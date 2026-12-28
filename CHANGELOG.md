# jupy 变更记录

记录 jupy 相对上游 vnpy 的自主变更，按版本倒序排列。上游 vnpy 的历史变更保留在文末，仅作追溯参考。

jupy 版本号自行维护，与 vnpy 上游版本解耦；`jupy-base-4.4.0` 是首个基线 tag。

## [Unreleased]

### 新增
- 新增内置模拟盘网关 `PAPER`（`vnpy/web/services/paper_gateway.py`）：随服务启动自动注册、无需安装接口包与真实账号，即使 `VNPY_WEB_TRADING_ENABLED` 关闭也可连接、下单、撤单与重置；支持限价/市价/STOP/FAK/FOK、部分成交、资金与手续费账本、持仓冻结与一致性检查
- Web 交易页新增模拟盘行情与账户卡片：支持推送模拟行情（`POST /api/trading/paper/tick`）、重置模拟账户（`POST /api/trading/paper/reset`）并展示可用资金、冻结资金、手续费与对账状态
- 新增紧急停止与解除：`POST /api/trading/emergency-stop` 撤销所有活动委托并禁止新委托与连接网关，`POST /api/trading/emergency-resume` 恢复；撤单、断开网关与重置模拟盘在紧急停止期间仍允许
- 新增 `GET /api/trading/status`（开关、紧急停止、模拟盘状态）与 `GET /api/trading/reconciliation`（按网关统计与模拟盘账本对账）
- 交易操作审计补充紧急停止/解除、推送模拟行情与重置模拟账户动作
- 新增交易操作审计日志：添加接口、连接/断开网关、下单、撤单与全撤写入 `<data_root>/audit/trading.jsonl`，记录操作人、动作、网关、订单摘要、成功状态与错误，网关连接凭据不落审计；新增 `GET /api/trading/audit` 查询接口
- 回测任务新增 FIFO 排队能力：并发槽满时立即返回 `status=pending` 与 `queue_position`，并由 WebSocket 实时推送排队位次；支持取消排队任务，排队上限由 `VNPY_WEB_MAX_QUEUED_BACKTESTS` 控制
- 账号角色落地：首个注册账号自动成为 `admin`，后续注册为 `trader`；`viewer` 为只读角色，写接口统一返回 403；`/api/auth/me` 返回角色，角色以 `user.json` 为准
- Web 交易页新增交易接口目录，列出 CTP、CTP Mini、顶点 HTS、中泰 XTP、华鑫奇点、盈透证券等 25 个官方接口的交易品种、支持系统、安装命令与连接说明
- 支持按需「添加」接口：`POST /api/trading/gateways/{name}/add` 在接口包未安装时自动执行 `pip install` 并立即注册，无需重启；平台不支持时返回 400
- 新增 `GET /api/trading/gateway-catalog` 与 `GET /api/trading/gateways/{name}/form` 接口，返回目录状态、连接字段与账号说明
- Web 服务启动时按接口目录自动注册全部本机已安装的官方接口包（此前仅尝试注册 CTP）
- 新增 AI 智能客服：任意页面右下角悬浮入口，内置平台 FAQ（未配置模型时也可回答常见问题）、回答附带页面跳转建议、共享 AI 助手的模型配置，模型异常时自动回退 FAQ
- 客服新增只读平台工具 `get_platform_overview`、`list_gateway_status`，与 AI 助手共用工具层且仅暴露只读工具
- 新增客服接口 `GET /api/ai/support/status` 与 `POST /api/ai/support/chat`，客服会话归档在用户目录 `ai_support/<session_id>/`
- Web 全局配置页新增「模型配置」标签页，与 AI 助手共用 `/api/ai/settings`，保存后立即生效
- 新增策略自动运行（阶段 C，模拟盘）：`vnpy/web/services/strategy_run_service.py` 以 `PAPER` 模拟行情驱动 `AlphaStrategy`，支持 1m/5m/15m/1h 周期聚合、生命周期状态（created/running/paused/stopped/risk_stopped/error/interrupted）、策略级持仓与盈亏归因、与模拟盘账户对账、异常与重启中断处理
- 新增策略运行基础风控：单笔数量、总仓（含在途委托）、当日亏损（触发后撤单并进入 `risk_stopped`）与每分钟下单次数；拒单与告警写入运行记录并定向推送
- 新增策略运行持久化与告警日志：实例记录写入 `users/<user_id>/strategy_runs/<run_id>.json`，服务启动时把遗留的运行/暂停实例标记为 `interrupted` 并告警；状态变化通过 WebSocket `strategy_run` 只向所属用户推送
- 新增策略运行 REST 接口 `/api/strategy-runs`（列表、创建、详情、对账、启动、暂停、恢复、停止、删除）与前端「策略运行」页面，支持新建配置、启停控制、持仓/盈亏/对账、告警、风控拒单、日志及委托成交明细查看
- 受控实盘二次确认（阶段 D1）：新增 `POST /api/trading/live/confirm` 签发绑定用户、动作、网关的一次性短时令牌，实盘连接与下单必须携带有效 `confirm_token`；模拟盘不受影响，紧急停止清空待用令牌，令牌申请与失败操作写入审计
- 网关连接监控与自动重连（阶段 D3）：新增 `GatewayMonitorService` 跟踪各网关连接状态，断线后按指数退避自动重连保存的连接配置，用户断开不重连、紧急停止期间冻结重连；`GET /api/trading/status` 新增 `gateways` 监控状态
- 成交回报对账（阶段 D3）：`GET /api/trading/reconciliation` 新增 `trade_reconciliation`，校验成交回报与委托累计成交量一致性并合并进各网关异常
- 模拟盘市场规则与费用模型（阶段 D4）：`PaperGateway` 支持按合约配置涨跌停比例、滑点、多/空费率（默认股票 ±10%、其它 0、滑点 0、多空费率等于手续费率），委托价超涨跌停拒单，成交价按滑点调整、按最小价位取整并夹取在涨跌停内，新增 `GET/POST /api/trading/paper/rules` 与交易页「合约规则」对话框
- 受控实盘部署文档（阶段 D5）：补充 Linux/Windows 网关拓扑、PAPER 与 SimNow 演练步骤、配置项说明与交易页网关监控卡片

### 调整
- 交易接口目录新增内置模拟盘条目（`paper: true`），`Runtime.add_gateway` 对内置接口跳过平台与安装包检查；前端交易页与监控面板按网关 `paper` 标志放行模拟盘连接、下单、撤单与平仓
- `VNPY_WEB_TRADING_ENABLED` 关闭时不再阻止模拟盘操作；实盘网关仍保持开关与鉴权双保险
- 监控面板与交易页新增紧急停止状态提示，紧急停止期间禁用新委托与实盘连接，但保留撤单入口
- 回测进度 `backtest_progress` 改为按任务所属用户定向推送（`EventHub.broadcast_to_user`），不再广播给其他用户；消息新增 `queue_position` 字段
- 回测启动在入队前完成源码安全校验与合约参数校验，参数不合法时不再占用并发槽位；已结束任务快照保留 1 小时后自动清理，避免长期运行内存累积
- 未设置或使用占位值的 `VNPY_WEB_TOKEN_SECRET` 启动时生成随机密钥并告警，不再回退到公开的默认密钥；Token 中的 role 以 `user.json` 角色为准，调整角色无需等待旧令牌过期
- `GET /api/trading/gateways` 返回已注册（已添加）的接口名，Web 总览与交易页据此展示接口目录与状态
- `POST /api/trading/connect` 要求接口已添加，按接口默认字段类型转换参数，并将连接配置保存到 `connect_<接口名小写>.json`，与桌面 `ConnectDialog` 共用并回填表单
- `GET /api/trading/gateways/{name}/default-setting` 返回合并已保存连接配置的默认值，未知接口返回 404
- `MainLayout.vue` 全局挂载智能客服抽屉组件 `SupportAssistant.vue`；文档菜单顺序补充 AI 助手
- `POST /api/trading/paper/tick` 支持可选 `datetime`（ISO 字符串）指定模拟 tick 时间，便于策略运行按周期回放测试
- 紧急停止会同时自动暂停运行中的策略运行实例并在响应中返回 `paused_runs`；断开模拟盘 `PAPER` 同样自动暂停运行中的策略并记录告警
- `MainLayout.vue` 菜单在「回测记录」之后新增「策略运行」，对应路由 `/strategy-runs`
- 实盘连接与下单流程新增前端确认短语输入与确认令牌携带，实盘断开增加二次确认；交易页新增「网关连接监控与成交回报对账」卡片与「合约规则」配置入口
- `PaperGateway` 费用与撮合升级：`_prepare_order` 校验涨跌停、`_match_order` 成交价应用滑点与涨跌停夹取、手续费按多/空方向取 `long_rate`/`short_rate`；策略运行服务计算策略手续费与合约乘数时改为读取 `PaperGateway.get_effective_rule`，与模拟盘账本保持一致
- 交易状态与对账响应扩展：`GET /api/trading/status` 增加 `gateways`，`GET /api/trading/reconciliation` 增加 `trade_reconciliation`；`GET /api/trading/audit` 动作新增 `live_confirm` 与 `paper_rules`
- 新增环境变量 `VNPY_WEB_LIVE_CONFIRM_TTL`、`VNPY_WEB_GATEWAY_MONITOR_INTERVAL`、`VNPY_WEB_GATEWAY_RECONNECT_DELAY`、`VNPY_WEB_GATEWAY_RECONNECT_MAX_DELAY`、`VNPY_WEB_GATEWAY_CONNECT_GRACE`

