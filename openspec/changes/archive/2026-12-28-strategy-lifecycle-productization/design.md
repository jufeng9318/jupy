# Design

## Context

动机与范围见 `proposal.md`，行为契约见 `specs/` 下四个能力。这里只记录实现约束与关键技术决策。

现状与约束：

- 回测归档由 `vnpy/strategy_manager/recorder.py` 维护，`meta.json` 保存 `strategy_name`、`vt_symbols`、`interval`、`lab_name`、`signal_name`、`setting`、`status`、`source_hash`（sha1）与 `data_hash`，`runs/index.json` 通过文件锁原子更新；归档目录视为不可变历史。
- 策略运行由 `vnpy/web/services/strategy_run_service.py` 实现，记录持久化在 `<data_root>/users/<user_id>/strategy_runs/<run_id>.json`，写入使用临时文件替换的原子写；实例只驱动 `PAPER`，`PAPER` 为进程内存共享账本。
- Web 写接口统一 `Depends(require_operator)`，只读接口 `get_current_user`；角色以 `user.json` 磁盘记录为准。
- 推送通过 `EventHub.broadcast_to_user` 定向到实例所属用户，`Runtime` 持有单一 `loop`；后台线程（如 `GatewayMonitorService`）通过 `loop.call_soon_threadsafe` 交付消息。
- `uvicorn --workers` 必须为 1；`vnpy/web` 不得引入 Qt；不新增第三方依赖。

## Goals / Non-Goals

**Goals:**

- 交接、准入检查、监控告警与运维操作全部复用既有回测归档、策略引擎与模拟盘能力，不改变 Alpha 回测引擎与既有归档格式。
- 所有新增状态字段对旧运行记录向后兼容（缺省即视为无来源、无监控告警）。
- 新增自动化（监控告警）只做检测与提示，不自动下单、不自动停机、不自动启动策略。

**Non-Goals:**

- 不新增策略自动实盘、不调整实盘开关/确认令牌/人工下单链路。
- 不实现自动调参、自动风控平仓（收尾平仓仅由操作者显式触发且仅针对模拟盘归因持仓）。
- 不引入邮件/IM 外部通知，告警只通过页面与所属用户 WebSocket 推送。
- 不修改桌面 Qt 端策略管理的默认行为。

## Decisions

### D1 回测到运行的交接

- 新增 `POST /api/strategy-runs/from-backtest`（`require_operator`），请求体 `StrategyRunFromBacktestRequest`：`backtest_run_id`、`risk`（沿用 `StrategyRunRisk`）、可选 `setting` 覆盖、`ignore_source_mismatch: bool = false`。
- 服务端用当前用户的 `BacktestRecorder.load_run` 读取 `meta.json`；记录不存在或不属于当前用户返回 404，状态非 `success` 返回 400，`interval == "d"` 返回 400。
- 源码哈希沿用 `hashlib.sha1(source.encode("utf-8")).hexdigest()`，与 `StrategyManagerEngine` 写入 `source_hash` 的算法一致；先比较当前源码哈希与 `meta["source_hash"]`，不一致且未显式覆盖时返回 400（同时给出两个哈希）。随后复用已有的 `assert_safe`、策略类加载、参数 `validate_setting`、周期校验、合约列表校验、信号加载与 `validate_contract_settings`。
- 在现有 `create_run` 抽取共享校验/构建逻辑，交接仅额外注入 `origin` 字段。运行记录新增可选字段：

```json
"origin": {
  "backtest_run_id": "...",
  "source_hash": "...",
  "data_hash": "...",
  "linked_at": "...",
  "source_mismatch": false,
  "cloned_from": ""
}
```

- 快照额外计算 `current_source_hash` 与 `source_drift`（当前源码哈希是否仍等于 `origin.source_hash`）。`source_drift` 仅用于展示与监控告警，不阻止交接（交接时已单独保护）也不阻止启动（启动仍会执行 AST 校验）。
- 回测归档保持不可变：关联查询不改写 `meta.json`。`GET /api/backtests/runs/{run_id}` 通过扫描当前用户的运行实例（内存中按用户加载）收集 `origin.backtest_run_id == run_id` 的实例标识与摘要；生产线量级（单用户运行实例数十条）下扫描成本可接受，备选方案是在 `meta.json` 追加关联或在 `runs/index.json` 记录，两者都会破坏归档不可变/索引最小化原则，放弃。
- 删除保护放在 `backtest_router.delete_run`：删除前检查该用户是否存在引用该 `run_id` 的实例，存在则返回 400 并列出实例标识。

### D2 准入检查与验收记录

