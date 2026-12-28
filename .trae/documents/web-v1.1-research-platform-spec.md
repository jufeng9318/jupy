# VeighNa Web V1.1+ 开发规格：无 Qt 可运行的研究与交易平台

| 项 | 内容 |
| --- | --- |
| 状态 | Active |
| 基线提交 | `3e0f961`（`main`） |
| 关联方案 | [web-architecture-migration-plan.md](./web-architecture-migration-plan.md) |
| 产品文档 | [docs/community/app/web_interface.md](../../docs/community/app/web_interface.md) |
| 评估日期 | 2026-12-14 |
| 目标读者 | 后续在本仓库继续开发的工程师 / 编码智能体 |

---

## 1. Context

### 1.1 产品目标

把本仓库做成可在 **Linux 服务器无图形界面、不安装 PySide6** 的条件下部署，并通过浏览器完成量化研究与交易操作的平台。

**V1.1 新增硬性目标**：用 Web 功能替代本仓库桌面 Qt 端已提供的主路径能力，使日常使用不再依赖 Qt。Qt 代码可暂时保留，但不得再作为服务器部署或主开发路径的前置条件。

能力分层：

| 层级 | 目标 | 当前判断 |
| --- | --- | --- |
| L0 无 Qt 运行 | 默认安装不含 Qt；`vnpy.web` 与研究/交易主路径可独立启动 | 已达成（Qt 已移入 `desktop` extra，无 Qt 守卫测试通过） |
| L1 研究平台 | 数据准备 → 策略编辑 → 回测 → 复盘 → 参数优化 | 主体已通；可信度与 Qt 功能对齐仍是主线 |
| L2 手动交易 | 网关连接、行情、委托、撤单、持仓资金监控 | 接口与页面已有雏形；连接 UI / 对账未闭环 |
| L3 模拟自动交易 | 策略实例启停、模拟成交、持仓恢复 | **未做** |
| L4 实盘 | 账户风控、审计、断线恢复、紧急停止 | **默认关闭** |

### 1.2 不可动摇的架构约束

与迁移方案一致，后续开发不得违反：

1. `uvicorn --workers` 必须为 `1`（`MainEngine` / `EventEngine` / OMS 为进程级单例）。
2. 用户策略源码必须经 `vnpy.web.security.ast_guard` 白名单；保存与启动回测双入口校验。
3. 每个回测一个 `spawn` 子进程；进度走 Queue，取消走 Event。
4. 多用户隔离仅覆盖「策略 + 回测记录 + 用户 AlphaLab」；交易网关侧仍是部署级单租户。
5. `vnpy/web` 不得引入 Qt（由 `tests/test_web_no_qt.py` 保证）。
6. 实盘下单默认关闭：`VNPY_WEB_TRADING_ENABLED=0`。
7. 容器必须设置 `TZ` + `tzdata`，否则 K 线时间偏移。
8. **V1.1 起**：默认/服务器安装路径不得要求 PySide6；Qt 仅允许出现在可选 extra（如 `.[desktop]`）。

### 1.3 本规格与迁移方案的关系

- 迁移方案 P0–P5 解决的是「有没有 Web 壳与主路径」。
- 本规格解决的是「结果是否可信、研究流程是否闭环、**桌面 Qt 能力是否被 Web 替掉、何时可无 Qt 部署**、何时接到模拟/实盘」。
- **未完成的迁移项（如 Web 参数优化 = 原 P6）并入本规格的阶段交付，不再另开平行路线。**
- 去 Qt 分两步：**先功能替代 + 依赖可选化（V1.1）**，再考虑删除 `ui/` / `chart/` 目录（V1.1 DoD 达成后的清理里程碑）。

---

## 2. Goals / Non-Goals

### 2.1 Goals

1. **无 Qt 可安装、可启动、可完成主路径**：研究 + 手动交易不依赖桌面进程。
2. **功能替代，而非界面临摹**：Web 覆盖 Qt 主窗口与策略管理模块的等价能力（见 §3.4 对照表）。
3. 回测归档语义可信：完整成功、策略失败、无数据、用户取消可区分。
4. 撮合只使用真实行情；补价仅用于估值。
5. 数据管理、回测、复盘共用同一套数据集与周期语义。
6. 回测任务并发、取消、异常退出、超时行为可预期。
7. 实时监控表主键与桌面 Monitor 一致，不会互相覆盖。
8. 在 L1 可信且 Qt 主路径可替代后，再交付模拟自动运行；最后才开放实盘。

### 2.2 Non-Goals（本规格明确不做或延后）