### 修复
- 修复回测进度跨用户广播泄漏策略名、`run_id` 与错误信息的问题
- 修复回测任务查询与取消接口未校验任务归属用户的问题，非本人任务返回 404
- 修复写接口未校验账号角色、只读账号可执行修改操作的问题
- 移除无需登录的 `/api/auth/decode` 接口，避免无鉴权暴露密码解码入口

### 破坏性变更
- 写接口对 `viewer` 角色返回 403；首个注册账号为 `admin`（此前所有账号均为 `trader`）
- 未设置 `VNPY_WEB_TOKEN_SECRET` 时不再使用固定默认密钥，改用随机密钥，服务重启后需重新登录
- 并发槽满时 `POST /api/backtests` 返回 `pending` 任务而不是阻塞等待槽位

### 设计决策
- 决策：受控实盘的二次确认采用服务端一次性令牌（`POST /api/trading/live/confirm` → `confirm_token`），令牌绑定用户、动作（`connect`/`order`）与网关名并带 TTL，模拟盘豁免；网关监控由 `GatewayMonitorService` 后台线程定期检查网关连接状态，仅对曾连接且非用户主动断开的网关按指数退避重连，紧急停止期间冻结重连；成交回报对账统一从主引擎 OMS 的委托与成交快照比对。
- 原因：单独前端确认框无法防止绕过前端直接调用 API，一次性服务端令牌能确保二次确认真正生效且可审计；断线重连放入 Web 监督层可在网关未内置重连时提供兜底，同时用户主动断开不被自动重连；模拟盘市场规则对齐阶段 A 后，回测与模拟盘的涨跌停、滑点与双边费率假设一致。
- 影响文件：`vnpy/web/services/trading_service.py`、`vnpy/web/services/gateway_monitor.py`、`vnpy/web/services/paper_gateway.py`、`vnpy/web/services/strategy_run_service.py`、`vnpy/web/core/config.py`、`vnpy/web/core/runtime.py`、`vnpy/web/routers/trading_router.py`、`vnpy/web/schemas/trading.py`、`web/src/views/Trading.vue`、`web/src/stores/trading.ts`、`web/src/api/types.ts`、`tests/test_web_live_trading.py`
- 决策：策略自动运行复用现有 `AlphaStrategy`，由新建的 `StrategyRun` 充当 `strategy_engine`，订阅 `PAPER` 的 tick 并按全局周期桶聚合后调用 `on_bars`；策略委托以限价单发送到 `PAPER`，通过自身 `own_orderids` 归因订单、成交、持仓与盈亏；风控在下单前检查，日亏损触发后撤单并进入 `risk_stopped`。
- 原因：复用现有 Alpha 策略模板与模拟盘撮合，避免引入 CTA 引擎与 Qt 依赖；策略级归因可在一个共享模拟盘账户内区分不同实例，并为后续阶段 D 的实盘策略运行提供 runner 基础。通知先以运行日志、站内告警和按用户 WebSocket 推送实现，邮件/IM 后续接入。
- 影响文件：`vnpy/web/services/strategy_run_service.py`、`vnpy/web/schemas/strategy_run.py`、`vnpy/web/routers/strategy_run_router.py`、`vnpy/web/core/paths.py`、`vnpy/web/core/runtime.py`、`vnpy/web/core/app.py`、`vnpy/web/routers/trading_router.py`、`vnpy/web/services/trading_service.py`、`vnpy/web/schemas/trading.py`、`web/src/views/StrategyRun.vue`、`web/src/stores/strategyRun.ts`、`web/src/api/types.ts`、`web/src/router/index.ts`、`web/src/layouts/MainLayout.vue`
- 决策：模拟盘实现为 Web 服务内置网关 `PaperGateway`，在 `gateway_catalog.GATEWAY_SPECS` 以 `builtin=True` 登记，由 `Runtime` 启动自动注册；账本保存在进程内存，撮合基于 `publish_tick` 与缓存的 `EVENT_TICK`。
- 原因：阶段 B 需要在不依赖真实柜台与实盘开关的前提下跑通委托、拒单、部分成交、撤单与对账链路，并复用现有事件引擎与监控面板；内存账本不引入额外数据库依赖。
- 影响文件：`vnpy/web/services/paper_gateway.py`、`vnpy/web/services/gateway_catalog.py`、`vnpy/web/core/runtime.py`、`vnpy/web/services/trading_service.py`、`vnpy/web/routers/trading_router.py`、`vnpy/web/schemas/trading.py`、`web/src/views/Trading.vue`、`web/src/views/Monitor.vue`、`web/src/stores/trading.ts`、`web/src/api/types.ts`
- 决策：紧急停止状态保存在 `Runtime.trading_halted`，先置位再撤销全部活动委托；紧急停止期间仅阻止新委托与连接网关，撤单、断开与模拟盘重置保持可用；对账直接读取 `PaperGateway` 内存账本校验冻结与持仓占用。
- 原因：确保停止瞬间不会再有新委托进入，同时保留降低风险所需的撤单与断开能力；对账不依赖异步 OMS 快照，可即时发现账本异常。
- 影响文件：`vnpy/web/core/runtime.py`、`vnpy/web/services/trading_service.py`、`vnpy/web/routers/trading_router.py`、`web/src/views/Trading.vue`、`web/src/views/Monitor.vue`
- 决策：回测调度改为 FIFO 显式队列，槽位释放时由 `release_slot` 直接启动下一个排队任务；任务保留 1 小时 TTL。
- 原因：此前信号量轮询会让等待中的 HTTP 请求长时间挂起且争抢顺序不确定，`tasks` 字典还会无限增长。
- 影响文件：`vnpy/web/services/backtest_service.py`、`vnpy/web/core/config.py`、`vnpy/web/core/runtime.py`
- 决策：角色权限在依赖层统一用 `require_operator` 校验，角色读取 `user.json`；交易动作统一写 JSONL 审计且不记录连接凭据。
- 原因：为后续模拟交易与受控实盘提供可追溯的操作人、只读隔离与审计基础，同时避免凭据泄露。
- 影响文件：`vnpy/web/security/deps.py`、`vnpy/web/routers/*.py`、`vnpy/web/services/trading_audit.py`
- 决策：接口包安装限定在 `gateway_catalog.GATEWAY_SPECS` 白名单内，在运行时互斥锁下执行；添加接口不要求开启 `VNPY_WEB_TRADING_ENABLED`。
- 原因：只需安装实际使用的接口包，同时避免任意包安装带来的风险；关闭实盘交易时也可先查看连接方式并做好接口准备。
- 影响文件：`vnpy/web/services/gateway_catalog.py`、`vnpy/web/core/runtime.py`、`vnpy/web/services/trading_service.py`、`vnpy/web/routers/trading_router.py`、`web/src/views/Trading.vue`、`web/src/views/Dashboard.vue`
- 决策：智能客服复用 AI 工具层但强制只读（`allow_write=False`），无模型时走内置 FAQ 兜底，会话独立归档在 `ai_support/`。
- 原因：让用户在未配置模型时也能获得帮助；客服面向全站使用咨询，不应修改数据或参与交易，也避免与 AI 助手的策略会话混淆。
- 影响文件：`vnpy/ai/support.py`、`vnpy/ai/tools/support_tools.py`、`vnpy/ai/tools/registry.py`、`vnpy/web/ai/services/support_service.py`、`vnpy/web/ai/routers/support_router.py`、`vnpy/web/core/paths.py`、`vnpy/web/schemas/ai.py`、`vnpy/web/core/app.py`、`web/src/components/SupportAssistant.vue`、`web/src/layouts/MainLayout.vue`、`web/src/api/types.ts`

