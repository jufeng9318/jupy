# strategy-run-observability Specification

## Purpose

在策略运行期间持续检查健康状态并生成去重、可确认、可自动解除的告警，只向实例所属用户实时推送，并提供按用户聚合的运维总览，减少人工逐实例巡查与漏报。

## Requirements

### Requirement: 行情停滞告警
系统 SHALL 周期性检测处于 `running` 状态的策略实例，当其超过配置时长未收到 `PAPER` 行情 tick 时产生级别为 `warning`、类型为 `stale_feed` 的告警并记录最近一次收到行情的时间；在收到新的 `PAPER` tick 后 MUST 自动将告警标记为已解除。处于 `paused` 状态时 MUST NOT 因缺少行情产生行情停滞告警。

#### Scenario: 运行中长时间无行情
- **WHEN** 状态为 `running` 的策略实例超过配置的无行情阈值未收到 `PAPER` tick
- **THEN** 系统为该实例创建状态为 `active`、级别为 `warning`、类型为 `stale_feed` 的告警，说明中包含最近一次收到行情的时间

#### Scenario: 新行情到达后自动解除
- **WHEN** 已存在 `stale_feed` 告警的实例收到新的 `PAPER` tick
- **THEN** 该告警状态变为 `resolved` 并记录解除时间；若后续再次超时，系统创建新的告警记录

#### Scenario: 暂停状态不产生行情停滞告警
- **WHEN** 状态为 `paused` 的实例长时间未收到 `PAPER` tick
- **THEN** 系统 MUST NOT 创建 `stale_feed` 告警

### Requirement: 活动委托滞留告警
系统 SHALL 检测处于活动状态（提交中、未成交、部分成交）的实例委托，当同一委托保持活动超过配置时长时产生级别为 `warning`、类型为 `stale_order` 的告警并在证据中包含委托号；委托成交、撤销或实例停止后 MUST 自动解除。

#### Scenario: 委托长时间未成交或撤销
- **WHEN** 实例的一笔活动委托持续时间超过配置阈值
- **THEN** 系统创建包含该委托号的 `stale_order` 告警

#### Scenario: 委托结束后解除
- **WHEN** 被滞留告警的委托变为已成交、已撤销或已拒绝
- **THEN** 对应的 `stale_order` 告警状态变为 `resolved`

### Requirement: 源码漂移告警
系统 SHALL 为非 `created` 状态的策略实例确定基准源码哈希（存在交接来源时取回测记录的 `source_hash`，否则取最近一次启动时的源码快照哈希），当策略当前源码哈希与基准不一致时产生级别为 `warning`、类型为 `source_drift` 的告警并记录两个哈希值，源码恢复一致后 MUST 自动解除。

#### Scenario: 运行期间修改策略源码
- **WHEN** 策略实例运行期间策略源码被保存修改，当前源码哈希不再等于基准源码哈希
- **THEN** 系统为该实例创建包含当前哈希与基准哈希的 `source_drift` 告警

#### Scenario: 源码恢复一致后解除
- **WHEN** 策略源码恢复为与基准哈希一致的内容
- **THEN** 该实例的 `source_drift` 告警状态变为 `resolved`

#### Scenario: 无交接来源的实例重启后更新基准
- **WHEN** 没有回测交接来源的已停止实例在源码修改后重新启动
- **THEN** 系统以启动时的当前源码哈希作为新基准，不因修改前的旧基准产生 `source_drift` 告警

### Requirement: 对账差异与账本异常告警
系统 SHALL 周期性对存在运行历史的实例执行策略级对账，当出现非零合约差额或模拟盘账本一致性异常时产生级别为 `warning`、类型为 `reconciliation_diff` 的告警并在证据中列出差额合约与数量；对账差异消失且账本无异常后 MUST 自动解除。告警说明 MUST 提示模拟盘为共享账户，差异可能来自同账户其它策略或手动持仓。

#### Scenario: 策略级对账出现差额
- **WHEN** 实例的策略级对账存在非零合约差额或模拟盘账本一致性检查返回异常
- **THEN** 系统创建 `reconciliation_diff` 告警，证据包含存在差异的合约、策略持仓、模拟盘持仓与差额

#### Scenario: 对账恢复正常后解除
- **WHEN** 后续检查中所有合约差额为零且模拟盘账本一致性检查无异常
- **THEN** 该实例的 `reconciliation_diff` 告警状态变为 `resolved`

### Requirement: 风控拒单集中告警
系统 SHALL 统计策略实例在滑动时间窗口内的风控拒单次数，当次数达到配置阈值时产生级别为 `warning`、类型为 `risk_rejection` 的告警，证据包含窗口内拒单次数与涉及的规则名称；窗口内拒单次数回落到阈值以下后 MUST 自动解除。

#### Scenario: 拒单次数达到阈值
- **WHEN** 实例在配置时间窗口内的风控拒单次数达到或超过配置阈值
- **THEN** 系统创建 `risk_rejection` 告警，说明中包含拒单次数与涉及的风控规则

#### Scenario: 拒单回落后解除
- **WHEN** 随时间推移窗口内拒单次数低于配置阈值
- **THEN** 该 `risk_rejection` 告警状态变为 `resolved`