- 不重写 vnpy 核心交易引擎，不替换 Alpha 回测框架。
- 不在本阶段做多租户资金账户隔离（网关账户仍是部署共享）。
- 不把 Web 做成完整商业 SaaS（计费、组织权限、配额等延后）。
- 不默认承诺「回测收益可在实盘复现」；需按目标市场校准成交与成本模型。
- 不把 CTA 桌面插件自动等同为 Web Alpha 策略的实盘运行器。
- **不要求像素级复刻 Qt 布局**（Dock 摆放、快捷键、原生文件对话框等）。
- **V1.1 不强制 Web 化全部可选生态 App**（如期权、价差、Excel RTD）；仅覆盖本仓库主路径与已声明要替代的桌面能力。见 §3.4「延后」列。

---

## 3. 现状基线（2026-12-14）

### 3.1 已具备且应保留

- FastAPI + Vue3 菜单：总览 / 数据管理 / 交易 / 策略 / 回测 / 回测记录 / 全局配置。
- JWT 登录、用户目录隔离、AST 白名单、子进程回测、回测归档（`meta/stats/daily/orders/trades`）。
- 回测周期：`1m` / `5m` / `15m` / `1h` / `d`（由 1 分钟或日线聚合）。
- 交易页 K 线：历史 + tick 合成实时 `1m/5m/15m`。
- Docker 多阶段构建、Compose、健康检查、非 root。
- 验证基线：全仓 pytest `248 passed`；前端 `vue-tsc` 与 Vite 生产构建通过。

### 3.2 实测缺陷与处理状态

以下结论来自隔离目录合成行情与模拟事件，不是实盘验收。

| ID | 缺陷 | 实测现象 | 状态 |
| --- | --- | --- | --- |
| B1 | 回测中途异常仍标成功 | 第 10 天抛错只剩 9 天，`status=success` 且 `error` 为空 | **已修**（异常上抛；记录器记 failed） |
| B2 | 无行情区间仍标成功 | 空区间 `total_days=0` 仍 success | **已修**（无 dts 直接失败） |
| B3 | 缺行情补价参与撮合 | 删掉一合约某日 K 线后当日仍成交 | **已修**（补价不进 `tradeable`） |
| B4 | 回测并发槽过早释放 | `max=1` 仍可同时启动多个 running | **已修**（槽位覆盖任务全生命周期） |
| B5 | 监控增量主键用合约代码 | 同合约两笔委托/成交 key 相同，前端覆盖 | **已修**（order/trade 用自身 ID） |
| B6 | 只有日线时短周期误标 | `5m` 请求可能返回带 `5m` 标签的日线 | **已修**（不可下拆则返回空） |
| B7 | 取消与失败语义混用 | 取消走 failed；前端未处理 cancelled | **已修**（`BacktestCancelled` → cancelled） |
| B8 | 数据管理与回测目录断裂 | 数据页用 `lab_name`，回测页手填绝对路径 | **已修**（回测按 `lab_name` 解析用户 lab） |
| B9 | 复盘 K 线数据源不一致 | 详情固定 `default` + 首合约；lab 接口只认 `1m/d` | **已修**（详情用 run 的 lab/周期，支持 5m/15m/1h 聚合） |
| B10 | 回测超时未真正执行 | `backtest_timeout` 仅配置 | **已修**（超时取消并 failed，释放槽位） |
| B11 | 记录索引并发写覆盖风险 | 多进程读改写同一 `index.json` | **已修**（文件锁 + 原子写） |
| B12 | 交易页无网关连接表单 | store 有 `connect`，页面未接；本机无 CTP | **已修**（网关选择、默认参数、连接提示） |
| B13 | Alpha 撮合规则偏简化 | 固定 ±10% 涨跌停、触价全成 | **已修**（默认 A 股主板 ±10%，合约可配 `price_limit`/`slippage`，`price_limit=0` 关闭；触价全成与不模拟 T+1 写入文档假设） |
| B14 | 统计除零 | `max_drawdown==0` 时崩溃 | **已修** |
| B15 | 回测进度广播串用户、任务接口越权 | `broadcast` 把策略名/`run_id`/错误发给其他用户连接，任务查询/取消未校验归属 | **已修**（`broadcast_to_user` 按任务所属用户推送；非本人任务返回 404） |
| B16 | 角色校验缺失、交易无审计、默认密钥 | JWT 中 role 从未校验，任何登录账号可写；连接凭据无审计；未设密钥时使用公开默认值 | **已修**（`require_operator` 写接口校验、`trading_audit` JSONL、占位密钥随机化并告警、移除 `/api/auth/decode`） |
| B17 | 回测排队挂起请求、任务无限累积 | 槽位不足时 HTTP 请求阻塞等待，`tasks` 字典不清理 | **已修**（FIFO 队列 + `pending`/`queue_position`、排队上限、1 小时 TTL 清理、可取消排队任务） |

### 3.3 本轮已落地的代码位置（供回归）