### 依赖与兼容
- 生态包基线：vnpy_ctastrategy 1.4.1、vnpy_ctabacktester 1.3.0、vnpy_datamanager 1.2.0、vnpy_sqlite 1.1.3
- 保持兼容的公共接口：BaseApp / BaseEngine / BaseGateway / BaseDatabase / BaseDatafeed

### 上游同步
- 无

### 迁移说明
- 无

## [jupy-base-4.4.0] - 2026-12-11

### 基线
- 基于 VeighNa vnpy 4.4.0 的独立分支，tag 指向首个可用状态

### 已有定制
- 新增 vnpy.strategy_manager：策略注册、源码在线编辑与重载、参数反射、回测执行与归档、参数优化
- 全局配置对话框按 font / log / email / datafeed / database 分组为选项卡，并提供连接测试
- vnpy.alpha 回测引擎与数据集相关函数调整
- vnpy.trader.utility 工具函数调整

### 破坏性变更
- 无


# 上游 vnpy 变更记录

# 4.4.0版本

## 新增

1. 新增微信通知功能，支持基于微信iLink协议的扫码绑定、消息推送、推送间隔配置和会话过期提示
2. MainEngine新增send_notification函数，支持统一通过邮件和微信渠道发送通知
3. vnpy.alpha增加自定义表达式函数注册机制register_functions
4. vnpy.alpha增加数据处理函数：process_replace_inf、process_ts_norm、process_drop_feature、process_cs_fill_na
5. DataProxy增加更多运算符支持：反向加减乘除、整除、取模、幂运算、负号和不等于比较
6. 新增用于对接QuestDB高性能时序数据库的vnpy_questdb模块
7. vnpy_esunny重构调整为基于易盛启明星V9 API接口开发，支持期货和黄金TD交易

## 调整

1. vnpy.alpha改进数据集、处理器、模型和回测相关实现，优化类型提示和数据处理流程
2. DataProxy的比较运算结果统一返回pl.Int32，并补充相关单元测试
3. 微信通知增加推送间隔控制，间隔内的新消息会暂存并合并发送
4. 替换send_email为新的send_notification消息发送函数：vnpy_ctastrategy / vnpy_portfoliostrategy / vnpy_spreadtrading / vnpy_scripttrader
5. vnpy_tora更新升级：行情API至v1.0.9_20250825、股票API至v4.1.6_20251121、期权API至v1.3.4_20230908
6. vnpy_ctp中对于因为报单提交被拒绝导致的撤单状态，调整映射为拒单状态
7. vnpy_ctp调整特殊情况撤单（非交易时段、资金不足等）的日志输出
8. vnpy_rohon更新升级至6.7.2版本的底层API
9. vnpy_tts更新升级至6.7.11版本的底层API，并增加Mac OS支持

## 修复

1. 修复loguru日志格式化错误
2. vnpy.alpha修复AlphaLab查询信号文件路径错误的问题
3. vnpy_rqdata修复下载数据时，由于end没有时区信息下载报错的问题
4. vnpy_rqdata修复由于没有成交，导致实时行情中字段缺失的问题
5. vnpy_tora修复Fens服务器登录的问题
6. vnpy_spreadtrading修复算法成交判断中的四舍五入误差问题


# 4.3.0版本

## 新增

1. vnpy.alpha增加WorldQuant的Alpha 101因子特征数据集

## 调整

1. vnpy_sec/vnpy_esunny升级适配4.0版本
2. vnpy_ctabacktester的策略代码编辑功能支持cursor和pycharm编辑器
3. vnpy_ctastrategy的回测引擎，增加RGR绩效统计指标（感谢上弦之月贡献）
4. ArrayManager增加对于指标计算函数重载（Function Overload）的类型提示声明
5. vnpy_ctp增加特殊情况撤单（非交易时段、资金不足等）的日志输出
6. DataProxy的所有比较运算，直接返回pl.Int32（而不是Bool）
7. 重构ts_slope / ts_rsquare / ts_resi算子函数

## 修复

1. vnpy_ib修复查询历史数据问题（query_history函数增加查询锁解决多线程冲突问题）
2. vnpy_optionmaster修复深度虚值期权的隐含波动率计算收敛问题


# 4.2.0版本

## 新增

1. vnpy_riskmanager模块重构
    a. 采用插件式设计，提供标准化风控规则开发模板
    b. 支持中国期货程序化交易系统监管要求中的风控规则
    c. 输出拦截日志后播放提示声音，目前仅支持Windows系统
    d. 使用系统托盘栏图标，弹出交易风控拦截日志气泡框
    e. 提供Cython版本的风控规则开发模板以及具体规则实现
    f. 支持自动扫描加载用户自定义风控规则（放置于Trader目录下的rules文件夹中）
2. vnpy_polygon数据服务接口，支持海外股票、期货、期权等资产品种的历史数据获取

## 调整

1. vnpy_ctp更新底层API到6.7.11（生产和测试统一版本）
2. vnpy_dolphindb升级适配4.0版本
3. vnpy_tqsdk简化时间戳的格式化方法，提高效率
4. vnpy_sqlite支持使用配置文件中声明的数据文件
5. vnpy_taos优化get_bar_overview和get_tick_overview函数性能（直接访问超级表的tags）
6. vnpy_spreadtrading / vnpy_portfoliostrategy / vnpy_scripttrader 注册模块日志输出到日志引擎
7. vnpy_optionmaster优化定价模型中期权最小价值边界判断的逻辑
8. 全局配置中的log.level改为INFO（10），默认启用详细日志记录输出
9. MainEngine增加交易功能函数的调用日志输出
10. vnpy.alpha中的Dataset增加process_data函数，便于测试不同数据处理器的效果
11. vnpy_ib更新支持ibapi至10.40.1版本


## 修复

1. vnpy_gm修复中金所和大商所合约代码转换的问题
2. vnpy_rqdata修复RqdataGateway中的行情订阅函数错误问题
3. vnpy_optionmaster修复关闭窗口时的异常报错
4. vnpy_portfoliostrategy修复遗传算法参数优化中的调用传参问题
5. 修复Linux系统上的sdist安装问题：vnpy_mini / vnpy_sopt / vnpy_rohon / vnpy_tap / vnpy_tts
6. vnpy_xt修复XtGateway断线重连时的传参错误
7. vnpy_optionmaster修复black-76模型中theta计算公式的问题
8. vnpy_postgresql修复写入主键冲突时数据不会更新的问题


# 4.1.0版本

# 新增

1. vnpy_mcdata新增对于Tick数据查询的支持
2. OrderType枚举值增加ETF类型，支持ETF申购和赎回业务
3. 增加遗传算法优化函数run_ga_optimization的入参，允许用户控制优化过程中所使用的全部超参
4. CTA策略回测引擎，增加对于遗传算法优化函数新入参的支持

