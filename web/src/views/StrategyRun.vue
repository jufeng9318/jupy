<template>
  <div>
    <el-tabs v-model="pageTab">
      <el-tab-pane label="运行实例" name="runs">
    <el-card shadow="never" class="section">
      <template #header>
        <div class="card-header">
          <span>策略自动运行（模拟盘 PAPER）</span>
          <span class="header-hint">Alpha 策略由模拟盘行情驱动，支持启停、暂停恢复、持仓归因与基础风控</span>
        </div>
      </template>

      <el-alert
        type="info"
        :closable="false"
        class="section"
        title="策略运行在模拟盘 PAPER 上，模拟行情可在交易页推送或由接口写入；紧急停止或断开模拟盘会自动暂停运行中的策略。运行状态通过 WebSocket 定向推送，无需刷新页面。"
      />

      <div v-if="overview" class="overview-bar">
        <el-tag size="small">总实例 {{ overview.summary.total }}</el-tag>
        <el-tag size="small" type="success">运行中 {{ overview.summary.status.running || 0 }}</el-tag>
        <el-tag size="small" type="warning">待处理 {{ totalPending }}</el-tag>
        <el-tag size="small" type="danger">活动告警 {{ totalActiveAlerts }}</el-tag>
        <el-tag size="small" type="danger">健康异常 {{ overview.summary.health.error || 0 }}</el-tag>
        <el-tag v-for="item in overview.runs.filter(run => run.active_alert_count > 0)" :key="item.run_id" size="small" type="warning">
          {{ item.strategy_name }}：{{ item.active_alert_count }} 条告警
        </el-tag>
      </div>

      <div class="toolbar">
        <el-button
          type="primary"
          size="small"
          :disabled="!canOperate"
          @click="openCreate"
        >
          新建运行
        </el-button>
        <el-button size="small" :loading="store.loading" @click="onRefresh">刷新</el-button>
        <span class="header-hint">共 {{ store.runs.length }} 个运行实例</span>
      </div>

      <el-table
        v-loading="store.loading"
        :data="store.runs"
        size="small"
        border
        stripe
        empty-text="暂无策略运行实例"
      >
        <el-table-column prop="strategy_name" label="策略" width="150" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="健康" width="90">
          <template #default="{ row }">
            <el-tag :type="healthType(healthOf(row.run_id))" size="small">
              {{ healthLabel(healthOf(row.run_id)) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="周期 / 合约" min-width="180">
          <template #default="{ row }">
            <span>{{ row.interval }}</span>
            <span class="symbol-text">{{ (row.vt_symbols || []).join('、') }}</span>
          </template>
        </el-table-column>
        <el-table-column label="持仓" width="90">
          <template #default="{ row }">{{ row.positions ? row.positions.length : 0 }}</template>
        </el-table-column>
        <el-table-column label="总盈亏" width="100">
          <template #default="{ row }">
            <span :class="pnlClass(row.total_pnl)">{{ formatNumber(row.total_pnl) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="当日盈亏" width="100">
          <template #default="{ row }">
            <span :class="pnlClass(row.daily_pnl)">{{ formatNumber(row.daily_pnl) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="委托 / 成交" width="110">
          <template #default="{ row }">{{ row.order_count }} / {{ row.trade_count }}</template>
        </el-table-column>
        <el-table-column label="风控拒单" width="90">
          <template #default="{ row }">{{ row.risk_rejection_count }}</template>
        </el-table-column>
        <el-table-column label="活动告警" width="90">
          <template #default="{ row }">
            <el-tag v-if="row.active_alert_count" type="danger" size="small">
              {{ row.active_alert_count }}
            </el-tag>
            <span v-else>0</span>
          </template>
        </el-table-column>
        <el-table-column label="更新时间" width="170">
          <template #default="{ row }">{{ formatTime(row.updated_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="460" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="canOperate && canStart(row.status)"
              link
              type="success"
              size="small"
              :loading="busyId === row.run_id"
              @click="onAction('start', row)"
            >
              启动
            </el-button>
            <el-button
              v-if="canOperate && row.status === 'created'"
              link
              type="primary"
              size="small"
              :loading="busyId === row.run_id"
              @click="openEdit(row)"
            >
              编辑
            </el-button>
            <el-button
              v-if="canOperate"
              link
              type="primary"
              size="small"
              :loading="busyId === row.run_id"
              @click="openClone(row)"
            >
              复制
            </el-button>
            <el-button
              v-if="canOperate && row.status !== 'created'"
              link
              type="warning"
              size="small"
              :loading="busyId === row.run_id"
              @click="onStopWithFlatten(row)"
            >
              收尾平仓
            </el-button>
            <el-button
              v-if="canOperate && row.status === 'running'"
              link
              type="warning"
              size="small"
              :loading="busyId === row.run_id"
              @click="onAction('pause', row)"
            >
              暂停
            </el-button>
            <el-button
              v-if="canOperate && row.status === 'paused'"
              link
              type="success"
              size="small"
              :loading="busyId === row.run_id"
              @click="onAction('resume', row)"
            >
              恢复
            </el-button>
            <el-button
              v-if="canOperate && (row.status === 'running' || row.status === 'paused')"
              link
              type="danger"
              size="small"
              :loading="busyId === row.run_id"
              @click="onAction('stop', row)"
            >
              停止
            </el-button>
            <el-button link type="primary" size="small" @click="openDetail(row.run_id)">详情</el-button>
            <el-button
              v-if="canOperate && !isActive(row.status)"
              link
              type="danger"
              size="small"
              @click="onDelete(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
      </el-tab-pane>

      <el-tab-pane label="上线验收" name="promotion">
        <el-card shadow="never" class="section">
          <template #header>
            <div class="card-header">
              <span>上线验收</span>
              <span class="header-hint">阈值配置、准入检查与验收决定记录</span>
            </div>
          </template>

          <el-form :inline="true" size="small" class="threshold-form">
            <el-form-item label="最低总收益率(%)">
              <el-input v-model="thresholdForm.min_total_return" placeholder="不限制" style="width: 120px" />
            </el-form-item>
            <el-form-item label="最低夏普比率">
              <el-input v-model="thresholdForm.min_sharpe_ratio" placeholder="不限制" style="width: 120px" />
            </el-form-item>
            <el-form-item label="最大回撤上限(%)">
              <el-input v-model="thresholdForm.max_drawdown_percent" placeholder="不限制" style="width: 120px" />
            </el-form-item>
            <el-form-item>
              <el-button @click="loadPromotion">刷新</el-button>
              <el-button
                type="primary"
                :disabled="!canOperate"
                :loading="savingThresholds"
                @click="onSaveThresholds"
              >
                保存阈值
              </el-button>
            </el-form-item>
          </el-form>
          <el-alert
            type="info"
            :closable="false"
            title="阈值按用户维度保存，留空表示不限制；检查项存在失败时仅管理员可在保存验收记录时填写原因豁免，暂缓上线不需要豁免。"
          />

          <div class="toolbar">
            <el-input v-model="promotionFilters.strategy_name" placeholder="策略名称" style="width: 150px" clearable />
            <el-input v-model="promotionFilters.backtest_run_id" placeholder="基准回测 run_id" style="width: 210px" clearable />
            <el-input v-model="promotionFilters.candidate_run_id" placeholder="候选运行实例 run_id" style="width: 210px" clearable />
            <el-button size="small" :loading="promotionStore.loading" @click="loadPromotionRecords">筛选</el-button>
            <el-button size="small" @click="resetPromotionFilters">重置</el-button>
          </div>

          <el-table
            v-loading="promotionStore.loading"
            :data="promotionStore.records"
            size="small"
            border
            stripe
            empty-text="暂无验收记录"
          >
            <el-table-column prop="promotion_id" label="记录号" width="200" />
            <el-table-column prop="strategy_name" label="策略" width="130" />
            <el-table-column label="决定" width="90">
              <template #default="{ row }">
                <el-tag :type="decisionType(row.decision)" size="small">
                  {{ decisionLabel(row.decision) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="目标" width="80">
              <template #default="{ row }">{{ row.target === 'live' ? '实盘' : '模拟盘' }}</template>
            </el-table-column>
            <el-table-column prop="backtest_run_id" label="基准回测" width="190" />
            <el-table-column prop="candidate_run_id" label="候选运行" width="190" />
            <el-table-column label="检查" width="110">
              <template #default="{ row }">
                <span>{{ row.fail_count ?? 0 }} 失败 / {{ row.warn_count ?? 0 }} 警告</span>
              </template>
            </el-table-column>
            <el-table-column label="豁免" width="80">
              <template #default="{ row }">
                <el-tag v-if="row.override_used" type="warning" size="small">已豁免</el-tag>
                <span v-else>-</span>
              </template>
            </el-table-column>
            <el-table-column label="时间" width="170">
              <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column prop="note" label="备注" min-width="180" />
            <el-table-column label="操作" width="80" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="openRecordDetail(row.promotion_id)">详情</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="createVisible" :title="dialogTitle" width="560px">
      <el-form label-width="120px" size="small">
        <el-form-item label="策略">
          <el-select
            v-model="form.strategy_name"
            placeholder="请选择策略"
            :disabled="dialogMode !== 'create'"
            @change="onStrategyChange"
          >
            <el-option
              v-for="item in strategyStore.strategies"
              :key="item.name"
              :label="item.name"
              :value="item.name"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="合约代码">
          <el-input v-model="form.vt_symbols_text" placeholder="多个合约用英文逗号分隔，如 600000.SSE,000001.SZSE" />
        </el-form-item>
        <el-form-item label="K线周期">
          <el-select v-model="form.interval">
            <el-option label="1分钟" value="1m" />
            <el-option label="5分钟" value="5m" />
            <el-option label="15分钟" value="15m" />
            <el-option label="1小时" value="1h" />
          </el-select>
        </el-form-item>
        <el-form-item label="数据目录">
          <el-input v-model="form.lab_name" placeholder="AlphaLab 名称，默认 default" />
        </el-form-item>
        <el-form-item label="信号文件">
          <el-input v-model="form.signal_name" placeholder="可留空" />
        </el-form-item>
        <el-form-item label="策略参数 JSON">
          <el-input v-model="form.setting_text" type="textarea" :rows="3" spellcheck="false" />
        </el-form-item>
        <el-form-item label="单笔数量上限">
          <el-input-number v-model="form.max_order_volume" :min="0" :step="100" controls-position="right" />
          <span class="field-hint">0 表示不限制</span>
        </el-form-item>
        <el-form-item label="总仓上限">
          <el-input-number v-model="form.max_position" :min="0" :step="100" controls-position="right" />
          <span class="field-hint">0 表示不限制</span>
        </el-form-item>
        <el-form-item label="当日亏损上限">
          <el-input-number v-model="form.max_daily_loss" :min="0" :step="100" controls-position="right" />
          <span class="field-hint">0 表示不限制</span>
        </el-form-item>
        <el-form-item label="每分钟下单上限">
          <el-input-number v-model="form.max_orders_per_minute" :min="0" :step="1" controls-position="right" />
          <span class="field-hint">0 表示不限制</span>
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="onCreate">
          {{ dialogMode === 'edit' ? '保存' : dialogMode === 'clone' ? '创建副本' : '创建' }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="detailVisible" title="策略运行详情" width="1080px" top="5vh">
      <template v-if="current">
        <div class="detail-header">
          <div class="detail-tags">
            <el-tag :type="statusType(current.status)" size="small">{{ statusLabel(current.status) }}</el-tag>
            <el-tag :type="current.paper_connected ? 'success' : 'info'" size="small">
              模拟盘{{ current.paper_connected ? '已连接' : '未连接' }}
            </el-tag>
            <span class="detail-name">{{ current.strategy_name }} · {{ current.run_id }}</span>
          </div>
          <div class="detail-actions">
            <el-button
              v-if="canOperate && canStart(current.status)"
              type="success"
              size="small"
              :loading="busyId === current.run_id"
              @click="onAction('start', current)"
            >
              启动
            </el-button>
            <el-button
              v-if="canOperate && current.status === 'running'"
              type="warning"
              size="small"
              :loading="busyId === current.run_id"
              @click="onAction('pause', current)"
            >
              暂停
            </el-button>
            <el-button
              v-if="canOperate && current.status === 'paused'"
              type="success"
              size="small"
              :loading="busyId === current.run_id"
              @click="onAction('resume', current)"
            >
              恢复
            </el-button>
            <el-button
              v-if="canOperate && current.status === 'created'"
              type="primary"
              size="small"
              :loading="busyId === current.run_id"
              @click="openEdit(current)"
            >
              编辑
            </el-button>
            <el-button
              v-if="canOperate"
              size="small"
              :loading="busyId === current.run_id"
              @click="openClone(current)"
            >
              复制
            </el-button>
            <el-button
              v-if="canOperate && (current.status === 'running' || current.status === 'paused')"
              type="danger"
              size="small"
              :loading="busyId === current.run_id"
              @click="onAction('stop', current)"
            >
              停止
            </el-button>
            <el-button
              v-if="canOperate && current.status !== 'created'"
              type="warning"
              size="small"
              :loading="busyId === current.run_id"
              @click="onStopWithFlatten(current)"
            >
              收尾平仓
            </el-button>
            <el-button
              v-if="canOperate"
              type="primary"
              size="small"
              @click="onOpenPromotion(current)"
            >
              上线准入
            </el-button>
            <el-button size="small" @click="refreshDetail">刷新</el-button>
          </div>
        </div>

        <el-alert
          v-if="current.error"
          type="error"
          :closable="false"
          class="detail-alert"
          :title="current.error"
        />

        <el-descriptions :column="4" border size="small" class="detail-section">
          <el-descriptions-item label="策略类">{{ current.class_name }}</el-descriptions-item>
          <el-descriptions-item label="周期">{{ current.interval }}</el-descriptions-item>
          <el-descriptions-item label="合约" :span="2">{{ current.vt_symbols.join('、') }}</el-descriptions-item>
          <el-descriptions-item label="数据目录">{{ current.lab_name }}</el-descriptions-item>
          <el-descriptions-item label="信号文件">{{ current.signal_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="已处理 K 线">{{ current.bars_processed }}</el-descriptions-item>
          <el-descriptions-item label="最近 K 线">{{ formatTime(current.last_bar_time) }}</el-descriptions-item>
          <el-descriptions-item label="已实现盈亏">{{ formatNumber(current.realized_pnl) }}</el-descriptions-item>
          <el-descriptions-item label="浮动盈亏">{{ formatNumber(current.unrealized_pnl) }}</el-descriptions-item>
          <el-descriptions-item label="手续费">{{ formatNumber(current.fees) }}</el-descriptions-item>
          <el-descriptions-item label="总盈亏">{{ formatNumber(current.total_pnl) }}</el-descriptions-item>
          <el-descriptions-item label="当日盈亏">{{ formatNumber(current.daily_pnl) }}</el-descriptions-item>
          <el-descriptions-item label="委托 / 成交">{{ current.order_count }} / {{ current.trade_count }}</el-descriptions-item>
          <el-descriptions-item label="活动委托">{{ current.active_order_count }}</el-descriptions-item>
          <el-descriptions-item label="启动时间">{{ formatTime(current.started_at) || '-' }}</el-descriptions-item>
          <el-descriptions-item label="停止时间">{{ formatTime(current.stopped_at) || '-' }}</el-descriptions-item>
          <el-descriptions-item label="风控限制" :span="4">
            单笔 {{ current.risk.max_order_volume }} / 总仓 {{ current.risk.max_position }} /
            日亏损 {{ current.risk.max_daily_loss }} / 每分钟 {{ current.risk.max_orders_per_minute }} 笔
          </el-descriptions-item>
          <el-descriptions-item label="来源回测">
            {{ current.origin && current.origin.backtest_run_id ? current.origin.backtest_run_id : '-' }}
          </el-descriptions-item>
          <el-descriptions-item label="源码状态">
            <el-tag v-if="current.source_drift" type="warning" size="small">源码漂移</el-tag>
            <span v-else-if="current.current_source_hash">{{ current.current_source_hash.slice(0, 12) }}…</span>
            <span v-else>-</span>
          </el-descriptions-item>
          <el-descriptions-item label="最近行情">{{ formatTime(current.last_tick_at) || '-' }}</el-descriptions-item>
          <el-descriptions-item label="最近验收">
            {{ current.latest_promotion ? `${current.latest_promotion.promotion_id} / ${decisionLabel(current.latest_promotion.decision)}` : '-' }}
          </el-descriptions-item>
        </el-descriptions>

        <div class="detail-section">
          <div class="sub-title">
            <span>活动告警</span>
            <el-tag :type="activeAlerts.length ? 'danger' : 'success'" size="small">
              {{ activeAlerts.length }} 条
            </el-tag>
          </div>
          <el-table
            v-if="activeAlerts.length"
            :data="activeAlerts"
            size="small"
            border
            stripe
            empty-text="暂无活动告警"
          >
            <el-table-column prop="kind" label="类型" width="150" />
            <el-table-column label="级别" width="90">
              <template #default="{ row }">
                <el-tag :type="alertType(row.severity)" size="small">{{ row.severity }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="message" label="内容" min-width="260" />
            <el-table-column label="创建时间" width="170">
              <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="确认" width="120">
              <template #default="{ row }">
                <el-tag v-if="row.acknowledged" type="success" size="small">
                  已确认{{ row.ack_by ? `（${row.ack_by}）` : '' }}
                </el-tag>
                <span v-else>待确认</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="90">
              <template #default="{ row }">
                <el-button
                  v-if="canOperate && !row.acknowledged"
                  link
                  type="primary"
                  size="small"
                  :loading="busyId === current.run_id"
                  @click="onAckAlert(row)"
                >
                  确认
                </el-button>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-else description="暂无活动告警" :image-size="60" />
        </div>

        <div class="detail-section">
          <div class="sub-title">策略持仓</div>
          <el-table :data="current.positions" size="small" border stripe empty-text="暂无持仓">
            <el-table-column prop="vt_symbol" label="合约" width="130" />
            <el-table-column prop="direction" label="方向" width="70" />
            <el-table-column prop="volume" label="数量" width="100" />
            <el-table-column prop="avg_price" label="持仓均价" width="110" />
            <el-table-column prop="last_price" label="最新价" width="110" />
            <el-table-column prop="unrealized_pnl" label="浮动盈亏" width="110" />
            <el-table-column prop="realized_pnl" label="已实现盈亏" width="110" />
          </el-table>
        </div>

        <div class="detail-section">
          <div class="sub-title">
            <span>策略与模拟盘账户对账</span>
            <el-tag
              v-if="reconciliation"
              size="small"
              :type="reconciliation.consistent ? 'success' : 'danger'"
            >
              {{ reconciliation.skipped ? '已跳过' : reconciliation.consistent ? '一致' : '不一致' }}
            </el-tag>
          </div>
          <el-alert
            v-if="reconciliation && reconciliation.skipped"
            type="info"
            :closable="false"
            title="该运行实例已中断，未执行对账"
          />
          <el-alert
            v-for="(item, index) in (reconciliation ? reconciliation.anomalies : [])"
            :key="index"
            type="error"
            :closable="false"
            class="detail-alert"
            :title="item"
          />
          <el-table
            v-if="reconciliation && reconciliation.matches.length"
            :data="reconciliation.matches"
            size="small"
            border
            stripe
          >
            <el-table-column prop="vt_symbol" label="合约" width="130" />
            <el-table-column prop="strategy_volume" label="策略持仓" width="120" />
            <el-table-column prop="paper_volume" label="模拟盘持仓" width="120" />
            <el-table-column prop="diff" label="差额" width="120" />
          </el-table>
        </div>

        <el-tabs v-model="detailTab" class="detail-section">
          <el-tab-pane label="告警" name="alerts">
            <el-table :data="current.alerts || []" size="small" border stripe empty-text="暂无告警">
              <el-table-column prop="time" label="时间" width="190">
                <template #default="{ row }">{{ formatTime(row.time) }}</template>
              </el-table-column>
              <el-table-column label="级别" width="90">
                <template #default="{ row }">
                  <el-tag :type="alertType(row.level)" size="small">{{ row.level }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="message" label="内容" min-width="300" />
            </el-table>
          </el-tab-pane>

          <el-tab-pane label="风控拒单" name="rejections">
            <el-table :data="current.risk_rejections || []" size="small" border stripe empty-text="暂无风控拒单">
              <el-table-column prop="time" label="时间" width="190">
                <template #default="{ row }">{{ formatTime(row.time) }}</template>
              </el-table-column>
              <el-table-column prop="rule" label="规则" width="150" />
              <el-table-column prop="message" label="说明" min-width="260" />
            </el-table>
          </el-tab-pane>

          <el-tab-pane label="日志" name="logs">
            <div class="log-box">
              <div v-for="(item, index) in (current.logs || [])" :key="index" class="log-line">
                <span class="log-time">{{ formatTime(item.time) }}</span>
                <span>{{ item.message }}</span>
              </div>
              <el-empty v-if="!(current.logs || []).length" description="暂无日志" :image-size="60" />
            </div>
          </el-tab-pane>

          <el-tab-pane label="委托与成交" name="orders">
            <div class="sub-title">委托</div>
            <el-table :data="current.orders || []" size="small" border stripe empty-text="暂无委托">
              <el-table-column prop="vt_orderid" label="委托号" width="140" />
              <el-table-column prop="vt_symbol" label="合约" width="120" />
              <el-table-column prop="direction" label="方向" width="70" />
              <el-table-column prop="offset" label="开平" width="70" />
              <el-table-column prop="status" label="状态" width="90" />
              <el-table-column prop="price" label="价格" width="90" />
              <el-table-column prop="volume" label="数量" width="80" />
              <el-table-column prop="traded" label="成交" width="80" />
            </el-table>
            <div class="sub-title">成交</div>
            <el-table :data="current.trades || []" size="small" border stripe empty-text="暂无成交">
              <el-table-column prop="vt_tradeid" label="成交号" width="140" />
              <el-table-column prop="vt_symbol" label="合约" width="120" />
              <el-table-column prop="direction" label="方向" width="70" />
              <el-table-column prop="offset" label="开平" width="70" />
              <el-table-column prop="price" label="价格" width="90" />
              <el-table-column prop="volume" label="数量" width="80" />
              <el-table-column prop="datetime" label="时间" width="180">
                <template #default="{ row }">{{ formatTime(row.datetime) }}</template>
              </el-table-column>
            </el-table>
          </el-tab-pane>
        </el-tabs>
      </template>
    </el-dialog>

    <PromotionDialog
      v-model="promotionVisible"
      :backtest-run-id="promotionContext.backtestRunId"
      :strategy-name="promotionContext.strategyName"
      :candidate-run-id="promotionContext.candidateRunId"
      :candidate-options="store.runs"
      @saved="onPromotionSaved"
    />

    <el-dialog v-model="recordVisible" title="上线验收记录详情" width="860px">
      <template v-if="recordDetail">
        <el-descriptions :column="3" border size="small">
          <el-descriptions-item label="记录号">{{ recordDetail.promotion_id }}</el-descriptions-item>
          <el-descriptions-item label="策略">{{ recordDetail.strategy_name }}</el-descriptions-item>
          <el-descriptions-item label="决定">
            <el-tag :type="decisionType(recordDetail.decision)" size="small">
              {{ decisionLabel(recordDetail.decision) }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="基准回测">{{ recordDetail.backtest_run_id }}</el-descriptions-item>
          <el-descriptions-item label="候选运行">{{ recordDetail.candidate_run_id }}</el-descriptions-item>
          <el-descriptions-item label="目标">
            {{ recordDetail.target === 'live' ? `实盘 ${recordDetail.gateway_name || ''}` : '模拟盘' }}
          </el-descriptions-item>
          <el-descriptions-item label="操作人">{{ recordDetail.operator }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ formatTime(recordDetail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="指纹">
            {{ recordDetail.fingerprint ? `${recordDetail.fingerprint.slice(0, 16)}…` : '-' }}
          </el-descriptions-item>
          <el-descriptions-item label="备注" :span="3">{{ recordDetail.note || '-' }}</el-descriptions-item>
          <el-descriptions-item v-if="recordDetail.override_used" label="管理员豁免" :span="3">
            {{ recordDetail.override?.by }}：{{ recordDetail.override?.reason }}
          </el-descriptions-item>
        </el-descriptions>

        <el-table :data="recordDetail.checks || []" size="small" border stripe class="detail-section">
          <el-table-column prop="title" label="检查项" width="160" />
          <el-table-column label="结果" width="80">
            <template #default="{ row }">
              <el-tag :type="checkStatusType(row.status)" size="small">
                {{ row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="message" label="说明" min-width="240" />
          <el-table-column label="证据" min-width="200">
            <template #default="{ row }">
              <span class="evidence-text">{{ evidenceText(row.evidence) }}</span>
            </template>
          </el-table-column>
        </el-table>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import wsClient, { type WsMessage } from '@/api/ws'
import PromotionDialog from '@/components/PromotionDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { usePromotionStore } from '@/stores/promotion'
import { useStrategyRunStore } from '@/stores/strategyRun'
import { useStrategyStore } from '@/stores/strategy'
import type {
  PromotionRecord,
  StrategyRun,
  StrategyRunMonitorAlert
} from '@/api/types'

type RunAction = 'start' | 'pause' | 'resume' | 'stop'
type DialogMode = 'create' | 'edit' | 'clone'

const route = useRoute()
const auth = useAuthStore()
const store = useStrategyRunStore()
const strategyStore = useStrategyStore()
const promotionStore = usePromotionStore()

const pageTab = ref('runs')
const createVisible = ref(false)
const creating = ref(false)
const dialogMode = ref<DialogMode>('create')
const targetRunId = ref('')
const detailVisible = ref(false)
const detailTab = ref('alerts')
const busyId = ref('')
const promotionVisible = ref(false)
const promotionContext = ref({
  backtestRunId: '',
  strategyName: '',
  candidateRunId: ''
})
const thresholdForm = ref({
  min_total_return: '',
  min_sharpe_ratio: '',
  max_drawdown_percent: ''
})
const savingThresholds = ref(false)
const promotionFilters = ref({
  strategy_name: '',
  backtest_run_id: '',
  candidate_run_id: ''
})
const recordVisible = ref(false)
const recordDetail = ref<PromotionRecord | null>(null)

function emptyForm(): Record<string, any> {
  return {
    strategy_name: '',
    vt_symbols_text: '',
    interval: '1m',
    lab_name: 'default',
    signal_name: '',
    setting_text: '{}',
    max_order_volume: 0,
    max_position: 0,
    max_daily_loss: 0,
    max_orders_per_minute: 0
  }
}

const form = ref<Record<string, any>>(emptyForm())

const current = computed<StrategyRun | null>(() => store.current)
const reconciliation = computed(() => store.reconciliation)
const overview = computed(() => store.overview)
const totalPending = computed<number>(() => {
  if (!overview.value) {
    return 0
  }
  return Object.values(overview.value.pending || {}).reduce((sum, value) => sum + Number(value || 0), 0)
})
const totalActiveAlerts = computed<number>(() => {
  if (!overview.value) {
    return 0
  }
  return (overview.value.runs || []).reduce((sum, item) => sum + Number(item.active_alert_count || 0), 0)
})
const activeAlerts = computed<StrategyRunMonitorAlert[]>(() => {
  if (!current.value) {
    return []
  }
  if (current.value.active_alerts) {
    return current.value.active_alerts
  }
  const items: StrategyRunMonitorAlert[] = Object.values(current.value.monitor_alerts || {})
  return items.filter(item => item.status === 'active')
})
const dialogTitle = computed<string>(() => {
  if (dialogMode.value === 'edit') {
    return '编辑策略运行配置'
  }
  if (dialogMode.value === 'clone') {
    return '复制新建策略运行'
  }
  return '新建策略运行'
})
const canOperate = computed<boolean>(() => {
  const role: string = auth.profile?.role || ''
  return role === 'admin' || role === 'trader'
})

const STATUS_LABELS: Record<string, string> = {
  created: '已创建',
  running: '运行中',
  paused: '已暂停',
  stopped: '已停止',
  risk_stopped: '风控停机',
  error: '异常',
  interrupted: '已中断'
}

const STATUS_TYPES: Record<string, string> = {
  created: 'info',
  running: 'success',
  paused: 'warning',
  stopped: 'info',
  risk_stopped: 'danger',
  error: 'danger',
  interrupted: 'danger'
}

function statusLabel(status: string): string {
  return STATUS_LABELS[status] || status
}

function statusType(status: string): string {
  return STATUS_TYPES[status] || 'info'
}

function alertType(level: string): string {
  if (level === 'error' || level === 'fail') {
    return 'danger'
  }
  if (level === 'warning' || level === 'warn') {
    return 'warning'
  }
  return 'info'
}

function checkStatusType(status: string): string {
  if (status === 'fail') {
    return 'danger'
  }
  if (status === 'warn') {
    return 'warning'
  }
  return 'success'
}

function healthOf(runId: string): string {
  const item = (overview.value?.runs || []).find(run => run.run_id === runId)
  return item ? item.health : ''
}

function healthLabel(health: string): string {
  if (health === 'normal') {
    return '正常'
  }
  if (health === 'warning') {
    return '关注'
  }
  if (health === 'error') {
    return '异常'
  }
  return '-'
}

function healthType(health: string): string {
  if (health === 'normal') {
    return 'success'
  }
  if (health === 'warning') {
    return 'warning'
  }
  if (health === 'error') {
    return 'danger'
  }
  return 'info'
}

function decisionLabel(decision: string): string {
  if (decision === 'promote') {
    return '同意上线'
  }
  if (decision === 'defer') {
    return '暂缓上线'
  }
  return decision || '-'
}

function decisionType(decision: string): string {
  if (decision === 'promote') {
    return 'success'
  }
  if (decision === 'defer') {
    return 'warning'
  }
  return 'info'
}

function evidenceText(evidence: Record<string, any> | undefined): string {
  if (!evidence || !Object.keys(evidence).length) {
    return '-'
  }
  const text: string = JSON.stringify(evidence)
  return text.length > 160 ? `${text.slice(0, 160)}…` : text
}

function isActive(status: string): boolean {
  return status === 'running' || status === 'paused'
}

function canStart(status: string): boolean {
  return status !== 'running' && status !== 'paused'
}

function pnlClass(value: number): string {
  if (value > 0) {
    return 'pnl-up'
  }
  if (value < 0) {
    return 'pnl-down'
  }
  return ''
}

function formatNumber(value: number | undefined | null): string {
  if (value === undefined || value === null || Number.isNaN(Number(value))) {
    return '-'
  }
  return Number(value).toFixed(2)
}

function formatTime(value: string | undefined | null): string {
  if (!value) {
    return ''
  }
  return value.replace('T', ' ').slice(0, 19)
}

async function refreshOverview(): Promise<void> {
  try {
    await store.fetchOverview()
  } catch (error) {
    // Ignore overview refresh failures, the list still remains usable
  }
}

async function onRefresh(): Promise<void> {
  await Promise.all([
    store.fetchRuns(),
    refreshOverview()
  ])
}

function openCreate(): void {
  dialogMode.value = 'create'
  targetRunId.value = ''
  form.value = emptyForm()
  createVisible.value = true
}

function fillFormFromRun(run: StrategyRun): void {
  form.value = {
    strategy_name: run.strategy_name,
    vt_symbols_text: (run.vt_symbols || []).join(','),
    interval: run.interval,
    lab_name: run.lab_name,
    signal_name: run.signal_name || '',
    setting_text: JSON.stringify(run.setting || {}, null, 2),
    max_order_volume: run.risk.max_order_volume || 0,
    max_position: run.risk.max_position || 0,
    max_daily_loss: run.risk.max_daily_loss || 0,
    max_orders_per_minute: run.risk.max_orders_per_minute || 0
  }
}

function openEdit(run: StrategyRun): void {
  if (run.status !== 'created') {
    ElMessage.warning('只有已创建状态的运行实例可以编辑配置')
    return
  }
  dialogMode.value = 'edit'
  targetRunId.value = run.run_id
  fillFormFromRun(run)
  createVisible.value = true
}

function openClone(run: StrategyRun): void {
  dialogMode.value = 'clone'
  targetRunId.value = run.run_id
  fillFormFromRun(run)
  createVisible.value = true
}

function onStrategyChange(name: string): void {
  const entry = strategyStore.strategies.find(item => item.name === name)
  form.value.setting_text = JSON.stringify((entry && entry.setting) || {}, null, 2)
}

async function onCreate(): Promise<void> {
  if (!form.value.strategy_name) {
    ElMessage.warning('请选择策略')
    return
  }

  const vtSymbols: string[] = String(form.value.vt_symbols_text || '')
    .split(/[,，\s]+/)
    .map(item => item.trim())
    .filter(item => item.length > 0)

  if (!vtSymbols.length) {
    ElMessage.warning('请至少填写一个合约代码')
    return
  }

  let setting: Record<string, any> = {}
  try {
    const parsed: any = JSON.parse(form.value.setting_text || '{}')
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      ElMessage.error('策略参数必须是 JSON 对象')
      return
    }
    setting = parsed
  } catch (error) {
    ElMessage.error('策略参数 JSON 格式错误')
    return
  }

  const configPayload: Record<string, any> = {
    vt_symbols: vtSymbols,
    interval: form.value.interval,
    lab_name: form.value.lab_name || 'default',
    signal_name: form.value.signal_name || '',
    setting,
    risk: {
      max_order_volume: Number(form.value.max_order_volume || 0),
      max_position: Number(form.value.max_position || 0),
      max_daily_loss: Number(form.value.max_daily_loss || 0),
      max_orders_per_minute: Number(form.value.max_orders_per_minute || 0)
    }
  }

  creating.value = true
  try {
    if (dialogMode.value === 'edit') {
      await store.updateConfig(targetRunId.value, configPayload)
      ElMessage.success('配置已更新')
    } else if (dialogMode.value === 'clone') {
      await store.cloneRun(targetRunId.value, configPayload)
      ElMessage.success('已复制创建新的策略运行实例')
    } else {
      await store.create({
        strategy_name: form.value.strategy_name,
        ...configPayload
      })
      ElMessage.success('策略运行实例已创建')
    }
    createVisible.value = false
    await refreshOverview()
    if (detailVisible.value && store.current) {
      await refreshDetail(store.current.run_id)
    }
  } finally {
    creating.value = false
  }
}

async function onAction(action: RunAction, run: StrategyRun): Promise<void> {
  busyId.value = run.run_id
  try {
    if (action === 'start') {
      try {
        await store.start(run.run_id)
        ElMessage.success('策略已启动')
      } catch (error: any) {
        const detail: string = String(error?.response?.data?.detail || '')
        if (error?.response?.status === 400 && detail.includes('残留持仓')) {
          try {
            await ElMessageBox.confirm(detail, '确认重启', {
              type: 'warning',
              confirmButtonText: '确认重启',
              cancelButtonText: '取消'
            })
          } catch (confirmError) {
            return
          }
          await store.start(run.run_id, true)
          ElMessage.success('已确认重启，策略已启动')
        } else {
          return
        }
      }
    } else if (action === 'pause') {
      await store.pause(run.run_id)
      ElMessage.success('策略已暂停')
    } else if (action === 'resume') {
      await store.resume(run.run_id)
      ElMessage.success('策略已恢复运行')
    } else {
      await store.stop(run.run_id)
      ElMessage.success('策略已停止')
    }

    await refreshOverview()
    if (detailVisible.value && store.current?.run_id === run.run_id) {
      await refreshDetail()
    }
  } catch (error) {
    // Error already reported by the http interceptor
  } finally {
    busyId.value = ''
  }
}

async function onStopWithFlatten(run: StrategyRun): Promise<void> {
  try {
    await ElMessageBox.confirm(
      '将停止该实例并撤销活动委托，同时按最新价平掉该实例归因持仓，是否继续？',
      '收尾平仓',
      { type: 'warning', confirmButtonText: '停止并平仓', cancelButtonText: '取消' }
    )
  } catch (error) {
    return
  }

  busyId.value = run.run_id
  try {
    const result = await store.stopWithFlatten(run.run_id)
    if (result.unflattened.length) {
      const symbols: string = result.unflattened.map(item => item.vt_symbol).join('、')
      ElMessage.warning(`已提交 ${result.submitted.length} 笔平仓委托，部分合约未能平仓：${symbols}`)
    } else {
      ElMessage.success(`已停止并提交 ${result.submitted.length} 笔平仓委托`)
    }
    await refreshOverview()
    if (detailVisible.value && store.current?.run_id === run.run_id) {
      await refreshDetail()
    }
  } catch (error) {
    // Error already reported by the http interceptor
  } finally {
    busyId.value = ''
  }
}

async function onAckAlert(alert: StrategyRunMonitorAlert): Promise<void> {
  if (!store.current) {
    return
  }
  const runId: string = store.current.run_id
  busyId.value = runId
  try {
    await store.ackAlert(runId, alert.id)
    ElMessage.success('告警已确认')
    await refreshOverview()
    if (detailVisible.value) {
      await refreshDetail(runId)
    }
  } catch (error) {
    // Error already reported by the http interceptor
  } finally {
    busyId.value = ''
  }
}

async function onDelete(run: StrategyRun): Promise<void> {
  await ElMessageBox.confirm(`确认删除策略运行 ${run.run_id}？`, '提示', {
    type: 'warning'
  })
  await store.remove(run.run_id)
  ElMessage.success('已删除')
  await refreshOverview()
}

async function openDetail(runId: string): Promise<void> {
  detailVisible.value = true
  detailTab.value = 'alerts'
  await refreshDetail(runId)
}

async function refreshDetail(runId?: string): Promise<void> {
  const activeId: string = runId || store.current?.run_id || ''
  if (!activeId) {
    return
  }

  await store.fetchDetail(activeId)
  try {
    await store.fetchReconciliation(activeId)
  } catch (error) {
    store.reconciliation = null
  }
}

function onOpenPromotion(run: StrategyRun): void {
  promotionContext.value = {
    backtestRunId: run.origin?.backtest_run_id || '',
    strategyName: run.strategy_name,
    candidateRunId: run.run_id
  }
  promotionVisible.value = true
}

function thresholdText(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return ''
  }
  return String(value)
}

async function loadPromotionSettings(): Promise<void> {
  try {
    const settings = await promotionStore.fetchSettings()
    thresholdForm.value = {
      min_total_return: thresholdText(settings.min_total_return),
      min_sharpe_ratio: thresholdText(settings.min_sharpe_ratio),
      max_drawdown_percent: thresholdText(settings.max_drawdown_percent)
    }
  } catch (error) {
    // Keep the current threshold form when loading fails
  }
}

async function loadPromotionRecords(): Promise<void> {
  const params: Record<string, string> = {}
  const entries: [string, string][] = [
    ['strategy_name', promotionFilters.value.strategy_name],
    ['backtest_run_id', promotionFilters.value.backtest_run_id],
    ['candidate_run_id', promotionFilters.value.candidate_run_id]
  ]
  for (const [key, value] of entries) {
    if (String(value || '').trim()) {
      params[key] = String(value).trim()
    }
  }
  await promotionStore.fetchRecords(params)
}

async function loadPromotion(): Promise<void> {
  await Promise.all([
    loadPromotionSettings(),
    loadPromotionRecords()
  ])
}

function parseThreshold(value: string): number | null | undefined {
  const text: string = String(value ?? '').trim()
  if (!text) {
    return null
  }
  const number: number = Number(text)
  if (!Number.isFinite(number) || number < 0) {
    return undefined
  }
  return number
}

async function onSaveThresholds(): Promise<void> {
  const payload: Record<string, number | null> = {}
  const fields: [string, string][] = [
    ['min_total_return', thresholdForm.value.min_total_return],
    ['min_sharpe_ratio', thresholdForm.value.min_sharpe_ratio],
    ['max_drawdown_percent', thresholdForm.value.max_drawdown_percent]
  ]
  for (const [key, raw] of fields) {
    const parsed = parseThreshold(raw)
    if (parsed === undefined) {
      ElMessage.error('阈值必须为非负数字，或留空表示不限制')
      return
    }
    payload[key] = parsed
  }

  savingThresholds.value = true
  try {
    const settings = await promotionStore.saveSettings(payload)
    thresholdForm.value = {
      min_total_return: thresholdText(settings.min_total_return),
      min_sharpe_ratio: thresholdText(settings.min_sharpe_ratio),
      max_drawdown_percent: thresholdText(settings.max_drawdown_percent)
    }
    ElMessage.success('阈值已保存')
  } catch (error) {
    // Error already reported by the http interceptor
  } finally {
    savingThresholds.value = false
  }
}

function resetPromotionFilters(): void {
  promotionFilters.value = {
    strategy_name: '',
    backtest_run_id: '',
    candidate_run_id: ''
  }
  loadPromotionRecords()
}

async function onPromotionSaved(_record: PromotionRecord): Promise<void> {
  await loadPromotionRecords()
  if (detailVisible.value && store.current) {
    await refreshDetail(store.current.run_id)
  }
}

async function openRecordDetail(promotionId: string): Promise<void> {
  recordDetail.value = await promotionStore.fetchRecord(promotionId)
  recordVisible.value = true
}

function onRunEvent(message: WsMessage): void {
  if (message.type === 'strategy_run' && message.data) {
    const snapshot = message.data as StrategyRun
    const previous = store.runs.find(item => item.run_id === snapshot.run_id)
    store.handleEvent(snapshot)
    if (
      !previous
      || previous.status !== snapshot.status
      || (previous.active_alert_count || 0) !== (snapshot.active_alert_count || 0)
    ) {
      refreshOverview()
    }
  }
}

async function onAlertEvent(message: WsMessage): Promise<void> {
  if (message.type !== 'strategy_run_alert' || !message.data) {
    return
  }
  const alert = message.data as StrategyRunMonitorAlert
  if (alert.status === 'active') {
    ElMessage.warning(`策略告警：${alert.message || alert.kind}`)
  }
  await Promise.all([
    store.fetchRuns(),
    refreshOverview()
  ])
  if (detailVisible.value && store.current?.run_id === alert.run_id) {
    await refreshDetail(alert.run_id)
  }
}

watch(pageTab, value => {
  if (value === 'promotion') {
    loadPromotion()
  }
})

onMounted(async () => {
  wsClient.on('strategy_run', onRunEvent)
  wsClient.on('strategy_run_alert', onAlertEvent)
  await Promise.all([
    strategyStore.fetchStrategies(),
    store.fetchRuns(),
    refreshOverview(),
    loadPromotionSettings()
  ])
  const queryRunId: string = String(route.query.run_id || '')
  if (queryRunId) {
    await openDetail(queryRunId)
  }
})

onBeforeUnmount(() => {
  wsClient.off('strategy_run', onRunEvent)
  wsClient.off('strategy_run_alert', onAlertEvent)
})
</script>

<style scoped>
.section {
  margin-bottom: 16px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.header-hint {
  color: #909399;
  font-size: 12px;
}

.toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin: 12px 0;
}

.overview-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin: 12px 0;
}

.threshold-form {
  margin-bottom: 8px;
}

.evidence-text {
  color: #606266;
  font-size: 12px;
  word-break: break-all;
}

.symbol-text {
  margin-left: 8px;
  color: #606266;
}

.field-hint {
  margin-left: 10px;
  color: #909399;
  font-size: 12px;
}

.pnl-up {
  color: #f56c6c;
}

.pnl-down {
  color: #67c23a;
}

.detail-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.detail-tags {
  display: flex;
  align-items: center;
  gap: 8px;
}

.detail-name {
  font-weight: 600;
}

.detail-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
}

.detail-alert {
  margin-bottom: 8px;
}

.detail-section {
  margin-top: 14px;
}

.sub-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  font-weight: 600;
  font-size: 13px;
}

.log-box {
  max-height: 260px;
  overflow: auto;
  padding: 8px 12px;
  background-color: #f5f7fa;
  border-radius: 4px;
  font-size: 12px;
  line-height: 1.7;
}

.log-line {
  display: flex;
  gap: 10px;
}

.log-time {
  color: #909399;
  white-space: nowrap;
}
</style>
