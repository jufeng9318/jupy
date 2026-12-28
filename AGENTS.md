# AGENTS.md

本文件面向在本仓库中工作的编码智能体与开发者，说明项目结构、开发流程、代码约定和常见陷阱。修改代码或文档前请先阅读。

## 1. 项目概览

本仓库是 VeighNa（vnpy）量化交易框架的核心代码，版本见 [vnpy/__init__.py](vnpy/__init__.py)（当前 `4.4.0`）。在官方框架基础上，本仓库包含以下定制内容：

- **策略管理模块**：[vnpy/strategy_manager](vnpy/strategy_manager)。基于 `vnpy.alpha` 的 Alpha 策略管理 App，提供策略注册、源码在线编辑与重载、参数反射、回测执行与结果归档、参数优化等能力。
- **全局配置选项卡**：[vnpy/trader/ui/widget.py](vnpy/trader/ui/widget.py) 中的 `GlobalDialog`。配置项按 `font.`、`log.`、`email.`、`datafeed.`、`database.` 前缀分组为选项卡，并在邮件、数据服务、数据库选项卡提供“测试连接”按钮。
- **Web 接口**：[vnpy/web](vnpy/web)。基于 FastAPI + Uvicorn 的浏览器端后端，配套 [web](web) 目录下的 Vue3 + Vite 前端工程，使交易平台可在无图形界面的 Linux 服务器上运行。桌面 Qt 界面保持不变，二者并存。

核心框架组成：

| 目录 | 职责 |
| --- | --- |
| [vnpy/event](vnpy/event) | 事件引擎与事件对象，模块间解耦通信 |
| [vnpy/trader](vnpy/trader) | 交易对象、主引擎、应用/网关/数据服务/数据库抽象、UI 组件 |
| [vnpy/alpha](vnpy/alpha) | AlphaLab、数据集与因子、模型、策略模板、回测引擎 |
| [vnpy/chart](vnpy/chart) | K 线图表控件 |
| [vnpy/rpc](vnpy/rpc) | RPC 服务端/客户端 |
| [vnpy/strategy_manager](vnpy/strategy_manager) | 策略管理 App（引擎、回测记录器、UI） |
| [vnpy/web](vnpy/web) | Web 后端（路由、服务、事件桥接、安全校验、回测子进程） |
| [web](web) | Vue3 + Vite 前端工程，构建产物输出到 `vnpy/web/static/dist` |
| [tests](tests) | pytest 测试，包括 Alpha 因子、回测、策略管理与 Web 接口 |
| [examples](examples) | 各功能的可运行示例与 Notebook |
| [docs](docs) | Sphinx 文档（`.rst` 目录 + `.md` 正文） |

Qt 依赖（PySide6 / pyqtgraph）仅集中在 `vnpy/trader/ui`、`vnpy/chart`、`vnpy/strategy_manager/ui` 三个目录；`vnpy/web` 及其依赖链不引入 Qt，可运行在无图形界面的服务器上（由 `tests/test_web_no_qt.py` 保证）。

## 2. 环境与安装

- Python >= 3.10（推荐 3.13），支持 Windows / Ubuntu / macOS。
- 必需依赖见 [pyproject.toml](pyproject.toml) 的 `dependencies`；策略管理与 Alpha 回测需要可选依赖组 `alpha`（`polars`、`scipy`、`scikit-learn`、`lightgbm`、`torch`、`pyarrow` 等）。
- 桌面 Qt 界面依赖可选组 `desktop`（`PySide6`、`pyqtgraph`、`qdarkstyle`）。默认安装与 Docker Web 镜像都不安装 Qt，只有运行桌面界面、桌面示例或 Qt UI 测试时才需要安装该组。

```bash
# 开发安装（推荐可编辑模式）
python -m pip install -e .
python -m pip install -e ".[alpha]"   # 使用 alpha / strategy_manager 时必须
python -m pip install -e ".[web]"     # 使用 Web 接口时必须
python -m pip install -e ".[desktop]" # 使用桌面 Qt 界面或桌面示例时必须
python -m pip install -e ".[dev]"     # 类型存根与构建工具

注意：`install.bat`、`install.sh`、`install_osx.sh` 面向桌面用户，安装的是 `.[desktop]`；Docker Web 镜像安装 `.[alpha,web]`，不包含 Qt。

# 前端依赖与构建
cd web && npm install && npm run build

# 或使用仓库脚本（Windows / Ubuntu / macOS）
install.bat
bash install.sh
bash install_osx.sh
```

注意：`vnpy/strategy_manager` 在模块导入阶段就依赖 `polars`，未安装 `alpha` 可选依赖时导入会失败。

Linux 上 ta-lib 需源码编译（见 `install.sh`）；Docker 镜像已内置该步骤。容器必须设置 `TZ` 与安装 `tzdata`，否则 `tzlocal` 解析出的时区不是本地时区，K 线时间会偏移。

## 3. 常用命令

