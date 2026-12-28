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
| 交易 | 交易接口目录与连接说明、网关连接/断开、紧急停止与解除、内置模拟盘与模拟行情、合约查询、交易下单表单、K 线行情与实时监控面板 |
| 策略管理 | 策略列表、新建/导入/删除、源码在线编辑、参数配置与回测入口 |
| 回测 | 选择数据目录、合约、周期与信号启动回测或参数优化，查看进度与结果 |
| 回测记录 | 历史回测结果、绩效指标、逐日数据、K 线、源码快照、委托/成交下载、一键复跑与同批优化结果，支持从回测创建策略运行与查看上线验收 |
| 策略运行 | 将 Alpha 策略运行在模拟盘 PAPER 上，支持创建/编辑/复制、启停、暂停恢复、停止收尾平仓、持仓与盈亏归因、对账、活动告警与确认、运维总览与待办、上线验收记录与阈值配置 |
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

### 内置模拟盘与紧急停止

交易接口目录内置模拟盘 `PAPER`（显示名“模拟盘”），无需安装接口包或真实账号，服务启动时自动注册，即使 `VNPY_WEB_TRADING_ENABLED` 未开启也可以连接、下单、撤单与重置，便于在无柜台环境下演练完整交易链路：

1. 在接口目录选中「模拟盘」，连接字段为「初始资金」（默认 100 万）与「手续费率」（默认 0.0003），点击「连接」；
2. 在交易页「模拟盘行情与账户」卡片填写合约代码、交易所与最新价，点击「推送模拟行情」注入一笔模拟 tick；模拟行情默认买一/卖一价等于最新价，买一/卖一量默认不限制，REST 请求还可传入可选 `datetime`（ISO 字符串）指定 tick 时间，用于按周期回放；
3. 在交易下单表单中选择接口 `PAPER` 委托，支持限价、市价、STOP、FAK、FOK；未成交挂单会在下一次推送行情（或其它网关推送到同合约的实时 tick）时重新撮合；
4. 卡片展示初始资金、可用资金、冻结资金、累计手续费与对账状态，「重置模拟账户」会清空模拟盘委托、成交、持仓与行情并恢复初始资金；
5. 点击「合约规则」可按合约配置涨跌停比例、滑点、多头费率与空头费率，接口为 `GET/POST /api/trading/paper/rules`，修改写入审计。

模拟盘撮合与账务规则：股票交易所（SSE/SZSE/BSE）按合约乘数 1、最小变动价位 0.01 处理，其它交易所按期货合约乘数 10、最小变动价位 1.0 处理；买入开仓按委托价预冻结资金（含手续费），平仓按可平仓位冻结持仓，撤单或委托结束后自动释放冻结；市价单缺少行情时拒单；当对手盘委托量为正且小于剩余数量时按该数量部分成交，FOK 无法全部成交时整单撤销，FAK 按可成交数量成交后撤销剩余。市场规则与费用模型对齐阶段 A 样例：默认股票交易所涨跌停比例 0.10、其它交易所 0（关闭），滑点默认 0，多头/空头费率默认等于模拟盘 `手续费率`；以该合约上一笔 tick 价格作为昨收计算涨跌停，委托价格超出涨跌停范围时拒单，成交价先按滑点调整、按最小变动价位取整并夹取在涨跌停内，手续费按成交方向使用对应的多头或空头费率。模拟盘为简化模型：卖空不占用保证金，不模拟 T+1、日终结算与一字板排队，重启 Web 服务后模拟账本重置；`reset` 保留已配置的合约规则但清空昨收、行情与账本。`GET /api/trading/reconciliation` 返回各网关委托/活动委托/成交/持仓/账户数量、成交回报对账（`trade_reconciliation`）与模拟盘账本一致性检查结果（冻结资金与委托占用、持仓冻结等），`GET /api/trading/status` 返回实盘开关、紧急停止状态、模拟盘连接状态与 `gateways` 网关监控状态。