- `vnpy/alpha/strategy/backtesting.py`：异常上抛、空数据失败、可成交集合、回撤除零。
- `vnpy/web/services/backtest_service.py`：并发槽、异常退出标记 failed。
- `vnpy/web/bridge/{hub,payloads,event_bridge}.py`：监控行主键。
- `vnpy/web/services/bar_service.py`：禁止长周期伪装短周期。
- `web/src/views/Backtest.vue`：识别 `cancelled` / 展示失败信息。
- 测试：`tests/test_backtest_reliability.py`、`tests/test_web_backtest_service.py`，以及 bars / event_bridge 增补用例。

### 3.4 Qt → Web 功能替代对照（V1.1 核心需求）

对照来源：

- 桌面主窗口：`vnpy/trader/ui/mainwindow.py`、`widget.py`
- 策略管理：`vnpy/strategy_manager/ui/widget.py`
- 本仓库常用启动器：`examples/strategy_manager/run.py`、`examples/veighna_trader/run.py`

**替代原则**：能力等价、数据一致、无 Qt 可完成同一任务；不要求 UI 长得一样。

#### 3.4.1 主窗口 / 交易壳（Must，V1.1）

| Qt 能力 | Web 对应 | 状态 | V1.1 要求 |
| --- | --- | --- | --- |
| 连接网关 `ConnectDialog` | 交易接口目录 + 连接表单 + 状态 | 已完成 | 列出接口目录与状态，按需安装并添加官方接口包，填默认/上次保存配置、连接/断开、显示就绪或失败原因 |
| 交易下单 `TradingWidget` | `Trading.vue` | 已完成 | 方向/开平/价格/数量/类型；订阅；下单；全撤；单笔撤单；持仓回填平仓 |
| 行情/委托/活动委托/成交/持仓/资金/日志 Monitor | `Monitor.vue` + WS | 已完成 | 列与主键对齐桌面；活动委托可区分；刷新与重连后一致 |
| 合约查询 `ContractManager` | 合约 API + 页面检索 | 已完成 | 按代码过滤、查看合约细节与最小变动价位 |
| 全局配置 `GlobalDialog` + 测试连接 | `Settings.vue` | 已完成 | 分组读写；数据服务/数据库/邮件测试连接不阻塞 |
| 关于/版本 | `Dashboard` / `/api/about` | 已完成 | 保持 |
| 微信推送对话框 | 设置或通知页 | 已完成（配置） | V1.1 至少保留配置项与文档说明；异步发送可放 V1.2 |
| Dock 布局/还原窗口 | 不需要 | — | 明确不做 |

#### 3.4.2 策略管理 App（Must，V1.1）

| Qt 能力 | Web 对应 | 状态 | V1.1 要求 |
| --- | --- | --- | --- |
| 策略列表、新建、导入、删除 | `StrategyList.vue` | 已完成 | 对齐：模板新建、源码导入、删除确认 |
| 源码编辑、语法检查、保存、重载 | `StrategyEditor.vue` | 已完成 | 必须走 AST 白名单；错误含行号 |
| 参数反射与应用默认值 | 编辑页参数表 | 已完成 | 类型转换与未知参数校验与桌面一致 |
| 回测配置与启动/取消 | `Backtest.vue` | 已完成 | 用 `lab_name` 选数据，不要手填服务器路径 |
| 回测进度 | WS `backtest_progress` | 已完成 | 成功/失败/取消均可结束 UI 忙碌态 |
| 回测记录列表/详情/删除 | `Backtest`/`RunDetail` | 已完成 | 详情含统计、逐日、委托成交下载；失败显示 error |
| 打开运行目录 | 桌面专有 | 已完成（导出） | 改为导出/下载产物，不依赖本机资源管理器 |

#### 3.4.3 数据管理（Must，V1.1）

| Qt / 桌面 DataManager 能力 | Web 对应 | 状态 | V1.1 要求 |
| --- | --- | --- | --- |
| 概览、下载、CSV 导入导出、删除 | `DataManager.vue` | 已完成 | 保持并与回测选数打通 |
| 合约费率/乘数/最小变动 | 合约参数页 | 已完成 | 回测前可校验缺失合约配置；支持涨跌停比例与滑点 |
| K 线预览 | 有预览能力 | 已完成 | 周期语义与交易/回测一致 |

#### 3.4.4 本仓库启动器里常见、但属扩展的能力（V1.1 可延后）

| 桌面能力 | 说明 | 建议阶段 |
| --- | --- | --- |
| `CtaStrategyApp` 实盘 CTA | 外部包 + Qt UI；与 Alpha 策略不是同一模板 | 阶段 C 设计 runner 时再定是否桥接 |
| `CtaBacktesterApp` | 外部包 CTA 回测器 | 延后；V1.1 以 Alpha + strategy_manager 为准 |
| PaperAccount / RiskManager / 其他 App | 示例中多为注释 | 阶段 B/C/D 按需引入，不阻塞无 Qt 主路径 |

#### 3.4.5 无 Qt 打包与清理（Must，V1.1）