- 新增 `vnpy/web/services/promotion_service.py` 与 `vnpy/web/routers/promotion_router.py`（前缀 `/api/promotions`），在 `core/app.py` 注册路由。
- 检查项固定为以下标识，每项返回 `{id, category, title, status: pass|warn|fail, message, evidence}`：

| 检查项 id | 判定依据 |
| --- | --- |
| `data_contract_settings` | `validate_contract_settings`；缺失/不完整为 `fail` |
| `source_safety` | `assert_safe` 与策略类可加载；失败为 `fail` |
| `backtest_status` | 基准记录状态为 `success`，否则 `fail` |
| `backtest_metrics` | 依据用户阈值（`min_total_return`、`min_sharpe_ratio`、`max_drawdown_percent`），未配置的阈值不参与评估 |
| `source_consistency` | 当前源码哈希与基准 `source_hash` 相等，否则 `fail` |
| `data_consistency` | 当前数据目录指纹与基准 `data_hash` 相等，不等为 `warn`（复用 `compute_data_fingerprint`） |
| `run_config_match` | 候选实例的策略、合约列表、周期、数据目录、信号与参数与基准一致，否则 `fail` |
| `run_activity` | 候选实例 `bars_processed > 0`，否则 `fail` |
| `run_reconciliation` | 复用 `StrategyRun.reconciliation_locked()`：存在非零合约差额或账本异常为 `fail` |
| `run_risk_limits` | `max_position` 或 `max_daily_loss` 为 0 判 `fail`；`max_order_volume` 或 `max_orders_per_minute` 为 0 判 `warn` |
| `live_trading_switch` / `live_gateway_added` / `live_no_halt` | 仅 `target == "live"` 时加入：`WebConfig.trading_enabled` 为真、指定网关已在 `main_engine.gateways` 注册、`runtime.trading_halted` 为假；不满足为 `fail` |

- 阈值按用户保存在 `<user_root>/promotion_setting.json`（复用 `get_user_root`，原子写），`GET /api/promotions/settings` 用 `get_current_user`，`PUT` 用 `require_operator`。
- 检查结果指纹 `fingerprint` 为规范 JSON 的 sha1，输入包含：请求参数（策略、基准 `run_id`、候选 `run_id`、目标、网关）、阈值快照、当前源码哈希、当前数据指纹、候选实例快照关键字段（状态、配置、`bars_processed`、`updated_at`、对账结果）与逐项检查结果。保存验收记录时服务端重新执行评估并与请求指纹比较，不一致返回 409。
- 验收记录保存在 `<user_root>/strategy_promotions/<promotion_id>.json`，一次写入不可修改；列表按 `created_at` 倒序读取文件，支持按 `strategy_name`、`backtest_run_id`、`candidate_run_id` 过滤。只读接口 `get_current_user`，保存接口 `require_operator`。
- 豁免校验：在 `vnpy/web/security/deps.py` 增加 `require_admin`（读取 `user_profile` 的 `role` 字段判断 `admin`，保持与现有角色校验一致）。保存 `promote` 且存在 `fail` 项时：未声明豁免返回 400 并列出失败项；声明豁免但非管理员返回 403；管理员需提供非空原因，记录中保存 `override: {used, reason, by, waived_checks}`。`defer` 不要求豁免。
- 回测记录详情与运行详情返回 `latest_promotion` 摘要（标识、决策、目标、创建时间），由对应路由查询 `promotion_service`；运行快照本身不写回映射，避免跨服务写入耦合。

### D3 运行期监控与服务告警

- 新增 `vnpy/web/services/run_monitor.py` 的 `RunMonitorService`，结构对齐 `GatewayMonitorService`：`Runtime.start` 启动后台线程，`Runtime.close` 停止；`check_once()` 供测试与手动调用。配置项加入 `WebConfig`：

| 环境变量 | 默认值 | 含义 |
| --- | --- | --- |
| `VNPY_WEB_STRATEGY_RUN_MONITOR_INTERVAL` | `10` | 检查间隔秒，`0` 关闭后台检查 |
| `VNPY_WEB_RUN_STALE_TICK_SECONDS` | `300` | 行情停滞阈值 |
| `VNPY_WEB_RUN_ORDER_STALE_SECONDS` | `300` | 活动委托滞留阈值 |
| `VNPY_WEB_RUN_REJECT_WINDOW_SECONDS` | `300` | 拒单统计窗口 |
| `VNPY_WEB_RUN_REJECT_THRESHOLD` | `5` | 窗口内拒单告警阈值 |
| `VNPY_WEB_RUN_LOSS_WARN_RATIO` | `0.8` | 当日亏损预警比例 |

