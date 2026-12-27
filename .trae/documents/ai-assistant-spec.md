# VeighNa AI 助手开发规格：数据画像 → 写策略 → 回测闭环

| 项 | 内容 |
| --- | --- |
| 状态 | Draft（待评审） |
| 基线提交 | `388eb89`（`main`） |
| 关联规格 | [web-v1.1-research-platform-spec.md](./web-v1.1-research-platform-spec.md) |
| 架构背景 | [web-architecture-migration-plan.md](./web-architecture-migration-plan.md) |
| 评估日期 | 2026-12-17 |
| 目标读者 | 后续在本仓库继续开发的工程师 / 编码智能体 |

---

## 1. Context

### 1.1 产品目标

在既有 Web 研究平台之上，增加一层 **AI 助手**，让用户用自然语言完成量化研究的主链路：

```
自然语言需求 → AI 读懂 lab 数据（画像）→ AI 生成 AlphaStrategy 源码
   → 人工确认后落盘 → 人工确认后触发回测 → AI 解读回测结果并给出下一步
```

助手**不替代**已有的策略编辑页、回测页与回测记录页，而是作为它们的「副驾驶」：解释数据、生成代码、串联流程，最终产物仍然落到既有的策略注册表与回测归档中，用户可逐一手工复现。

### 1.2 能力分层与本轮范围

| 层级 | 能力 | 本轮状态 |
| --- | --- | --- |
| L0 数据画像 | 读懂 lab：覆盖率、缺口、分布、停牌、可用周期 | **本轮做** |
| L1 策略生成 | 生成符合 `AlphaStrategy` 模板与 AST 白名单的源码 | **本轮做** |
| L2 回测闭环 | 人工确认后触发回测，读取统计并解读 | **本轮做** |
| L3 因子/信号生成 | 自动计算因子、保存信号文件 | 延后（阶段 3） |
| L4 参数优化编排 | AI 选择参数空间并调度优化任务 | 延后（阶段 3） |
| L5 实盘接入 | AI 参与真实下单 | **永不做** |

### 1.3 不可动摇的架构约束

与既有规格一致，AI 能力不得违反：

1. `uvicorn --workers` 必须为 `1`；AI 会话状态不得跨进程分裂。
2. AI 生成的任何源码，在**落盘前**与**启动回测前**各过一次 `vnpy.web.security.ast_guard`；AI 不得绕过或替换该闸门。
3. AI 触发的回测必须走 `BacktestService` 的 `spawn` 子进程路径，主进程不得直接执行策略代码。
4. **AI 默认只读**。写策略文件、触发回测两类动作必须逐次人工确认。
5. **AI 永不接触实盘**。`VNPY_WEB_TRADING_ENABLED` 与 AI 模块完全解耦，AI 工具集中不提供下单类工具。
6. `vnpy/web` 与 `vnpy/ai` 均不得引入 Qt（由 `tests/test_web_no_qt.py` 扩展保证）。
7. AI 相关依赖放入 `pyproject.toml` 的可选 `ai` 分组；`pip install -e ".[alpha,web]"` 不装 AI 依赖也能正常启动 Web。
8. 运行时目录统一通过 `vnpy.trader.utility.get_folder_path` / `vnpy.web.core.paths` 解析，不硬编码路径。

### 1.4 与既有 Web 规格的关系

- 既有规格阶段 A（V1.1 可信研究平台）已交付「数据管理 → 策略管理 → 回测 → 回测记录」主路径，AI 助手是**其上的增强层**，不改动既有页面的主流程语义。
- AI 助手的写入路径**必须复用**既有服务函数（`strategy_service.write_source` / `create_strategy`、`backtest_service.start`），不另建一套写盘与回测逻辑，避免安全策略分叉。
- 既有规格 §3.2 的 B1–B14 缺陷修复已使回测异常上抛、信号查找建索引，AI 迭代所依赖的「错误可见」与「性能可接受」两个前提已满足（见 §3.3）。

---

## 2. Goals / Non-Goals

### 2.1 Goals

1. **数据可读**：AI 能回答「我的数据有什么、缺什么、能不能支撑这个回测区间」，且答案来自实际计算而非模型臆测。
2. **代码可审**：AI 生成的代码在用户确认前**不进入策略目录**，用户能看到完整 diff 与 AST 检查结果。
3. **结果可复现**：每轮会话、每次工具调用、每份生成代码都归档并带 hash，可回溯「这个结论由哪段代码、哪次回测支撑」。
4. **失败可见**：AI 触发的回测失败时，AI 拿到的是 `error` + `logs` + 数据覆盖率，而不是「success 但指标全 0」。
5. **双前端复用**：同一套工具逻辑同时服务 Web 内置面板与 MCP Server，行为完全一致。
6. **可独立测试**：不配置 LLM 的环境下，工具层、画像层、proposal 流程、审计归档均可单测。