| 工作项 | 要求 | 验收 |
| --- | --- | --- |
| 依赖可选化 | `PySide6` / `pyqtgraph` / `qdarkstyle` 移出默认 `dependencies`，放入 `desktop` extra | `pip install -e ".[alpha,web]"` 不装 PySide6 仍可 `import vnpy.web` 并启动服务 |
| 安装与 Docker | `install.sh` / Dockerfile / 文档默认走无 Qt | 镜像构建不安装 Qt；健康检查通过 |
| 示例入口 | 默认推荐 `examples/web/run.py`；Qt 示例标注 `[desktop]` | README / web_interface 以 Web 为主路径 |
| 守卫测试 | 扩展 `test_web_no_qt`；增加「无 Qt 安装烟雾」测试或 CI job | 未装 PySide6 时 Web 相关测试可跑 |
| 删除 Qt 目录 | **不作为 V1.1 编码中期目标** | V1.1 DoD 达成后再开清理 PR；此前允许 `.[desktop]` 共存 |

#### 3.4.6 A0.9 对照验收勾选（Must）

- [x] 交易壳：交易接口目录与按需添加、网关连接与断开、下单/撤单/全撤/订阅、持仓回填平仓
- [x] Monitor：行情/活动委托/委托/成交/持仓/资金/日志，活动委托可区分
- [x] 合约查询：按代码/名称过滤，查看合约细节与最小变动价位，可填入下单
- [x] 全局配置：分组读写与邮件/数据服务/数据库测试连接
- [x] 微信推送：V1.1 配置项与文档说明（异步发送留待 V1.2）
- [x] 策略管理：模板新建、源码导入/编辑/校验/重载、参数反射、删除确认
- [x] 回测：`lab_name` 选数据、启动/取消、进度状态、失败可见、逐日/委托/成交导出下载、复跑、优化批次
- [x] 数据管理：概览/下载/导入导出/删除、合约参数（含涨跌停比例与滑点）与回测前校验、K 线预览
- [x] 无 Qt：依赖可选化、无 Qt 守卫测试、文档以 Web 为主路径

---

## 4. 阶段交付

### 阶段 A — V1.1 可信研究平台 + Qt 功能替代（当前主线）

**目标**：

1. 同一策略、同一参数、同一行情，得到可解释、可复现、可比较的回测结果。
2. 浏览器内完成桌面策略管理 + 主窗口交易壳 + 数据管理的等价主路径。
3. 服务器以无 Qt 方式安装并运行。

#### A0. Qt 功能替代与无 Qt 运行（新增主线）

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| A0.1 依赖拆分 | Qt 相关库改为可选 `desktop` extra | `pyproject.toml`、安装脚本、Dockerfile | 无 Qt 可安装 web+alpha |
| [x] A0.2 网关连接替代 | 复制 `ConnectDialog` 能力到 Web | `Trading.vue` / `Settings.vue`、`trading_router` | 可选网关、填参、连接、看状态与日志 |
| A0.3 交易壳对齐 | 对齐 `TradingWidget` + Monitor 表 | `Trading.vue`、`Monitor.vue`、bridge | 下单/撤单/全撤/订阅；监控主键正确 |
| A0.4 策略管理对齐 | 对齐 `StrategyManagerWidget` 全流程 | `Strategy*`/`Backtest`/`RunDetail` | 新建→编辑→回测→记录→删除无需 Qt |
| A0.5 数据管理对齐 | 与桌面 DataManager 主能力等价并回填回测 | `DataManager.vue`、lab API | 见 §3.4.3 |
| [x] A0.6 合约查询对齐 | 对齐 `ContractManager` | 交易或独立页 | 可搜索并查看合约字段 |
| A0.7 配置与测试连接 | 对齐 `GlobalDialog` | `Settings.vue` | 三测试连接可用 |
| A0.8 文档与入口切换 | Web 成为默认运行方式 | README、`web_interface.md`、`AGENTS.md` | 新用户按文档可不碰 Qt |
| [x] A0.9 对照验收清单 | 按 §3.4 逐项勾选 | 本规格 + 手工/自动测试 | Must 项全部勾完才算 V1.1 完成（见 §3.4.6） |

> A0 与 A2–A5 并行：A0 管「桌面有的要在 Web 有」，A1–A5 管「结果可信且流程顺」。

#### A1. 回测语义与撮合（引擎层）

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| A1.1 运行结局枚举 | 至少区分 `success` / `failed` / `cancelled`；失败必须写 `error` | `recorder.py`、`backtesting.py`、`backtest_service.py` | 异常、无数据 → failed；取消 → cancelled；完整零成交可以 success |
| A1.2 可成交 vs 估值 | 缺 bar 只补估值，不撮合 | `backtesting.py` `new_bars`/`cross_order` | 缺行情合约当日成交数不增加 |
| [x] A1.3 已知答案样例 | 为股票/期货各做一组人工可核对样例 | `tests/` | 成交日、价格、手续费与手工表一致 |
| [x] A1.4 目标市场规则 | 选定一个主市场后，校准交易日、费率、涨跌停、滑点 | `backtesting.py`、合约参数 | 文档写明假设；样例覆盖停牌/涨跌停 |

