# Proposal

## Why

策略数量增长后，从回测通过到上线运行之间的工作高度依赖人工：配置需要从回测记录手工抄到策略运行，运行实例与基准回测之间没有源码/数据指纹关联；上线准入检查（数据与合约参数、源码安全、回测状态、样本外复跑、模拟盘试运行与对账、风控配置、实盘环境）只存在于文档清单，无法强制或留痕；运行期缺少行情停滞、源码漂移、对账差异、连续拒单与日亏损临近的主动告警；参数调整、停止收尾、误重启与残留持仓缺少安全的产品化操作。

《策略上线检查清单与日常运维 SOP》已经定义了流程，但流程需要平台承载才能减少漏检并保证可追溯。在保持“策略自动运行仅驱动模拟盘 `PAPER`、实盘默认关闭且人工二次确认”的安全边界下，本变更把策略全生命周期做成可追溯、可检查、可监控的产品能力。

## What Changes

- 回测记录一键创建策略运行实例：从成功的回测记录预填策略、合约、周期、数据目录、信号与参数，记录来源回测 `run_id`、`source_hash`、`data_hash`，源码不一致时默认拒绝并支持显式覆盖；回测记录与运行实例互相可查，被引用的回测记录禁止删除。
- 上线准入检查与验收记录：把 SOP 的 G0–G4 检查项转为结构化评估结果（`pass`/`warn`/`fail` 与证据），支持按用户配置回测指标阈值；保存上线/暂缓验收记录时校验检查结果指纹防止过期，未通过项仅允许管理员显式豁免并留痕；验收记录按用户隔离持久化。
- 策略运行期监控与主动告警：周期性检查行情停滞、活动委托滞留、源码漂移、对账差异、风控拒单与日亏损预警，告警去重、可确认、条件恢复或实例停止时自动解除，仅向实例所属用户实时推送；提供按用户聚合的运维总览。
- 运行实例运维操作：`created` 状态可编辑配置；可从任意实例复制配置创建新实例；提供仅模拟盘的“停止并收尾平仓”（先停止撤单，再按最新价平掉本实例归因持仓，不动其它策略或手动持仓），并写入交易审计；实例存在残留持仓时重启需显式确认。
- 同步更新 Web 前端页面、REST/WebSocket 接口、测试与文档。

## Capabilities

### New Capabilities

- `backtest-run-handoff`: 从成功的回测记录创建可追溯的模拟盘策略运行实例，检测源码漂移并保护回测历史不可变。
- `promotion-readiness`: 策略上线准入检查、回测指标阈值配置、验收记录归档与管理员豁免留痕。
- `strategy-run-observability`: 策略运行期健康检查、主动告警去重与确认、所属用户定向推送及运维总览。
- `strategy-run-operations`: 运行配置编辑与复制、残留持仓重启确认、模拟盘停止收尾平仓与审计。

### Modified Capabilities

无。

## Impact

- 后端：扩展 `vnpy/web/services/strategy_run_service.py`；新增准入服务与运行监控服务；扩展 `vnpy/web/routers/strategy_run_router.py`、`vnpy/web/routers/backtest_router.py`；新增准入路由；涉及 `vnpy/web/core/runtime.py`、`vnpy/web/core/config.py`、`vnpy/web/core/paths.py`、`vnpy/web/schemas`、`vnpy/web/security/deps.py`、`vnpy/web/services/trading_audit.py`。
- 前端：`web/src/views/RunDetail.vue`、`web/src/views/StrategyRun.vue`、`web/src/stores/strategyRun.ts`，新增准入相关 store 与 API 调用；不改变既有菜单顺序。
- 测试与文档：新增/扩展 `tests/test_web_*.py`；更新 `docs/community/app/web_interface.md`、`docs/community/app/strategy_manager.md`、`docs/community/app/strategy_ops_sop.md` 与 `AGENTS.md`。
- 保持不变：Alpha 回测引擎与归档格式、AST 白名单、`PAPER` 共享账户与内存账本、实盘开关与二次确认令牌、`uvicorn` 单 worker、多用户隔离与用户定向推送；不引入 Qt 依赖，不新增策略自动实盘。