### 2.2 Non-Goals

- 不做实盘下单、不做实盘风控、不让 AI 参与任何真实委托。
- 不做自动因子挖掘与自动信号落盘（阶段 3 之前）。
- 不做模型微调、不做本地推理部署的运维方案（仅通过 `base_url` 兼容）。
- 不引入 LangChain / LlamaIndex 等重型 Agent 框架。
- 不做多用户之间的记忆共享，不做跨用户的知识库检索。
- 不替换既有策略编辑页与回测页，AI 面板是增强而非替代。

---

## 3. 现状基线（2026-12-17）

### 3.1 已具备且必须复用

| 资产 | 路径 | 复用方式 |
| --- | --- | --- |
| AST 安全闸门 | [vnpy/web/security/ast_guard.py](../../vnpy/web/security/ast_guard.py) | AI 生成代码的**唯一**合法性判据，不新写一套检查 |
| 策略注册与反射 | [vnpy/strategy_manager/engine.py](../../vnpy/strategy_manager/engine.py) | `read_source` / `write_source` / `create_strategy_file` / `register_strategy` / `get_strategy_parameters` / `validate_setting` |
| 回测调度 | [vnpy/web/services/backtest_service.py](../../vnpy/web/services/backtest_service.py) | `BacktestService.start` + `build_request`，天然具备子进程隔离、并发槽、超时、取消 |
| 回测归档 | [vnpy/strategy_manager/recorder.py](../../vnpy/strategy_manager/recorder.py) | `meta.json` 已含 `source` / `source_hash` / `data_hash`，AI 结论可锚定到具体 run |
| 数据读写 | [vnpy/web/services/lab_service.py](../../vnpy/web/services/lab_service.py) | `list_overview` / `list_bars` / `load_bars` / `get_contracts` / `list_signals` |
| 存储体系 | [vnpy/alpha/lab.py](../../vnpy/alpha/lab.py) | parquet 布局、合约参数、信号文件 |
| 事件广播 | [vnpy/web/bridge/hub.py](../../vnpy/web/bridge/hub.py) | 需扩展「按用户定向广播」（见 §4.3 B6） |
| 鉴权与隔离 | [vnpy/web/security/deps.py](../../vnpy/web/security/deps.py)、[vnpy/web/core/paths.py](../../vnpy/web/core/paths.py) | AI 路由沿用 `get_current_user`，工具层按 `user_id` 隔离 |

### 3.2 现存缺口（本次要补的）

| ID | 缺口 | 影响 |
| --- | --- | --- |
| C1 | 无数据画像层 | AI 无法回答「数据够不够」，只能靠用户口述或全量喂数据 |
| C2 | 无受控工具层 | 缺少「工具定义 / 参数 schema / 结果结构 / 只读分级」的统一抽象，两端复用无从谈起 |
| C3 | 无 Agent 循环 | 无 OpenAI 兼容协议的工具调用循环，无法让模型驱动工具 |
| C4 | 无会话归档 | AI 的推理链、工具调用、生成代码没有留痕，不可复现、不可审计 |
| C5 | 无 AST 审计 | 知道代码是否安全，但不知道「这段代码是谁、哪一轮生成的、通过了还是被拒」 |
| C6 | 无 proposal（待确认区）机制 | AI 生成代码若直接落盘，违反「逐次人工确认」约束 |
| C7 | `EventHub.broadcast` 无用户维度 | AI 面板的流式输出若走现广播会串到其他用户 |
| C8 | 回测产物不含策略日志 | `stats.json` 无 `logs`，AI 迭代拿不到策略内部日志，违反「失败可见」目标 |
| C9 | 无 MCP Server | 外部 Agent 无法复用平台工具 |
| C10 | AI 依赖未做可选化隔离 | `pyproject.toml` 无 `ai` 分组 |

### 3.3 已修复的既有风险（本规格依赖其已成立）

- **回测假成功**：回放期异常已上抛（[vnpy/alpha/strategy/backtesting.py](../../vnpy/alpha/strategy/backtesting.py) `run_backtesting`），记录器将失败 run 标记 `failed` 并写入 `error`。AI 依赖此语义判断成败。
- **信号查找性能**：信号表已按 `datetime` 建索引（`build_signal_index`），AI 多轮回测不会因全表过滤而放大耗时。
- **回测无行情仍标成功**：空区间直接失败。