| 目的 | 命令 |
| --- | --- |
| 代码风格检查 | `ruff check .` |
| 静态类型检查 | `mypy vnpy` |
| 运行测试 | `python -m pytest tests -q` |
| 运行单个测试文件 | `python -m pytest tests/test_strategy_manager.py -q` |
| 启动带策略管理模块的示例 | `python examples/strategy_manager/run.py` |
| 启动基础交易平台示例 | `python examples/veighna_trader/run.py` |
| 启动 Web 服务 | `python examples/web/run.py` |
| 构建前端 | `cd web && npm run build` |
| 构建文档 | `sphinx-build -b html docs docs/_build/html` |

构建文档需要额外安装 `sphinx` 与 `recommonmark`（`pyproject.toml` 未包含）。无图形界面的 Linux 环境运行 UI 测试时可设置 `QT_QPA_PLATFORM=offscreen`。

## 4. 架构要点

### 应用模型

- 应用继承 `vnpy.trader.app.BaseApp`，声明 `app_name`、`app_module`、`app_path`、`display_name`、`engine_class`、`widget_name`、`icon_name`。
- 通过 `main_engine.add_app(AppClass)` 注册；主引擎据此实例化引擎，并在打开窗口时延迟创建 `vnpy.<app>.ui.widget` 中的控件。
- 引擎继承 `vnpy.trader.engine.BaseEngine`，构造时传入 `MainEngine` 与 `EventEngine`；跨模块通信优先使用事件，避免直接耦合。
- 网关、数据服务、数据库分别实现 `BaseGateway`、`BaseDatafeed`、`BaseDatabase` 抽象接口。

### Alpha 回测

- `vnpy.alpha.lab.AlphaLab` 管理本地数据目录（K 线、合约配置、信号、数据集、模型）。
- `vnpy.alpha.strategy.BacktestingEngine` 负责加载数据、逐 bar 驱动策略、撮合、统计；`AlphaStrategy` 子类实现 `on_init`、`on_bars`、`on_trade`。
- 策略参数通过 `setting` 字典按类属性名注入；未知参数会被模板静默忽略，因此策略管理模块在回测前调用 `validate_setting` 显式报错。
- 信号 DataFrame 的 schema 为 `datetime`、`vt_symbol`、`signal`，可通过 `AlphaLab.save_signal` / `load_signal` 存取。
- 撮合规则：`set_parameters` 接收 `price_limit`（默认 0.10，按 A 股主板近似）与 `slippage`（默认 0），合约参数中的同名可选字段可逐合约覆盖，`price_limit=0` 关闭涨跌停；首根无前收盘价的 K 线不限制涨跌停。假设与简化项见 `docs/community/app/web_interface.md`。

### 策略管理模块

- 注册表：`<运行时目录>/strategy_manager/strategies.json`，条目包含 `name`、`module_name`、`class_name`、`file_path`、`setting`。
- 策略源文件：`<运行时目录>/strategy_manager/strategies/<name>.py`；`module_name` 必须与文件名词干一致。
- 动态加载：将策略目录加入 `sys.path`，`importlib.import_module` 后 `importlib.reload`，再校验类是否为 `AlphaStrategy` 子类。
- 回测记录：`BacktestRecorder` 为每次运行创建独立目录，写入 `meta.json`、`stats.json`、`daily.parquet`、`orders.csv`、`trades.csv`，并维护 `runs/index.json`；失败的回测同样落盘并记录 `error`。索引更新使用文件锁与原子写，服务重启时会把遗留的 `running` 记录标记为失败。
- 可复现：`meta.json` 额外保存 `lab_name`、策略源码快照 `source`、`source_hash`、数据文件指纹 `data_hash`；Web 端可查看源码快照并基于原参数一键复跑。
- 取消：用户取消时抛出 `BacktestCancelled`，记录状态为 `cancelled`，与失败状态区分。
- 参数优化：使用 `run_bf_optimization` / `run_ga_optimization`，每个参数组合在子进程中执行一次完整回测，结果分别归档为独立 run。
- UI 执行：`BacktestWorker`（`QThread`）运行回测，进度经 `engine.on_progress` 上报，取消经 `engine.should_stop` 在检查点生效。

### Web 接口

