# Web 接口 - 浏览器端交易平台

## 功能简介

`vnpy.web` 在 VeighNa 核心框架之上提供一个 FastAPI 后端与一套 Vue3 前端，使交易平台可以在无图形界面的 Linux 服务器上运行，并通过浏览器完成策略管理、回测执行、实时监控与手动下单。

核心业务逻辑（事件引擎、主引擎、OMS、Alpha 回测、策略管理）**完全复用**，Web 层只做三件事：

1. 把现有 Python 接口暴露成 HTTP 与 WebSocket；
2. 把事件引擎线程中的事件翻译成 asyncio 消息；
3. 把回测调度到受控的子进程中。

桌面 Qt 界面保持不变，两者可以并存使用。

## 平台依赖

本仓库**并非仅支持 Windows**。全仓仅 4 处平台相关代码，其中唯一的 Windows 硬依赖（`ctypes.windll`）已被 `platform.uname()` 包裹。跨平台部署时需要注意的只有两点：

- **ta-lib**：Linux 上需要源码编译，Docker 镜像已内置构建步骤；
- **时区**：`tzlocal.get_localzone_name()` 依赖系统时区，容器必须设置 `TZ` 与 `tzdata`，否则 K 线时间会偏移 8 小时。

## 环境准备

```bash
# 后端依赖（Web 服务不需要 Qt）
python -m pip install -e ".[alpha,web]"

# 前端依赖
cd web
npm install
npm run build
```

桌面端界面依赖 PySide6，已移入可选依赖组 `desktop`。只部署 Web 服务时无需安装；需要使用桌面 Qt 界面或运行桌面示例时，额外执行：

```bash
python -m pip install -e ".[desktop]"
```

前端构建产物输出到 `vnpy/web/static/dist`，由后端直接托管，无需额外的静态服务器。

## 启动方式

```bash
# 开发模式（前端热更新）
cd web && npm run dev

# 生产模式
python examples/web/run.py
# 或
uvicorn vnpy.web.server:app --host 0.0.0.0 --port 8000 --workers 1
```

> **注意**：`--workers` 必须为 1。交易平台的状态保存在进程级单例中（`MainEngine`/`EventEngine`/`OmsEngine`），多 worker 会导致行情内存状态分裂。

服务启动后访问 <http://127.0.0.1:8000>，接口文档位于 `/docs`。

## 页面结构

登录后左侧菜单依次为：

| 菜单 | 说明 |
| --- | --- |
| 总览 | 服务状态、版本信息、交易接口目录与状态、运行概况 |
| 数据管理 | 数据浏览、下载与导入、合约参数三个标签页 |
| 交易 | 交易接口目录与连接说明、网关连接/断开、合约查询、交易下单表单、K 线行情与实时监控面板 |
| 策略管理 | 策略列表、新建/导入/删除、源码在线编辑、参数配置与回测入口 |
| 回测 | 选择数据目录、合约、周期与信号启动回测或参数优化，查看进度与结果 |
| 回测记录 | 历史回测结果、绩效指标、逐日数据、K 线、源码快照、委托/成交下载、一键复跑与同批优化结果 |
| AI 助手 | 数据画像、策略生成提案、人工确认写入与回测、模型配置与会话记录 |
| 全局配置 | 字体、日志、邮件、数据服务、数据库、微信推送、模型配置及连接测试 |

实时监控已合并到交易页面，不再提供独立的“实时监控”菜单；面板内的标签页依次为行情、活动委托、委托、成交、持仓、资金、报价、日志。活动委托仅展示状态为提交中、未成交、部分成交的委托；工具栏支持选中委托单笔撤单与选中持仓平仓，平仓会回填交易下单表单。交易页的合约查询支持按代码或名称过滤，可查看合约最小变动价位等字段并一键填入下单表单；网关卡片支持断开已连接网关，结果提示与日志可在监控面板查看。

### AI 智能客服

登录后任意页面右下角都有一个“智能客服”悬浮按钮，点击打开客服抽屉，可以咨询平台怎么用，也可以只读查看当前用户的数据、策略、交易接口和回测状态：