> 这三项若被回退，AI 迭代结论将不可信。相关回归用例位于 `tests/test_backtest_reliability.py`，修改引擎时必须保持全绿。

---

## 4. 阶段交付

### 阶段 0 — 基础层（不依赖大模型）

**目标**：把工具契约、数据画像、proposal 闸门、审计归档做成可单测的确定性模块。

#### A1. 包结构与依赖可选化

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| A1.1 新增 `vnpy/ai` 包 | 工具层、画像、Agent、审计、会话归档、MCP 全部收敛在此包，不散落到 `vnpy/web` | `vnpy/ai/**` | `vnpy/ai` 不 import 任何 Qt 模块 |
| A1.2 新增 `ai` 可选依赖组 | `mcp`（MCP Python SDK）；LLM 调用用既有 `requests`；不引入 LangChain | `pyproject.toml` | `pip install -e ".[alpha,web]"` 不含 `mcp`，Web 正常启动 |
| A1.3 惰性导入 | `vnpy/web` 仅在调用 AI 接口时导入 `vnpy.ai`；未装 `ai` 依赖时 AI 接口返回 503 + 中文提示 | `vnpy/web/ai/*` | 未装 `mcp` 时非 AI 页面全部正常 |
| A1.4 无 Qt 守卫扩展 | `tests/test_web_no_qt.py` 扫描范围扩到 `vnpy/ai` | `tests/test_web_no_qt.py` | 扫描含 `vnpy/ai` 时全绿 |

#### A2. 工具契约层（Tool Registry）

统一抽象，是双前端复用的前提。

| 字段 | 说明 |
| --- | --- |
| `name` | 工具名，`snake_case`，全局唯一 |
| `description` | 面向模型的自然语言描述，需写清何时调用、返回什么 |
| `parameters` | JSON Schema（object），供模型结构化调用 |
| `handler` | 同步或异步执行体，入参为已校验的 dict |
| `access` | `read` / `write` 两级；`write` 工具在 UI 上必须二次确认 |
| `danger` | `none` / `confirm_required`，`confirm_required` 的工具统一走 proposal 流程 |
| `timeout` | 单次执行上限，超时中止并回报错误 |

- 工具参数用 pydantic 模型定义，registry 自动转 JSON Schema（避免手写 schema 与代码不同步）。
- 工具异常统一封装为 `ToolError(code, message, detail)`，**不把 traceback 直接喂给模型**，只回传可读中文摘要与结构化细节。
- registry 提供 `list_specs()`（返回给前端展示与 MCP 声明）与 `invoke(name, args, user_ctx)`。

#### A3. 数据画像层

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| A3.1 覆盖率 | 统计每个合约在区间内的实际 bar 数、期望 bar 数、覆盖率；日线按交易日历近似，分钟线按区间内自然分钟数近似 | `vnpy/ai/profiling.py` | 单测覆盖区间完整、缺失、部分缺失 |
| A3.2 缺口定位 | 输出连续缺失区间列表（起止时间、缺失根数） | 同上 | 单测断言缺口边界 |
| A3.3 价格与成交统计 | min/max/均值/分位、日波动率、成交量均值、成交额均值 | 同上 | 单测数值与构造数据一致 |
| A3.4 停牌/无效识别 | 全零价或缺失价标记为无效 bar 计数 | 同上 | 单测断言无效根数 |
| A3.5 多周期可用性 | 判断区间内能否聚合出 `5m/15m/1h`，缺分钟数据时明确报告不可下拆 | 同上 | 与 `lab_service.parse_interval` 语义一致 |
| A3.6 合约参数检查 | 复用 `backtest_service.validate_contract_settings` 的判定口径，报告缺失/不完整的合约 | 同上 | 与回测前置校验结论一致 |
| A3.7 画像 JSON 契约 | 固定 schema，前端与模型共用；字段含 `coverage` / `gaps` / `stats` / `usable_periods` / `contract_issues` | 同上 | schema 快照测试 |

> 画像计算只读 parquet，禁止触发回测；大数据量时对行数与时间跨度设上限并回报「已截断」。

#### A4. 只读工具集（P0 交付的最小工具面）