- 分层：`vnpy/web/core`（配置、运行时、路径、异常）、`vnpy/web/security`（AST 白名单、鉴权）、`vnpy/web/bridge`（事件桥接）、`vnpy/web/services`（业务适配）、`vnpy/web/routers`（HTTP 路由）、`vnpy/web/workers`（回测子进程）。
- 页面结构：`web/src/layouts/MainLayout.vue` 的菜单顺序固定为总览、数据管理、交易、策略管理、回测、回测记录、策略运行、AI 助手、全局配置；交易页 `Trading.vue` 直接嵌入 `Monitor.vue`，不再保留独立的实时监控路由与菜单，修改菜单或页面归属时需同步 `web/src/router/index.ts`。全局悬浮的智能客服组件 `SupportAssistant.vue` 也挂载在 `MainLayout.vue`。
- 事件桥接：`EventBridge` 通过 `EventEngine.register_general` 一次性接管全部事件，用 `loop.call_soon_threadsafe` 送入 asyncio 侧；tick 与 log 在 asyncio 侧限流合并。
- 订阅者模型：每个 WebSocket 连接持有一个 `Subscriber`（channel 集合 + symbol 集合 + 独立队列），队列满时丢弃最旧帧，慢客户端不阻塞其他连接。`backtest_progress` 含策略名与 run_id，必须通过 `broadcast_to_user` 按任务所属用户定向推送，不能使用全局 `broadcast`。
- 账号与权限：首个注册账号为 `admin`，后续注册为 `trader`；`viewer` 为只读角色。所有写接口（策略/数据/回测/配置修改、交易与添加接口）统一使用 `security.deps.require_operator`，角色以 `user.json` 磁盘记录为准（优先于令牌中的 role）；`get_current_user` 仅用于只读接口。
- 源码安全：`vnpy/web/security/ast_guard.py` 是用户源码进入系统的唯一闸门，在「保存源码」、「启动回测」以及「创建/启动策略运行」入口强制执行。桌面的 `check_syntax` 只做 `ast.parse`，两者不可互相替代。
- 回测隔离：一个回测一个 `spawn` 子进程，进度经 `multiprocessing.Queue`，取消经 `multiprocessing.Event`；子进程入口 `backtest_worker_entry` 必须定义在模块级。参数优化同样在独立子进程中按参数组合顺序执行，每个组合归档为独立 run 并共享 `optimization_id`。
- 回测排队：`BacktestService` 用 FIFO 待执行队列，槽位满时立即返回 `pending` 快照与 `queue_position`，由 `release_slot` 按顺序把槽位交给下一个任务并启动；排队上限由 `VNPY_WEB_MAX_QUEUED_BACKTESTS` 控制，结束后任务快照保留 1 小时由 `_purge_expired` 清理，排队任务可直接取消。
- 回测超时：`BacktestService` 在进度轮询中检查超时，超时后先置位取消事件，仍未退出则终止子进程并标记失败。
- 回测前校验：`BacktestService.start` 与 `start_optimization` 在入队前通过 `validate_contract_settings` 检查合约参数的 `long_rate`/`short_rate`/`size`/`pricetick`，缺失或不完整时返回 400。
- 交易替代：`trading_router` 提供连接/断开网关（实盘网关需 `VNPY_WEB_TRADING_ENABLED=1`、接口必须已添加，连接与下单还必须先经 `POST /api/trading/live/confirm` 获取一次性确认令牌；内置模拟盘 `PAPER` 不受开关和令牌限制）、合约查询（`flt` 大小写不敏感匹配并返回 `price_digits`）与活动委托列；`/api/trading/gateways` 返回已注册的接口名。前端交易页含接口目录、紧急停止栏、模拟盘行情卡片、合约规则、网关连接监控与成交回报对账、合约查询与断开按钮，监控面板支持活动委托、单笔撤单与持仓回填平仓。实盘连接与下单在前端需输入确认短语后申请令牌，再携带令牌调用接口。
- 内置模拟盘：`vnpy/web/services/paper_gateway.py` 的 `PaperGateway`（`default_name="PAPER"`）在 `gateway_catalog.GATEWAY_SPECS` 中以 `builtin=True` 登记并随 `Runtime` 启动自动注册，无需安装接口包；`trading_service.connect` 对模拟盘仍保存连接配置。模拟盘在内存中维护资金、冻结、手续费、持仓与委托，缓存 `EVENT_TICK`/`EVENT_CONTRACT` 并在 `publish_tick` 推送模拟行情时撮合活动委托；支持限价、市价、STOP、FAK、FOK、部分成交、撤单释放冻结与 `reset`/`get_state`/`check_consistency`。`POST /api/trading/paper/tick` 推送模拟行情、`POST /api/trading/paper/reset` 重置账本，均写审计。市场规则与费用模型对齐阶段 A：`get_effective_rule`/`set_contract_rule` 支持逐合约配置 `price_limit`、`slippage`、`long_rate`、`short_rate`、`size`、`pricetick`（`GET/POST /api/trading/paper/rules` 与前端“合约规则”），默认股票交易所涨跌停 `0.10`、其它交易所 `0`，滑点 `0`，多/空费率默认等于 `fee_rate`；以该合约上一笔 tick 作为 `pre_close`，委托价格超出涨跌停范围时拒单，成交价按滑点调整、按 `pricetick` 取整并夹取在涨跌停内。重置账本保留已配置规则但清空 `pre_closes`。简化假设（卖空不占保证金、不模拟 T+1/日终结算/一字板排队、重启后账本重置）需保持文档同步。
- 紧急停止与对账：`Runtime.trading_halted` 保存进程级紧急停止状态；`POST /api/trading/emergency-stop` 撤销全部活动委托、禁止新委托与连接网关（撤单、断开、重置模拟盘仍允许）、清空待用实盘确认令牌并自动暂停运行中的策略，`POST /api/trading/emergency-resume` 解除；断开模拟盘 `PAPER` 同样会暂停运行中的策略并写入告警；紧急停止期间网关监控不会自动重连。`GET /api/trading/status` 返回开关、紧急停止、模拟盘连接状态与 `gateways` 监控健康状态，`GET /api/trading/reconciliation` 返回各网关统计、成交回报对账 `trade_reconciliation` 与模拟盘账本一致性检查结果。前端交易页根据 `auth.tradingEnabled` 与网关 `paper` 标志分别放行模拟盘操作，紧急停止时禁用新委托。
- 受控实盘与网关监控：`trading_service` 提供一次性实盘确认令牌（`LiveConfirmation`，`issue_live_confirmation` / `consume_live_confirmation` / `clear_live_confirmations`，存于 `Runtime.live_confirmations`，由 `trading_lock` 保护，默认 TTL `live_confirm_ttl=120s`，绑定 `user_id`/`action`/`gateway_name`，动作限 `connect`/`order`）；实盘连接和下单必须携带有效令牌，模拟盘不受影响。`GatewayMonitorService`（`vnpy/web/services/gateway_monitor.py`）在 `Runtime.start` 启动后台线程（默认 5 秒，可通过 `VNPY_WEB_GATEWAY_MONITOR_INTERVAL` 调整，测试设 0 可关闭）并可由 `check_once` 手动驱动：读取网关 `connected` 属性，对曾连接且非显式断开的网关按指数退避（`gateway_reconnect_delay` 到 `gateway_reconnect_max_delay`）调用保存的连接配置重连，连接请求有 `gateway_connect_grace` 宽限期，用户断开后 `desired=False` 不再自动重连，紧急停止期间冻结重连；缺少 `connected` 属性的网关按内部自管理处理并视为已连接。`build_trade_reconciliation` 校验成交回报与主引擎委托累计成交是否一致，异常按网关并入对账结果。`trading_audit` 新增 `live_confirm` 与 `paper_rules` 动作记录。
- 策略自动运行：`vnpy/web/services/strategy_run_service.py` 的 `StrategyRunService` / `StrategyRun` 以模拟盘 `PAPER` 的 `EVENT_TICK` 驱动 `AlphaStrategy`，按 1m/5m/15m/1h 将 tick 聚合为全局周期 K 线，仅在周期切换时调用 `on_bars`（首次 tick 初始化周期，复制上一周期全部合约 K 线）；只接受 `PAPER` 行情与本策略自身委托归属。`StrategyRun` 实现 `AlphaStrategy` 所需的 `get_signal`/`write_log`/`get_cash_available`/`get_holding_value`/`send_order`/`cancel_order` 接口，按策略维护净持仓、均价、已实现/浮动盈亏、手续费与周期级每日盈亏，并可通过 `GET /api/strategy-runs/{run_id}/reconciliation` 与模拟盘账户持仓对账。生命周期状态为 `created` / `running` / `paused` / `stopped` / `risk_stopped` / `error` / `interrupted`；暂停会撤销活动委托并继续记录最新价用于估值，停止先置为非运行状态再撤单，保证停止后不再发单；`on_init`/`on_bars`/`on_trade` 回调异常会将实例置为 `error` 并告警。
- 策略运行风控与通知：下单前依次检查紧急停止、模拟盘连接、单笔数量 `max_order_volume`、总仓 `max_position`（含在途委托）、当日亏损 `max_daily_loss`、每分钟下单次数 `max_orders_per_minute`，任一限制为 0 表示不启用；拒单写入 `risk_rejections`、日志与 `warning` 告警，日亏损触发时置为 `risk_stopped` 并撤销活动委托。告警与日志保存在运行记录中，状态/持仓/委托/成交/日志变化经 `EventHub.broadcast_to_user` 以 `{"type": "strategy_run", "data": snapshot}` 只推送给所属用户；断线与异常停止通过告警与日志感知（邮件/IM 暂未接入）。
- 策略运行持久化与恢复：每个实例持久化为 `<data_root>/users/<user_id>/strategy_runs/<run_id>.json`（`paths.get_user_strategy_run_path`），服务启动时 `recover_interrupted_runs` 将遗留的 `running` / `paused` 记录标为 `interrupted`（错误信息“服务重启导致策略运行中断，请人工确认后重新启动”）并追加告警；`Runtime.close` 同样会中断活动实例。关闭的实例只能删除，运行/暂停中的实例禁止删除；重新启动会重置运行期状态。模拟盘 `PAPER` 是部署级共享账户，策略级对账在同一账户存在其它策略或手动持仓时会如实提示差异。
- 回测到运行交接：`StrategyRunService.create_run_from_backtest` 与 `POST /api/strategy-runs/from-backtest`（`require_operator`，请求含 `backtest_run_id`、可选 `setting`、`risk`、`ignore_source_mismatch`）将成功回测转为运行实例：校验记录归属与 `success` 状态、拒绝日线、核对合约参数与 AST、比对当前策略源码与 `meta.source_hash`（不一致需显式覆盖），并写入 `origin`（`backtest_run_id`/`source_hash`/`data_hash`/`linked_at`/`source_mismatch`/`cloned_from`）。快照输出 `origin`、`current_source_hash`、`source_drift`；回测详情 `GET /api/backtests/runs/{run_id}` 返回关联 `strategy_runs` 与 `latest_promotion`，被运行实例引用的回测记录禁止删除（400）；交接不修改归档 `meta.json` 与 `runs/index.json`。
- 上线准入与验收：`vnpy/web/services/promotion_service.py` 实现 `POST /api/promotions/checks` 的检查项（合约参数、源码安全、回测状态/指标阈值、源码与数据一致性、运行配置匹配、运行活跃度、对账、风控限额，以及 `live` 专属的实盘开关、网关已添加、非紧急停止）；阈值保存在 `<user_root>/promotion_setting.json`（`GET/PUT /api/promotions/settings`，PUT 要求操作员，字段非负且可空），验收记录不可变保存在 `<user_root>/strategy_promotions/<promotion_id>.json`（`POST/GET /api/promotions`、`GET /api/promotions/{promotion_id}`），保存时重算指纹不一致返回 409；存在 `fail` 时 `promote` 未豁免返回 400、`trader` 请求豁免返回 403、仅 `admin` 可填原因豁免并留痕，`defer` 允许失败项。`deps.py` 的 `require_admin` 与 `get_operator_actor` 用于角色校验。
- 运行期监控与告警：`vnpy/web/services/run_monitor.py` 的 `RunMonitorService` 在 `Runtime.start`/`close` 启停，间隔 `VNPY_WEB_STRATEGY_RUN_MONITOR_INTERVAL`（默认 10 秒，0 关闭）；检测 `stale_feed`、`stale_order:<vt_orderid>`、`source_drift`、`reconciliation_diff`、`risk_rejection`、`daily_loss_warning`，相关阈值环境变量为 `VNPY_WEB_RUN_STALE_TICK_SECONDS`、`VNPY_WEB_RUN_ORDER_STALE_SECONDS`、`VNPY_WEB_RUN_REJECT_WINDOW_SECONDS`、`VNPY_WEB_RUN_REJECT_THRESHOLD`、`VNPY_WEB_RUN_LOSS_WARN_RATIO`。告警存于 `monitor_alerts`，按 `key` 去重，状态 `active`/`resolved`，可确认；实例停止/风控停机/异常/中断/删除/重启恢复时自动解除。快照返回 `active_alerts`/`active_alert_count`；新告警与确认变化经 `EventHub.broadcast_to_user` 以 `{"type": "strategy_run_alert", "data": {...,"run_id": ...}}` 只推送所属用户。`GET /api/strategy-runs/overview` 返回健康级别与待办统计，`POST /api/strategy-runs/{run_id}/alerts/{alert_id}/ack` 要求操作员。旧运行记录缺失监控字段时按空值加载。
- 运行实例运维操作：`PUT /api/strategy-runs/{run_id}/config` 仅允许 `created` 状态修改配置并写日志；`POST /api/strategy-runs/{run_id}/clone` 复制配置与 `origin`（新实例 `cloned_from` 为来源实例），不继承运行态；`POST /api/strategy-runs/{run_id}/stop-with-flatten` 先停止/撤单，再按模拟盘最新价对 `net_positions` 中本实例归因持仓提交反向平仓（引用 `strategy_flatten:{run_id}` 用于成交/委托归因），返回 `submitted`/`unflattened`，`created`、紧急停止或模拟盘未连接时拒绝，成功与失败均写交易审计 `strategy_run_flatten`；`POST /api/strategy-runs/{run_id}/start` 支持可选 `{"confirm_restart": bool}`，曾启动过的实例存在策略级或模拟盘同合约残留净持仓且未确认时返回 400 并提示，确认后写日志「已确认重启（存在残留持仓）」。
- 交易审计：`vnpy/web/services/trading_audit.py` 将添加接口、连接/断开、下单、撤单、全撤、紧急停止/解除、实盘确认令牌申请、模拟盘规则修改、模拟行情推送、模拟账户重置与策略运行收尾平仓 `strategy_run_flatten` 以 JSONL 追加到 `<data_root>/audit/trading.jsonl`，记录操作人 `user_id`、动作、网关、订单摘要、成功状态与错误；**连接参数包含密码，禁止写入审计日志**。`GET /api/trading/audit` 返回最近记录。
- 令牌密钥：`get_config()` 对缺失或占位值的 `VNPY_WEB_TOKEN_SECRET` 生成随机密钥并告警（重启后需重新登录），不再使用公开内置默认值；生产部署应显式设置环境变量。
- 交易接口目录：`vnpy/web/services/gateway_catalog.py` 维护 25 个官方接口的安装包、字段、支持平台与连接说明（`GATEWAY_SPECS`），并同时作为 `pip install` 的白名单；`Runtime.register_optional_gateways` 启动时只自动注册本机已安装的接口包，`Runtime.add_gateway` 在 `gateway_lock` 下按需安装并注册。交易页可对目录中的接口执行「添加」：`POST /api/trading/gateways/{name}/add`（不在 `VNPY_WEB_TRADING_ENABLED` 保护范围内）会按白名单安装缺失的接口包并立即注册，无需重启；不支持当前系统的接口直接返回 400。`GET /api/trading/gateway-catalog` 与 `GET /api/trading/gateways/{name}/form` 供交易页展示目录、连接字段与账号说明；`trading_service.connect` 会按接口默认字段类型转换参数（`coerce_setting`），并把配置写入 `connect_<接口名小写>.json`，与桌面 `ConnectDialog` 共用、回填表单。
- 微信配置：`settings_service` 将 `wechat.*` 字段独立保存到 `wechat_setting.json`，与桌面 `WechatEngine` 一致；V1.1 仅提供配置与说明。
- AI 模型配置：Web 端在「全局配置 → 模型配置」与「AI 助手 → 模型配置」两处维护同一份每用户配置（`/api/ai/settings` → `<user_root>/ai_setting.json`），AI 助手与智能客服共用；支持 OpenAI 兼容服务，并可由 `VNPY_AI_BASE_URL` / `VNPY_AI_API_KEY` / `VNPY_AI_MODEL` 覆盖。
- AI 智能客服：`vnpy/ai/support.py` 维护平台 FAQ 知识库、快捷问题与客服 system prompt；`vnpy/ai/tools/support_tools.py` 注册只读工具有关平台状态（`get_platform_overview`、`list_gateway_status`），与 AI 助手共用工具层，客服会话始终 `allow_write=False`，不暴露提案/回测写工具。`vnpy/web/ai/services/support_service.py` 与 `routers/support_router.py` 暴露 `GET /api/ai/support/status`、`POST /api/ai/support/chat`：未配置模型时由内置 FAQ 回答常见问题，模型调用失败也回退 FAQ。客服会话归档在 `<user_root>/ai_support/<session_id>/`（与 AI 助手 `ai_sessions/` 分离），前端入口为 `web/src/components/SupportAssistant.vue`（右下角悬浮抽屉，回答可附带页面跳转建议）。
- 数据管理：`vnpy/web/routers/lab_router.py` 暴露 AlphaLab 数据概览、数据服务下载、CSV 导入导出与删除；前端 `web/src/views/DataManager.vue` 分为数据浏览、下载与导入、合约参数三个标签页；`lab_name` 与 `vt_symbol` 会进入文件路径，读写前必须经过 `sanitize_lab_name` / `validate_vt_symbol` 校验。
- K 线行情：`vnpy/web/services/bar_service.py` 负责历史 K 线，数据源为用户 AlphaLab 或平台数据库，更长周期由 1 分钟线聚合；历史窗口以该合约最后一根 K 线为终点，已停止交易的合约同样可查。`vnpy/web/bridge/bar_bridge.py` 用 `BarGenerator` 从 tick 合成实时 1m/5m/15m K 线，经 `bar` 通道推送；前端 `web/src/stores/bar.ts` 合并历史与实时序列。
- 多用户隔离：通过 `StrategyManagerEngine.__init__` 的可选 `base_path` 参数注入用户目录，不改动桌面端默认行为。
- 实盘下单默认关闭，由 `VNPY_WEB_TRADING_ENABLED` 控制；开启后实盘连接/下单仍需 `require_operator`、一次性二次确认令牌与审计，实盘确认 TTL 与网关监控/重连参数见 `WebConfig`（`VNPY_WEB_LIVE_CONFIRM_TTL`、`VNPY_WEB_GATEWAY_MONITOR_INTERVAL`、`VNPY_WEB_GATEWAY_RECONNECT_DELAY`、`VNPY_WEB_GATEWAY_RECONNECT_MAX_DELAY`、`VNPY_WEB_GATEWAY_CONNECT_GRACE`）；策略运行监控参数见 `WebConfig`（`VNPY_WEB_STRATEGY_RUN_MONITOR_INTERVAL`、`VNPY_WEB_RUN_STALE_TICK_SECONDS`、`VNPY_WEB_RUN_ORDER_STALE_SECONDS`、`VNPY_WEB_RUN_REJECT_WINDOW_SECONDS`、`VNPY_WEB_RUN_REJECT_THRESHOLD`、`VNPY_WEB_RUN_LOSS_WARN_RATIO`）。前端策略运行页在 `web/src/views/StrategyRun.vue`，准入检查对话框在 `web/src/components/PromotionDialog.vue`，状态与验收数据分别在 `web/src/stores/strategyRun.ts` 与 `web/src/stores/promotion.ts`。
- `uvicorn --workers` 必须为 1，交易平台状态保存在进程级单例中。
- Web 后续迭代规格见 [.trae/documents/web-v1.1-research-platform-spec.md](.trae/documents/web-v1.1-research-platform-spec.md)（**无 Qt 可运行 + 替代桌面主路径** → 可信回测 → 模拟交易 → 自动运行 → 实盘）；架构迁移背景见 [.trae/documents/web-architecture-migration-plan.md](.trae/documents/web-architecture-migration-plan.md)。V1.1 要求默认安装可不依赖 PySide6，Qt 仅可作为可选 `desktop` extra 暂留。

