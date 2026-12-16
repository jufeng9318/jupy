# Web 研究平台 V1.1 补齐功能变更说明

## 1. 变更概述

- **版本范围**：Web 研究平台 V1.1（补齐 `.trae/documents/web-v1.1-research-platform-spec.md` 中阶段 A 剩余 Must 项）
- **对应提交**：`d351c64 feat: 补齐 Web 研究平台 V1.1 未完成功能`
- **日期**：2026-12-16
- **目标**：完成 Qt 到 Web 的主路径替代验收，补齐网关断开、合约查询、交易壳细节、回测撮合市场规则校准、回测前参数校验、产物导出、微信推送配置，并完成 §3.4 对照验收清单勾选。

## 2. 功能变更清单

### 2.1 A0.2 网关断开

- 后端新增 `POST /api/trading/disconnect`，请求体 `{ "gateway_name": "..." }`；受 `VNPY_WEB_TRADING_ENABLED` 控制，默认仍为关闭（返回 403）。
- `trading_service.disconnect` 查找 `main_engine.gateways`，写入断开日志后调用 `gateway.close()`；找不到网关时返回 400，并提示「找不到网关…」。
- 前端交易页网关卡片新增“断开”按钮，操作结果显示在页面提示区，详细日志在监控面板查看；实盘交易未开启时按钮禁用并提示原因。
- 涉及文件：
  - `vnpy/web/schemas/trading.py`
  - `vnpy/web/services/trading_service.py`
  - `vnpy/web/routers/trading_router.py`
  - `web/src/stores/trading.ts`
  - `web/src/views/Trading.vue`

### 2.2 A0.6 合约查询

- `GET /api/trading/contracts?flt=`：关键字大小写不敏感匹配 `vt_symbol`、`symbol`、`name` 三个字段；无匹配时返回空数组。
- 返回的每条合约数据新增 `price_digits`（由 `pricetick` 计算最小变动价位小数位）。
- 前端交易页新增“合约查询”卡片：输入关键字查询、表格展示、详情对话框查看字段，并支持“填入下单”回填交易表单。
- 涉及文件：
  - `vnpy/web/services/trading_service.py`
  - `web/src/stores/trading.ts`
  - `web/src/views/Trading.vue`

### 2.3 交易壳与监控面板补全

- 活动委托：`/api/trading/snapshot/{channel}` 与 `/api/trading/columns/{channel}` 支持 `active_order`，复用委托表的列与主键（`vt_orderid`）；前端按委托状态 `提交中`、`未成交`、`部分成交` 过滤展示。
- 监控面板新增“活动委托”标签；表格支持点击选中行（`DataTable` 增加 `highlight-current-row` 与 `row-click` 事件）。
- 工具栏新增：刷新、导出 CSV、撤选中委托（调用单笔撤单接口）、平选中持仓（回填交易页下单表单）。
- 上述交易操作同样受 `VNPY_WEB_TRADING_ENABLED` 控制，关闭时按钮禁用提示。
- 涉及文件：
  - `vnpy/web/schemas/columns.py`
  - `web/src/components/DataTable.vue`
  - `web/src/views/Monitor.vue`
  - `web/src/views/Trading.vue`
  - `web/src/stores/trading.ts`

### 2.4 A1.4 回测撮合市场规则校准

默认按 **A 股主板**规则近似，并支持逐合约覆盖：

| 规则 | 默认值 | 说明 |
| --- | --- | --- |
| 涨跌停比例 `price_limit` | `0.10` | 以上一根 K 线收盘价计算涨跌停价并取整到最小变动价位；设为 `0` 关闭限制（适合期货等无涨跌停品种） |
| 滑点 `slippage` | `0.0` | 买入成交价上浮、卖出下浮，取整到最小变动价位后夹在涨跌停区间内 |
| 首根 K 线 | 不限制 | 没有前收盘价时不施加涨跌停限制，避免首日无法成交 |
| 一字板 | 不成交 | 一字涨停时买单不成交、一字跌停时卖单不成交 |
| 费用 | 合约设置 | 按多头/空头费率双边收取 |
| 停牌/缺 bar | 只估值不撮合 | 缺失 K 线的合约当日不产生成交 |

- `BacktestingEngine.__init__` 新增默认值属性 `price_limit`、`slippage` 与逐合约字典 `price_limits`、`slippages`。
- `BacktestingEngine.set_parameters` 新增可选参数 `price_limit=0.10`、`slippage=0.0`；若合约参数中存在同名可选字段则逐合约覆盖，缺省回退为默认值。
- 合约参数（`AlphaLab.add_contract_setting`、Web `lab_router`、`lab_service`、`DataManager.vue`）新增可选字段 `price_limit`、`slippage`：仅非空时写入 JSON，留空使用回测默认值；前端以数字输入框编辑并提示默认值。
- 市场假设与简化项（触价全量成交、不模拟 T+1、涨跌停排队、交易所分笔规则，年化按 240 交易日）已写入 `docs/community/app/web_interface.md`。
- 涉及文件：
  - `vnpy/alpha/strategy/backtesting.py`
  - `vnpy/alpha/lab.py`
  - `vnpy/web/routers/lab_router.py`
  - `vnpy/web/services/lab_service.py`
  - `web/src/api/types.ts`
  - `web/src/views/DataManager.vue`