交易页顶部提供「紧急停止」按钮：确认后会立即撤销全部网关的活动委托、自动暂停运行中的策略运行实例、清空待使用的实盘确认令牌并进入紧急停止状态，期间禁止新委托与连接网关、网关自动重连也会冻结，撤单、断开网关与重置模拟盘仍然可用；点击「解除紧急停止」恢复。相关接口为 `POST /api/trading/emergency-stop`、`POST /api/trading/emergency-resume`、`POST /api/trading/paper/tick`、`POST /api/trading/paper/reset`、`GET/POST /api/trading/paper/rules`。

### 策略自动运行（模拟盘 PAPER）

「策略运行」页面把回测通过的 `AlphaStrategy` 变成可启停的运行实例，当前仅驱动模拟盘 `PAPER`，不涉及实盘：

1. 先在「交易」页连接内置模拟盘 `PAPER`，并准备好已通过源码安全校验的 Alpha 策略；
2. 在「策略运行」页点击「新建运行」，选择策略、填写合约列表（如 `600000.SSE,000001.SZSE`）、K 线周期（1m/5m/15m/1h）、数据目录、可选信号文件、策略参数 JSON 与风控限额；
3. 启动后，模拟盘推送的 `PAPER` tick 会按全局周期桶聚合为 K 线，只有在周期切换时调用策略 `on_bars`（首次 tick 初始化当前周期），策略通过模板的 `buy`/`sell`/`short`/`cover` 发出的委托以限价单提交到 `PAPER`；页面展示策略级持仓、已实现/浮动盈亏、手续费、当日盈亏、委托/成交数量与对账结果；
4. 支持暂停（撤销活动委托、清空当前周期并继续记录最新价用于估值）、恢复、停止（先置为非运行状态再撤单，停止后不再发单）与删除（仅非活动实例）；重新启动会清空运行期状态并重新初始化策略，但不会自动平掉模拟盘账户已有持仓；
5. 策略状态包括 `created`、`running`、`paused`、`stopped`、`risk_stopped`、`error`、`interrupted`。服务重启时遗留的运行/暂停实例会被标记为 `interrupted` 并提示人工确认，错误信息为“服务重启导致策略运行中断，请人工确认后重新启动”。

基础风控在下单前检查，限额填 0 表示不启用：单笔数量上限 `max_order_volume`、总仓上限 `max_position`（含在途委托）、当日亏损上限 `max_daily_loss`（达到后撤销活动委托并进入 `risk_stopped`）、每分钟下单次数上限 `max_orders_per_minute`。拒单会记录在「风控拒单」中并生成告警；紧急停止或断开模拟盘会自动暂停运行中的策略。告警、日志、持仓、委托与成交变化通过 WebSocket 的 `strategy_run` 消息只推送给实例所属用户，详情页可直接查看告警、风控拒单、日志、委托与成交明细。

策略级与账户级对账通过 `GET /api/strategy-runs/{run_id}/reconciliation` 查看：按策略自身委托号归因成交与持仓，并与 `PAPER` 账户持仓逐合约比较，同时附带模拟盘账本一致性检查；若模拟盘账户同时存在其他策略或手动持仓，对账会如实提示差异。模拟盘 `PAPER` 是部署级共享账户，账本保存在进程内存，重启后清空。

策略运行接口：`GET /api/strategy-runs`（列表）、`POST /api/strategy-runs`（创建）、`GET /api/strategy-runs/{run_id}`（详情）、`GET /api/strategy-runs/{run_id}/reconciliation`（对账）、`POST /api/strategy-runs/{run_id}/start`、`/pause`、`/resume`、`/stop`、`DELETE /api/strategy-runs/{run_id}`。

#### 从回测到策略运行（交接与追溯）

在「回测记录」详情页点击「创建策略运行」，或调用 `POST /api/strategy-runs/from-backtest`（写接口，要求 `trader`/`admin`），可直接基于一条成功回测记录创建运行实例：