| 工具 | access | 说明 |
| --- | --- | --- |
| `list_labs` | read | 列出当前用户可用的 lab 目录 |
| `list_contracts` | read | 列出 lab 内合约、可用周期、区间 |
| `profile_data` | read | 调用画像层，返回覆盖率/缺口/统计 |
| `list_signals` | read | 列出可用信号文件 |
| `list_strategies` | read | 列出策略注册表 |
| `read_strategy_source` | read | 读取某个策略源码 |
| `list_backtest_runs` | read | 列出回测记录（含状态与核心指标） |
| `get_backtest_result` | read | 读取某次 run 的 stats / daily / error |

#### A5. Proposal（待确认区）与审计

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| A5.1 暂存目录 | 生成物落在 `<user_root>/ai_sessions/<session_id>/proposals/<proposal_id>/`，**不写入 `strategies/`** | `vnpy/ai/proposal.py` | 未确认时 `strategies/` 无新文件 |
| A5.2 生成即校验 | 写入暂存区**之前**先过 `ast_guard.check_strategy_source`，违规直接拒绝并回报违规明细 | 同上 | 违规代码不落盘 |
| A5.3 提案对象 | 记录 `proposal_id` / `session_id` / `kind`（`create_strategy` / `update_source`）/ `target_name` / `source` / `source_hash` / `ast_ok` / `violations` / `diff_summary` / `status` | 同上 | 可查询、可审批 |
| A5.4 审批语义 | `approved` → 调用既有 `strategy_service.create_strategy` / `write_source`（**该函数会再次 AST 校验**）；`rejected` → 删除暂存物并记录原因 | `vnpy/web/ai/services/ai_service.py` | 审批后策略出现在注册表；拒绝后策略目录无残留 |
| A5.5 AST 审计留痕 | 每次生成与每次审批的校验结果（通过/违规列表）写入会话归档 | `vnpy/ai/audit.py` | 审计文件含规则名与行号 |
| A5.6 会话归档 | `<user_root>/ai_sessions/<session_id>/` 下落 `meta.json` / `messages.jsonl` / `tools.jsonl` / `proposals/` / `code_hashes.json` | `vnpy/ai/session.py` | 归档内容可回放 |

#### A6. 回测产物补日志（修复 C8）

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| A6.1 落盘策略日志 | 回测结束时把 `engine.logs` 写入 `logs.txt`，并在 `stats.json`/meta 中带 `log_count` | `vnpy/strategy_manager/recorder.py`、`engine.py` | run 目录含 `logs.txt`；失败 run 也有日志 |
| A6.2 读取接口 | `get_backtest_result` 工具与前端详情页可读 `logs.txt` | `vnpy/web/routers/backtest_router.py` | 接口返回日志行数与内容（分页/截断） |
| A6.3 失败摘要 | 失败 run 额外给出 `error` 首行摘要与最后 N 条日志 | `vnpy/ai/profiling.py` 或结果组装处 | AI 拿到的是可诊断信息，不是空壳 |

> 改动 `recorder.py` 属既有归档格式变更，需同步 `web-v1.1-research-platform-spec.md` §3.3 与 `docs/community/app/web_interface.md`。

**阶段 0 DoD**

- [ ] `vnpy/ai` 可导入，无 Qt 依赖，`ruff check` 与 `mypy vnpy` 通过。
- [ ] 画像层与工具层有独立单测，覆盖完整/缺失/无效数据三类样本。
- [ ] proposal 流程端到端单测：生成 → AST 违规被拒 → 合规生成 → 审批落盘 → 注册表可见。
- [ ] 会话归档目录结构与 schema 有测试固定。
- [ ] `pip install -e ".[alpha,web]"`（不含 `ai`）下 Web 全部既有测试通过。

---

### 阶段 1 — Agent 循环与 Web 面板

**目标**：接上模型，让 AI 在受控工具集的驱动下完成「画像 → 写策略 → 触发回测 → 解读」。

#### B1. 模型接入层（OpenAI 兼容）

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| B1.1 配置项 | `ai.base_url` / `ai.api_key` / `ai.model` / `ai.timeout` / `ai.max_steps` / `ai.temperature`，均从**用户级**配置文件读取 | `vnpy/ai/config.py` | 配置缺失时 AI 接口返回明确中文提示，不崩溃 |
| B1.2 凭据存储 | `api_key` 存于 `<user_root>/ai_setting.json`，文件权限 600；**不写入**全局 `vntrader_setting.json`，不进入日志与归档 | `vnpy/ai/config.py` | 日志与归档中检索不到 key |
| B1.3 客户端 | 基于 `requests` 的 `chat/completions` 调用，支持 `tools` 字段与 `tool_choice`；`base_url` 可指向任意 OpenAI 兼容服务 | `vnpy/ai/llm.py` | 单测用假 transport 验证请求体与工具声明 |
| B1.4 异步化 | 在事件循环中通过 `asyncio.to_thread` 执行，避免阻塞 Web | `vnpy/web/ai/services/ai_service.py` | 长响应不阻塞其他请求 |
| B1.5 错误归一 | 网络失败 / 超时 / 鉴权失败 / 限流 → 结构化中文错误 + 可重试标记 | 同上 | 前端有明确提示，非 500 |