## 5. 代码约定

- 所有函数/方法必须带类型注解。`mypy` 配置启用了 `disallow_untyped_defs`、`disallow_incomplete_defs`、`no_implicit_optional` 等严格选项。
- 遵循 `ruff` 规则集 `B`、`E`、`F`、`UP`、`W`；`E501` 已忽略，但仍应保持行宽合理。
- 用户可见文本（界面、日志、异常消息）使用中文，并通过 `vnpy.trader.locale._` 包裹以支持国际化；docstring 保持英文，与现有代码一致。
- 导入顺序：标准库 → 第三方库 → `vnpy` 内部模块，组间空一行。
- 文件读写显式指定 `encoding="UTF-8"`。
- 运行时目录统一通过 `vnpy.trader.utility.get_folder_path` 获取，不要硬编码用户主目录或 `cwd`；容器部署可用 `VNPY_TRADER_DIR` 覆盖。
- 不新增非必要依赖；Alpha 相关能力只能放在可选依赖组中；Web 依赖放在 `web` 可选依赖组中。
- 新增 App 时同步提供 `ui/widget.py`、`ui/__init__.py`，必要时在 `examples/` 下补充启动脚本。

## 6. 测试约定

- 使用 `pytest`，优先通过 `tmp_path` 隔离文件写入，禁止读写真实的 `~/.vntrader`。
- 回测相关测试可使用 `tests/test_strategy_manager.py` 中的 `SyntheticLab` 构造确定性行情，避免依赖外部数据集。
- UI 测试通过 `QApplication.instance()` 复用应用实例，并用 `StrategyManagerEngine.__new__` 构造引擎后注入 `main_engine.engines`，绕过磁盘注册表。
- 涉及多进程的优化逻辑，工作函数必须定义在模块级（Windows 使用 `spawn` 启动方式，闭包/lambda 无法序列化）。
- Web 测试通过 `fastapi.testclient.TestClient` 驱动，使用 `WebConfig(data_root=tmp_path)` 隔离数据目录；多租户测试用 `monkeypatch` 替换 `web_paths.get_data_root`。
- `tests/test_web_no_qt.py` 扫描 `vnpy/web` 下的源码，禁止出现 Qt 相关的 import。