## 调整

1. 升级扩展模块适配4.0版本：
    * 交易接口：
        * 期货类：vnpy_uft/vnpy_mini/vnpy_femas/vnpy_ctptest
        * 股票类：vnpy_xtp/vnpy_tora
        * 期权类：vnpy_hts/vnpy_sopt/vnpy_sopttest
        * 资管类：vnpy_rohon/vnpy_lstar/vnpy_jees
        * 其他类：vnpy_ksgold/vnpy_tts/vnpy_tap/vnpy_da/vnpy_ib
    * 策略应用：
        * 策略类：vnpy_portfoliostrategy/vnpy_ctabacktester/vnpy_spreadtrading/vnpy_scripttrader
        * 交易类：vnpy_algotrading/vnpy_optionmaster/vnpy_portfoliomanager/vnpy_paperaccount
        * 数据类：vnpy_datarecorder/vnpy_excelrtd/vnpy_datamanager
        * 辅助类：vnpy_chartwizard/vnpy_webtrader/vnpy_rpcservice/vnpy_riskmanager
    * 数据库：vnpy_mysql/vnpy_postgresql/vnpy_mongodb/vnpy_taos
    * 数据服务：vnpy_gm/vnpy_xt/vnpy_tqsdk/vnpy_ifind/vnpy_tushare/vnpy_wind
2. 使用close函数替代unbind，来实现vnpy.rpc模块中zmq.Socket的安全关闭
3. 修改PySide6依赖版本为6.8.2.1，解决部分底层warning输出问题
4. 修改ta-lib依赖版本为0.6.4，解决Linux和Mac系统的安装问题
5. 调整Qt层捕捉到全局异常时的日志输出级别为Critical
6. vnpy_datarecorder移除不必要的行情录制异常抛出，改为记录日志
7. vnpy_rqdata下载股票数据时，除权方式有pre改为pre_volume
8. 数据库模块录制行情数据时，默认跳过extra字段
9. vnpy_ib支持10.30.1版本的ibapi，增加对于新版本撤单函数的传参支持

## 修复

1. 修复新版本ta-lib中，MA_Type类不再是枚举值导致的部分指标计算问题
2. 修复补全MainEngine缺失的get_tick函数
3. 修复邮件发送引擎在使用QQ邮箱时出现的发送后报错问题
4. 修复日志模块由于缺失默认gateway_name参数，在Qt层捕捉到全局异常时输出错误的问题
5. vnpy_rohon新增Linux安装脚本，解决动态库找不到的问题
6. vnpy_rqdata修复品种代码为小写合约的次主力88A2历史数据查询问题

# 4.0.0版本

## 新增

1. 新增面向机器学习多因子策略的vnpy.alpha模块
2. MultiCharts数据服务模块vnpy_mcdata

## 调整

1. 核心支持版本升级到Python 3.13
2. 使用pyproject.toml统一项目配置
3. 日志功能使用loguru替代logging
4. 使用mypy优化静态类型声明
5. 使用ruff优化代码细节质量
6. 使用uv作为开发环境管理工具
7. 升级扩展模块适配4.0版本：vnpy_ctp/vnpy_ctastrategy/vnpy_sqlite/vnpy_rqdata

## 修复

1. 修复PySide6中单元格排序可能出现的乱序问题

# 3.9.4版本

## 新增

1. vnpy_tora增加登录时终端动态密钥支持
2. vnpy_taos升级支持TDengine的3.0版本

## 调整

1. vnpy_xt行情接口增加实时行情中的涨跌停价字段
2. vnpy_taos移除不必要的时区转换提高性能
3. vnpy_dolphindb优化写入大量数据时候的内存占用
4. vnpy_portfoliostrategy简化回测引擎的calculate_pnl每日盈亏计算函数
5. vnpy_tap/vnpy_tts升级pybind11封装工具库的版本，支持Python 3.12编译
6. EmailEngine发送邮件失败后，捕捉异常并输出日志

## 修复

1. vnpy_optionmaster移除不必要的价格缓存代码
2. vnpy_dolphindb修复保存overview的时区不正确问题


# 3.9.3版本

## 新增

1. 利星资管交易接口vnpy_lstar
2. 咏春大师数据服务vnpy_voltrader
3. vnpy_rpcservice增加数据服务代理工具RpcDatafeed

## 调整

1. 适配6.3.0版本以上的PySide6模块：vnpy/vnpy_ctastrategy/vnpy_ctabacktester/vnpy_portfoliostrategy/vnpy_spreadtrading/vnpy_datamanager/vnpy_algotrading/vnpy_portfoliomananger/vnpy_optionmaster
2. vnpy_uft升级3.7.4.1004版本API
3. vnpy_ib的execDetails成交回报使用本地缓存的委托记录填充交易所，解决SMART交易所字段可能发生变化的问题
4. vnpy_ib的openOrder委托回报优先使用本地缓存的委托记录，解决交易所字段可能发生变化的问题
5. vnpy_ib的查询历史数据时，使用UTC时间戳传参
6. vnpy_ib的查询历史数据时，异步返回最长等待时间延长为600秒
7. vnpy_ib的增加期权链合约数据更新结束回报
8. vnpy_ib的合约乘数支持浮点数
9. 合约信息ContractData数据类，增加单笔最大委托数量max_volume

## 修复

1. 修复vnpy_spreadtrading回测引擎clear_data时，没有清空价差仓位的问题
2. 修复vnpy_ib查询历史数据失败时的日志输出错误


# 3.9.2版本

## 新增

1. vnpy_xt增加实时行情接口XtGateway
2. vnpy_xt增加基于文件锁实现的xtdc单例运行
3. vnpy_ib增加行情退订功能
4. vnpy_ib的合约乘数支持浮点数
5. vnpy_ib增加期权链合约数据更新结束回报
6. vnpy_ctabacktester、vnpy_ctastrategy、vnpy_portfoliostrategy增加i18n国际化支持

## 调整

1. vnpy_algotrading增加委托/成交推送时，对于算法状态的过滤
2. vnpy_tushare模块的to_ts_asset函数增加ETF基金支持
3. vnpy_xt更新适配xtquant的240613.1.1版本
4. vnpy_xt开启使用期货真实夜盘时间，增加期货历史数据集合竞价K线合成支持
5. vnpy_tts更新API版本到6.7.2
6. vnpy_rohon更新API版本：行情1.4.1.3，交易30.4.1.24
7. vnpy_tap完善API日志输出功能
8. vnpy_rest发送REST请求时，增加对于json参数的支持
9. vnpy_excelrtd优化PyXLL启动时加载模块的方式
10. vnpy_spreadtrading使用线程池实现策略初始化的异步执行
11. vnpy_ib移除期权合约的自动查询功能
12. vnpy_ib缓存查询返回的IB合约数据，简化行情切片查询函数
13. vnpy_ib查询历史数据时，使用UTC时间戳传参，并将最长等待时间延长为600秒
14. vnpy_ctastrategy的绩效统计值增加基于指数移动平均计算的EWM Sharpe比率
15. vnpy_ctastrategy回测引擎的show_chart函数直接返回图表对象

## 修复

1. 修复vnpy_rhon行情登录失败时的判断逻辑问题
2. 修复vnpy_datarecorder记录价差数据时缺失的localtime字段
3. 修复vnpy_spreadtraidng从datafeed加载数据时，时间戳传参缺失时区信息的问题
4. 修复vnpy_paperaccount委托数量为0撮合之后导致的ZeroDivisionError问题
5. 修复vnpy_portoliostrategy停止策略时，没有自动撤销策略委托的功能

# 3.9.1版本

## 新增

1. 增加i18n国际化支持，以及对应的英文翻译
2. 增加CFD和SWAP品种类型枚举值
3. vnpy_ib增加COMEX、Eurex交易所支持
4. vnpy_ib增加CFD品种支持

## 调整