- `StrategyRun` 记录新增可向后兼容字段：
  - `last_tick_at`：收到 `PAPER` tick 的墙钟时间（ISO 字符串），用于行情停滞判断；
  - `order_active_since`：`vt_orderid -> 委托首次进入活动状态的时间`，委托结束或撤单后移除；
  - `runtime_source_hash`：启动时的源码哈希（无交接来源时作为源码漂移基准）；
  - `monitor_alerts`：按告警键（`stale_feed`、`stale_order:<vt_orderid>`、`source_drift`、`reconciliation_diff`、`risk_rejection`、`daily_loss_warning`）保存告警对象，字段含 `id`、`kind`、`severity`、`status`（`active`/`resolved`）、`message`、`evidence`、`created_at`、`resolved_at`、`acknowledged`、`ack_by`、`ack_at`；去重与自动解除以该字典为准，不受既有 `alerts` 列表截断影响。
- 原 `alerts` 列表继续保留并记录告警创建、确认、解除事件（带 `alert_id`、`kind`、`severity`、`status`），遵循 `MAX_ALERT_COUNT`，快照 `alerts` 返回该历史列表，另外返回 `active_alerts` 与 `active_alert_count`。
- 监控检查规则（单次 `check_once` 遍历各用户已加载/按需加载的运行实例）：
  - `stale_feed`：`status == "running"` 且 `now - last_tick_at > 阈值`；新 tick 触发解除；`paused` 不检查。
  - `stale_order`：`active_orderids` 中存在持续活动超过阈值的委托；委托结束或撤单时移除并解除。
  - `source_drift`：基准哈希取 `origin.source_hash`（若有非空来源），否则取 `runtime_source_hash`；当前源码哈希由 `StrategyManagerEngine.read_source` 计算；相等解除。重启时无来源实例会用当前源码更新 `runtime_source_hash`。
  - `reconciliation_diff`：调用 `reconciliation_locked()`，存在差额或 `anomalies` 非空即告警，告警文案提示模拟盘共享账户。
  - `risk_rejection`：统计 `risk_rejections` 中位于滑窗内的条目数与规则集合，达到阈值告警；窗口内回落解除。
  - `daily_loss_warning`：`max_daily_loss > 0`、`daily_pnl <= -max_daily_loss * 比例` 且状态不是 `risk_stopped` 时告警。
- 告警解除时机：实例进入 `stopped`、`risk_stopped`、`error`、`interrupted` 或被删除时统一解除全部活动监控告警（在状态迁移方法内加锁调用 helper）；`recover_interrupted_runs` 加载时同样将遗留活动告警标为解除。
- 推送：新增 `broadcast_alert(user_id, alert)`，消息 `{"type": "strategy_run_alert", "data": {...}}`，通过 `loop.call_soon_threadsafe(hub.broadcast_to_user, ...)` 仅发给实例所属用户；不改变既有 `strategy_run` 快照推送频率。
- 新接口（全部在 `strategy_run_router.py`，注意 `/overview` 需定义在 `/{run_id}` 之前）：
  - `GET /api/strategy-runs/overview`（`get_current_user`）：按用户汇总健康级别、活动告警计数与级别分布、待办分类、最近 `last_tick_at`/`last_bar_time`/`updated_at`。健康级别：状态为 `error`/`interrupted`/`risk_stopped` 为 `error`，状态为 `paused` 或存在活动告警为 `warning`，其余为 `normal`。
  - `POST /api/strategy-runs/{run_id}/alerts/{alert_id}/ack`（`require_operator`）：写确认人与时间，更新 `alerts` 历史并推送。
- 锁与线程：监控检查获取实例锁做状态读取与标记，避免跨实例嵌套锁；I/O（读源码、读模拟盘状态、持久化）在监控线程顺序执行；`EventEngine` 线程只更新 tick 时间与委托活动时间等轻量字段。

### D4 运行实例操作