- 请求字段：`backtest_run_id`（必填）、可选 `setting`（覆盖回测参数）、`risk`（四项风控限额）与 `ignore_source_mismatch`（默认 `false`）；
- 校验：回测记录必须属于当前用户且状态为 `success`；日线回测（`interval=d`）不支持交接；合约参数与信号必须完整；创建前会再次执行 AST 源码校验并比对当前策略源码哈希与回测 `meta.json` 中的 `source_hash`，不一致时返回 400，前端提示并由用户确认后以 `ignore_source_mismatch=true` 显式覆盖；
- 追溯：运行实例保存 `origin`（`backtest_run_id`、`source_hash`、`data_hash`、`linked_at`、`source_mismatch`、`cloned_from`），快照返回 `origin`、`current_source_hash` 与 `source_drift`；运行列表/详情展示来源回测与源码漂移标记；
- 回测归档 `meta.json` 与 `runs/index.json` 不因交接改变；回测详情 `GET /api/backtests/runs/{run_id}` 返回关联运行实例列表 `strategy_runs` 与最近验收摘要 `latest_promotion`；仍被运行实例引用的回测记录调用 `DELETE /api/backtests/runs/{run_id}` 会返回 400。

#### 上线准入检查与验收记录

「策略运行」页提供「上线验收」标签页，也可在回测详情或运行详情打开「上线准入」对话框：选择基准回测、候选运行实例与目标（`paper`/`live`，`live` 需填写网关名），执行检查并保存不可变的验收记录。

- 检查接口：`POST /api/promotions/checks`，请求字段 `strategy_name`、`backtest_run_id`、`candidate_run_id`、`target`（`paper`/`live`）、`gateway_name`；返回 `checked_at`、`inputs`、`thresholds`、`checks`、`ready`、`fail_count`、`warn_count` 与结果指纹 `fingerprint`。检查项覆盖合约参数、源码安全、回测状态、回测指标阈值、源码一致性、数据指纹一致性、运行配置匹配、运行活跃度（`bars_processed>0`）、对账一致性、风控限额与实盘专属检查（开关、接口已添加、非紧急停止）；
- 阈值接口：`GET /api/promotions/settings`（登录可读）与 `PUT /api/promotions/settings`（`trader`/`admin`），字段 `min_total_return`、`min_sharpe_ratio`、`max_drawdown_percent`，均为非负数或 `null` 表示不限制，按用户保存到 `<user_root>/promotion_setting.json`；
- 记录接口：`POST /api/promotions`（要求操作员，保存验收决定）与 `GET /api/promotions`（支持 `strategy_name`、`backtest_run_id`、`candidate_run_id` 过滤）、`GET /api/promotions/{promotion_id}`；记录保存在 `<user_root>/strategy_promotions/<promotion_id>.json`，一经保存不可修改；
- 决策规则：保存请求包含 `decision`（`promote`/`defer`）、`note`、`fingerprint`、`override`、`override_reason`；指纹与当前重新计算结果不一致返回 409，要求重新检查；存在 `fail` 时 `promote` 未豁免返回 400，`trader` 请求豁免返回 403，只有 `admin` 可填写豁免原因并留痕；`defer` 允许存在失败项。回测详情与运行详情返回 `latest_promotion` 摘要（仅当前用户记录）。

#### 运行期监控、告警与运维操作

后台监控服务 `RunMonitorService` 按 `VNPY_WEB_STRATEGY_RUN_MONITOR_INTERVAL`（默认 10 秒，`0` 关闭）轮询当前所有用户的运行实例，检测行情停滞（`stale_feed`）、活动委托滞留（`stale_order:<vt_orderid>`）、源码漂移（`source_drift`）、策略级对账差异（`reconciliation_diff`）、风控拒单频发（`risk_rejection`）与当日亏损预警（`daily_loss_warning`）。告警按固定 `key` 去重并记录于 `monitor_alerts`，状态为 `active`/`resolved`，支持确认（`acknowledged`、`ack_by`、`ack_at`）；实例停止、风控停机、异常、中断、删除或服务重启恢复时自动解除活动告警。新告警与确认变化通过 WebSocket 类型 `strategy_run_alert` 只推送给实例所属用户；运维总览接口 `GET /api/strategy-runs/overview` 返回健康级别（`normal`/`warning`/`error`）、待办统计（`paused`/`interrupted`/`error`/`risk_stopped`）与运行摘要；确认接口为 `POST /api/strategy-runs/{run_id}/alerts/{alert_id}/ack`（要求操作员，`viewer` 返回 403）。

运维接口与操作语义：

