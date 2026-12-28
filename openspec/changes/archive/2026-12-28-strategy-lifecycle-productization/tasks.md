# Tasks

## 1. 回测到运行的交接（backtest-run-handoff）

- [x] 1.1 在 `vnpy/web/services/strategy_run_service.py` 抽离共享创建校验并新增 `create_run_from_backtest`（校验记录归属与 `success` 状态、拒绝日线周期、比对当前源码哈希与 `source_hash`、支持显式覆盖、注入 `origin`），验证：新增 `tests/test_web_strategy_handoff.py` 覆盖成功交接、失败/取消/运行中拒绝、日线拒绝、源码不一致拒绝与显式覆盖均通过
- [x] 1.2 在 `vnpy/web/schemas/strategy_run.py` 增加交接请求模型，在 `vnpy/web/routers/strategy_run_router.py` 注册 `POST /api/strategy-runs/from-backtest` 并强制 `require_operator`，验证：测试覆盖 `viewer` 返回 403、跨用户返回 404、缺失合约参数/未知参数/缺失信号/AST 失败返回 400
- [x] 1.3 在实例快照输出 `origin`、`current_source_hash` 与 `source_drift`；在 `vnpy/web/routers/backtest_router.py` 的回测详情返回关联实例、删除被引用记录时返回 400，验证：测试断言交接前后归档 `meta.json` 与 `index.json` 内容不变、删除保护生效、解除引用后可删除
- [x] 1.4 前端 `web/src/views/RunDetail.vue` 增加「从回测创建策略运行」表单（预填配置、四项风控限额、源码不一致提示与覆盖确认），运行列表与详情展示来源及漂移标记，验证：`cd web && npm run build` 通过并用浏览器完成一次从回测详情创建运行实例的冒烟验证
- [x] 1.5 更新 `docs/community/app/web_interface.md`、`docs/community/app/strategy_manager.md`、`docs/community/app/strategy_ops_sop.md` 与 `AGENTS.md` 的交接流程与接口说明，验证：文档中的接口路径与请求字段与实际路由一致，且后端 `ruff check .` 通过

## 2. 准入检查与验收记录（promotion-readiness）

- [x] 2.1 新增 `vnpy/web/services/promotion_service.py`，实现全部检查项、按用户阈值读写与结果指纹计算，验证：单元测试覆盖每项检查的 `pass`/`warn`/`fail` 路径以及状态变化后指纹变化
- [x] 2.2 在 `vnpy/web/core/paths.py` 增加准入记录与阈值文件路径，新增 `vnpy/web/routers/promotion_router.py` 与 schema 并注册到应用：`POST /api/promotions/checks`、`GET/PUT /api/promotions/settings`、`POST/GET /api/promotions`、`GET /api/promotions/{promotion_id}`，验证：测试覆盖 `viewer` 可检查可读但修改阈值/保存返回 403、跨用户列表与详情不可见、按策略名/基准 `run_id`/候选 `run_id` 过滤正确
- [x] 2.3 在 `vnpy/web/security/deps.py` 增加 `require_admin`，实现保存时重算指纹不一致返回 409、存在 `fail` 时 `promote` 未豁免返回 400、`trader` 请求豁免返回 403、`admin` 填写原因豁免留痕、`defer` 允许存在 `fail`、已保存记录不可修改，验证：测试覆盖上述全部决策与豁免场景
- [x] 2.4 在回测记录详情与策略运行详情返回 `latest_promotion` 摘要，验证：测试覆盖详情包含最近验收摘要且不泄露其他用户记录
- [x] 2.5 前端在 `web/src/views/RunDetail.vue` 与 `web/src/views/StrategyRun.vue` 增加准入检查对话框、阈值设置与「上线验收」记录列表/过滤页面（豁免仅管理员填写原因），验证：`cd web && npm run build` 通过并用浏览器冒烟完成一次检查 → 保存暂缓记录 → 列表查看
- [x] 2.6 更新 `docs/community/app/web_interface.md`、`docs/community/app/strategy_ops_sop.md` 与 `AGENTS.md` 的准入接口、权限与界面说明，验证：文档描述与路由/字段一致，且 `ruff check .` 与 `mypy vnpy` 对新增服务通过

## 3. 运行期监控与告警（strategy-run-observability）