1. vnpy_rqdata完善对于周五夜盘数据查询的支持
2. vnpy_ib订阅行情和委托下单时，检查代码字符串是否包含空格
3. vnpy_ib解析合约对象时，增加对于ConId是否包含非数字字符的检查
4. vnpy_ib查询历史K线数据，支持更长时间段跨度（不再限制半年）
5. vnpy_da更新API版本到1.18.2.0
6. vnpy_da移除历史数据查询功能
7. vnpy_tora调整期权接口的委托号生成规则，支持上限10万数量委托
8. vnpy_xtp调整账户冻结资金的计算逻辑
9. vnpy_optionmaster增加对IB的股票期权品种支持
10. vnpy_optionmaster定价模型改为计算理论希腊值
11. vnpy_optionmaster调整对象希腊值为理论模式
12. vnpy_optionmaster调整中值隐波动的计算方法
13. vnpy_spreadtrading使用线程池实现策略初始化的异步执行
14. vnpy_postgresql支持自动重用已经打开的数据库连接
15. vnpy_ctptest更新API版本至6.7.2
16. 接口封装升级更新pybind11到2.11.1版本：vnpy_ctptest、vnpy_sopttest
17. vnpy_ctp更新API版本到6.7.2
18. 调整extract_vt_symbol函数，兼容代码中带有"."的情况，如HHI.HK-HKD-FUT.HKFE
19. 更新vnpy框架的核心依赖模块到2024年较新的版本

## 修复

1. 修复vnpy_portfoliostrategy调用stop_strategy没有撤销活动委托的问题
2. 修复vnpy_xtp的API封装中queryTickersPriceInfo底层调用错误
3. 修复RpcClient中_last_received_ping变量的类型问题


# 3.9.0版本

## 新增

1. 迅投研数据服务vnpy_xt，支持股票、期货、期权、债券、基金历史数据获取
2. vnpy_ib增加对CBOE和CBOT交易所的支持、对指数期权的支持
3. vnpy_rqdata增加对于88A2连续次主力合约的支持
4. vnpy_wind增加广期所和上期能源交易所的数据支持

## 调整

1. vnpy_sopt升级3.7.0版本API
2. vnpy_portfoliostrategy回测引擎支持交易日参数annual_days
3. K线合成器（BarGenerator）移除对于Tick时间戳的检查过滤逻辑，交由用户层负责控制过滤
4. vnpy_ib收到期权合约数据后，自动查询其切片行情数据
5. vnpy_paperaccount实现对于IB接口合约的特殊路由处理
6. 接口封装升级更新pybind11到2.11.1版本：vnpy_ctp、vnpy_sopt、vnpy_tora
7. vnpy_ctp过滤不支持的委托状态推送
8. vnpy_mysql兼容无数据库写入权限情况下的数据表初始化
9. vnpy_chartwizard支持关闭单个图表标签页
10. vnpy_portfoliostrategy移除策略后同时清除对应的策略状态缓存数据
11. vnpy_portfoliostrategy调整每日盈亏清算对象开盘持仓数据的初始化方式
12. 策略模块遗传优化函数增加ngen_size和max_workers参数


## 修复

1. 修复vnpy_tora接口中的委托部分撤单状态映射缺失
2. 修复vnpy_wind查询日线历史数据时数值存在NaN的问题
3. 修复vnpy_mongodb的Tick汇总数据的条数统计错误
4. 修复vnpy_chartwizard对于升级后的vnpy_spreadtrading价差行情显示问题
5. 修复vnpy_ctastrategy回测成交记录为空时的报错
6. 修复vnpy_ctastrategy策略初始化时，历史数据重复推送调用on_bar的问题


# 3.8.0版本

## 新增

1. K线合成器（BarGenerator）增加对日K线的合成支持
2. 基于华鑫奇点柜台的C++ API重构vnpy_tora，实现VeighNa Station加载支持
3. 新增vnpy_ib对于期权合约查询、波动率和希腊值等扩展行情数据的支持

## 调整

1. vnpy_rest/vnpy_websocket限制在Windows上改为必须使用Selector事件循环
2. vnpy_rest/vnpy_websocket客户端关闭时确保所有会话结束，并等待有异步任务完成后安全退出
3. vnpy_ctp升级6.6.9版本API
4. vnpy_ctp支持大商所的1毫秒级别行情时间戳
5. vnpy_tqsdk过滤不支持的K线频率查询并输出日志
6. vnpy_datamanager增加数据频率下按交易所显示支持，优化数据加载显示速度
7. vnpy_ctabacktester如果加载的历史数据为空，则不执行后续回测
8. vnpy_spreadtrading采用轻量级数据结构，优化图形界面更新机制
9. vnpy_spreadtrading价差子引擎之间的事件推送，不再经过事件引擎，降低延迟水平
10. vnpy_rpcservice增加对下单返回委托号的gateway_name替换处理
11. vnpy_portfoliostrategy策略模板增加引擎类型查询函数get_engine_type
12. vnpy_sec更新行情API至1.6.45.0版本，更新交易API版本至1.6.88.18版本
13. vnpy_ib更新10.19.1版本的API，恢复对于数字格式代码（ConId）的支持
14. 没有配置数据服务或者加载模块失败的情况下，使用BaseDatafeed作为数据服务
15. 遗传优化算法运行时，子进程指定使用spawn方式启动，避免数据库连接对象异常
16. 合约管理控件，增加对于期权合约的特有数据字段显示

## 修复

1. 修复vnpy_datarecorder对于新版本vnpy_spreadtrading价差数据的录制支持
2. 修复vnpy_algotrading条件委托算法StopAlgo全部成交后状态更新可能缺失的问题
3. 修复vnpy_ctastrategy策略初始化时，历史数据重复推送调用on_bar的问题
4. 修复vnpy_wind查询日线历史数据时，数值存在NaN的问题


# 3.7.0版本

## 新增

1. 新增沪股通和深股通交易所枚举值
2. 增加vnpy_tap对于Linux系统的支持
3. 增加vnpy_rqdata对于新型主力合约数据支持（切换前一日收盘价比例复权）

## 调整

1. vnpy_ctastrategy/vnpy_ctabacktester加载策略类时，过滤TargetPosTemplate模板
2. vnpy_ctp连接登录过程中，只有在授权码错误的情况下，才禁止再次发起认证
3. vnpy_uft增加对广期所GFEX的支持
4. vnpy_tqsdk增加对于output日志输出功能的支持
5. vnpy_dolphindb允许指定用户自行配置具体的数据库实例
6. vnpy_rqdata优化对于郑商所期货和期权合约的查询代码转换规则
7. vnpy_rqdata增加对广期所GFEX的支持
8. vnpy_portfoliostrategy增加回测爆仓检查
9. vnpy_portfoliostrategy策略模板增加合约乘数查询函数get_size
10. vnpy_portfoliostrategy回测加载日线和小时线数据时，不使用分段加载

## 修复

1. 修复vnpy_rpcservice中，RPC接口对于推送数据的vt前缀相关字段错误问题
2. 修复vnpy_mini中，对于INE交易所今昨仓位的特殊处理
3. 修复vnpy_datamanager中，批量数据更新时缺失output函数的问题
4. 修复vnpy_spreadtrading中，回测加载数据时优先从数据服务获取历史数据的问题，改为优先从本地数据库加载


# 3.6.0版本

## 新增

1. 新增vnpy_ctp的Mac系统支持（M1/M2）

## 调整

1. BaseDatafeed的相关功能函数增加output入参用于输出日志
2. 修改相关数据服务模块适配output参数：vnpy_rqdata/vnpy_ifind/vnpy_wind/vnpy_tushare
3. 修改相关策略应用模块适配output参数：vnpy_ctastrategy/vnpy_ctabacktester/vnpy_portfoliostrategy/vnpy_spreadtrading/vnpy_datamanager
3. OffsetConverter增加对于SHFE/INE合约的锁仓模式支持
4. 在OmsEngine中添加全局的OffsetConverter功能，不再需要各AppEngine自行维护
5. 添加CTA策略模块在执行参数优化时的最大进程数量限制参数：vnpy_ctastrategy/vnpy_ctabacktester
6. 增加穷举优化算法运行过程中基于tqdm的进度条输出
7. 增加遗传优化算法运行过程中的迭代次数进度输出
8. 增加vnpy_optionmaster模块的期权产品对应标的合约的匹配函数，不再限制产品范围
9.  升级vnpy_tts的dll链接库，解决openctp升级导致的资金不显示的问题
10. 修改vnpy_ctastrategy使用vnpy.trader.database中统一定义的时区来加载数据
11. 增加vnpy_ctastrategy策略模板的合约乘数查询函数get_size
12. 增加vnpy_spreadtrading回测中统计绩效时对于爆仓情况的检查
13. 增加vnpy_scripttrader基于vt_symbol和direction查询持仓数据的函数
14. 修改vt_positionid的字符串内容，增加gateway_name前缀标识