### 2.5 A1.3 已知答案样例

- 新增股票（`size=100`、按成交额双边费率）与期货（`size=300`、`price_limit=0`）的手工可核对回测用例，覆盖成交日、成交价与手续费计算。
- 涉及文件：`tests/test_backtest_reliability.py`

### 2.6 回测前合约参数校验

- 新增 `validate_contract_settings(lab_path, vt_symbols)`，校验每个回测合约是否具备 `long_rate`、`short_rate`、`size`、`pricetick`。
- 缺失时提示「缺少合约参数配置：…，请先在数据管理-合约参数中补充」；字段不完整时提示「合约参数配置不完整：…，请检查费率和最小变动价位」。
- 在 `BacktestService.start` 与 `start_optimization` 中先解析 lab 路径再校验；`backtest_router` 的回测启动与复跑接口捕获 `ValueError` 返回 400。
- 涉及文件：
  - `vnpy/web/services/backtest_service.py`
  - `vnpy/web/routers/backtest_router.py`

### 2.7 策略导入

- 前端策略管理页新增“导入策略”对话框：输入策略名称、选择本地 `.py` 文件或直接粘贴源码，调用 `POST /api/strategies/import` 后刷新列表；与新建/保存一致，仍经过源码 AST 白名单校验。新建对话框补充模板新建说明。
- 涉及文件：
  - `web/src/stores/strategy.ts`
  - `web/src/views/StrategyList.vue`

### 2.8 回测详情：逐日数据与产物下载

- 回测详情页新增“逐日数据”卡片，按记录动态生成列并支持客户端导出 CSV。
- 页头新增“下载委托”“下载成交”按钮，调用回测记录导出接口以下载附件形式保存。
- 涉及文件：`web/src/views/RunDetail.vue`

### 2.9 微信推送配置

- 全局配置新增 `wechat` 分组（前缀 `wechat.`），包含字段：`bot_id`、`token`、`base_url`、`user_id`、`send_interval`。
- 默认值：`base_url = https://ilinkai.weixin.qq.com`、`send_interval = 60`。
- `settings_service` 将 `wechat.*` 去前缀后独立保存到 `wechat_setting.json`（与桌面微信配置一致），不会写入主设置文件。
- 前端全局配置新增“微信推送”标签页及说明提示：V1.1 仅提供配置项与文档，扫码绑定与后台异步发送留待 V1.2。
- 涉及文件：
  - `vnpy/web/services/settings_service.py`
  - `web/src/views/Settings.vue`

### 2.10 A0.9 对照验收

- 规格文档 §3.4.1 / §3.4.2 / §3.4.3 状态列更新为已完成（导出），并新增 §3.4.6「A0.9 对照验收勾选（Must）」9 项清单全部勾选。
- 规格中 A0.2、A0.6、A0.9、A1.3、A1.4 工作项标记 `[x]`；§7 开放问题中的主市场、回测请求 API、取消语义、微信推送已记录拍板结论。
- 同步更新 `AGENTS.md` 与 `docs/community/app/web_interface.md`。

## 3. 接口与数据格式变更

| 类型 | 变更 | 兼容性 |
| --- | --- | --- |
| `POST /api/trading/disconnect` | 新增，Body `{ gateway_name }` | 新增接口，受实盘开关控制 |
| `GET /api/trading/contracts` | 查询参数 `flt` 支持按 `vt_symbol` / `symbol` / `name` 大小写不敏感匹配；返回项新增 `price_digits` | 向后兼容，仅新增字段和匹配范围 |
| `/api/trading/snapshot/{channel}`、`/api/trading/columns/{channel}` | 新增 `active_order` 通道 | 新增通道，列定义复用 `order` |
| `POST /api/lab/contracts` | 新增可选字段 `price_limit`、`slippage` | 可选，缺省不写入 JSON |
| `GET /api/settings` | 新增 `wechat` 分组与 5 个 `wechat.*` 字段 | 新增分组 |
| `POST /api/settings` | `wechat.*` 写入 `wechat_setting.json`，其余写入主设置文件 | 独立文件存储 |
| `AlphaLab.add_contract_setting` | 新增可选参数 `price_limit`、`slippage` | 可选，默认 `None` 不写入 |
| `BacktestingEngine.set_parameters` | 新增可选参数 `price_limit=0.10`、`slippage=0.0` | 可选，默认行为按 A 股主板近似 |

存量回测记录、策略注册表与合约配置无需迁移；未配置 `price_limit` / `slippage` 的合约自动使用默认值 `0.10` / `0.0`。

## 4. 约束与安全边界