## 7. 文档约定

- 文档入口为 [docs/index.rst](docs/index.rst)，社区版内容位于 `docs/community/`，通过各目录的 `index.rst` toctree 组织。
- `.md` 由 `recommonmark` 解析；正文一级标题使用 `#`，`rst` 标题下划线使用 `~~~`，与现有文件保持一致。
- 新增策略类应用文档时，放入 `docs/community/app/` 并在 [docs/community/app/index.rst](docs/community/app/index.rst) 中登记，否则不会出现在导航中。
- 截图使用文档现有的外部图床 URL，不要提交本地图片或 `_static` 资源。
- 修改功能行为时，同步更新对应文档与 `AGENTS.md` 中的相关说明。

## 8. 常见陷阱

- 策略注册的 `module_name` 与源文件不匹配会导致 `导入模块...失败`；改名时需同时更新注册表或重新注册。
- `importlib.reload` 只对已导入模块有效，新增文件首次加载仍依赖 `sys.path` 中存在策略目录。
- 优化结果通过 `stats["__setting__"]` 回传参数组合，删除该字段会使结果无法归因。
- 回测记录目录一经生成即视为不可变历史，删除应通过 `BacktestRecorder.delete_run`，不要只删目录而遗漏索引。
- 取消回测是协作式的：仅在数据加载、回测循环等检查点生效，不能强制终止线程。
- `runs/index.json` 的读改写必须通过 `BacktestRecorder.update_index` / `delete_run`（内含文件锁）；直接覆盖写会丢失并发任务。
- 回测超时、服务重启留下的 `running` 记录会在启动时被标记为失败，不要依赖手动清理。
- Web 端的回测子进程不继承父进程的运行时配置，`base_path` 等路径必须由父进程解析后通过 payload 传入。
- 交易接口的安装包名只能来自 `gateway_catalog.GATEWAY_SPECS`，`install_gateway_package` 对非白名单包直接拒绝；新增官方接口时需同时登记 `GATEWAY_SPECS`，否则交易页目录看不到也装不上。`builtin=True` 的条目（当前为 `PAPER`）没有安装包，`Runtime.add_gateway` 会跳平台与安装检查，切勿把 `package` 写成空字符串的普通接口。
- 模拟盘不受 `VNPY_WEB_TRADING_ENABLED` 限制，但紧急停止期间新委托与连接网关仍返回 403；撤单、断开、重置模拟盘保持可用。判断是否模拟盘统一走 `trading_service.is_paper_gateway`，不要在前端硬编码字符串以外的逻辑。
- 实盘连接/下单二次确认令牌是一次性的，绑定用户、动作与网关名；校验顺序为先开关/角色、再检查接口已添加、再消费令牌，避免未添加接口的错误信息被确认提示覆盖。模拟盘规则默认股票涨跌停 0.10、其它交易所 0，测试中模拟盘跨日/大幅跳价行情若未配置规则需注意委托价格涨跌停校验；`set_paper_rule` 只接受显式传入的字段，`PaperGateway.reset` 保留规则但清空 `pre_closes`/行情/账本。
- 网关监控只对显式请求连接过且非用户主动断开的网关自动重连，紧急停止期间冻结重连；重连使用 `connect_<接口名小写>.json` 保存的配置，不写审计（非用户动作）。新增网关若没有 `connected` 布尔属性，监控无法感知断线，需由网关自身负责重连或补充该属性。
- 模拟盘账本仅保存在 `PaperGateway` 内存中，`reset` 只清空网关自身账本并发送零持仓与账户事件，已在主引擎 OMS 中的历史委托/成交快照不会回滚；对账以 `PaperGateway.get_state` / `check_consistency` 为准。
- 策略运行只能使用模拟盘：启动与恢复前会再次校验源码 `assert_safe`、策略类与参数，并检查 `PAPER` 已连接且未处于紧急停止；`POST /api/trading/paper/tick` 支持可选 `datetime`（ISO 字符串）写入 tick 时间，便于按周期回放测试。策略运行实例的日志/告警/风控拒单/订单/成交上限分别截断，持久化文件使用原子写。
- 策略运行页面在 `web/src/views/StrategyRun.vue`，状态管理在 `web/src/stores/strategyRun.ts`；写接口（创建/启动/暂停/恢复/停止/删除）使用 `Depends(require_operator)`，只读接口使用 `get_current_user`，WebSocket `strategy_run` 消息必须携带所属用户定向推送。模拟盘为部署级共享账户，策略级持仓归因按本实例委托号过滤，不要绕过 `own_orderids` 直接统计网关全部成交。
- 运行中的策略禁止删除；重启策略会清空策略级持仓/盈亏与日志并重新实例化策略类，不会自动平掉模拟盘账户已有持仓，对账会暴露差异；存在残留持仓时必须带 `confirm_restart=true` 才能重启。`on_bars` 等回调异常会被捕获并置为 `error` 状态，不要让异常穿透事件引擎线程。
- 交接与验收的边界：`from-backtest` 只接受当前用户自己的 `success` 回测且拒绝日线；`meta.json`/`runs/index.json` 在交接后保持不变，不要把运行配置回写到回测归档。验收记录保存不可修改，指纹不一致必须重新执行检查而不是跳过；豁免仅限 `admin` 且必须填写原因，检查逻辑不得自动开实盘或提交任何订单。
- 运行监控与告警只做检测：`RunMonitorService` 不自动撤单/平仓/暂停；告警键需稳定以便多轮检查去重，状态迁移与重启恢复要解除遗留活动告警；`strategy_run_alert` 必须按实例所属用户定向推送，不能全局广播。`_now_iso()` 仅精确到秒，测试时间阈值时可留出 >1 秒间隔；`POST /api/trading/paper/tick` 事件异步，测试移除行情/模拟断线前注意等待事件处理。
- 模拟盘是部署级共享账户：`stop-with-flatten` 只能平本实例归因持仓，不能按模拟盘账户全部持仓反向下单；委托/成交事件归因既依赖 `own_orderids`，也依赖 `strategy_flatten:{run_id}` 引用兜底，缺失价格或涨跌停/资金限制导致未平部分会写入 `unflattened` 与审计。
- 交易页连接前必须先「添加」接口：`trading_service.connect` 会检查 `main_engine.gateways`，未注册时返回 400；`add_gateway` 不受实盘开关限制，而 `connect` / `disconnect` 受 `VNPY_WEB_TRADING_ENABLED` 控制。
- 新增 Web 写接口时必须使用 `Depends(require_operator)` 而非 `get_current_user`，否则 `viewer` 只读角色可以被绕过；角色校验以 `user.json` 为准。
- 回测进度、AI 会话等携带用户内容的消息必须走 `hub.broadcast_to_user(user_id, message)`；全局 `hub.broadcast` 只用于部署级共享的行情/交易通道。
- 智能客服是只读的：它复用 AI 工具层但只允许 `Access.READ` 工具，新增客服能力时不要暴露写工具或交易工具；客服会话必须写入 `ai_support/`，不要混入 AI 助手的 `ai_sessions/`；新增 FAQ 主题后要确保 `QUICK_QUESTIONS` 的题目能匹配到对应主题。
- `MainEngine.__init__` 会执行 `os.chdir(TRADER_DIR)`，进程内只能存在一个 `MainEngine` 实例。
- `uvicorn --workers` 大于 1 会导致行情内存状态分裂，必须保持为 1。
- 容器缺少 `TZ` 与 `tzdata` 时，`tzlocal` 解析出的时区不是本地时区，K 线时间会偏移。
- `.vntrader/`、`docs/_build/`、`lab/`、`web/node_modules/`、`vnpy/web/static/dist/` 等目录已被 `.gitignore` 忽略，不要提交其中的运行产物。
- 提交信息沿用现有风格，使用 `feat:`、`fix:`、`chore:` 等前缀，描述聚焦改动本身。