## 修复

1. 修复异常捕捉钩子threading_excepthook的参数错误问题
2. 修复vnpy_ib获取历史数据时的异常失败问题
3. 修复vnpy_rest/vnpy_websocket中aiohttp的代理参数proxy传空时必须为None的问题
4. 修复vnpy_optionmaster模块的Greeks监控表行数设置不足的问题
5. 修复vnpy_rqdata查询股票期权数据报错的问题
6. 修复vnpy_rqdata中RqdataGateway获取期货指数和连续合约信息时错误的问题
7. 修复vnpy_portfoliostrategy中，从缓存文件恢复数据，导致defaultdict变成dict的问题


# 3.5.0版本

## 新增

1. 新增基于米筐RQData的跨市场行情数据接口RqdataGateway
2. 新增东方财富证券EMT柜台交易接口vnpy_emt

## 调整

1. 调整vnpy_algotrading模块设计（模板、引擎），只支持单合约算法执行交易
2. 优化vnpy_algotrading的算法状态控制，增加状态枚举值，算法支持暂停和恢复运行
3. 升级vnpy_hft接口支持HFT国君统一交易网关的2.0版本API
4. 优化vnpy_portfoliostrategy的策略模板，支持持仓目标调仓交易模式

## 修复

1. 修复后台线程异常捕捉钩子函数，对于Python 3.7的语法兼容性问题
2. 修复vnpy_mysql加载历史数据时存在时段重复的问题
3. 修复vnpy_ib由于TWS客户端升级导致的委托失败问题
4. 修复vnpy_rest/vnpy_websocket对Python 3.10后asyncio的支持
5. 修复vnpy_sopt由于流控导致的委托失败时，返回【提交中】状态委托的问题


# 3.4.0版本

## 新增

1. 新增杰宜斯资管系统交易接口vnpy_jees

## 调整

1. 开启vnpy.rpc的pyzmq连接keepalive机制，避免在复杂网络环境下闲置连接的断开
2. 移除vnpy_rpcservice中服务端的EVENT_TIMER定时事件推送
3. 调整vnpy_postgresql采用批量方式写入数据，提高效率
4. 添加VeighNa Trader中的子线程异常捕捉（需要Python>=3.8）
5. 调整vnpy_ib接口查询历史K线数据时，对外汇和贵金属均采用中间价（而非成交价）
6. 增加vnpy_ctastrategy对于回测过程中资金爆仓（小于等于0）情况的检查
7. 优化vnpy_webtrader模块的加密鉴权，支持web进程关闭重启

## 修复

1. 修复vnpy.rpc模块对于23.0以上版本pyzmq的NOBLOCK兼容性问题
2. 修复vnpy_taos由于TDengine版本升级，出现d的一系列兼容问题
3. 修复vnpy_datamanager刷新数据汇总信息显示时，老数据点移除失败的问题



# 3.3.0版本

## 新增
1. 新增数据库组件vnpy.trader.database中的TickOverview对象
2. 新增掘金仿真环境交易接口vnpy_gm
3. BaseData基础数据类型增加extra字段（字典类型），用于传送任意相关数据

## 调整
1. 使用Python内置的zoneinfo库替换三方的pytz库
2. 调整相关交易接口、数据服务接口、数据库适配器、应用模块，使用新的ZoneInfo对象来标识时区信息
3. 数据库适配器接口vnpy.trader.database写入数据时，新增流式写入参数stream，提高行情录制性能


# 3.2.0版本

## 新增
1. 添加广州期货交易所枚举值字段GFEX
2. 新增CTP期权（ETF）穿透式测试接口vnpy_sopttest
3. 新增Currency.CAD（加元）枚举值
4. 新增Exchange.TSE（多伦多交易所）和Exchange.AMEX（美洲交易所）枚举值
5. 新增vnpy_taos，涛思数据TDengine时序数据库适配器
5. 新增vnpy_timescaledb，TimescaleDB时序数据库适配器

## 调整
1. 更新vnpy_ctp/vnpy_ctptest支持广州期货交易所
2. 更新vnpy_tora的现货API接口到最新版本：API_Python3.7_交易_v4.0.3_20220222
3. 更新vnpy_tora的期权API接口到最新版本：API_Python3.7_v1.3.2_20211201
4. 更新vnpy_esunny/vnpy_tap添加关闭接口时对于API退出函数的调用
5. 移除vnpy_ctastrategy/vnpy_ctabacktester/vnpy_optionmaster的反向合约支持
6. 增加vnpy_ib对于沪股通、深股通、多伦多交易所、美洲交易所的支持
7. 增加vnpy_ib对于指数行情数据的支持
8. 添加vnpy_ctastrategy策略交易管理界面的策略实例查找功能

## 修复

1. 修复vnpy_mongodb中K线数据量统计的问题（使用新的count_documents函数）
2. 修复由于PySide6对象销毁先于__del__调用，导致的BaseMonitor衍生组件无法自动保存界面状态的问题



# 3.1.0版本

## 新增
1. 新增恒生云UF2.0证券仿真环境交易接口vnpy_uf
2. 新增火象投教仿真环境交易接口vnpy_hx

## 调整
1. 升级tzlocal库的版本到4.2，消除get_localzone()函数的warning
2. 完善代码中函数和变量类型提示
3. 使用QtCore.Signal代替老的QtCore.pyqtSignal
4. 优化vnpy_rohon接口的委托成交相关细节功能
5. 更新vnpy_xtp到2.2.32.2.0版本XTP API，支持上交所新债系统
6. 优化vnpy_mongodb的数据写入速度，基于pymongo 4.0版本的批量写入功能
7. 增加vnpy_ctp对于委托函数返回值为非0（请求发送失败）状态的处理
8. 对vnpy_ctastrategy和vnpy_ctabacktester的策略模板下拉框中内容，改为基于首字母排序

## 修复
1. 修复vnpy_optionmaster模块希腊值监控组件的数据刷新问题
2. 修复vnpy_mongodb由于时间戳的时区信息确实，导致的数据加载范围问题
3. 修复vnpy_tts的sdist源代码打包缺失lib文件的问题
4. 修复vnpy_rqdata由于查询返回数据为NaN导致的解析问题


# 3.0.0版本

## 调整
1. 移除api、gateway、app子模块的目录
2. 移除requirements.txt对于插件的默认依赖
3. 简化重构rpc子模块，定位于可靠环境下跨进程通讯（本机、局域网）
4. 移除rpc子模块对于鉴权的支持
5. 调整rpc子模块中的心跳机制的实现方式
6. 移除基于QScintilla开发的代码编辑器，改用VSCode打开代码
7. 优化MainWindow主窗口中，对于QAction按钮图标的加载逻辑
8. MainEngine添加交易接口时，支持自定义接口名称

## 修复
1. 使用非原生窗口菜单栏，修复Linux/Mac下【配置】按钮不显示的问题


# 2.9.0版本

## 新增
1. 新增顶点HTS柜台交易接口vnpy_hts

## 调整
1. 移除恒生期权hsoption接口
2. vnpy_webtrader增加对于自定义监听地址和端口的支持
3. vnpy_mongodb锁定pymongo的依赖版本为3.12.3
4. vnpy_udata安装脚本中添加hs_udata库的依赖
5. vnpy_uft升级使用3.7.2.4版本的恒生API接口