- 校验复用：将 `create_run` 中的源码校验、参数合并校验、周期/合约/数据目录/信号/风控校验抽为内部方法，供创建、配置编辑、复制、交接共同使用。
- 配置编辑：`PUT /api/strategy-runs/{run_id}/config`（`require_operator`），请求体为配置字段子集（不含状态与来源）；仅 `status == "created"` 允许，否则 400；成功后追加日志「配置已更新」并广播快照。
- 复制：`POST /api/strategy-runs/{run_id}/clone`（`require_operator`），请求体可选覆盖字段（合约、周期、数据目录、信号、参数、风控）；保留原实例来源并写入 `origin.cloned_from`；新实例通过统一校验后以 `created` 创建，不复制任何运行态字段。
- 停止并收尾平仓：`POST /api/strategy-runs/{run_id}/stop-with-flatten`（`require_operator`）。
  - 前置校验：`status != "created"`、未处于紧急停止、`PAPER` 已连接；任一不满足在改变状态前拒绝。
  - 流程：先按停止语义置 `stopped` 并调用 `_cancel_active_orders_locked()`，随后遍历 `net_positions` 中绝对值大于容差的合约；从 `PaperGateway` 的 ticks 缓存读取最新价，无有效价格则记入 `unflattened`；有价格则取整到合约 `pricetick`，按净持仓方向提交反向平仓限价单（净多卖、净空买，`offset` 使用平仓枚举），并通过内部下单方法把委托号登记到 `own_orderids`/`active_orderids`/`orders`，使现有委托与成交事件处理自动归因到本实例台账。
  - 内部平仓下单绕过策略风控限额（目的为降低风险），但仍校验紧急停止、模拟盘连接、有效价格与数量大于 0；委托在后续 `PAPER` tick 撮合，结果返回已提交委托与未平合约。
  - 审计：调用 `trading_audit.record_event(user_id, "strategy_run_flatten", gateway_name=PAPER_GATEWAY_NAME, ...)`，成功与失败均写入，记录实例、合约、委托号与未平原因。
- 重启确认：`POST /api/strategy-runs/{run_id}/start` 新增可选请求体 `{confirm_restart: bool = false}`。
  - 需确认条件：实例曾经启动过（`started_at` 非空或状态属于 `stopped`/`risk_stopped`/`error`/`interrupted`），且存在残留：`net_positions` 任一非零，或 `PAPER` 账户在 `vt_symbols` 上净持仓非零。
  - 未携带确认时返回 400，错误信息按合约列出策略级与模拟盘残留数量；调用方在启动前不会触发 `_reset_runtime_state_locked`。携带确认时按现有语义重置策略级状态并启动，追加日志「已确认重启（存在残留持仓）」。
  - 既有测试与脚本中涉及“存在残留持仓的停止实例再次启动”的用例需要补充确认标志；无残留场景行为不变。

### D5 权限、路径与审计

- 新增写入接口全部使用 `require_operator`，详情与列表使用 `get_current_user`；跨用户访问统一返回 404。`require_admin` 负责验收记录豁免校验。
- `vnpy/web/core/paths.py` 新增 `get_user_promotion_path(user_id)` 与 `get_user_promotion_setting_path(user_id)`；所有读写显式 `encoding="UTF-8"`，文件写入沿用临时文件替换的原子写。
- 新增审计动作仅 `strategy_run_flatten`（写入现有 `audit/trading.jsonl`），不记录任何连接凭据；配置编辑、复制、重启确认、告警确认写入实例自身日志或告警记录。

## Risks / Trade-offs

- [共享模拟盘导致对账差异告警与准入失败误报] → 告警与检查项文案明确指出共享账户可能来自其它策略或手动持仓，并展示差额证据；SOP 与文档提示先清理或隔离模拟盘。
- [交接来源保留回测基准，源码迭代后持续提示漂移] → 交接与克隆保留来源用于追溯；漂移为 warning，不阻塞启动；需要更新基准时按新回测重新交接。无来源实例重启时刷新 `runtime_source_hash`。
- [残留持仓重启确认改变既有自动化行为] → 仅在存在残留时要求确认，无残留与首次启动保持原行为；同步更新前端确认弹窗、既有测试与文档。
- [收尾平仓依赖最新行情且成交异步] → 响应只保证委托提交结果，未平合约明确返回；实际成交以委托/成交列表与对账为准；无行情时不报假成功。
- [监控线程与事件线程的并发与锁竞争] → 监控按实例顺序取锁、锁内不做阻塞 I/O；推送始终通过所属用户定向方法；监控间隔可设为 0 完全关闭，便于故障隔离。
- [管理员豁免被滥用] → 仅磁盘角色为 `admin` 可豁免，必须填写原因并记录豁免项，验收记录不可修改且可查询审计。
- [旧运行记录兼容性] → 新字段全部有缺省值（`origin=None`、`runtime_source_hash=""`、`monitor_alerts={}`、`order_active_since={}`），读取旧 JSON 不报错；不存在一次性数据迁移。

## Migration Plan

- 部署：更新代码并重启单一 Web 进程即可生效，无数据库或归档迁移；新环境变量均有默认值。
- 回滚：新功能均为增量接口与可选字段；回滚代码后旧版本可忽略新记录字段，验收记录目录与新增配置保持无害。回滚前无需删除数据。
- 文档与测试同步：随各组任务更新 `docs/community/app/web_interface.md`、`strategy_manager.md`、`strategy_ops_sop.md` 与 `AGENTS.md`，并补充 `tests/test_web_*.py` 与前端构建验证。

## Open Questions

无。默认阈值、告警比例等均可通过配置调整，不阻塞实现。
