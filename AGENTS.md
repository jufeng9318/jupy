# AGENTS.md

本文件面向在本仓库中工作的编码智能体与开发者，说明项目结构、开发流程、代码约定和常见陷阱。修改代码或文档前请先阅读。

## 1. 项目概览

本仓库是 VeighNa（vnpy）量化交易框架的核心代码，版本见 [vnpy/__init__.py](vnpy/__init__.py)（当前 `4.4.0`）。在官方框架基础上，本仓库包含以下定制内容：

- **策略管理模块**：[vnpy/strategy_manager](vnpy/strategy_manager)。基于 `vnpy.alpha` 的 Alpha 策略管理 App，提供策略注册、源码在线编辑与重载、参数反射、回测执行与结果归档、参数优化等能力。
- **全局配置选项卡**：[vnpy/trader/ui/widget.py](vnpy/trader/ui/widget.py) 中的 `GlobalDialog`。配置项按 `font.`、`log.`、`email.`、`datafeed.`、`database.` 前缀分组为选项卡，并在邮件、数据服务、数据库选项卡提供“测试连接”按钮。

核心框架组成：

| 目录 | 职责 |
| --- | --- |
| [vnpy/event](vnpy/event) | 事件引擎与事件对象，模块间解耦通信 |
| [vnpy/trader](vnpy/trader) | 交易对象、主引擎、应用/网关/数据服务/数据库抽象、UI 组件 |
| [vnpy/alpha](vnpy/alpha) | AlphaLab、数据集与因子、模型、策略模板、回测引擎 |
| [vnpy/chart](vnpy/chart) | K 线图表控件 |
| [vnpy/rpc](vnpy/rpc) | RPC 服务端/客户端 |
| [vnpy/strategy_manager](vnpy/strategy_manager) | 策略管理 App（引擎、回测记录器、UI） |
| [tests](tests) | pytest 测试，包括 Alpha 因子、回测与策略管理 |
| [examples](examples) | 各功能的可运行示例与 Notebook |
| [docs](docs) | Sphinx 文档（`.rst` 目录 + `.md` 正文） |

## 2. 环境与安装

- Python >= 3.10（推荐 3.13），支持 Windows / Ubuntu / macOS。
- 必需依赖见 [pyproject.toml](pyproject.toml) 的 `dependencies`；策略管理与 Alpha 回测需要可选依赖组 `alpha`（`polars`、`scipy`、`scikit-learn`、`lightgbm`、`torch`、`pyarrow` 等）。

```bash
# 开发安装（推荐可编辑模式）
python -m pip install -e .
python -m pip install -e ".[alpha]"   # 使用 alpha / strategy_manager 时必须
python -m pip install -e ".[dev]"     # 类型存根与构建工具

# 或使用仓库脚本（Windows / Ubuntu / macOS）
install.bat
bash install.sh
bash install_osx.sh
```

注意：`vnpy/strategy_manager` 在模块导入阶段就依赖 `polars`，未安装 `alpha` 可选依赖时导入会失败。

## 3. 常用命令

| 目的 | 命令 |
| --- | --- |
| 代码风格检查 | `ruff check .` |
| 静态类型检查 | `mypy vnpy` |
| 运行测试 | `python -m pytest tests -q` |
| 运行单个测试文件 | `python -m pytest tests/test_strategy_manager.py -q` |
| 启动带策略管理模块的示例 | `python examples/strategy_manager/run.py` |
| 启动基础交易平台示例 | `python examples/veighna_trader/run.py` |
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

### 策略管理模块

- 注册表：`<运行时目录>/strategy_manager/strategies.json`，条目包含 `name`、`module_name`、`class_name`、`file_path`、`setting`。
- 策略源文件：`<运行时目录>/strategy_manager/strategies/<name>.py`；`module_name` 必须与文件名词干一致。
- 动态加载：将策略目录加入 `sys.path`，`importlib.import_module` 后 `importlib.reload`，再校验类是否为 `AlphaStrategy` 子类。
- 回测记录：`BacktestRecorder` 为每次运行创建独立目录，写入 `meta.json`、`stats.json`、`daily.parquet`、`orders.csv`、`trades.csv`，并维护 `runs/index.json`；失败的回测同样落盘并记录 `error`。
- 参数优化：使用 `run_bf_optimization` / `run_ga_optimization`，每个参数组合在子进程中执行一次完整回测，结果分别归档为独立 run。
- UI 执行：`BacktestWorker`（`QThread`）运行回测，进度经 `engine.on_progress` 上报，取消经 `engine.should_stop` 在检查点生效。

## 5. 代码约定

- 所有函数/方法必须带类型注解。`mypy` 配置启用了 `disallow_untyped_defs`、`disallow_incomplete_defs`、`no_implicit_optional` 等严格选项。
- 遵循 `ruff` 规则集 `B`、`E`、`F`、`UP`、`W`；`E501` 已忽略，但仍应保持行宽合理。
- 用户可见文本（界面、日志、异常消息）使用中文，并通过 `vnpy.trader.locale._` 包裹以支持国际化；docstring 保持英文，与现有代码一致。
- 导入顺序：标准库 → 第三方库 → `vnpy` 内部模块，组间空一行。
- 文件读写显式指定 `encoding="UTF-8"`。
- 运行时目录统一通过 `vnpy.trader.utility.get_folder_path` 获取，不要硬编码用户主目录或 `cwd`。
- 不新增非必要依赖；Alpha 相关能力只能放在可选依赖组中。
- 新增 App 时同步提供 `ui/widget.py`、`ui/__init__.py`，必要时在 `examples/` 下补充启动脚本。

## 6. 测试约定

- 使用 `pytest`，优先通过 `tmp_path` 隔离文件写入，禁止读写真实的 `~/.vntrader`。
- 回测相关测试可使用 `tests/test_strategy_manager.py` 中的 `SyntheticLab` 构造确定性行情，避免依赖外部数据集。
- UI 测试通过 `QApplication.instance()` 复用应用实例，并用 `StrategyManagerEngine.__new__` 构造引擎后注入 `main_engine.engines`，绕过磁盘注册表。
- 涉及多进程的优化逻辑，工作函数必须定义在模块级（Windows 使用 `spawn` 启动方式，闭包/lambda 无法序列化）。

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
- `.vntrader/`、`docs/_build/`、`lab/` 等目录已被 `.gitignore` 忽略，不要提交其中的运行产物。
- 提交信息沿用现有风格，使用 `feat:`、`fix:`、`chore:` 等前缀，描述聚焦改动本身。