> A1.1 / A1.2 核心行为已落地，后续只补边界用例与文档化假设。

#### A2. 数据 → 回测 → 复盘打通（产品层）

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| A2.1 回测选数据集 | 回测页选择 `lab_name`，后端解析为用户 lab 路径；禁止依赖用户手填服务器绝对路径 | `Backtest.vue`、`backtest` schemas/router、`paths.py` | 非 `default` 目录导入后可直接回测 |
| A2.2 合约/周期/区间助手 | 根据 lab overview 列出合约、可用周期、起止日期 | `DataManager`/`Backtest`、`lab_service` | 选合约后自动填区间；缺分钟数据时分钟周期不可选或明确提示 |
| A2.3 统一 K 线读取 | 复盘与交易图走同一聚合口径；详情按 `meta.lab_path`/`lab_name` + 全部合约 | `RunDetail.vue`、`lab_service`/`bar_service` | 5m/15m/1h 回测详情能画出正确周期；只有日线时短周期为空 |
| A2.4 信号文件选择 | 信号从 lab `list_signals` 选择，而不是纯手填 | `Backtest.vue`、`lab_router` | 无信号可留空；有信号可选 |

#### A3. 任务调度可靠性

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| A3.1 并发槽 | 槽位从启动持有到结束 | `backtest_service.py` | `max=1` 时第二任务等待或排队 |
| A3.2 超时 | 真正执行 `backtest_timeout`：超时取消并 failed | `backtest_service.py` | 超时后进程结束、槽位释放、状态失败 |
| A3.3 异常退出 | 子进程无消息退出 → failed | `backtest_service.py` | 已覆盖；保持回归 |
| A3.4 索引并发安全 | `index.json` 更新原子写或加文件锁 | `recorder.py` | 两用户/两任务并发完成后索引条数正确 |
| A3.5 服务重启 | 任务状态持久化或启动时清理僵尸 running | `backtest_service.py`、recorder | 重启后不出现永久 running |

#### A4. 研究结果可复现

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| A4.1 源码快照 | 每次 run 保存策略源码副本 | `recorder.py`、`engine.py` | 复盘页可查看当时源码 |
| A4.2 数据指纹 | meta 记录 lab 名、合约、周期、区间、可选数据 hash | `engine.py` | 换数据后旧 run 仍标明当时输入 |
| A4.3 一键复跑 | 从 run meta 重建回测请求 | `RunDetail`/`Backtest` | 复跑产生新 run_id，结果可对比 |
| A4.4 分析视图 | 净值、回撤、成交列表、费用；买卖点可选 | `RunDetail`、图表组件 | 失败 run 显示错误，不展示伪成功曲线 |

#### A5. Web 参数优化（原迁移 P6）

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| A5.1 API | 暴露穷举/遗传优化；每个组合独立 run | `backtest_router`、`engine.run_optimization` | schema 已有雏形；补路由与权限 |
| A5.2 进度 | 优化任务进度可 WS 推送 | `backtest_service` / hub | 前端可见完成数/总数 |
| A5.3 结果 | 排名表、应用参数、过拟合提示（样本外可选） | 新页面或 Run 列表 | 不把最优训练集收益直接当最终结论 |

**阶段 A Definition of Done**

- [ ] §3.4 Must 对照表全部勾选；A0–A5 对应用例进入 `tests/`，相关 Web/策略测试全绿。
- [ ] `pip install -e ".[alpha,web]"`（或不含 desktop 的同等方式）后，不安装 PySide6 可启动 Web 并完成主路径。
- [ ] Docker/文档默认路径无 Qt。
- [ ] 用户文档 `web_interface.md` 与本规格验收表一致；README 以 Web 为推荐入口。
- [ ] 人工路径（无 Qt 机器）：注册 → 配置/连接（或模拟）→ 导入数据 → 建策略 → 回测 → 失败可见 → 成功复盘 → 复跑 → 手动下单监控，全程浏览器完成，无需 SSH 填路径、无需桌面进程。

---

### 阶段 B — V1.2 模拟交易加固

**目标**：在 V1.1 已具备交易壳替代的基础上，用模拟账户把成交链路跑稳（仍可不依赖 Qt）。

| 工作项 | 要求 | 验收 |
| --- | --- | --- |
| B1 模拟账户 | 优先复用生态 PaperAccount 或等价实现 | 委托、拒单、部分成交、撤单、日终可对账 |
| B2 交易审计 | 关键操作留日志 | 可按时间追溯下单/撤单 |
| B3 会话恢复 | 刷新/重连恢复订阅与表格 | 不断开网关的前提下 UI 自愈 |
| B4 活动委托体验 | 对齐桌面 ActiveOrderMonitor | 仅活动单视图可用、可撤 |