- 实盘下单与断开默认关闭，由 `VNPY_WEB_TRADING_ENABLED` 控制。
- 用户策略源码仍须通过 AST 白名单校验，导入策略与启动回测入口均强制执行。
- 回测与参数优化仍在独立 `spawn` 子进程中执行，取消与超时语义不变。
- Uvicorn `--workers` 必须保持为 1。
- 未新增第三方依赖，未改动 Qt 桌面代码路径；Web 依赖链仍不引入 Qt。

## 5. 验收结果

### 5.1 自动化测试

- 全量回归：`python -m pytest tests -q --tb=short` → **279 passed, 5 warnings**（耗时 12:53）。
- 新增/补充用例：

| 测试文件 | 用例 | 验收点 |
| --- | --- | --- |
| `tests/test_backtest_reliability.py` | `test_price_limit_blocks_one_word_boards` | 一字涨停买单、一字跌停卖单不成交，次日恢复正常成交 |
| `tests/test_backtest_reliability.py` | `test_first_bar_without_pre_close_is_not_limited` | 首根无前收盘价 K 线不受涨跌停限制 |
| `tests/test_backtest_reliability.py` | `test_contract_rule_overrides_and_disable_limit` | 合约级 `price_limit` 覆盖默认值，`0` 关闭限制 |
| `tests/test_backtest_reliability.py` | `test_slippage_applied_and_clamped_to_price_limit` | 滑点方向、取整与涨跌停夹取正确 |
| `tests/test_backtest_reliability.py` | `test_set_parameters_reads_contract_rule_overrides` | `set_parameters` 正确读取逐合约规则与默认回退 |
| `tests/test_backtest_reliability.py` | `test_known_answer_stock_and_futures_round_trip` | 股票与期货成交价、成交日、双边手续费与手工计算一致 |
| `tests/test_web_api_contract.py` | `test_monitor_columns`（扩展） | `active_order` 列与主键对齐 `order` |
| `tests/test_web_api_contract.py` | `test_trading_disconnect_and_contract_filter` | 断开接口在实盘关闭时 403、网关不存在时 400；合约过滤无匹配返回空 |
| `tests/test_web_api_contract.py` | `test_contract_search_matches_fields_and_reports_digits` | 按 `vt_symbol` / `symbol` / `name` 匹配并返回 `price_digits` |
| `tests/test_web_api_contract.py` | `test_strategy_import` | 导入策略成功并通过 AST 校验，危险源码被拒绝 |
| `tests/test_web_api_contract.py` | `test_settings_endpoints`（扩展） | 设置接口返回 `wechat` 分组及默认 `base_url` |
| `tests/test_web_backtest_service.py` | `test_validate_contract_settings` | 合约参数缺失、完整、字段不完整三种校验分支 |
| `tests/test_web_settings.py` | `test_wechat_group_and_roundtrip` | 微信分组默认值、独立文件读写、无字段泄漏到主设置文件 |

### 5.2 静态检查与构建

- `ruff check`：相关改动文件全部通过。
- `mypy`：改动相关模块无新增类型错误（仓库既有无关模块错误未改动）。
- `npm run build`：前端 Vue3 + Vite 构建成功，产物输出至 `vnpy/web/static/dist`。

### 5.3 浏览器端到端验证

使用隔离数据目录启动服务（`VNPY_WEB_TRADING_ENABLED=0`）与 headless Chrome，通过 CDP 执行真实页面操作与 DOM 断言，全部通过：

- 交易页：存在网关“断开”按钮、合约查询区域与按代码查询输入框；实盘未开启时相关操作按钮禁用；监控面板存在“活动委托”标签且撤单按钮禁用。
- 全局配置：存在“微信推送”标签，展示 `wechat_setting.json` 说明、`wechat.send_interval` 字段及默认地址 `https://ilinkai.weixin.qq.com`。
- 数据管理合约参数页：展示“滑点”相关列与 `600000.SSE` 合约，涨跌停比例输入框 placeholder 显示“默认 0.10”。
- 策略管理：通过“导入策略”对话框实际提交策略源码，导入成功并出现在策略列表。
- 回测记录详情：存在“下载委托”“下载成交”按钮，逐日数据表显示日期 `2024-01-02`，下载按钮可用；直接请求委托/成交导出接口返回 200 且带 `Content-Disposition: attachment`。
- 验证结束时输出 `BROWSER VERIFICATION PASSED`。

## 6. 已知限制与后续事项

- 回测撮合仍为触价全量成交，不模拟 T+1、涨跌停排队、停牌撮合与交易所分笔规则；不同市场请通过合约参数 `price_limit` / `slippage` 与费率调整，结果解读时需参考文档中的市场假设。
- 微信推送在 V1.1 仅提供配置项与独立文件存储；扫码绑定与后台异步发送计划在 V1.2 实现。
- 实盘交易默认关闭，需要显式设置 `VNPY_WEB_TRADING_ENABLED=1` 才能连接/断开网关及下单撤单。
- Qt 桌面代码未在本轮删除；按规格约定，待 V1.1 验收完成后再单独进行 Qt 清理。