- [x] 3.1 扩展 `StrategyRun` 持久化字段 `last_tick_at`、`order_active_since`、`runtime_source_hash`、`monitor_alerts` 及快照 `active_alerts`/`active_alert_count`，实现告警创建、按告警键去重、确认与随状态迁移自动解除，验证：测试覆盖缺失新字段的旧 JSON 可正常加载、持续异常多轮检查不重复生成告警、实例停止/删除后活动告警自动解除
- [x] 3.2 新增 `vnpy/web/services/run_monitor.py` 的 `RunMonitorService` 与 `vnpy/web/core/config.py` 监控配置项，并在 `Runtime.start`/`close` 启停，验证：`check_once` 单元测试覆盖行情停滞、委托滞留、源码漂移、对账差异、风控拒单、当日亏损预警的触发条件与自动解除，以及监控间隔为 0 时不产生新告警
- [x] 3.3 实现 `strategy_run_alert` 用户定向推送与 `POST /api/strategy-runs/{run_id}/alerts/{alert_id}/ack`、`GET /api/strategy-runs/overview`，并在 `recover_interrupted_runs` 中解除遗留活动告警，验证：测试确认仅所属用户收到告警消息、其他用户无法读取或确认、`viewer` 可读总览但确认返回 403、待办分类与健康级别符合规则
- [x] 3.4 前端 `web/src/stores/strategyRun.ts` 与 `web/src/views/StrategyRun.vue`（必要时 `web/src/views/Dashboard.vue`）接入告警实时消息、活动告警展示与确认、运维总览与待办，验证：`cd web && npm run build` 通过并用浏览器冒烟验证告警展示与确认流程
- [x] 3.5 更新 `docs/community/app/web_interface.md`、`docs/community/app/strategy_ops_sop.md` 与 `AGENTS.md` 的监控环境变量、告警与总览说明，验证：环境变量表与 `vnpy/web/core/config.py` 一致，且 `ruff check .` 与 `mypy vnpy` 对新增代码通过

## 4. 运行实例运维操作（strategy-run-operations）

- [x] 4.1 实现 `PUT /api/strategy-runs/{run_id}/config`（仅 `created` 状态）与 `POST /api/strategy-runs/{run_id}/clone`（复制配置与来源、记录 `cloned_from`、支持覆盖、不继承运行态），验证：测试覆盖创建态编辑成功、非创建态返回 400、非法配置返回 400、复制实例运行态为空且原实例不变、`viewer` 返回 403、跨用户返回 404
- [x] 4.2 实现 `POST /api/strategy-runs/{run_id}/stop-with-flatten`（前置校验、停止并撤单、按最新价提交反向平仓、无行情合约返回未平数量、只平本实例归因持仓），验证：测试覆盖正常收尾、部分合约无行情、模拟盘同合约存在其他持仓时数量不被扩大、紧急停止或模拟盘未连接时拒绝且状态不变、`viewer`/跨用户/`created` 实例被拒绝
- [x] 4.3 在 `vnpy/web/services/trading_audit.py` 增加 `strategy_run_flatten` 动作记录，成功与失败均写入审计，验证：测试读取 `audit/trading.jsonl` 断言包含操作者、实例标识、提交委托与未平合约且不含敏感信息
- [x] 4.4 为 `POST /api/strategy-runs/{run_id}/start` 支持可选请求体 `{confirm_restart: bool}` 并实现残留持仓检查（策略级净持仓或模拟盘同合约净持仓非零），验证：测试覆盖有残留未确认返回 400 且状态不变、确认后启动并写日志、无残留无需确认、首次启动无需确认，并更新 `tests/test_web_strategy_run.py` 中受影响的旧用例
- [x] 4.5 前端 `web/src/views/StrategyRun.vue` 增加配置编辑、复制实例、停止并收尾平仓入口与残留持仓重启确认弹窗，验证：`cd web && npm run build` 通过并用浏览器冒烟验证重启确认与收尾平仓交互
- [x] 4.6 更新 `docs/community/app/web_interface.md`、`docs/community/app/strategy_ops_sop.md` 与 `AGENTS.md` 的运维操作说明与接口列表，验证：文档描述与接口字段一致，且 `ruff check .` 与 `mypy vnpy` 对新增代码通过

## 5. 集成验证

- [x] 5.1 运行 `python -m pytest tests -q`，验证全部后端测试（含新增与既有）通过且 `tests/test_web_no_qt.py` 无 Qt 依赖回归
- [x] 5.2 运行 `ruff check .`、`mypy vnpy` 与 `cd web && npm run build`，验证静态检查与前端构建全部通过
- [x] 5.3 按 `docs/community/app/strategy_ops_sop.md` 的 G2–G4 主路径在浏览器完成一次端到端冒烟：回测记录创建运行 → 驱动模拟行情 → 准入检查 → 保存验收记录 → 产生并确认告警 → 停止并收尾平仓，验证页面、接口与文档描述一致并留存截图

## Workflow follow-up

- 归档前运行 `openspec validate strategy-lifecycle-productization --strict`，确认本变更全部规格与任务校验通过。
- 按仓库评审要求完成实现、文档同步后归档本变更，并确认归档后的主规格更新正确。