> 原「监控主键 / 网关连接 UI / 单笔撤单」已上收为 V1.1 的 A0 Must，不再放到 B 才开始。

**阶段 B 前置**：阶段 A DoD 完成；实盘开关仍可保持 0。

**实现进展（P1 已完成）**：

- B1：新增内置模拟盘网关 `PAPER`（`vnpy/web/services/paper_gateway.py`），自动注册、不受实盘开关限制，支持委托、拒单、部分成交、撤单、资金/持仓账本与 `GET /api/trading/reconciliation` 对账；简化假设（卖空不占保证金、不模拟 T+1/日终结算、重启后重置）已记录在 `docs/community/app/web_interface.md`。
- B2：交易审计已覆盖添加接口、连接/断开、下单、撤单、全撤、紧急停止/解除、模拟行情与模拟账户重置（`<data_root>/audit/trading.jsonl`）。
- B3：前端 WebSocket 断线重连后重新订阅监控通道，页面刷新恢复状态（`GET /api/trading/status` 与监控快照）；不断开网关即可自愈。
- B4：监控面板「活动委托」对齐桌面 ActiveOrderMonitor，仅展示活动状态并支持单笔撤单；模拟盘订单同样支持撤单与持仓回填平仓。
- 同时落地 `POST /api/trading/emergency-stop` / `emergency-resume` 与紧急停止态，为阶段 D2 的实盘紧急停止提供基础（策略停止待阶段 C）。

---

### 阶段 C — V1.3 策略自动运行（Paper）

**目标**：把「回测通过的 Alpha 策略」变成可启停的运行实例，而不是只有手动下单。

| 工作项 | 要求 | 验收 |
| --- | --- | --- |
| C1 运行模型 | 明确 AlphaStrategy 实时驱动方式（复用/适配现有 CTA 或新建 runner） | 设计评审通过后再编码 |
| C2 实例生命周期 | 创建、初始化、启动、暂停、停止、异常退出 | 服务重启可恢复或明确要求人工确认 |
| C3 持仓与委托归属 | 策略级持仓/盈亏与账户级对账 | 无重复下单；停止后不再发单 |
| C4 基础风控 | 单笔数量、总仓、日亏损、下单频率 | 触发后拒绝并告警 |
| C5 通知 | 邮件/日志/可选 IM | 断线、异常停止可感知 |

**实现进展（P2 已完成）**：

- C1：新建 Web runner `StrategyRunService` / `StrategyRun`（`vnpy/web/services/strategy_run_service.py`），复用 `AlphaStrategy`：订阅模拟盘 `PAPER` 的 tick 并按全局周期桶（1m/5m/15m/1h）聚合 K 线，仅在周期切换时调用 `on_bars`；`StrategyRun` 实现 `get_signal`/`write_log`/`get_cash_available`/`get_holding_value`/`send_order`/`cancel_order`，支持可选用户信号文件。
- C2：实现 `created` / `running` / `paused` / `stopped` / `risk_stopped` / `error` / `interrupted` 生命周期与 `/api/strategy-runs` 启停/暂停恢复/删除接口；实例持久化为 `<data_root>/users/<user_id>/strategy_runs/<run_id>.json`，服务启动时 `recover_interrupted_runs` 将遗留运行/暂停实例标记为 `interrupted` 并提示人工确认；回调异常置为 `error` 并撤单告警。
- C3：按策略 `own_orderids` 归因委托与成交，维护策略级净持仓、均价、已实现/浮动盈亏、手续费与每日盈亏；停止先置非运行状态再撤单，停止后不再发单；`GET /api/strategy-runs/{run_id}/reconciliation` 对比策略持仓与模拟盘账户持仓并附带账本一致性检查。模拟盘为部署级共享账户，存在其它策略/手动持仓时对账如实提示差异。
- C4：下单前检查单笔数量、总仓（含在途委托）、当日亏损与每分钟下单次数（0 表示不启用）；拒单写入风控记录与日志告警，日亏损触发后撤销活动委托并进入 `risk_stopped`。
- C5：告警与日志随实例持久化并通过 `EventHub.broadcast_to_user` 的 `strategy_run` 消息定向推送；紧急停止与断开模拟盘自动暂停运行中策略并告警，异常停止可感知。邮件/IM 暂未接入，后续复用全局配置实现。
- 前端新增「策略运行」页面（`web/src/views/StrategyRun.vue`）与 store，支持新建配置、启停控制、持仓/盈亏/对账、告警、风控拒单、日志与委托成交明细查看。

---

### 阶段 D — V1.4 受控实盘

**目标**：小规模真钱验证，默认仍关闭。

| 工作项 | 要求 |
| --- | --- |
| D1 | 开启开关 + 角色权限 + 二次确认 + 操作审计 |
| D2 | 紧急停止：停策略 + 全撤 + 禁止新开仓 |
| D3 | 断线重连与成交回报对账 |
| D4 | 目标市场规则与费用模型与阶段 A 样例对齐 |
| D5 | Linux/Windows 网关拓扑文档（CTP 等）落地并演练 |

