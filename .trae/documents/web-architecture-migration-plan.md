# VeighNa 桌面 UI → Web 架构改造方案

## Context

当前仓库基于 VeighNa v4.4.0，本地定制了「策略管理 App」（源码在线编辑、参数反射、Alpha 回测、结果归档）与「全局配置选项卡」。现状问题：

1. **必须桌面 GUI**：PySide6 桌面程序，无法在 Linux 服务器上无头运行、无法多用户访问、无法远程操作。
2. **单用户模型**：一个 `.vntrader` 目录、一个 `strategies.json`，多人共用会互相覆盖。
3. **平台调查结论**：项目**并非 Windows-only**——全仓仅 4 处平台相关代码，唯一 Windows 硬依赖是 [qt.py](file:///d:/Code/Python/jupy/vnpy/trader/ui/qt.py#L38-L41) 的 `ctypes.windll`（已用 `if "Windows" in platform.uname()` 包裹）。真正卡住 Linux 的只有 **ta-lib 原生库**（[install.sh](file:///d:/Code/Python/jupy/install.sh#L14-L34) 需源码编译）。`pyproject.toml` classifiers 已声明 Linux/MacOS。

**关键前提（已实测）**：`import vnpy.trader.engine` 不需要 PySide6 即可成功。PySide6/pyqtgraph 依赖仅集中在 3 个目录（`vnpy/trader/ui/`、`vnpy/chart/`、`vnpy/strategy_manager/ui/`），业务层完全解耦。

**目标**：新增 FastAPI + Vue3 Web 前端，**桌面 Qt UI 保留不动**，二者并存。业务逻辑零重写。

**用户已确认**：全量范围（含 K 线图 + 下单）、FastAPI + Uvicorn、Vue3 + Vite 独立工程、Linux + Docker 部署。

---

## 1. 架构

```
浏览器  Vue3 + Vite + TS + Pinia + Element Plus + klinecharts
    │  REST /api/*  +  WebSocket /ws
┌───▼──────────────────────────────────────────────┐
│ vnpy/web/            ← 唯一新增主体              │
│  core/    app 工厂、runtime 单例、paths、errors  │
│  security/ ast_guard(AST白名单)、auth(JWT)      │
│  bridge/  event_bridge(线程→asyncio)、hub、payloads│
│  services/ trading strategy backtest lab settings│
│  routers/  auth trading strategy backtest lab    │
│            settings ws                            │
│  workers/  backtest_worker(spawn 子进程入口)      │
│  schemas/  pydantic DTO + columns(Qt无关列元数据) │
│  static/dist  ← Vue 构建产物                     │
└───┬──────────────────────────────────────────────┘
    │ 直接调用现有函数
┌───▼──────────────────────────────────────────────┐
│ vnpy/trader/engine.py  vnpy/event/                │
│ vnpy/alpha/lab.py      vnpy/alpha/strategy/       │
│ vnpy/strategy_manager/{engine,recorder}.py        │
└────────────────────────────────────────────────────┘
```

**边界**：交易/网关侧保持**单租户**（进程内一个 `MainEngine`）；多用户隔离只覆盖「策略 + 回测 + 行情数据目录」。

---

## 2. 对现有代码的改动（仅 3 处，全部向后兼容）

| 文件 | 改动 | 理由 |
| --- | --- | --- |
| [vnpy/strategy_manager/engine.py](file:///d:/Code/Python/jupy/vnpy/strategy_manager/engine.py#L49) | `__init__` 增加可选参数 `base_path: str \| Path \| None = None`（None 时保持 `get_folder_path("strategy_manager")`）与 `safety_validator: Callable[[str], None] \| None = None`；`main_engine`/`event_engine` 改为可选（当前仅 `super().__init__` 用到，grep 确认无其他引用） | 多用户路径隔离 + 安全校验收口点，子进程回测无需 MainEngine |
| [vnpy/alpha/strategy/backtesting.py](file:///d:/Code/Python/jupy/vnpy/alpha/strategy/backtesting.py#L441) | 新增 `build_chart() -> go.Figure` / `build_performance(benchmark_symbol) -> go.Figure`；原 `show_chart()` 改为 `self.build_chart().show()`（桌面行为不变） | Web 端需要 figure JSON 而非 `fig.show()` |
| [vnpy/trader/utility.py](file:///d:/Code/Python/jupy/vnpy/trader/utility.py#L63) | `_get_trader_dir` 增加 `VNPY_TRADER_DIR` 环境变量支持（未设置则保持现状） | 容器内数据卷路径确定性 |

`get_signal()`（backtesting.py:746）的全表 filter 性能问题作为 P3 阶段的独立小改动处理（按 datetime 建 dict 索引）。

---

## 3. 新增文件清单

### 3.1 后端 `vnpy/web/`（随 wheel 打包）

```
vnpy/web/
├── __init__.py                     导出 create_app
├── server.py                       uvicorn 入口: app = create_app()
├── core/
│   ├── config.py                   WebConfig(BaseModel)：data_root/token_secret/token_ttl/workers
│   ├── app.py                      create_app() + lifespan（启动 Runtime，关闭 main_engine.close()）
│   ├── runtime.py                  Runtime：main_engine/event_engine/hub/strategy_engines(按user缓存)
│   ├── paths.py                    get_user_root/get_user_lab_path（基于 get_folder_path("web")）
│   └── errors.py                   ApiError + install_exception_handlers（StrategyError→400 中文）
├── security/
│   ├── ast_guard.py                AST 白名单校验器（详见 §5）
│   ├── auth.py                     pbkdf2 哈希 + JWT 签发/解码
│   └── deps.py                     get_current_user / get_ws_user
├── schemas/
│   ├── columns.py                  MONITOR_COLUMNS（Qt 无关镜像 ui/widget.py:420-592）
│   ├── trading.py  strategy.py  backtest.py  settings.py  common.py
├── bridge/
│   ├── hub.py                      EventHub：订阅者注册表 + dispatch
│   ├── event_bridge.py             register_general + loop.call_soon_threadsafe
│   └── payloads.py                 事件 → JSON（复用 recorder.to_jsonable）
├── services/
│   ├── trading_service.py          合约/下单/撤单/订阅/五档行情
│   ├── strategy_service.py         策略 CRUD + 源码读写（唯一 AST 校验入口）
│   ├── backtest_service.py         任务调度：spawn 子进程 + mp.Queue 消费
│   ├── lab_service.py              AlphaLab 适配（K线 → klinecharts 结构）
│   └── settings_service.py         全局配置 + 三个「测试连接」（后台线程执行）
├── routers/
│   ├── auth_router.py  trading_router.py  strategy_router.py
│   ├── backtest_router.py  lab_router.py  settings_router.py  ws_router.py
├── workers/
│   └── backtest_worker.py          backtest_worker_entry(payload, queue, stop_event)  模块级函数
└── static/.gitkeep                 Vue 产物落点
```

### 3.2 前端工程 `web/`（仓库根，与 `vnpy/` 并列的独立 JS 工程）

```
web/
├── package.json  vite.config.ts  tsconfig.json  index.html
└── src/
    ├── main.ts  App.vue  router/index.ts
    ├── api/client.ts  api/ws.ts（重连+心跳）  api/types.ts
    ├── stores/auth.ts  monitor.ts  strategy.ts  trading.ts
    ├── views/Login Dashboard Monitor Trading StrategyEditor
    │        Backtest RunDetail Settings ConnectGateway
    └── components/DataTable DepthPanel OrderPanel
             KlineChart.vue(klinecharts) PerformanceChart.vue(plotly.js)
```

- `vite.config.ts`: `build.outDir = '../vnpy/web/static/dist'`，`emptyOutDir: true`；dev proxy 转发 `/api`、`/ws` → `127.0.0.1:8000`
- `.gitignore` 追加 `node_modules/`、`vnpy/web/static/dist/`

### 3.3 Docker

```
docker/web.Dockerfile        multi-stage：node:20-alpine 构建 Vue → python:3.13-slim 运行时
docker/docker-compose.yml    web 服务 + 数据卷 + TZ=Asia/Shanghai
docker/.dockerignore
docker/entrypoint.sh         exec uvicorn vnpy.web.server:app --host 0.0.0.0 --port 8000 --workers 1
```

---

## 4. API 与 WebSocket

### 4.1 REST（鉴权：除 `/api/auth/login`、`/api/health` 外均需 `Authorization: Bearer <JWT>`）

**交易**（`routers/trading_router.py`）

| 方法 | 路径 | 复用 |
| --- | --- | --- |
| GET | `/api/trading/gateways` | `get_all_gateway_names` engine.py:216 |
| GET | `/api/trading/exchanges` | `get_all_exchanges` engine.py:228 |
| GET | `/api/trading/gateways/{name}/default-setting` | `get_default_setting` engine.py:207 |
| POST | `/api/trading/connect` | `MainEngine.connect` engine.py:234 |
| GET | `/api/trading/contracts` `/{vt_symbol}` | `get_all_contracts` engine.py:534 / `get_contract` engine.py:492 |
| GET | `/api/trading/ticks\|orders\|active-orders\|trades\|positions\|accounts\|quotes` | `get_all_*` engine.py:504-552 |
| POST | `/api/trading/order` | `OrderRequest` object.py:321 → `send_order` engine.py:254 |
| POST | `/api/trading/orders/{vt_orderid}/cancel` | `OrderData.create_cancel_request` object.py:143 → `cancel_order` engine.py:266 |
| POST | `/api/trading/orders/cancel-all` | 复刻 ui/widget.py:1026 |
| POST | `/api/trading/subscribe` | `SubscribeRequest` object.py:307 → `subscribe` engine.py:244 |
| POST | `/api/trading/close-position` | 复刻 ui/widget.py:1035 `update_with_cell` 的反向平仓规则 |

**策略**（`routers/strategy_router.py`）：`GET/POST /api/strategies`、`DELETE /api/strategies/{name}`、`GET/PUT /api/strategies/{name}/source`、`POST /api/strategies/{name}/reload`、`GET /api/strategies/{name}/parameters`、`PUT /api/strategies/{name}/setting`、`POST /api/strategies/{name}/validate`、`GET /api/strategies/template`
→ 分别复用 sm/engine.py:93 / :99 / :105 / :132 / :172 / :184 / :262 / :268 / :142 / :294，模板复制 ui/widget.py:427（去 Qt）

**回测**（`routers/backtest_router.py`）

| 方法 | 路径 | 复用 |
| --- | --- | --- |
| POST | `/api/backtests` | 异步 → `run_backtest` sm/engine.py:318（子进程） |
| GET | `/api/backtests/tasks/{task_id}` | 子进程 mp.Queue 转发 |
| POST | `/api/backtests/tasks/{task_id}/cancel` | mp.Event → `should_stop` 回调 |
| GET | `/api/backtests/runs` | `load_index` recorder.py:145 |
| GET | `/api/backtests/runs/{id}` `/stats` `/daily` | `load_run`:190 / `load_stats`:204 / `load_daily`:218 |
| GET | `/api/backtests/runs/{id}/orders` `/trades` | `orders.csv` / `trades.csv` |
| GET | `/api/backtests/runs/{id}/chart` | 新增 `build_chart()` |
| DELETE | `/api/backtests/runs/{id}` | `delete_run` recorder.py:372 |
| POST | `/api/backtests/optimize` | `run_optimization` sm/engine.py:421 |

**数据目录 / 配置**：`GET /api/lab/signals`（`list_all_signals` lab.py:478）、`GET /api/lab/bars`（`load_bar_data` lab.py:96 → klinecharts 结构）、`GET/POST /api/lab/contracts`（`load_contract_setttings` lab.py:379 / `add_contract_setting` lab.py:349）、`GET/PUT /api/settings`（`SETTINGS` setting.py:11 + 前缀分组逻辑 ui/widget.py:1263 + `save_json` utility.py:131）、`POST /api/settings/test/{datafeed|database|email}`（复刻 ui/widget.py:1414/1484/1543，改后台线程执行）

### 4.2 WebSocket `WS /ws?token=<JWT>`

客户端 → 服务端：

```json
{"op":"subscribe","channels":["tick","order","trade","position","account","quote","log"],"symbols":["rb2410.SHFE"]}
{"op":"unsubscribe","channels":["tick"],"symbols":[]}
{"op":"ping","ts":1733800000}
```

服务端 → 客户端：

```json
{"type":"snapshot","channel":"order","rows":[...]}
{"type":"tick","key":"rb2410.SHFE","data":{...}}
{"type":"pong","ts":1733800000}
```

**事件 → 前端表格 upsert 映射**（复用 Monitor 的 `data_key` 语义）

| channel | 主键 | 前端行为 | 枚举列 |
| --- | --- | --- | --- |
| tick | `vt_symbol` | upsert | exchange |
| order | `vt_orderid` | upsert（活动单隐藏行，对齐 ActiveOrderMonitor ui/widget.py:1071） | exchange/type/direction/offset/status |
| position | `vt_positionid` | upsert | exchange/direction |
| account | `vt_accountid` | upsert | – |
| quote | `vt_quoteid` | upsert | exchange/bid_offset/ask_offset/status |
| trade | 无 | 追加（按 tradeid 去重） | exchange/direction/offset |
| log | 无 | 追加（保留最近 N 条） | – |

列定义与中文显示名来自 `schemas/columns.py`（Qt 无关镜像）。**后端不做小数位格式化**（与 Qt 一致），前端按 `contract.pricetick` 用 `get_digits()`(utility.py:175) 处理；时间返回 ISO8601，前端渲染 `HH:MM:SS.mmm`（对齐 TimeCell ui/widget.py:184）。

心跳：服务端 20s 发 ping；客户端 10s 无帧主动 ping；连续 2 次超时 → 指数退避重连（1s→30s）；重连后服务端下发**全量 snapshot**（`OmsEngine.get_all_*`）保证状态一致。

---

## 5. 线程 → asyncio 桥接与 AST 白名单

### 5.1 桥接

```python
class EventBridge:
    def start(self, loop: asyncio.AbstractEventLoop, event_engine: EventEngine) -> None:
        self.loop = loop
        event_engine.register_general(self._on_event)   # event/engine.py:132

    def _on_event(self, event: Event) -> None:           # 运行在 EventEngine 线程
        self.loop.call_soon_threadsafe(self.hub.dispatch, event.type, event.data)
```

要点：
- `register_general` 一次拿到全部事件，`event.type` 前缀 `eTick.` 等在 `dispatch` 内归一化为 channel
- 过滤在 asyncio 侧做：每个 WS 连接独立 `asyncio.Queue` + 独立 `send` 协程，慢客户端只阻塞自己（队列上限 1000，满则丢最旧并计数）
- 限流：tick 每 100ms 合并同 `vt_symbol` 最新帧；log 每 200ms 批量推 20 条；无订阅者直接 return
- 连接建立时先推各 channel snapshot（`OmsEngine.get_all_*`），之后推增量

### 5.2 AST 白名单校验器

位置：`vnpy/web/security/ast_guard.py`（纯 Python，无 Web 依赖，未来可被 MCP/AI 模块复用）。

| 类别 | 规则 |
| --- | --- |
| import 白名单 | 仅允许根模块：`vnpy, numpy, pandas, polars, scipy, sklearn, lightgbm, torch, talib, math, statistics, random, datetime, collections, itertools, functools, abc, copy, enum, dataclasses, decimal, fractions, typing, re, json, csv, bisect, heapq, string` |
| 禁用调用 | `eval, exec, compile, open, input, exit, quit, breakpoint, __import__, globals, locals, vars` |
| 禁用属性 | 所有 `__dunder__`（`__class__` / `__subclasses__` / `__globals__` / `__builtins__` / `__code__` / `__mro__` / `__reduce__` / `__dict__` / `__getattribute__`） |
| 危险模块 | `os` / `sys` / `subprocess` / `socket` / `shutil` / `importlib` / `pickle` / `marshal` / `ctypes` / `multiprocessing` |
| 结构要求 | 必须定义至少一个 `AlphaStrategy` 子类（复用 ui/widget.py:510 `guess_class_name` 的 AST 逻辑） |

错误返回：中文 + 行号 + 规则名，例如 `策略源码不安全：第 3 行禁止导入模块 os（forbidden_import）；第 12 行禁止调用 eval（forbidden_call）`。

**三个入口的集成与取舍**：

| 入口 | 做法 |
| --- | --- |
| Web 新建/保存源码 | `strategy_service.write_source` → **先** `assert_safe(source)` → **再** `engine.write_source()`（内部仍做 `ast.parse`） |
| Web 运行回测 | `backtest_service.start` → 读盘源码 → **再** `assert_safe`（防绕过 API 直接改盘）→ 才 spawn 子进程 |
| `StrategyManagerEngine` 本身 | **不内建**，但通过新增 `safety_validator` 构造参数预留收口点；Web 层构造引擎时注入 `assert_safe`，桌面层不传 → 桌面行为完全不变 |

取舍理由：只在 Web 层做 → 桌面老策略含 `import os` 不会被误杀，且 Web 是唯一不可信入口；内建到引擎 → 桌面行为破坏性变更、需全量回归。「可选参数 + Web 注入」同时获得纵深防御与零回归。

---

## 6. 并发回测隔离

**结论：一个回测 = 一个独立进程（`spawn`）+ 一个 `mp.Queue` + 一个 `mp.Event`。不使用线程池。**

理由：`load_strategy_class`(sm/engine.py:226) 依赖 `sys.path.append` + `importlib.reload`，是**进程级全局状态**，同进程并发必然串味；且项目 memory 硬约束要求「回测必须在独立子进程中运行」。

模块名冲突：子进程独占一个 `StrategyManagerEngine`（`base_path` 指向该用户目录），`sys.path` 追加只发生在该子进程内，一个子进程只加载一个策略 → 用户间/任务间天然不冲突，**无需重命名模块**。

进度与取消：

```python
# vnpy/web/workers/backtest_worker.py  （模块级函数，spawn 可 pickle）
def backtest_worker_entry(payload: dict, queue: mp.Queue, stop_event: mp.Event) -> None:
    ...
    meta = engine.run_backtest(
        ...,
        on_progress=lambda pct, msg: queue.put(("progress", pct, msg)),
        should_stop=lambda: stop_event.is_set(),   # 直接映射 engine.py:333
    )
    queue.put(("done", meta))
```

- 进度：`mp.Queue.put` → 父进程守护线程 `queue.get(timeout=0.2)` → `loop.call_soon_threadsafe` → WS **只推给发起者**
- 取消：`should_stop` 直接读 `mp.Event.is_set()`，与 `BacktestingEngine.stop_requested()`(backtesting.py:80) 的协作式取消语义一致（检查点：数据加载 :146、回放循环 :188）
- 选 `Queue` 而非 `Manager().dict()`：后者每次读写走代理进程，数百次进度上报延迟与开销更高；`Queue` 单生产者单消费者最快，且 `optimize.py:114` 已在用 `get_context("spawn")`，风格一致
- 兜底：父进程 watchdog 默认 2h；取消后 10s 未退出则 `terminate()` → `kill()`
- 结果落盘：子进程内 `run_with_recorder`(recorder.py:390) 直接写用户目录，父进程只收最终 `meta`，无跨进程共享状态

---

## 7. 多用户隔离

```
<data_root>/                       # = get_folder_path("web")，可用 VNPY_WEB_ROOT 覆盖
├── users/<uid>/
│   ├── user.json                  用户名、密码哈希、角色
│   ├── strategy_manager/          # 复用 sm/engine.py:59 的目录结构
│   │   ├── strategies.json
│   │   ├── strategies/<name>.py
│   │   └── runs/index.json + <run_id>/{meta,stats,daily,orders,trades}
│   └── lab/<lab_name>/            # 复用 AlphaLab 目录结构 lab.py:23-36
└── shared/lab/                    # 可选共享行情库（只读挂载）
```

- **全局配置单份**（`SETTINGS` + `vt_setting.json`）：数据服务/数据库/邮件/网关是部署级，且 `SETTINGS` 在 import 期被 `database.py:14` / `logger.py:36` / `engine.py:611` 读取，运行时按请求切换会数据竞争
- **隔离实现**：`StrategyManagerEngine.__init__` 增加可选 `base_path`（3 行改动、零回归）；`strategy_dir`/`setting_path`/`recorder` 已全部由 `base_path` 派生，`BacktestRecorder` 本身已支持 `base_path`(recorder.py:119)
- **每用户一个引擎实例**：`Runtime.strategy_engines` 缓存，同用户写操作用 `asyncio.Lock` 串行化，避免 `strategies.json` 写覆盖
- **`os.chdir` 处理**：`MainEngine.__init__`(engine.py:99) 会 `os.chdir(TRADER_DIR)`；处理方式：① `server.py` 入口先 chdir 到数据卷父目录；② 进程内只创建一个 `MainEngine`；③ `_get_trader_dir` 增加 `VNPY_TRADER_DIR` 环境变量支持

---

## 8. 分阶段路线

| 阶段 | 交付物 | 涉及文件 | 验收标准 |
| --- | --- | --- | --- |
| **P0 地基** | FastAPI 骨架、健康检查、JWT 登录、目录/配置、`vnpy/web/` 全量空壳 | `web/core/*`、`web/security/auth.py`、`web/routers/auth_router.py`、pyproject 新增 `web` 可选依赖组 | `uvicorn vnpy.web.server:app` 启动；`/api/health` 200；`ruff check .` + `mypy vnpy` + `pytest tests -q` 全绿 |
| **P1 只读监控** | WS 桥接 + 8 个 Monitor 表格 + REST 快照 | `web/bridge/*`、`web/routers/trading_router.py`、`web/schemas/columns.py`、`web/services/trading_service.py` | 2000 tick/s 单连接无丢帧；断线重连后 snapshot 与断线前一致；`columns.py` 与 `ui/widget.py` headers 一致性测试通过 |
| **P2 策略管理** | 策略 CRUD、源码编辑器、AST 白名单、参数反射 | `web/security/ast_guard.py`、`web/services/strategy_service.py`、`web/routers/strategy_router.py` | 写入 `import os` 的源码返回 400 + 中文提示；桌面 `check_syntax` 行为不变；`tests/test_strategy_manager*.py` 全绿 |
| **P3 回测** | 子进程回测、进度/取消、结果归档、绩效图表 | `web/workers/backtest_worker.py`、`web/services/backtest_service.py`、`web/routers/backtest_router.py`、backtesting.py(+build_chart) | 两个同名策略并发回测互不干扰；取消 2s 内生效；产物目录结构与桌面端一致；chart 返回合法 plotly JSON |
| **P4 交易** | 下单/撤单/全撤、连接网关、订阅、五档行情、K 线图 | `web/services/trading_service.py`、`web/services/lab_service.py`、`web/routers/lab_router.py` | 下单请求体与 `OrderRequest`(object.py:321) 字段一一对应；K 线字段与 `BarData`(object.py:88) 一一对应；**默认只读模式**（`VNPY_WEB_TRADING_ENABLED=0`） |
| **P5 多用户 + Docker** | 用户目录隔离、Dockerfile/compose、时区/locale、非 root、部署文档 | `web/core/paths.py`、sm/engine.py(+base_path)、`docker/*`、docs | 容器内 `get_localzone_name() == "Asia/Shanghai"`；A 用户看不到 B 用户策略；非 root 可写数据卷 |
| **P6 增强** | 参数优化、全局配置测试连接、微信推送 asyncio 化 | `web/routers/settings_router.py`、`web/services/settings_service.py` | 三个「测试连接」不阻塞事件循环；优化任务进度可推送 |

---

## 9. Docker 部署要点

- **多阶段**：stage1 `node:20-alpine` 构建 Vue → stage2 `python:3.13-slim`
- **ta-lib**：Linux 需源码编译（对齐 install.sh:14-28：`wget ta-lib-0.6.4-src.tar.gz` → `./configure --prefix=/usr/local` → `make` → `make install` → `pip install ta-lib==0.6.4`）；用 BuildKit cache mount 缓存 `make` 产物
- **locale/timezone**：`apt install tzdata locales` + `ENV TZ=Asia/Shanghai` + `ln -snf /usr/share/zoneinfo/$TZ /etc/localtime` + `locale-gen zh_CN.GB18030`。`tzlocal.get_localzone_name()`(setting.py:6) 依赖系统时区，容器默认 UTC 会让 K 线时间错 8 小时 → **必须显式设置**
- **workers 必须为 1**：`MainEngine`/`EventEngine`/`OmsEngine` 是进程级单例，多 worker 会导致行情内存状态分裂、WS 事件只到某个 worker
- **非 root**：`useradd -u 1000 -m vnpy`，`/home/vnpy/.vntrader` 与数据卷 chown
- **数据卷**：`vnpy_data:/home/vnpy/.vntrader`（`_get_trader_dir` utility.py:63 在 CWD 无 `.vntrader` 时回落到 `Path.home()`）+ `vnpy_lab:/data/lab` 共享行情
- **compose 环境变量**：`TZ=Asia/Shanghai`、`VNPY_WEB_ROOT`、`VNPY_TRADER_DIR`、`VNPY_WEB_TOKEN_SECRET`、`VNPY_WEB_TRADING_ENABLED=0`

---

## 10. 测试方案

| 测试文件 | 覆盖点 |
| --- | --- |
| `tests/test_web_ast_guard.py` | 白名单正/反例；错误含中文与行号；`assert_safe` 抛 `SafetyError` |
| `tests/test_web_schemas.py` | pydantic 校验（缺字段 422、非法 interval） |
| `tests/test_web_auth.py` | pbkdf2、JWT 签发/解码/过期、无 token → 401 |
| `tests/test_web_api_contract.py` | `TestClient` 打通全部 REST 端点（用 `StrategyManagerEngine.__new__` + `tmp_path` 注入，沿用 tests/test_strategy_manager_ui.py:67 手法）；断言字段名与 `BarData`/`OrderData` 一致 |
| `tests/test_web_ws.py` | `websocket_connect("/ws?token=...")`；subscribe → snapshot；注入假事件 → upsert 帧；ping → pong；未订阅 channel 不推送 |
| `tests/test_web_event_bridge.py` | 线程内 `event_engine.put(Event(EVENT_TICK, tick))` → asyncio 侧收到；tick 限流合并生效 |
| `tests/test_web_backtest_worker.py` | `tmp_path` 隔离下 spawn 子进程回测（复用 tests/test_strategy_manager.py:32 的 `SyntheticLab`）；进度到达；`stop_event` 置位后中止；产物齐全 |
| `tests/test_web_multitenant.py` | 两用户 `strategies.json`/`runs/` 互不可见；`base_path` 参数生效 |
| `tests/test_web_no_qt.py` | **AST 扫描断言 `vnpy/web/` 下无任何模块 import `vnpy.trader.ui` / `vnpy.chart` / `vnpy.strategy_manager.ui`**，保证无 PySide6 也能跑 |
| `tests/test_web_settings.py` | 前缀分组逻辑与 ui/widget.py:1263 一致；未匹配前缀的 key 被丢弃 |

**避开 Qt**：`vnpy/web` 不得 import `vnpy.trader.ui`；`web` 可选依赖组不含 PySide6；Docker 镜像不装 Qt。

---

## 11. 风险登记

| # | 风险 | 影响 | 缓解 |
| --- | --- | --- | --- |
| R1 | **RCE**：Web 开放源码写入 | 服务器沦陷 | AST 白名单 + 写入前/回测前双重校验 + 回测在 spawn 子进程 + 非 root + 容器限制出网 |
| R2 | 多用户串数据 | 数据泄漏 | 用户级 `base_path` 隔离 + `Runtime` 按 user 缓存引擎 + 多租户单测 |
| R3 | 并发回测互相污染（`sys.path`/`importlib.reload`） | 结果错乱 | 一任务一进程；子进程内独占引擎；不用线程池 |
| R4 | tick 广播风暴 | WS 延迟、CPU 打满 | asyncio 侧 100ms 合并 + 无订阅早退 + 每连接独立队列 + 慢客户端丢最旧帧 |
| R5 | 网关平台限制（CTP 仅 Windows 等） | Linux 无法实盘 | 生产拓扑：Windows 跑网关（`vnpy/rpc` RpcServer）+ Linux 跑 Web（RpcClient）；部署文档给出双机方案 |
| R6 | `get_signal()` 全表 filter | 回测耗时随 bar 数放大 | P3 阶段按 datetime 建索引 |
| R7 | `os.chdir`(engine.py:99) + `_get_trader_dir`(utility.py:63) | 路径不确定 | 入口 chdir + 进程内单 MainEngine + `VNPY_TRADER_DIR` 环境变量 |
| R8 | 容器时区/locale（tzlocal） | K 线时间错 8 小时 | Dockerfile 装 tzdata + `ENV TZ` + `locale-gen zh_CN.GB18030`；启动自检断言 |
| R9 | uvicorn 多 worker | 内存状态分裂 | 强制 `--workers 1`；扩展需分离网关进程 |
| R10 | 实盘下单暴露到 Web | 误操作、越权 | 默认 `VNPY_WEB_TRADING_ENABLED=0` 只读；开启需角色鉴权 + 二次确认 + 审计日志 |
| R11 | AST 白名单误杀 | 用户体验 | 白名单常量可扩展；错误明确指出规则与行号 |
| R12 | pydantic v2 与既有代码风格冲突 | mypy 报错 | `vnpy/web` 单独 mypy overrides，字段显式标注类型 |
| R13 | 回测子进程 OOM（torch/lightgbm） | 容器被杀 | Docker `mem_limit` + asyncio Semaphore 限并发 + 失败回测按 recorder.py:406 落盘记 `error` |

---

## 12. Critical Files

- [vnpy/strategy_manager/engine.py](file:///d:/Code/Python/jupy/vnpy/strategy_manager/engine.py) — `__init__:49`（+base_path/safety_validator）、`run_backtest:318`（on_progress/should_stop 复用点）、`load_strategy_class:226`（并发污染源）
- [vnpy/trader/engine.py](file:///d:/Code/Python/jupy/vnpy/trader/engine.py) — `MainEngine:81`、`OmsEngine:360`（REST/WS 数据源与下单接口）、`os.chdir` 在 `:99`
- [vnpy/event/engine.py](file:///d:/Code/Python/jupy/vnpy/event/engine.py) — `register_general:132`（线程→asyncio 唯一挂载点）
- [vnpy/trader/ui/widget.py](file:///d:/Code/Python/jupy/vnpy/trader/ui/widget.py) — `:242-592` Monitor 的 data_key/headers（Web 列元数据对照源）、`:916-1063` 下单/撤单/持仓回填规则、`:1232-1626` 全局配置与三个测试连接
- [vnpy/alpha/strategy/backtesting.py](file:///d:/Code/Python/jupy/vnpy/alpha/strategy/backtesting.py) — `run_backtesting:175`、`get_signal:746`、`show_chart:441`、`calculate_statistics:265`
- [vnpy/strategy_manager/recorder.py](file:///d:/Code/Python/jupy/vnpy/strategy_manager/recorder.py) — `to_jsonable:69`（Web 序列化复用）、`load_daily:218`、`delete_run:372`
- [vnpy/trader/utility.py](file:///d:/Code/Python/jupy/vnpy/trader/utility.py) — `_get_trader_dir:63`、`get_folder_path:97`、`save_json:131`、`get_digits:175`