- `PUT /api/strategy-runs/{run_id}/config`：仅 `created` 状态可修改 `vt_symbols`、`interval`、`lab_name`、`signal_name`、`setting`、`risk`，写日志「配置已更新」；
- `POST /api/strategy-runs/{run_id}/clone`：复制配置与 `origin`（新实例 `origin.cloned_from` 记录来源实例），支持覆盖字段，不继承运行态，写日志；
- `POST /api/strategy-runs/{run_id}/stop-with-flatten`：已创建实例不可用；紧急停止或模拟盘未连接时返回 400；先停止/撤单，再按模拟盘最新价对本实例归因持仓提交反向平仓委托，返回 `submitted` 与 `unflattened`；审计动作 `strategy_run_flatten` 成功与失败均记录；模拟盘共享账户中同合约的其他持仓不会被扩大平仓数量；
- `POST /api/strategy-runs/{run_id}/start`：可选请求体 `{"confirm_restart": bool}`。对曾经启动过的实例，若策略级或模拟盘同合约存在残留净持仓且未确认，返回 400 并提示残留持仓；确认后清空策略级状态并启动，日志记录「已确认重启（存在残留持仓）」；首次启动或重启时无残留持仓无需确认。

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
| `VNPY_WEB_TOKEN_SECRET` | 未设置时随机生成 | 登录令牌签名密钥；未设置或仍为占位值时每次启动生成随机密钥并告警，**生产环境必须显式配置** |
| `VNPY_WEB_TOKEN_TTL` | `86400` | 令牌有效期（秒） |
| `VNPY_WEB_TRADING_ENABLED` | `0` | 实盘下单开关，默认关闭 |
| `VNPY_WEB_LIVE_CONFIRM_TTL` | `120` | 实盘二次确认令牌有效期（秒） |
| `VNPY_WEB_GATEWAY_MONITOR_INTERVAL` | `5` | 网关监控轮询间隔（秒），`0` 关闭后台自动重连检查 |
| `VNPY_WEB_GATEWAY_RECONNECT_DELAY` | `2` | 网关断线后首次自动重连延迟（秒），之后指数退避 |
| `VNPY_WEB_GATEWAY_RECONNECT_MAX_DELAY` | `60` | 网关自动重连最大退避间隔（秒） |
| `VNPY_WEB_GATEWAY_CONNECT_GRACE` | `15` | 发起连接后等待网关进入已连接状态的宽限期（秒），期间不触发重连 |
| `VNPY_WEB_STRATEGY_RUN_MONITOR_INTERVAL` | `10` | 策略运行监控轮询间隔（秒），`0` 关闭后台监控 |
| `VNPY_WEB_RUN_STALE_TICK_SECONDS` | `300` | 运行实例行情停滞告警阈值（秒） |
| `VNPY_WEB_RUN_ORDER_STALE_SECONDS` | `300` | 活动委托滞留告警阈值（秒） |
| `VNPY_WEB_RUN_REJECT_WINDOW_SECONDS` | `300` | 风控拒单频发统计窗口（秒） |
| `VNPY_WEB_RUN_REJECT_THRESHOLD` | `5` | 统计窗口内风控拒单告警阈值（次） |
| `VNPY_WEB_RUN_LOSS_WARN_RATIO` | `0.8` | 当日亏损接近限额的预警比例 |
| `VNPY_WEB_MAX_BACKTESTS` | `2` | 同时运行的回测任务上限 |
| `VNPY_WEB_MAX_QUEUED_BACKTESTS` | `20` | 等待执行槽位的回测排队上限 |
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
        ├── strategy_runs/             策略自动运行记录 <run_id>.json
        ├── promotion_setting.json     用户级上线验收阈值
        ├── strategy_promotions/       不可变上线验收记录 <promotion_id>.json
        └── lab/<lab_name>/            AlphaLab 数据目录