未完成 D1–D4 前，文档与 UI 必须继续强调「实盘未开启」。

**实现进展（P3 已完成 D1–D4 与 D5 文档；真实柜台演练需人工执行）**：

- D1：保留 `VNPY_WEB_TRADING_ENABLED` 默认关闭、`require_operator` 角色校验与操作审计；新增 `POST /api/trading/live/confirm` 签发一次性短时确认令牌（绑定用户、`connect`/`order` 动作与网关），实盘连接和下单必须携带 `confirm_token`，模拟盘豁免；反馈为 400/403 并写审计，前端交易页对实盘连接/下单要求输入确认短语并展示网关监控卡片。
- D2：紧急停止在原有全撤与禁止新委托/连接网关基础上，自动暂停运行中的策略、清空待用实盘确认令牌，并冻结网关监控的自动重连；解除后恢复。
- D3：新增 `GatewayMonitorService`（`vnpy/web/services/gateway_monitor.py`）跟踪网关连接状态，按指数退避自动重连已保存配置，区分用户主动断开与意外断线；`GET /api/trading/status` 增加 `gateways` 状态；`GET /api/trading/reconciliation` 增加 `trade_reconciliation` 校验成交回报与委托累计成交量一致性，并并入网关异常。
- D4：`PaperGateway` 增加逐合约规则（涨跌停、滑点、多/空费率、合约乘数、最小价位），默认与阶段 A 对齐（股票涨跌停 0.10、其它 0、滑点 0、多空费率等于手续费率）；委托价格超涨跌停拒单，成交价按滑点调整、按最小价位取整并夹取在涨跌停内；新增 `GET/POST /api/trading/paper/rules` 与前端“合约规则”对话框；策略运行手续费/合约乘数同步读取有效规则。
- D5：`docs/community/app/web_interface.md` 增加 Linux/Windows 网关拓扑、PAPER 自动化演练与 SimNow/仿真柜台人工演练步骤；PAPER 链路已由 `tests/test_web_live_trading.py` 与既有自动化测试演练，真实柜台（CTP/SimNow）需在具备账号与网关包的环境按文档人工演练并留存审计记录。
- 新增 `tests/test_web_live_trading.py` 覆盖实盘确认令牌（开关/角色/绑定/过期/一次性/审计）、网关监控重连与紧急停止冻结、成交回报对账与模拟盘涨跌停/滑点/双边费率。

---

## 5. 跨切面要求

### 5.1 测试

| 类型 | 要求 |
| --- | --- |
| 单元/集成 | 每个缺陷 ID 至少一个回归用例；优先 `tmp_path` 隔离，禁止写真实 `~/.vntrader` |
| 回测 | 继续用合成 lab；覆盖 success/failed/cancelled/缺 bar/空区间 |
| Web | TestClient + WS；并发槽、主键、bars 周期 |
| 质量门 | `pytest` 相关子集全绿；`ruff check`；`web` 下 `vue-tsc`；改引擎时补可靠性测试 |
| 禁止 | 用「收益率变好」代替正确性断言 |

### 5.2 安全

- 不放宽 AST 白名单，除非有明确模块需求与审计。
- `lab_name` / `vt_symbol` 继续 `sanitize` / `validate`，防止路径穿越。
- 生产强制自定义 `VNPY_WEB_TOKEN_SECRET`。
- 实盘相关 API 保持开关与鉴权双保险。

### 5.3 文档同步

改行为时同步：

1. 本规格的缺陷表 / 验收勾选。
2. `docs/community/app/web_interface.md`。
3. 若影响开发约定，更新根目录 `AGENTS.md`。

### 5.4 前端体验底线（研究流 + 无 Qt）

- 回测进行中可取消；结束后刷新记录。
- 失败 run 在列表与详情都可见错误摘要。
- 不要求用户知道服务器文件系统路径。
- 凡桌面用本地弹窗/打开目录完成的事，Web 必须有浏览器内等价物（下载、导出、页面详情）。

### 5.5 Qt 退役策略

1. **V1.1 期间**：功能替代 + 依赖可选；Qt 目录可保留给 `.[desktop]`。
2. **V1.1 DoD 之后**：单独「Remove Qt」里程碑：删示例默认 Qt 入口、评估删除 `vnpy/trader/ui`、`vnpy/chart`、`vnpy/strategy_manager/ui`、UI 测试。
3. 清理前必须：无 Qt CI 绿、§3.4 Must 全勾、文档不再指引桌面为主路径。

---

## 6. 建议实施顺序（给后续会话）

按依赖关系，而不是按页面好看程度：