- **开箱可用**：尚未配置模型服务时，客服使用内置常见问题解答，覆盖数据导入、合约参数、策略编辑、回测与失败排查、交易接口添加与连接、实盘开关、模型配置、时区与登录等问题；回答下方提供页面跳转按钮。未匹配到的问题会引导到「AI 助手」页面配置模型。
- **接入模型**：在「全局配置 → 模型配置」或「AI 助手」页面完成模型配置（Base URL、API Key、模型名称）后，客服会自动切换为 AI 对话模式，与 AI 助手共用同一份模型配置（保存后立即生效）。模型服务异常时会自动回退到内置解答。
- **只读约束**：客服只能调用只读工具（平台概况、接口目录状态、数据/策略/回测查询），不会修改文件、不会启动回测、不会下单或撤单；涉及写入或交易的操作只给出页面指引。
- **会话归档**：客服会话保存在用户目录下的 `ai_support/<session_id>/`，与 AI 助手会话分开存放；前端在本地浏览器中保留最近一次客服对话。
- **REST 接口**：`GET /api/ai/support/status` 返回模型配置状态与快捷问题，`POST /api/ai/support/chat` 发送问题（可带 `session_id`、`page`、`context`），返回回答、工具调用、页面建议与会话编号。

### 交易接口连接

交易页会列出 VeighNa 支持的交易接口目录，涵盖 CTP、CTP 测试、CTP Mini、飞马、中泰 XTP、顶点 HTS、恒生 UFT、易盛、华鑫奇点、盈透证券、TTS 等 25 个官方接口。启动 Web 服务时只会自动注册本机已安装的接口包，其余接口留在目录中供按需添加，不必一次安装全部：

1. 在接口目录中选中目标接口，查看交易品种、支持的操作系统、安装包与安装命令、账号说明和注意事项；
2. 点击「添加」。若接口包尚未安装，服务器会执行对应的 `pip install`，完成后立即加载，无需重启；当前操作系统不在支持列表时（例如 HTS 仅支持 Windows）会给出提示并禁止添加；
3. 待状态变为「已添加」或「已就绪」后，按桌面 `ConnectDialog` 相同字段填写账号信息并点击「连接」。未添加的接口无法连接。

每一项都会显示当前状态：未添加、已安装未添加、已添加、已就绪。连接表单的字段与类型取自接口默认配置（下拉字段以下拉框呈现，字段名含“密码”的按密文输入），并回填上次保存的连接配置；提交连接时会按默认字段类型整理参数，再保存到运行时目录下的 `connect_<接口名小写>.json`（如 `connect_ctp.json`），与桌面端共用。例如 CTP 需要用户名、密码、经纪商代码、交易/行情服务器、产品名称、授权编码以及柜台环境与产品信息；HTS 需要账号、密码、行情/交易地址、行情协议、授权码、产品号、采集类型和行情压缩，且仅支持 Windows。

交易接口目录还提供以下 REST 接口：`GET /api/trading/gateway-catalog` 返回目录与安装、注册、就绪状态，`GET /api/trading/gateways/{name}/form` 返回连接表单与说明，`POST /api/trading/gateways/{name}/add` 安装并注册指定接口。

### K 线行情

交易页右侧的 K 线卡片支持 1 分钟、5 分钟、15 分钟、1 小时和日线五个周期，数据来源可在「用户数据」与「平台数据库」之间切换：

- **用户数据**：读取当前用户 AlphaLab 目录 `users/<user_id>/lab/default` 下的 parquet 文件，该目录只保存 1 分钟线与日线，更长的周期由 1 分钟线聚合得到；
- **平台数据库**：读取交易平台数据库中的 K 线，1 小时线与日线直接取用，其余周期由 1 分钟线聚合得到。

历史 K 线的窗口以该合约**最后一根 K 线的时间**为终点，因此已停止交易的合约同样可以查看。实时 K 线由 tick 合成，1 分钟线逐笔生成，5 分钟与 15 分钟线由 1 分钟线聚合，持续通过 WebSocket 的 `bar` 通道推送：

```json
{"type": "bar", "key": "rb2410.SHFE", "data": {"interval": "5m", "timestamp": 1735781400000, "open": 3500.0, "high": 3510.0, "low": 3490.0, "close": 3505.0}}
```

对应的 REST 接口为 `GET /api/trading/bars/{vt_symbol}`，参数为 `interval`、`source`、`lab_name` 与 `count`。

## 配置项