## 剥离
2. 将国泰君安证券统一接入网关交易接口剥离到vnpy_hft项目中
3. 将顶点飞创交易接口剥离到vnpy_sec项目中
4. 将RPC服务和接口剥离到vnpy_rpcservice项目中

## 修复
1. 修复vnpy_tora撤单时，由于撤单编号和委托编号冲突导致的撤单失败问题
2. 修复vnpy_tora股票委托状态中【未成交】状态的错误映射问题
3. 修复vnpy_ctabacktester中，回测开始日期编辑框的数据缓存问题
4. 修复vnpy_udata中，分段下载数据时，可能进入死循环的问题
5. 修复vnpy_udata中，修复下载的数据量为空时，出现的异常报错问题
6. 修复vnpy_dolphindb中，合约名带有符号时数据无法读取问题


# 2.8.0版本

## 新增
1. 新增东证OST柜台交易接口vnpy_ost
2. 增加投资组合策略模块的策略参数优化功能

## 修复
1. 修复部分C++接口模块剥离后，遗留的安装脚本编译代码导致的报错问题
2. 修复vnpy_xtp订阅深交所行情后，可能出现的闪退问题
3. 修复vnpy_tushare部分数据字段为None时，导致的数据错误
4. 修复vnpy_mini，在夜盘换日时上期所行情时间戳的日期字段误差问题
5. 修复vnpy_uft的ETF期权合约信息解析缺失的问题
6. 修复vnpy_wind下载数据存在缺失时的N/A解析问题
7. 修复vnpy_webtrader的html静态文件缺失的问题
8. 修复vnpy_dolphindb存储Tick数据时的数据类型问题
9. 修复vnpy_dolphindb读取数据为空时的BUG
10. 修复vnpy_esunny查询黄金TD合约的合约乘数为0的问题
11. 修复vnpy_ctastrategy策略初始化读取布尔值false失败的问题
12. 修复vnpy_rohon的期权合约字段赋值错误的问题
13. 修复vnpy_leveldb的Linux安装依赖库问题

## 调整
1. 移除老版本基于requests库的RestClient客户端
2. 移除老版本基于websocket-client库的WebsocketClient客户端
3. vnpy_tts增加对上交所和深交所股票模拟交易的支持
4. 移除vnpy_ctp的期权询价指令支持
5. 增加vnpy_ctp的授权码验证失败后，避免重复操作的功能
6. 优化vnpy_uft的断线重连行情订阅逻辑
7. 增加vnpy_arctic对于用户名和密码的鉴权功能
8. 增加vnpy_mini对于股指期权的支持

## 剥离
1. 将华鑫奇点交易接口剥离到vnpy_tora项目中，并升级到4.0版本
2. 将飞马交易接口剥离到vnpy_femas项目中
3. 将金仕达黄金接口剥离到vnpy_ksgold项目中
4. 将投资组合策略模块剥离到vnpy_portfoliostrategy项目中
5. 将Excel RTD模块剥离到vnpy_excelrtd项目中
6. 将本地仿真模拟交易模块剥离到vnpy_paperaccount项目中

# 2.7.0版本

## 新增
1. 新增天软数据服务项目vnpy_tinysoft
2. 新增同花顺iFinD数据服务项目vnpy_ifind
3. 新增dYdx交易接口vnpy_dydx
4. 新增万得Wind数据服务项目vnpy_wind
5. 新增PortfolioStrategy专用的PortfolioBarGenerator

## 调整
1. 移除KasiaGateway
4. 移除MarketRadarApp
5. 算法交易模块中移除套利和网格两个非执行类算法
6. vnpy_tushare数据服务，增加持仓量和成交额字段
8. vnpy_datamanager数据管理器，查询的K线信息按合约代码排序显示
13. vnpy_dolphindb优化数据的加载解析速度
14. vnpy_influxdb采用pandas解析CSV数据，提高整体速度

## 修复
1. 修复vnpy_ctp的CtpGateway，在夜盘换日时上期所行情时间戳的日期字段误差问题
2. 修复vnpy_arctic的数据重复写入时出现的错误覆盖问题

## 剥离
1. 将InteractiveBrokers交易接口剥离到vnpy_ib项目中
2. 将飞鼠交易接口剥离到vnpy_sgit项目中
3. 将易盛外盘交易接口剥离到vnpy_tap项目中
4. 将直达期货交易接口剥离到vnpy_da项目中
5. 将算法交易模块剥离到vnpy_algotrading项目中
6. 将脚本交易模块剥离到vnpy_scripttrader项目中
7. 将交易组合管理模块剥离到vnpy_portfoliomanager项目中


# 2.6.0版本

## 新增
1. 增加双边报价业务的发送和撤销函数功能
2. 增加双边报价监控UI组件
3. 增加用于对接数据库的抽象接口vnpy.trader.database
4. 新增基于Arctic的MongoDB数据库接口项目vnpy_arctic
5. 新增LevelDB数据库接口项目vnpy_leveldb
6. 新增DolphinDB数据库接口项目vnpy_dolphindb
7. 增加用于对接数据服务的抽象接口vnpy.trader.datafeed
8. 新增TuShare数据服务项目vnpy_tushare
8. 新增恒生UData数据服务项目vnpy_udata
8. 新增天勤TQSDK数据服务项目vnpy_tqsdk
8. 新增CoinAPI数据服务项目vnpy_coinapi

## 调整
1. 移除批量委托和批量撤单相关的函数功能
2. 移除老虎证券交易接口TigerGateway
3. 移除鑫管家交易接口XgjGateway
4. 移除AlgoTrading算法交易模块对于金纳算法服务的支持
5. RestClient增加对操作系统代理配置的支持
6. RestClient和WebsocketClient的默认异常处理逻辑由抛出异常修改为打印输出
7. 价差交易模块移除对反向合约、线性价差、开平字段的支持
8. 价差交易模块优化对灵活价差的支持，优化价差行情推送过滤判断
9. 价差交易算法停止时，等待全部委托结束、各条腿平衡后，再结束算法

## 修复
1. 修复在Linux/Mac系统上，运行多进程优化时的进程启动错误
2. 修复WebsocketClient由于心跳机制不完善，导致的频繁断线问题

## 剥离
1. 将米筐数据接口剥离到vnpy_rqdata项目中，并升级到2.9.38版本
2. 将行情录制模块剥离到vnpy_datarecorder项目中
3. 将K线图表模块剥离到vnpy_chartwizard项目中
4. 将SQLite数据库接口剥离到vnpy_sqlite项目中
5. 将MySQL数据库接口剥离到vnpy_mysql项目中
6. 将PostgreSQL数据库接口剥离到vnpy_postgresql项目中
7. 将MongoDB数据库接口剥离到vnpy_mongodb项目中
8. 将InfluxDB数据库接口剥离到vnpy_influxdb项目中
13. 将期权波动率交易模块剥离到vnpy_optionmaster项目中


# 2.5.0版本
## 新增
1. 新增TTS交易系统（兼容CTP的仿真交易环境）的接口vnpy_tts（6.5.1）
2. 新增易盛启明星/北斗星兼容交易API的接口vnpy_esunny（1.0.2.2）
3. 新增BarData和TickData的成交额turnover字段

## 调整
1. 将SpreadTrading模块策略初始化时的K线价差数据加载，改为优先通过RQData查询数据
2. 在MainWindow的AboutDialog中，基于importlib_metadata模块来获取版本信息
3. 隐藏所有对话框右上角的【？】按钮
4. 将易盛外盘TapGateway的合约信息，从行情接口获取改为交易接口获取（避免外盘合约size为0的问题）
5. 改进VeighNa Trader的异常捕捉对话框弹出方式，避免多次重复报错情况下的程序卡死崩溃

## 修复
1. 修复Linux下安装时，对于已经剥离的XTP API的自动编译操作
2. 修复PortfolioManager的UI组件，对于成交事件监听类型错误的BUG
3. 修复vnpy_rest下的Response对象缺乏text字段导致的BUG
4. 修复RestClient，代理端口信息传空时，导致底层连接出错的BUG
6. 修复ArrayManager的Aroon指标计算输出结果顺序错误的BUG
7. 修复数据库管理器读写TickData时，由于缺少对localtime字段处理导致的BUG