### Requirement: 当日亏损临近预警
系统 SHALL 在实例启用当日亏损上限且当日亏损达到该上限的配置预警比例时，产生级别为 `warning`、类型为 `daily_loss_warning` 的告警；当实例进入 `risk_stopped`、已停止或当日亏损回升到预警线以上时 MUST 自动解除。

#### Scenario: 当日亏损接近限额
- **WHEN** 实例当日亏损达到当日亏损上限的预警比例（例如 80%）但尚未触发风控停机
- **THEN** 系统创建 `daily_loss_warning` 告警，说明中包含当前当日盈亏与亏损上限

#### Scenario: 触发风控停机后解除
- **WHEN** 实例因当日亏损达到上限而进入 `risk_stopped`
- **THEN** 对应的 `daily_loss_warning` 告警状态变为 `resolved`，不再重复产生当日亏损预警

#### Scenario: 未启用当日亏损上限不预警
- **WHEN** 实例的当日亏损上限为 0
- **THEN** 系统 MUST NOT 产生 `daily_loss_warning` 告警

### Requirement: 告警去重、确认与自动解除
系统 SHALL 为每条监控告警分配唯一标识并记录类型、级别、状态（`active`/`resolved`）、创建时间与证据；同一条件持续存在期间 MUST NOT 重复创建同类型同对象的活动告警；具备写权限的操作者可确认告警并记录确认人与时间；实例离开活动状态（变为 `stopped`、`risk_stopped`、`error`、`interrupted`）或被删除时，其全部活动监控告警 MUST 自动标记为 `resolved`。已确认告警在条件未解除前 MUST 保持已确认状态且不重复生成。

#### Scenario: 持续异常不重复生成告警
- **WHEN** 同一异常条件在多个检查周期内持续存在
- **THEN** 系统保持该告警为单条活动记录，不追加新的同条件告警

#### Scenario: 操作者确认告警
- **WHEN** 具备写权限的操作者确认一条活动告警
- **THEN** 该告警记录确认人与确认时间，状态保持 `active` 且不再重复生成同条件告警；只读角色尝试确认 MUST 返回 403

#### Scenario: 实例停止后自动解除活动告警
- **WHEN** 实例被停止、因风控停机、发生回调异常、被中断或被删除
- **THEN** 该实例全部活动监控告警状态变为 `resolved` 并记录解除时间

### Requirement: 告警仅向所属用户实时推送与持久化
系统 SHALL 在监控告警创建、确认与解除时，通过按用户定向推送向实例所属用户发送类型为 `strategy_run_alert` 的 WebSocket 消息，消息数据包含实例标识、告警标识、类型、级别、状态与说明；其他用户 MUST NOT 收到该消息。告警记录 MUST 持久化到实例记录并在服务重启后保留活动与确认状态。

#### Scenario: 所属用户收到实时告警
- **WHEN** 实例所属用户保持 WebSocket 连接且该实例产生新告警
- **THEN** 该用户收到 `strategy_run_alert` 消息，内容与告警记录一致

#### Scenario: 其他用户不接收告警
- **WHEN** 用户 A 的实例产生告警且用户 B 保持 WebSocket 连接
- **THEN** 用户 B MUST NOT 收到该告警消息，也无法通过任何接口读取用户 A 的实例告警

#### Scenario: 服务重启后告警状态保留
- **WHEN** 服务重启后读取实例详情
- **THEN** 重启前的告警记录、状态与确认信息仍然存在，运行中的活动告警可随实例被标记为 `interrupted` 而解除

### Requirement: 运维总览聚合
系统 SHALL 为已登录用户提供本人策略实例的运维总览，按实例返回健康级别（`normal`、`warning`、`error`）、未解除活动告警数量与级别分布、需人工处理的待办分类（`paused`、`interrupted`、`error`、`risk_stopped`）以及最近行情与更新时间；只读角色 MUST 可以查看，且总览 MUST 不包含其他用户的实例。

#### Scenario: 错误与停机实例进入待办
- **WHEN** 用户存在状态为 `error`、`interrupted`、`risk_stopped` 或 `paused` 的实例
- **THEN** 运维总览将该实例列入对应待办分类，健康级别为 `error` 或 `warning`

#### Scenario: 只读角色可查看本人总览
- **WHEN** 角色为 `viewer` 的用户请求运维总览
- **THEN** 系统返回 200，且只包含该用户自己的实例聚合信息

### Requirement: 监控周期与阈值可配置
系统 SHALL 允许部署者配置监控检查间隔（设为 0 时关闭后台自动检查）以及无行情时长、委托滞留时长、拒单统计窗口、拒单阈值与当日亏损预警比例。关闭后台自动检查后 MUST NOT 自动产生新的监控告警，但既有告警仍可查询与确认。

#### Scenario: 关闭后台监控
- **WHEN** 部署配置将监控检查间隔设为 0
- **THEN** 系统不自动产生新的监控告警，且不报错，既有告警查询与确认功能保持可用

#### Scenario: 自定义阈值生效
- **WHEN** 部署配置修改无行情时长阈值并重启服务后实例超过新阈值未收到行情
- **THEN** 系统按新的阈值产生 `stale_feed` 告警