```

隔离通过 `StrategyManagerEngine` 的可选 `base_path` 参数实现，桌面端的默认行为完全不变。

## 安全机制

### 账号角色与权限

账号角色保存在 `user.json` 的 `role` 字段，校验时以磁盘上的角色为准，角色调整无需等待旧令牌过期：

- `admin`：首个注册的账号自动成为管理员；
- `trader`：后续注册的普通账号，可进行策略、数据、回测与交易操作；
- `viewer`：只读角色，可查看策略、回测记录、策略运行与运维总览、上线验收检查与记录、数据与监控快照，但保存策略、导入/删除数据、启动回测/优化、创建/编辑/复制/控制策略运行、确认告警、修改验收阈值或保存验收记录、修改全局配置、下单/撤单、连接/断开网关、添加接口与查看交易审计等写操作一律返回 403。

### 源码安全校验

Web 端允许用户编写并运行 Python 策略，等同于开放了远程代码执行入口。因此所有写入或运行的源码都必须通过 `vnpy.web.security.ast_guard` 的 AST 白名单校验：

- **导入白名单**：仅允许 `vnpy`、`numpy`、`pandas`、`polars`、`scipy`、`sklearn`、`lightgbm`、`torch`、`talib` 及标准库中与数据处理相关的模块；
- **禁止调用**：`eval`、`exec`、`compile`、`open`、`input`、`__import__` 等；
- **禁止属性**：所有双下划线属性（`__class__`、`__subclasses__`、`__globals__` 等）；
- **结构要求**：源码必须定义至少一个 `AlphaStrategy` 子类。

校验在多个入口强制执行：保存源码时、启动回测前以及创建/启动策略运行前（防止绕过 API 直接修改磁盘文件）。校验失败时返回中文错误信息，包含行号与规则名：

```
策略源码不安全：第3行禁止导入模块 os（forbidden_import）
```

### 回测隔离

每个回测在**独立子进程**中执行。这既满足「回测必须在独立子进程运行」的约束，也避免了策略加载器依赖的 `sys.path` 与 `importlib.reload` 全局状态在并发任务之间互相污染。

回测的 K 线周期支持 1 分钟、5 分钟、15 分钟、1 小时和日线。AlphaLab 只存储 1 分钟线与日线，因此 5 分钟、15 分钟与 1 小时周期在加载时由 1 分钟线聚合得到，不改变数据存储格式。

回测通过数据目录名称（`lab_name`）选择数据，默认目录为 `default`；启动时自动读取该目录下的合约、可用周期与数据起止日期。信号文件可从同一数据目录中选择，留空表示不使用信号。

进度通过 `multiprocessing.Queue` 回传，取消通过 `multiprocessing.Event` 触发，与回测引擎的协作式取消语义一致。取消后的记录状态为 `cancelled`，失败为 `failed`，成功为 `success`。

并发任务超过 `VNPY_WEB_MAX_BACKTESTS` 时，新任务按提交顺序进入 FIFO 队列并立即返回 `status=pending` 与 `queue_position`（第 N 位），不会阻塞 HTTP 请求；每次有任务结束或取消时队列自动前移并通过 WebSocket 只向该任务所属用户推送 `backtest_progress`。排队数量达到 `VNPY_WEB_MAX_QUEUED_BACKTESTS` 时返回 400。排队中的任务可以直接取消，结束后任务快照保留 1 小时再自动清理。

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

### 实盘下单开关与二次确认

`VNPY_WEB_TRADING_ENABLED` 默认关闭。关闭时，实盘网关的下单、撤单、连接与断开接口一律返回 403，前端也相应禁用实盘接口的连接、断开与交易按钮；内置模拟盘 `PAPER` 不受该开关限制，可随时演练。查看接口目录与连接说明、填写连接表单、添加接口不受该开关限制，可在开启实盘交易前完成准备。紧急停止期间禁止新委托与连接网关，但撤单、断开网关与重置模拟盘始终允许。开启前请确认部署环境与权限控制符合预期。

实盘开启后，写操作仍要求 `admin` 或 `trader` 角色（`viewer` 返回 403），并且实盘连接与实盘下单增加服务端强制的二次确认：

1. 前端对实盘连接/下单弹出确认框，要求输入“确认实盘连接”或“确认实盘下单”；
2. 确认后调用 `POST /api/trading/live/confirm`（`action` 为 `connect` 或 `order`，`gateway_name` 为已添加的实盘接口）获取一次性 `token`，默认 120 秒有效；
3. 调用 `POST /api/trading/connect` 或 `POST /api/trading/order` 时携带 `confirm_token`，服务端校验令牌归属用户、动作、网关与有效期后消费，重复使用或过期返回 400；
4. 紧急停止会清空所有待用确认令牌；模拟盘不需要确认令牌。未先添加实盘接口时优先返回“接口尚未添加”，便于排查。

### 网关连接监控、自动重连与成交回报对账

`GatewayMonitorService` 随服务启动周期性检查已注册网关的连接状态，交易页「网关连接监控与成交回报对账」卡片展示各网关连接/重连状态、重连次数与最近错误。用户发起连接后，网关进入期望连接状态；若网关此前已连接、非用户主动断开且连接状态变为断开，服务按指数退避重连（延迟从 `VNPY_WEB_GATEWAY_RECONNECT_DELAY` 开始，上限 `VNPY_WEB_GATEWAY_RECONNECT_MAX_DELAY`），使用 `connect_<接口名小写>.json` 中保存的连接配置，连接尝试前有 `VNPY_WEB_GATEWAY_CONNECT_GRACE` 宽限期。用户点击断开后不再自动重连；紧急停止期间冻结重连。缺少 `connected` 布尔属性的网关视为由网关内部管理连接并显示为已连接，其断线由网关自身重连与日志体现。

成交回报对账在 `GET /api/trading/reconciliation` 的 `trade_reconciliation` 中返回：逐笔校验成交回报是否能找到对应委托、委托累计成交数量与所有成交回报数量之和是否一致，异常会按网关写入 `gateways[].anomalies` 并使总 `consistent` 为 `false`。

### 实盘网关部署拓扑（Linux / Windows）

Web 服务与交易网关必须在同一进程（`uvicorn --workers` 必须为 1），因此推荐把 Web 与网关部署在同一台主机：

- **Linux 主机**：适合 CTP（Linux 版）、中泰 XTP、华鑫奇点等提供 Linux 接口包的网关，以及数据分析/回测；容器部署时只保留一个 worker，挂载 `VNPY_TRADER_DIR`/`VNPY_WEB_ROOT` 数据卷。
- **Windows 主机**：适合顶点 HTS 等仅支持 Windows 的接口（CTP 同样可用 Windows 版）。Web 服务直接在 Windows 上以系统服务/计划任务运行，对外通过 Nginx 反向代理提供 HTTPS，并保持 `VNPY_WEB_TRADING_ENABLED=0` 直到演练完成。
- **混合部署**：若需要 Linux 前端/研究环境与 Windows 专属网关，可让 Windows 主机运行完整 Web 服务负责交易，Linux 侧仅用于研究/回测并通过反向代理访问该交易服务；仓库当前没有内置 RPC 网关桥，不建议把交易网关拆到独立进程后再自行桥接，除非基于 `vnpy.rpc` 单独实现并审计。

实盘演练建议按以下顺序执行（真实柜台需自行准备账号）：

1. **PAPER 演练（可自动化）**：连接 `PAPER`，配置合约规则，推送模拟行情，验证下单/撤单/风控/策略运行/紧急停止/断线暂停，再检查 `GET /api/trading/reconciliation` 与 `GET /api/trading/status`；
2. **网关开关演练**：设置 `VNPY_WEB_TRADING_ENABLED=1` 与强随机 `VNPY_WEB_TOKEN_SECRET`，添加 CTP 等接口但先不连接，验证实盘连接/下单缺少 `confirm_token` 返回 400、`viewer` 返回 403、审计日志记录失败操作；
3. **SimNow/仿真柜台演练**：使用 CTP 测试（SimNow）连接，验证二次确认短语、下单成交回报对账、断开网络后的自动重连与 `gateways` 状态、紧急停止撤销活动委托并暂停策略、解除后恢复；演练记录留存审计日志；
4. **小规模实盘准备**：确认账号与资金限额、网络与时钟同步（容器设置 `TZ=Asia/Shanghai` 并安装 `tzdata`）、备份 `users/` 与 `audit/`，再从最小手数开始。

### 交易操作审计

添加接口、连接/断开网关、下单、撤单、全撤、紧急停止/解除、实盘确认令牌申请、模拟盘规则修改、推送模拟行情与重置模拟账户会追加写入交易审计日志 `<data_root>/audit/trading.jsonl`，记录时间、操作人 `user_id`、动作、网关、成功与否、订单摘要与错误原因；网关连接参数包含账号密码，不会写入审计日志。`GET /api/trading/audit?limit=100` 返回最近的操作（按时间倒序，最多 500 条，需要 `trader` 或 `admin` 角色）。

## 接口概览

完整的接口列表见 `/docs`。主要分组：

| 分组 | 前缀 | 说明 |
| --- | --- | --- |
| 认证 | `/api/auth` | 注册、登录、当前用户 |
| 交易 | `/api/trading` | 接口目录、连接表单、添加接口、合约查询、行情快照、历史 K 线、连接/断开网关、实盘二次确认令牌、下单、撤单、订阅、交易审计、交易状态（含网关监控）、紧急停止/解除、对账（含成交回报对账）、模拟行情推送、模拟账户重置与模拟盘合约规则 |
| 策略 | `/api/strategies` | 策略增删改查、模板新建、源码导入、源码读写、参数反射 |
| 策略运行 | `/api/strategy-runs` | 模拟盘策略实例的创建、回测交接、编辑/复制、启停/暂停恢复、收尾平仓、告警确认、运维总览、对账与删除 |
| 上线验收 | `/api/promotions` | 准入检查、阈值设置、验收记录保存与查询 |
| 回测 | `/api/backtests` | 启动回测、任务状态、取消、回测记录（含关联运行与最近验收摘要） |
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
{"type": "backtest_progress", "task_id": "...", "status": "running", "percent": 42, "queue_position": 0}
```