#### B2. Agent 循环

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| B2.1 循环骨架 | 消息 → 模型 → 工具调用 → 工具结果 → 模型，循环直到无工具调用或达到 `max_steps` | `vnpy/ai/agent.py` | 单测用假模型驱动多轮工具调用 |
| B2.2 步数与预算 | `max_steps` 与总 token 预算双限，超限返回明确终止原因 | 同上 | 达到上限时归档标记 `truncated` |
| B2.3 工具错误回灌 | 工具报错以 `tool` 角色消息回传模型，允许其自纠；连续 N 次失败则终止 | 同上 | 单测覆盖「工具连续失败 → 终止」 |
| B2.4 只读默认 | Agent 只被授予 `read` 工具；`write` 工具仅在用户显式开启「允许 AI 提议修改」后可见，且**执行仍需审批** | 同上 | 默认会话的工具清单不含写工具 |
| B2.5 上下文裁剪 | 保留最近 N 轮完整消息 + 更早轮次摘要，摘要本身由模型生成并归档 | 同上 | 长会话归档含摘要 |

#### B3. 写策略工具链

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| B3.1 生成工具 | `propose_strategy`（新建）/ `propose_strategy_update`（改写已有）：模型产出源码 → AST 校验 → 落暂存区 → 返回 `proposal_id` 与 diff 摘要 | `vnpy/ai/tools/strategy_tools.py` | 违规源码返回违规明细且不落盘 |
| B3.2 回测工具 | `request_backtest`：仅在用户**审批后**调用；调用 `backtest_service.start`（子进程），返回 `task_id` | `vnpy/ai/tools/backtest_tools.py` | 未审批时该工具不可见/不可执行 |
| B3.3 模板提示 | 工具描述与系统提示中内嵌 `AlphaStrategy` 模板、`ast_guard` 的允许 import 清单与调用范式，减少必然被拒的生成 | `vnpy/ai/prompts.py` | 生成代码一次通过率可度量（指标写入归档） |
| B3.4 结果解读 | `get_backtest_result` 读取 stats / daily / logs，组装为「成功率、收益、回撤、成交笔数、失败原因」的稳定结构 | `vnpy/ai/tools/backtest_tools.py` | 失败 run 返回 `error` + 日志尾部，不返回空指标 |

#### B4. Web 侧适配层

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| B4.1 路由 | `/api/ai/sessions`、`/api/ai/sessions/{id}/messages`、`/api/ai/chat`、`/api/ai/proposals`、`/api/ai/proposals/{id}/approve|reject`、`/api/ai/tools`、`/api/ai/settings` | `vnpy/web/ai/routers/ai_router.py` | 全部要求 JWT；跨用户访问返回 404 |
| B4.2 服务层 | 会话生命周期、Agent 调用编排、proposal 审批落地 | `vnpy/web/ai/services/ai_service.py` | 审批走既有 `strategy_service`，不新写写盘逻辑 |
| B4.3 会话隔离 | 一切按 `user_id` 落到 `<user_root>/ai_sessions/`；`lab_name` 仍走 `sanitize_lab_name`，`vt_symbol` 仍走 `validate_vt_symbol` | `vnpy/web/core/paths.py` 增加 `get_user_ai_path` | 路径穿越用例被拒 |
| B4.4 流式输出 | AI 增量输出经 WebSocket 推送 | `vnpy/web/ai/*` + `ws_router` | 见 B6 的定向广播改造 |
| B4.5 未启用提示 | 未配置模型或未安装 `ai` 依赖时，前端展示明确说明与配置指引，而非白屏 | 同上 | 缺依赖时页面可用 |

