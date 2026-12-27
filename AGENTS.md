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
- 页面结构：`web/src/layouts/MainLayout.vue` 的菜单顺序固定为总览、数据管理、交易、策略管理、回测、回测记录、AI 助手、全局配置；交易页 `Trading.vue` 直接嵌入 `Monitor.vue`，不再保留独立的实时监控路由与菜单，修改菜单或页面归属时需同步 `web/src/router/index.ts`。全局悬浮的智能客服组件 `SupportAssistant.vue` 也挂载在 `MainLayout.vue`。
- 事件桥接：`EventBridge` 通过 `EventEngine.register_general` 一次性接管全部事件，用 `loop.call_soon_threadsafe` 送入 asyncio 侧；tick 与 log 在 asyncio 侧限流合并。
- 订阅者模型：每个 WebSocket 连接持有一个 `Subscriber`（channel 集合 + symbol 集合 + 独立队列），队列满时丢弃最旧帧，慢客户端不阻塞其他连接。
- 源码安全：`vnpy/web/security/ast_guard.py` 是用户源码进入系统的唯一闸门，在「保存源码」与「启动回测」两个入口强制执行。桌面的 `check_syntax` 只做 `ast.parse`，两者不可互相替代。
- 回测隔离：一个回测一个 `spawn` 子进程，进度经 `multiprocessing.Queue`，取消经 `multiprocessing.Event`；子进程入口 `backtest_worker_entry` 必须定义在模块级。参数优化同样在独立子进程中按参数组合顺序执行，每个组合归档为独立 run 并共享 `optimization_id`。
- 回测超时：`BacktestService` 在进度轮询中检查超时，超时后先置位取消事件，仍未退出则终止子进程并标记失败。
- 回测前校验：`BacktestService.start` 与 `start_optimization` 通过 `validate_contract_settings` 检查合约参数的 `long_rate`/`short_rate`/`size`/`pricetick`，缺失或不完整时返回 400。
- 交易替代：`trading_router` 提供连接/断开网关（连接与断开均需 `VNPY_WEB_TRADING_ENABLED=1`，连接前接口必须已添加）、合约查询（`flt` 大小写不敏感匹配并返回 `price_digits`）与活动委托列；`/api/trading/gateways` 返回已注册的接口名。前端交易页含接口目录、合约查询与断开按钮，监控面板支持活动委托、单笔撤单与持仓回填平仓。
- 交易接口目录：`vnpy/web/services/gateway_catalog.py` 维护 25 个官方接口的安装包、字段、支持平台与连接说明（`GATEWAY_SPECS`），并同时作为 `pip install` 的白名单；`Runtime.register_optional_gateways` 启动时只自动注册本机已安装的接口包，`Runtime.add_gateway` 在 `gateway_lock` 下按需安装并注册。交易页可对目录中的接口执行「添加」：`POST /api/trading/gateways/{name}/add`（不在 `VNPY_WEB_TRADING_ENABLED` 保护范围内）会按白名单安装缺失的接口包并立即注册，无需重启；不支持当前系统的接口直接返回 400。`GET /api/trading/gateway-catalog` 与 `GET /api/trading/gateways/{name}/form` 供交易页展示目录、连接字段与账号说明；`trading_service.connect` 会按接口默认字段类型转换参数（`coerce_setting`），并把配置写入 `connect_<接口名小写>.json`，与桌面 `ConnectDialog` 共用、回填表单。
- 微信配置：`settings_service` 将 `wechat.*` 字段独立保存到 `wechat_setting.json`，与桌面 `WechatEngine` 一致；V1.1 仅提供配置与说明。
- AI 模型配置：Web 端在「全局配置 → 模型配置」与「AI 助手 → 模型配置」两处维护同一份每用户配置（`/api/ai/settings` → `<user_root>/ai_setting.json`），AI 助手与智能客服共用；支持 OpenAI 兼容服务，并可由 `VNPY_AI_BASE_URL` / `VNPY_AI_API_KEY` / `VNPY_AI_MODEL` 覆盖。
- AI 智能客服：`vnpy/ai/support.py` 维护平台 FAQ 知识库、快捷问题与客服 system prompt；`vnpy/ai/tools/support_tools.py` 注册只读工具有关平台状态（`get_platform_overview`、`list_gateway_status`），与 AI 助手共用工具层，客服会话始终 `allow_write=False`，不暴露提案/回测写工具。`vnpy/web/ai/services/support_service.py` 与 `routers/support_router.py` 暴露 `GET /api/ai/support/status`、`POST /api/ai/support/chat`：未配置模型时由内置 FAQ 回答常见问题，模型调用失败也回退 FAQ。客服会话归档在 `<user_root>/ai_support/<session_id>/`（与 AI 助手 `ai_sessions/` 分离），前端入口为 `web/src/components/SupportAssistant.vue`（右下角悬浮抽屉，回答可附带页面跳转建议）。
- 数据管理：`vnpy/web/routers/lab_router.py` 暴露 AlphaLab 数据概览、数据服务下载、CSV 导入导出与删除；前端 `web/src/views/DataManager.vue` 分为数据浏览、下载与导入、合约参数三个标签页；`lab_name` 与 `vt_symbol` 会进入文件路径，读写前必须经过 `sanitize_lab_name` / `validate_vt_symbol` 校验。
- K 线行情：`vnpy/web/services/bar_service.py` 负责历史 K 线，数据源为用户 AlphaLab 或平台数据库，更长周期由 1 分钟线聚合；历史窗口以该合约最后一根 K 线为终点，已停止交易的合约同样可查。`vnpy/web/bridge/bar_bridge.py` 用 `BarGenerator` 从 tick 合成实时 1m/5m/15m K 线，经 `bar` 通道推送；前端 `web/src/stores/bar.ts` 合并历史与实时序列。
- 多用户隔离：通过 `StrategyManagerEngine.__init__` 的可选 `base_path` 参数注入用户目录，不改动桌面端默认行为。
- 实盘下单默认关闭，由 `VNPY_WEB_TRADING_ENABLED` 控制。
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
- 交易接口的安装包名只能来自 `gateway_catalog.GATEWAY_SPECS`，`install_gateway_package` 对非白名单包直接拒绝；新增官方接口时需同时登记 `GATEWAY_SPECS`，否则交易页目录看不到也装不上。
- 交易页连接前必须先「添加」接口：`trading_service.connect` 会检查 `main_engine.gateways`，未注册时返回 400；`add_gateway` 不受实盘开关限制，而 `connect` / `disconnect` 受 `VNPY_WEB_TRADING_ENABLED` 控制。
- 智能客服是只读的：它复用 AI 工具层但只允许 `Access.READ` 工具，新增客服能力时不要暴露写工具或交易工具；客服会话必须写入 `ai_support/`，不要混入 AI 助手的 `ai_sessions/`；新增 FAQ 主题后要确保 `QUICK_QUESTIONS` 的题目能匹配到对应主题。
- `MainEngine.__init__` 会执行 `os.chdir(TRADER_DIR)`，进程内只能存在一个 `MainEngine` 实例。
- `uvicorn --workers` 大于 1 会导致行情内存状态分裂，必须保持为 1。
- 容器缺少 `TZ` 与 `tzdata` 时，`tzlocal` 解析出的时区不是本地时区，K 线时间会偏移。
- `.vntrader/`、`docs/_build/`、`lab/`、`web/node_modules/`、`vnpy/web/static/dist/` 等目录已被 `.gitignore` 忽略，不要提交其中的运行产物。
- 提交信息沿用现有风格，使用 `feat:`、`fix:`、`chore:` 等前缀，描述聚焦改动本身。