`backtest_progress` 只推送给任务所属用户的连接，不会广播给其他用户；排队中的任务 `status` 为 `pending`，`queue_position` 为当前排队位次。策略运行状态/持仓/委托/成交/日志/告警变化通过 `strategy_run` 推送给所属用户；告警创建、更新与确认通过 `strategy_run_alert` 推送给所属用户（`data` 含 `run_id`、`id`、`kind`、`key`、`severity`、`status`、`message`、`evidence`、`created_at`、`acknowledged` 等字段）。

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

**实盘下单提示需要二次确认**

实盘连接与下单除 `VNPY_WEB_TRADING_ENABLED=1`、`trader`/`admin` 角色与接口已添加外，还要求服务端签发的一次性确认令牌。交易页会要求输入确认短语后自动申请令牌；自定义脚本调用时先调用 `POST /api/trading/live/confirm` 获取 `token`，再将其作为 `confirm_token` 传入连接或下单请求，令牌过期或重复使用需重新申请。

**没有实盘账号也想演练下单**

使用内置模拟盘 `PAPER`：在交易页接口目录选中「模拟盘」并连接，然后在「模拟盘行情与账户」卡片推送模拟行情，再选择接口 `PAPER` 下单。实盘开关关闭时模拟盘仍可使用；对账结果可在 `GET /api/trading/reconciliation` 查看。

**登录后接口返回 401**

令牌已过期或签名密钥发生了变化。检查 `VNPY_WEB_TOKEN_SECRET` 是否在服务启动后被修改。

**回测一直显示「正在启动」或「排队中」**

回测在独立子进程中运行，并发槽位已满时任务会按提交顺序排队并显示「排队中（第 N 位）」，可在任务列表或 WebSocket 进度中查看队列位置，也可以直接取消排队任务。若数据目录不存在或策略源码不合法，任务会转为失败状态并记录错误信息。查看 `/api/backtests/tasks/{task_id}` 获取详细状态。

**回测任务停留在「正在取消」**

取消是协作式的，只会在数据加载与回测循环的检查点生效。任务超过超时时间后服务会强制终止子进程并标记失败。服务重启时，遗留的 `running` 记录会被自动标记为失败，不会永久占用并发额度。

**K 线时间与本地时间相差 8 小时**

容器缺少时区配置。确认已设置 `TZ=Asia/Shanghai` 并安装 `tzdata`。

**WebSocket 频繁断开**

服务端每 20 秒发送一次心跳，前端 10 秒未收到帧会主动重连。若连接不稳定，检查反向代理是否正确转发了 WebSocket 升级请求。