#### B5. 前端 AI 面板

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| B5.1 页面 | `web/src/views/AiAssistant.vue`：会话列表 + 对话区 + 工具调用折叠视图 + proposal 审批卡片 | `web/src/views/AiAssistant.vue` | 与现有 Element Plus 风格一致 |
| B5.2 状态 | `web/src/stores/ai.ts`：会话、消息、pending 工具、proposal、流式片段 | 同上 | 与既有 store 风格一致 |
| B5.3 审批交互 | proposal 卡片展示 diff 摘要、AST 结果、目标策略；按钮为「应用」「拒绝」；应用前二次确认 | 同上 | 未点击应用时策略目录无变化 |
| B5.4 路由与菜单 | 同步 `web/src/router/index.ts` 与 `web/src/layouts/MainLayout.vue`（菜单顺序变更须与既有规格 §「页面结构」一致） | 两文件 | `vue-tsc` 通过；菜单顺序在规格中登记 |
| B5.5 从既有页面唤起 | 策略编辑页与回测页提供「用 AI 辅助」入口，带上下文（策略名 / 当前回测配置） | `StrategyEditor.vue`、`Backtest.vue` | 唤起后 AI 面板能拿到上下文 |

#### B6. 定向广播（修复 C7）

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| B6.1 hub 扩展 | `EventHub.broadcast_to_user(user_id, message)`，按订阅者所属用户定向投递 | `vnpy/web/bridge/hub.py` | 两用户并发时互不串消息 |
| B6.2 订阅者归属 | `Subscriber` 增加 `user_id` 字段，`ws_router` 建立连接时写入 | `vnpy/web/bridge/hub.py`、`ws_router.py` | 现有 `broadcast` 行为不变（回归） |
| B6.3 AI 通道 | 新增 `ai` 通道，承载流式 token、工具调用、proposal 事件 | `ws_router.py` 的 `VALID_CHANNELS` | 前端可按会话订阅 |

**阶段 1 DoD**

- [ ] 未配置模型时，AI 面板给出可操作提示，其余功能不受影响。
- [ ] 配置模型后，完成「问数据 → 生成策略 → 审批落盘 → 审批回测 → 解读结果」全链路（可用假模型做确定性回归）。
- [ ] AI 生成代码在审批前**不进入** `strategies/`；AST 违规被拒绝且原因可见。
- [ ] AI 触发的回测在独立子进程运行，可取消、可超时；失败时 AI 得到 `error` + 日志。
- [ ] 两用户同时使用 AI 面板，消息与提案互不可见。
- [ ] `ruff check` / `mypy vnpy` / 相关 pytest 全绿；前端 `vue-tsc` 与生产构建通过。

---

### 阶段 2 — MCP Server（双前端落地）

**目标**：把同一套工具以标准 MCP 协议暴露给外部 Agent 客户端。

| 工作项 | 要求 | 主要文件 | 验收 |
| --- | --- | --- | --- |
| C1.1 MCP Server | 基于 `mcp` SDK 的 stdio server，声明与 Web 面板**同一** registry 的工具 | `vnpy/ai/mcp/server.py` | 工具清单与 `list_specs()` 一致 |
| C2.1 用户身份 | 启动参数指定用户目录（`--user-id` / `--user-root`），MCP 侧不提供多用户切换 | `vnpy/ai/mcp/server.py` | 无身份时拒绝启动 |
| C2.2 权限同构 | MCP 侧同样默认只读；写工具走同一 proposal 流程，审批在 Web 面板完成 | 同上 | MCP 客户端无法绕过审批 |
| C2.3 会话映射 | MCP 调用产生的会话与工具调用同样归档，可与 Web 会话对照 | `vnpy/ai/session.py` | 归档含 `client` 字段区分来源 |
| C2.4 错误语义 | MCP 工具错误返回结构化内容，与 Web 侧同码同文 | 同上 | 同一错误在两端文案一致 |
| C2.5 启动入口 | `examples/ai/run_mcp_server.py`，显式打印用法与所需环境变量 | `examples/ai/` | 可独立启动并被客户端连接 |
| C2.6 文档 | MCP 工具清单、配置方式、权限模型写入产品文档 | `docs/community/app/ai_assistant.md` | 文档与实现一致 |

**阶段 2 DoD**

- [ ] MCP 客户端可列出全部工具并完成一次只读调用与一次 proposal 生成。
- [ ] MCP 与 Web 使用同一份工具定义文件，无重复实现。
- [ ] MCP 侧写操作同样无法绕过审批。

---

### 阶段 3 — 增强（延后，需单独立项）

| 工作项 | 说明 | 前置 |
| --- | --- | --- |
| D1 因子/信号生成 | AI 生成因子表达式 → 计算 → 人工确认后保存信号文件 → 回测使用该信号 | 阶段 1；需先定义因子 DSL 与安全求值边界 |
| D2 参数优化编排 | AI 依据画像与首轮结果建议参数空间 → 调度 `BacktestService.start_optimization` → 汇总排名 | 阶段 1；需明确过拟合提示口径 |
| D3 成本与配额 | 统计 token 消耗、调用次数、单用户日配额 | 阶段 1 |
| D4 记忆与知识沉淀 | 用户级策略偏好、常用指标口径沉淀为可检索笔记 | 阶段 1；需评估噪声与隐私边界 |