配置通过环境变量注入，全部为可选：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `VNPY_WEB_ROOT` | `~/.vntrader/web` | Web 数据根目录，按用户隔离策略与数据 |
| `VNPY_TRADER_DIR` | 自动探测 | 交易平台运行时目录，容器中应指向数据卷 |
| `VNPY_WEB_TOKEN_SECRET` | 内置默认值 | 登录令牌签名密钥，**生产环境必须修改** |
| `VNPY_WEB_TOKEN_TTL` | `86400` | 令牌有效期（秒） |
| `VNPY_WEB_TRADING_ENABLED` | `0` | 实盘下单开关，默认关闭 |
| `VNPY_WEB_MAX_BACKTESTS` | `2` | 同时运行的回测任务上限 |
| `VNPY_WEB_BACKTEST_TIMEOUT` | `7200` | 回测任务超时时间（秒） |
| `VNPY_WEB_HOST` / `VNPY_WEB_PORT` | `0.0.0.0` / `8000` | 监听地址与端口 |
| `VNPY_AI_BASE_URL` | 空 | AI 服务地址（OpenAI 兼容，优先于页面配置） |
| `VNPY_AI_API_KEY` | 空 | AI 服务密钥（优先于页面配置） |
| `VNPY_AI_MODEL` | 空 | AI 模型名称（优先于页面配置） |

## 多用户隔离

Web 服务按用户隔离策略与回测数据，全局配置（数据服务、数据库、邮件、网关）保持部署级单份：

```
<data_root>/
└── users/
    └── <user_id>/
        ├── user.json                  用户名、密码哈希、角色
        ├── strategy_manager/          策略注册表、源码、回测记录
        │   ├── strategies.json
        │   ├── strategies/<name>.py
        │   └── runs/
        └── lab/<lab_name>/            AlphaLab 数据目录
```

隔离通过 `StrategyManagerEngine` 的可选 `base_path` 参数实现，桌面端的默认行为完全不变。

## 安全机制

### 源码安全校验

Web 端允许用户编写并运行 Python 策略，等同于开放了远程代码执行入口。因此所有写入或运行的源码都必须通过 `vnpy.web.security.ast_guard` 的 AST 白名单校验：

- **导入白名单**：仅允许 `vnpy`、`numpy`、`pandas`、`polars`、`scipy`、`sklearn`、`lightgbm`、`torch`、`talib` 及标准库中与数据处理相关的模块；
- **禁止调用**：`eval`、`exec`、`compile`、`open`、`input`、`__import__` 等；
- **禁止属性**：所有双下划线属性（`__class__`、`__subclasses__`、`__globals__` 等）；
- **结构要求**：源码必须定义至少一个 `AlphaStrategy` 子类。

校验在两个入口强制执行：保存源码时，以及启动回测前（防止绕过 API 直接修改磁盘文件）。校验失败时返回中文错误信息，包含行号与规则名：

```
策略源码不安全：第3行禁止导入模块 os（forbidden_import）
```

### 回测隔离

每个回测在**独立子进程**中执行。这既满足「回测必须在独立子进程运行」的约束，也避免了策略加载器依赖的 `sys.path` 与 `importlib.reload` 全局状态在并发任务之间互相污染。

回测的 K 线周期支持 1 分钟、5 分钟、15 分钟、1 小时和日线。AlphaLab 只存储 1 分钟线与日线，因此 5 分钟、15 分钟与 1 小时周期在加载时由 1 分钟线聚合得到，不改变数据存储格式。

回测通过数据目录名称（`lab_name`）选择数据，默认目录为 `default`；启动时自动读取该目录下的合约、可用周期与数据起止日期。信号文件可从同一数据目录中选择，留空表示不使用信号。

进度通过 `multiprocessing.Queue` 回传，取消通过 `multiprocessing.Event` 触发，与回测引擎的协作式取消语义一致。取消后的记录状态为 `cancelled`，失败为 `failed`，成功为 `success`。

每个回测任务受 `VNPY_WEB_BACKTEST_TIMEOUT` 约束，超时后服务会先请求协作式取消，仍未退出则强制终止子进程，并把任务标记为失败。Web 请求中的 `timeout` 字段可覆盖单次任务的超时时间（0 表示使用服务默认值）。

### 可复现与参数优化

每次回测都会在 `runs/<run_id>/meta.json` 中保存：

- `lab_name` 与实际数据目录 `lab_path`；
- 策略源码快照 `source` 与源码哈希 `source_hash`；
- 数据文件指纹 `data_hash`（由文件大小与修改时间计算）；
- 完整的回测参数与成交统计。