## 剥离
1. 将融航接口剥离到vnpy_rohon项目中，并升级到6.5.1版本
2. 将CTP MINI接口剥离到vnpy_mini项目中，并升级到1.5.6版本
3. 将CTP期权接口剥离到vnpy_sopt项目中
4. 将恒生UFT柜台极速API接口剥离到vnpy_uft项目中


# 2.4.0版本

## 新增
1. 新增TickData的本地时间戳字段local_time（不带时区信息）
2. 新增基于asyncio和aiohttp实现的协程异步REST API客户端vnpy_rest项目
3. 新增基于asyncio和aiohttp实现的协程异步Websocket API客户端vnpy_websocket项目
4. 新增基于多进程模式的遗传算法优化功能
5. 新增XTP的API封装中，行情登录函数对于本地网卡地址的参数支持

## 调整
2. 剥离CTA策略模块下的穷举和遗传优化算法到vnpy.trader.optimize模块下
3. 遗传算法优化完成后，输出所有回测过的参数对应结果（而不只是最优结果）
4. CTA策略引擎加载策略文件时，增加模块重载的操作，使得任何策略文件修改可以立即生效
5. CTA策略引擎扫描特定目录下的策略文件时，使用glob函数（替换原有的os.walk），避免对子目录中文件的错误加载
6. 将CTA策略模块剥离到vnpy_ctastrategy项目中
7. 将CTA回测模块剥离到vnpy_ctabacktester项目中
8. 将XTP接口剥离到vnpy_xtp项目中，并升级到2.2.27.4版本
9. 将事前风控模块剥离到vnpy_riskmanager项目中
10. 将数据管理模块剥离到vnpy_datamanager项目中

## 修复
2. 修复MySQL和PostgreSQL数据库管理器删除K线数据时出错的问题
3. 修复基于aiohttp的RestClient和WebsocketClient，事件循环停止后重新启动失败的问题
7. 修复CtaBacktester基于Tick级别数据进行参数优化时，启动优化失败的问题
8. 修复ToraStockGateway和ToraOptionGateway，调用下单函数时没有返回委托号的问题
9. 修复InfluxDB数据管理器，导入数据时时间字段解析错误的问题

# 2.3.0版本

## 修复
1. 修复IbGateway断线重连后，没有自动订阅之前已订阅的合约行情问题
2. 修复CTA模块的净仓交易模式中，部分平仓部分开仓时，开仓部分下单错误的问题
6. 修复CtpGateway对于FAK和FOK委托指令的处理错误问题
10. 修复IbGateway，查询历史数据由于传参错误导致的查询失败问题
11. 修复IbGateway，当要查询的合约历史数据不存在时卡死的问题
12. 修复IbGateway，查询返回的合约乘数（字符串）未作转换导致的上层应用问题
14. 修复BarGenerator，在合成小时K线时部分情况下遗漏分钟K线收盘价更新的问题
15. 修复UftGateway，在连接ETF期权服务器时无法订阅行情的问题
16. 修复UftGateway，在连接ETF期权服务器时，对于包含毫秒的委托时间戳处理错误的问题

## 调整
1. 修改CTA模块的净仓交易模式，支持上期所和能交所的今昨仓拆分下单
2. 调整组合策略模块的回测引擎K线回放逻辑，当某个时间点K线数据缺失时，推送给策略的K线字典中不对其进行向前补齐
3. 将CTP接口和API封装，剥离到vnpy_ctp项目中
4. 将CTP穿透式测试接口和API封装，剥离到vnpy_ctptest项目中

## 新增
1. 新增DataManager在导入CSV文件时，对于时间戳时区的选择功能
2. 新增CtaStrategy模块的策略移仓助手功能，实现一键式期货换月移仓支持


# 2.2.0版本

## 修复
1. 修复DataManager查询数据库中K线数据范围时，开始和结束日期相反的问题
6. 修复PostgreSQL数据库对接层中，save_tick_data函数由于访问interval导致保存出错的问题
7. 修复DataRecorder模块中add_bar_recording下保存录制用合约配置错误的问题
8. 修复PostgreSQL数据库对接层中，由于事务执行失败导致的后续报错问题，创建数据库对象时设置自动回滚模式（autorollback=True）
9. 修复DataManager自动更新数据时，查询数据范围由于调用老版本函数导致的错误
10. 修复RQData下载获取的历史数据浮点数精度问题
11. 修复BarGenerator在合成N小时K线时，收盘价、成交量、持仓量字段缺失的问题
12. 修复K线图表底层组件ChartWidget当绘制数据较少时，坐标轴时间点显示重复的问题
13. 修复SpreadTrading模块生成的价差盘口数据的时区信息缺失问题
14. 修复IbGateway的现货贵金属行情数据缺失最新价和时间戳的问题
15. 修复BarGenerator在合成小时级别K线时，成交量字段部分缺失的问题
16. 修复vnpy.rpc模块启用非对称加密后无法正常退出的问题

## 调整
1. 修改vnpy.chart下ChartItem为按需绘制，大幅缩短图表第一次显示出来的耗时
2. 修改IbGateway的历史数据查询功能，包括所有可用时间（即欧美晚上的电子交易时段）
3. 修改DataRecorder的数据入库为定时批量写入，提高录制大量合约数据时的写入性能

## 新增
1. 新增IbGateway连接断开后的自动重连功能（每10秒检查）
2. 新增双边报价业务相关的底层数据结构和功能函数
3. 新增开平转换器OffsetConverter的净仓交易模式
4. 新增CtaStrategy模块策略模板的委托时的净仓交易可选参数
5. 新增CtaStrategy模块回测引擎中的全年交易日可选参数
6. 新增ChartWizard模块对于价差行情图表的显示支持
7. 新增MarketRadar模块的雷达信号条件提醒功能

# 2.1.9.1版本

## 修复
1. 修复RestClient中，因为pyopenssl.extract_from_urllib3引起的兼容性问题

## 调整
1. 调整OptionMaster模块中，期权链数据结构搜索平值行权价的算法，不再依赖标的物合约

## 新增
1. 新增OptionMaster模块使用合成期货作为定价标的合约的功能


# 2.1.9版本

## 修复
1. 修复BarGenerator的小时线合成时，出现同一个小时的K线重复推送两次的问题
2. 修复遗传算法优化时，因为lru_cache缓存导致的新一轮优化结果不变的问题
3. 修复RestClient发起请求时，由于requests库底层使用OpenSSL导致的WinError 10054 WSAECONNRESET的问题
5. 修复程序中频繁捕捉到异常时，异常捕捉对话框反复执行导致卡死的问题
7. 修复活动委托监控组件ActiveOrderMonitor，保存CSV时会将所有委托数据一起保存的问题
8. 修复XtpGateway重复发起登录操作时，出现的系统崩溃问题
9. 修复XtpGateway的股票市价委托类型映射错误问题

## 调整
1. 对XTP接口的行情价格数据基于合约最小价格跳动进行取整，资金保留2位小数
2. BaseMonitor保存CSV文件时，表头改为图形界面显示的中文（之前是数据的字段名英文）
3. 初始化TWAP算法时，对每轮委托数量取整到合约最小交易数量
4. 将原vnpy.trader.database中的数据库客户端拆分到独立的vnpy.database模块下
5. 对SQLite/MySQL/PostgreSQL/MongoDB/InfluxDB客户端进行代码重构优化，增加K线数据整体情况BarOverview查询功能

## 新增
1. 新增BaseMonitor数据监控UI组件（以及其子类），自动保存列宽的功能
2. 增加华鑫奇点ToraGateway对于FENS服务器连接和资金账户登录的支持，之前只支持前置机连接和用户代码登录 
4. 增加InfluxDB数据库客户端vnpy.database.influx对于Tick数据储存和加载的支持