---

## 5. 跨切面要求

### 5.1 安全

- **权限分级**：工具分 `read` / `write`；`write` 全部 `danger=confirm_required`，执行路径唯一（proposal → 审批 → 既有服务函数）。
- **AST 闸门唯一**：`vnpy/web/security/ast_guard` 是唯一合法性判据。AI 侧只能调用，不能替换或放宽；AI 不得修改 `ALLOWED_IMPORTS` / `FORBIDDEN_*`。
- **凭据保护**：API key 落在用户级文件（0600），不进日志、不进归档、不进异常消息。
- **实盘隔离**：AI 工具集中不存在下单类工具；`trading_router` 不被 AI 层引用；`VNPY_WEB_TRADING_ENABLED` 与 AI 无耦合。
- **路径安全**：`lab_name` 走 `sanitize_lab_name`，`vt_symbol` 走 `validate_vt_symbol`，AI 生成的标识符一律先过校验再拼路径。
- **提示注入**：工具返回内容视为不可信数据，注入到模型上下文时用明确分隔标记；模型输出不得直接作为文件路径或 shell 参数。

### 5.2 成本与性能

- 单次会话有步数上限与 token 预算（§B2.2），避免失控循环。
- 画像层对行数/时间跨度设上限并在结果中标注截断。
- 回测沿用既有并发槽（默认 `max_concurrent_backtests=2`），AI 不绕过排队；会话内多次回测需串行等待，避免占用全部槽位。
- LLM 调用在 asyncio 侧走线程池，不阻塞 Web 事件循环。

### 5.3 测试

| 类型 | 要求 |
| --- | --- |
| 单元 | 画像层、工具 registry、proposal 闸门、审计、会话归档各有用例 |
| 集成 | `TestClient` 驱动 AI 路由；假模型（stub transport）驱动完整 Agent 循环 |
| 安全 | AST 违规代码被拒；跨用户访问 404；路径穿越被拒；key 不出现在归档中 |
| 回测相关 | AI 触发的回测必须经子进程；取消/超时/失败三态可辨 |
| 回归 | 既有 `tests/` 全绿；`vnpy/web` 与 `vnpy/ai` 无 Qt import |
| 禁止 | 用「AI 说成功」代替真实回测断言 |

### 5.4 可观测性

- 会话归档即审计日志：`messages.jsonl`（模型交互）、`tools.jsonl`（工具调用与耗时）、`code_hashes.json`（生成代码 hash）。
- 归档写入需复用 `recorder.write_json` 的原子写思路，避免服务中断产生半截文件。
- 服务重启后遗留的 `running` 会话标记为中断（与回测 run 的 `recover_stale_runs` 语义一致）。

### 5.5 文档同步

改动行为时同步：

1. 本规格的状态列与 DoD 勾选。
2. `docs/community/app/ai_assistant.md`（新建）：功能说明、配置方式、工具清单、权限模型、常见问题。
3. `docs/community/app/index.rst` 登记新文档。
4. `docs/community/app/web_interface.md`：AI 面板加入后的页面结构与菜单顺序。
5. `AGENTS.md`：`vnpy/ai` 加入项目结构表，`ai` 可选依赖组加入安装说明。
6. `web-v1.1-research-platform-spec.md`：涉及回测归档格式变更（A6）时同步 §3.3。

### 5.6 前端体验底线

- AI 输出中的结论必须可点击回到依据（run 记录、策略源码、画像报告）。
- 流式输出可中断；中断后已归档内容不回滚。
- 失败必须有中文原因，且区分「模型不可用」「工具失败」「审批被拒」「回测失败」。
- 不要求用户理解 `base_url`/`model` 等字段，配置页需给默认值与说明。

---

## 6. 建议实施顺序（给后续会话）

按依赖关系推进，不要按页面完成度推进：

1. **立刻可做**：A1（包结构与依赖可选化）、A2（工具契约层）、A6（回测日志落盘）。
2. **随后**：A3（画像层）、A4（只读工具集）——这两项不依赖 LLM，可独立验证。
3. **再后**：A5（proposal 闸门 + 审计 + 会话归档）——这是安全底座，必须在写工具之前。
4. **然后**：B1（模型接入）、B2（Agent 循环）、B3（写策略工具链）。
5. **并行**：B6（定向广播）可与 B1–B3 并行。
6. **最后**：B4/B5（Web 适配与前端面板）、阶段 2（MCP Server）。
7. **延后**：阶段 3 逐项单独立项。