回测记录页可查看源码快照与数据指纹，并基于原参数一键复跑；复跑产生新的 run，不会覆盖历史记录。索引文件使用文件锁与原子写，服务重启时会把遗留的 `running` 记录标记为失败。

参数优化通过 `POST /api/backtests/optimize` 启动，每个参数组合都在独立子进程中顺序执行一次完整回测，并归档为独立 run，同时记录同一个 `optimization_id`。`GET /api/backtests/optimizations/{optimization_id}` 返回该批次全部结果，便于比较参数组合。

### 接口包安装白名单

交易页的「添加」接口会在服务端执行 `pip install`，安装包名严格限定在 `vnpy/web/services/gateway_catalog.py` 中 `GATEWAY_SPECS` 列出的官方包白名单内；接口名称不在目录中时返回 400。安装与注册过程持有运行时互斥锁，避免并发重复安装。该操作不受 `VNPY_WEB_TRADING_ENABLED` 控制，部署时需确保运行服务的 Python 环境允许安装依赖，或在部署阶段预先安装所需接口包。

### 实盘下单开关

`VNPY_WEB_TRADING_ENABLED` 默认关闭。关闭时，下单、撤单、连接与断开网关接口一律返回 403，前端也相应禁用连接、断开与交易按钮。查看接口目录与连接说明、填写连接表单、添加接口不受该开关限制，可在开启实盘交易前完成准备。开启前请确认部署环境与权限控制符合预期。

## 接口概览

完整的接口列表见 `/docs`。主要分组：

| 分组 | 前缀 | 说明 |
| --- | --- | --- |
| 认证 | `/api/auth` | 注册、登录、当前用户 |
| 交易 | `/api/trading` | 接口目录、连接表单、添加接口、合约查询、行情快照、历史 K 线、连接/断开网关、下单、撤单、订阅 |
| 策略 | `/api/strategies` | 策略增删改查、模板新建、源码导入、源码读写、参数反射 |
| 回测 | `/api/backtests` | 启动回测、任务状态、取消、回测记录 |
| 数据管理 | `/api/lab` | 数据浏览、下载、CSV 导入导出、合约配置 |
| 全局配置 | `/api/settings` | 配置分组读写、连接测试 |
| AI 助手与客服 | `/api/ai` | 模型配置、AI 会话与提案、智能客服状态与对话 |
| 实时推送 | `/ws` | WebSocket 事件流 |

## 数据管理

Web 端在「数据管理」页面提供与桌面 DataManager 对应的基础能力，页面分为数据浏览、下载与导入、合约参数三个标签页，数据保存在当前用户的 AlphaLab 目录 `users/<user_id>/lab/<数据目录>`：

- **数据浏览**：列出每个合约的日线/分钟线记录数、时间范围与文件大小，支持 K 线预览；
- **下载**：通过全局配置中的数据服务下载历史 K 线，支持日线与分钟线；
- **导入导出**：按合约导入 CSV（`datetime`、`open`、`high`、`low`、`close` 必填，`volume`、`turnover`、`open_interest` 可选），导出为与桌面端兼容的 CSV；
- **删除**：删除指定合约某个周期的数据文件；
- **合约参数**：维护多头/空头费率、合约乘数、最小变动价位，以及可选的涨跌停比例与滑点（留空使用回测默认值，涨跌停比例填 0 表示不限制）。

数据目录名称仅允许字母、数字、下划线或短横线，所有路径参数在读写文件前都会校验，避免越出当前用户的数据目录。

### 回测市场规则假设

Alpha 回测默认按 **A 股主板**规则近似，目标市场不同可通过合约参数逐合约覆盖：

- **涨跌停**：默认比例 0.10，按上一根 K 线收盘价计算涨跌停价并取整到最小变动价位；`price_limit` 为 0 时不限制涨跌停；首根 K 线没有前收盘价时不施加涨跌停限制。一字涨停时买单不成交、一字跌停时卖单不成交。
- **滑点**：默认 0，买入成交价上浮、卖出成交价下浮，计算后取整到最小变动价位并夹在涨跌停区间内；可通过合约参数 `slippage` 配置。
- **费用**：按合约设置的多头/空头费率双边收取；合约参数（费率、乘数、最小变动价位）缺失或不完整时，Web 端会在启动回测前直接报错提示。
- **交易日历**：按数据中实际存在的交易日推进；某合约当日缺少 K 线时只做估值，不撮合。
- **简化假设**：触价按全量成交，不模拟 T+1、涨跌停排队、停牌撮合与交易所分笔规则；年化收益默认按 240 个交易日折算。