1. **立刻可做**：A0.1 依赖可选化；A0.2/A0.3 网关连接与交易壳对齐；A2 数据/回测/复盘打通。
2. **并行**：A3.2 超时；A3.4 索引原子写；A4.1 源码快照；A0.4 策略管理缺口补齐。
3. **随后**：A4 复盘分析增强；A5 参数优化 Web 化；A0.8 文档入口切换。
4. **V1.1 收口**：按 §3.4 对照表做无 Qt 全路径验收。
5. **之后**：阶段 B 模拟加固 → C 自动运行 → D 实盘；Qt 目录删除另开清理里程碑。

每完成一个工作项：补测试 → 更新本规格状态列 / §3.4 勾选 → 再开下一项。

---

## 7. 开放问题（实现前需拍板）

1. **主市场**（已拍板）：默认按 **A 股主板**近似（±10% 涨跌停、双边费率、不模拟 T+1）；期货等其他市场通过合约参数 `price_limit` / `slippage` 逐合约覆盖，`price_limit=0` 关闭涨跌停。详见 `docs/community/app/web_interface.md`。
2. **回测请求 API**（已拍板）：Web 端以 `lab_name` 解析用户 lab 路径，保留 `lab_path` 兼容字段。
3. **取消语义**（已拍板）：任务状态与记录统一为 `success` / `failed` / `cancelled` 三态。
4. **Alpha 实盘 runner**（已拍板）：新建 Web runner，复用 `AlphaStrategy` 与 `PAPER` 行情驱动，后续阶段 D 扩展网关风控与审计；不桥接 CTA UI 引擎。
5. **共享行情**：`shared/lab` 与用户 lab 的产品关系是否在 V1.1 暴露到 UI？
6. **CTA / DataManager 外部包**：V1.1 是否只保证本仓库 Alpha 策略管理路径，CTA 明确延后？（本规格默认：**延后**，见 §3.4.4）
7. **微信推送**（已拍板）：V1.1 保留配置项（独立 `wechat_setting.json`）与文档说明，异步发送与扫码绑定放到 V1.2。

---

## 8. 附录：关键路径速查

| 领域 | 路径 |
| --- | --- |
| Alpha 回测引擎 | `vnpy/alpha/strategy/backtesting.py` |
| 策略管理 / 优化 | `vnpy/strategy_manager/engine.py` |
| 回测归档 | `vnpy/strategy_manager/recorder.py` |
| Web 回测调度 | `vnpy/web/services/backtest_service.py` |
| Web 回测子进程 | `vnpy/web/workers/backtest_worker.py` |
| 事件桥 / 监控 | `vnpy/web/bridge/` |
| K 线服务 | `vnpy/web/services/bar_service.py`、`lab_service.py` |
| 交易接口目录 | `vnpy/web/services/gateway_catalog.py` |
| 前端回测/复盘 | `web/src/views/Backtest.vue`、`RunDetail.vue` |
| 前端交易/监控 | `web/src/views/Trading.vue`、`Monitor.vue`、`stores/monitor.ts` |
| Qt 主窗口（待替代） | `vnpy/trader/ui/mainwindow.py`、`widget.py` |
| Qt 策略管理（待替代） | `vnpy/strategy_manager/ui/widget.py` |
| 无 Qt 守卫 | `tests/test_web_no_qt.py` |
| 可靠性测试 | `tests/test_backtest_reliability.py`、`tests/test_web_backtest_service.py` |
| 交易接口目录测试 | `tests/test_web_gateway_catalog.py` |

---

## 9. 修订记录

| 日期 | 说明 |
| --- | --- |
| 2026-12-14 | 初版：基于代码审查、合成行情实测与全量 pytest；纳入本轮已修复的 B1–B6/B14 |
| 2026-12-15 | 增加「替换桌面 Qt 功能 / 无 Qt 可运行」为 V1.1 硬性需求：§3.4 对照表、A0 工作项、依赖可选化与 Qt 退役策略；交易壳 Must 上收至 V1.1 |
| 2026-12-16 | 补齐 V1.1 Must 缺口：A0.2 网关断开、A0.6 合约查询、单笔撤单/平仓回填、活动委托、微信推送配置、策略导入、回测产物下载与逐日表、合约参数校验；A1.4 撮合规则可配置化并记录市场假设；§3.4 全部勾选 |
| 2026-12-27 | 新增交易接口目录：25 个官方接口的品种、平台、安装包与连接说明，交易页按需「添加」并自动安装、立即注册；启动时自动注册全部已安装接口包；连接前校验接口已添加并保存 `connect_<接口名小写>.json` |
| 2026-12-27 | P0 安全与调度加固：回测进度按用户定向推送；写接口统一校验账号角色（`viewer` 只读、首个账号 `admin`）；交易操作审计（不记录连接凭据）；`VNPY_WEB_TOKEN_SECRET` 占位值随机化；移除 `/api/auth/decode`；回测 FIFO 排队、排队位置广播、排队上限与任务 TTL 清理；更新 L0 状态与 B15–B17 |