每个工作项完成后：补测试 → 更新本规格状态列 → 再开下一项。

---

## 7. 开放问题（实现前需拍板）

1. **AI 菜单位置**（建议）：放在「回测记录」之后、「全局配置」之前，作为跨流程辅助入口；也可以作为策略管理页内的抽屉。需与既有「菜单顺序固定」约定一并登记。
2. **会话可见范围**：会话默认仅本人可见；是否支持用户主动「导出/分享」会话快照？建议 V1 不做。
3. **模型密钥来源**：默认由用户在设置页填写并本地保存（0600）；是否允许仅用环境变量注入而不落盘？建议两者都支持，环境变量优先。
4. **`max_steps` 与预算默认值**：建议 `max_steps=12`、单会话 token 预算按模型上下文自适应；需在设置页暴露。
5. **MCP 用户绑定方式**：建议启动参数显式指定用户目录，不做运行时切换；与 Web 多租户的隔离口径需在文档中讲清。
6. **画像数据量上限**：百万级 bar 的画像耗时需实测后定阈值；暂定单合约 200 万行、总量 500 万行，超出即截断并标注。
7. **是否允许 AI 读取回测源码快照**（`runs/{id}/source`）：建议允许，只读，且不自动写入当前策略。

---

## 8. 附录：关键路径速查

| 领域 | 路径 |
| --- | --- |
| AI 包根目录 | `vnpy/ai/`（新增） |
| 工具契约层 | `vnpy/ai/tools/registry.py`（新增） |
| 只读工具集 | `vnpy/ai/tools/data_tools.py`、`strategy_tools.py`、`backtest_tools.py`（新增） |
| 数据画像层 | `vnpy/ai/profiling.py`（新增） |
| Proposal 闸门 | `vnpy/ai/proposal.py`（新增） |
| AST 审计 | `vnpy/ai/audit.py`（新增） |
| 会话归档 | `vnpy/ai/session.py`（新增） |
| 模型接入层 | `vnpy/ai/llm.py`、`config.py`（新增） |
| Agent 循环 | `vnpy/ai/agent.py`、`prompts.py`（新增） |
| MCP Server | `vnpy/ai/mcp/server.py`（新增） |
| Web AI 适配层 | `vnpy/web/ai/routers/ai_router.py`、`services/ai_service.py`（新增） |
| 前端 AI 面板 | `web/src/views/AiAssistant.vue`、`web/src/stores/ai.ts`（新增） |
| 智能客服知识库与 prompt | `vnpy/ai/support.py`（新增） |
| 客服只读平台工具 | `vnpy/ai/tools/support_tools.py`（新增） |
| Web 客服适配层 | `vnpy/web/ai/routers/support_router.py`、`services/support_service.py`（新增） |
| 前端全局客服面板 | `web/src/components/SupportAssistant.vue`（新增，挂载于 `MainLayout.vue`） |
| 客服测试 | `tests/test_ai_support.py`（新增） |
| AST 安全闸门 | `vnpy/web/security/ast_guard.py`（只读引用，不得放宽） |
| 回测调度 | `vnpy/web/services/backtest_service.py`（复用） |
| 策略写入服务 | `vnpy/web/services/strategy_service.py`（复用） |
| 回测归档 | `vnpy/strategy_manager/recorder.py`（A6 补日志） |
| 事件广播 | `vnpy/web/bridge/hub.py`（B6 补定向广播） |
| 无 Qt 守卫 | `tests/test_web_no_qt.py`（A1.4 扩展） |
| 既有规格 | `.trae/documents/web-v1.1-research-platform-spec.md` |

---

## 9. 修订记录

| 日期 | 说明 |
| --- | --- |
| 2026-12-17 | 初版：基于代码库分析（AST 闸门、策略管理、回测调度、归档、事件桥现状），确立「数据画像 + 写策略 + 回测闭环」范围，输出阶段 0–3 交付计划、工具契约层设计、proposal 闸门与审计方案 |
| 2026-12-27 | 扩展 AI 智能客服：新增平台 FAQ 知识库与快捷问题、只读平台状态工具（`get_platform_overview`、`list_gateway_status`）、`/api/ai/support/*` 路由与全局悬浮客服面板；未配置模型时使用内置 FAQ 兜底，模型异常时自动回退；客服会话独立归档在 `ai_support/`，保持只读、不参与交易 |