微信推送配置位于全局配置的「微信推送」分组，保存到独立的 `wechat_setting.json`（字段为机器人 ID、令牌、服务地址、接收用户与发送间隔）；V1.1 仅保留配置与说明，扫码绑定与后台异步发送将在后续版本提供。

### WebSocket 协议

连接方式为 `ws://<host>/ws?token=<JWT>`。

客户端发送：

```json
{"op": "subscribe", "channels": ["tick", "order"], "symbols": ["rb2410.SHFE"]}
{"op": "unsubscribe", "channels": ["tick"], "symbols": []}
{"op": "ping", "ts": 1733800000}
```

服务端推送：

```json
{"type": "snapshot", "channel": "order", "data_key": "vt_orderid", "rows": [...]}
{"type": "tick", "key": "rb2410.SHFE", "data": {...}}
{"type": "backtest_progress", "task_id": "...", "status": "running", "percent": 42}
```

各通道的主键与前端 upsert 策略与桌面端的 Monitor 控件一致：

| 通道 | 主键 | 行为 |
| --- | --- | --- |
| tick | `vt_symbol` | upsert |
| bar | `vt_symbol` | upsert |
| order | `vt_orderid` | upsert |
| position | `vt_positionid` | upsert |
| account | `vt_accountid` | upsert |
| quote | `vt_quoteid` | upsert |
| trade | 无 | 追加 |
| log | 无 | 批量追加 |

订阅成功后服务端会先下发全量快照，之后再推送增量，保证重连后表格状态一致。

## Docker 部署

```bash
cd docker
docker compose up -d --build
```

镜像采用多阶段构建：Node 阶段编译前端，Python 阶段提供运行时并编译 ta-lib。容器以非 root 用户运行，运行时目录与行情目录挂载为数据卷。

```yaml
environment:
  TZ: Asia/Shanghai
  VNPY_TRADER_DIR: /home/vnpy/.vntrader
  VNPY_WEB_ROOT: /home/vnpy/.vntrader/web
  VNPY_WEB_TOKEN_SECRET: <生产环境请修改>
  VNPY_WEB_TRADING_ENABLED: "0"
volumes:
  - vnpy_data:/home/vnpy/.vntrader
  - vnpy_lab:/data/lab
```

## 与桌面端共存

桌面 Qt 界面（`vnpy/trader/ui`、`vnpy/chart`、`vnpy/strategy_manager/ui`）保持不变，仍然可以按原方式启动：

```bash
python examples/strategy_manager/run.py
```

Web 模块不依赖 PySide6，因此可以在不安装 Qt 的服务器上运行。仓库中有两条测试专门保证这一点：`tests/test_web_no_qt.py` 扫描 `vnpy/web` 的源码，`tests/test_web_research_platform.py` 校验 `pyproject.toml` 的默认依赖不包含 Qt 组件。

## 常见问题

**交易页找不到要用的接口或无法连接**

启动时只会自动注册本机已安装的接口包，未安装的接口仍会显示在接口目录中。点击「添加」后服务端才会安装并加载对应接口包；添加完成后即可填写连接信息。若接口显示的当前操作系统不在支持列表中，则该接口无法在当前主机使用。

**登录后接口返回 401**

令牌已过期或签名密钥发生了变化。检查 `VNPY_WEB_TOKEN_SECRET` 是否在服务启动后被修改。

**回测一直显示「正在启动」**

回测在独立子进程中运行，若数据目录不存在或策略源码不合法，任务会转为失败状态并记录错误信息。查看 `/api/backtests/tasks/{task_id}` 获取详细状态。

**回测任务停留在「正在取消」**

取消是协作式的，只会在数据加载与回测循环的检查点生效。任务超过超时时间后服务会强制终止子进程并标记失败。服务重启时，遗留的 `running` 记录会被自动标记为失败，不会永久占用并发额度。

**K 线时间与本地时间相差 8 小时**

容器缺少时区配置。确认已设置 `TZ=Asia/Shanghai` 并安装 `tzdata`。

**WebSocket 频繁断开**

服务端每 20 秒发送一次心跳，前端 10 秒未收到帧会主动重连。若连接不稳定，检查反向代理是否正确转发了 WebSocket 升级请求。
