<template>
  <div>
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
        <el-table-column label="更新时间" width="170">
          <template #default="{ row }">{{ formatTime(row.updated_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="280" fixed="right">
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

    <el-dialog v-model="createVisible" title="新建策略运行" width="560px">
      <el-form label-width="120px" size="small">
        <el-form-item label="策略">
          <el-select v-model="form.strategy_name" placeholder="请选择策略" @change="onStrategyChange">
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
        <el-button type="primary" :loading="creating" @click="onCreate">创建</el-button>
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
              v-if="canOperate && (current.status === 'running' || current.status === 'paused')"
              type="danger"
              size="small"
              :loading="busyId === current.run_id"
              @click="onAction('stop', current)"
            >
              停止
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
        </el-descriptions>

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
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import wsClient, { type WsMessage } from '@/api/ws'
import { useAuthStore } from '@/stores/auth'
import { useStrategyRunStore } from '@/stores/strategyRun'
import { useStrategyStore } from '@/stores/strategy'
import type { StrategyRun } from '@/api/types'

type RunAction = 'start' | 'pause' | 'resume' | 'stop'

const auth = useAuthStore()
const store = useStrategyRunStore()
const strategyStore = useStrategyStore()

const createVisible = ref(false)
const creating = ref(false)
const detailVisible = ref(false)
const detailTab = ref('alerts')
const busyId = ref('')

const form = ref({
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
})

const current = computed<StrategyRun | null>(() => store.current)
const reconciliation = computed(() => store.reconciliation)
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
  if (level === 'error') {
    return 'danger'
  }
  if (level === 'warning') {
    return 'warning'
  }
  return 'info'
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

async function onRefresh(): Promise<void> {
  await store.fetchRuns()
}

function openCreate(): void {
  form.value = {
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

  const vtSymbols: string[] = form.value.vt_symbols_text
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

  creating.value = true
  try {
    await store.create({
      strategy_name: form.value.strategy_name,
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
    })
    createVisible.value = false
    ElMessage.success('策略运行实例已创建')
  } finally {
    creating.value = false
  }
}

async function onAction(action: RunAction, run: StrategyRun): Promise<void> {
  busyId.value = run.run_id
  try {
    if (action === 'start') {
      await store.start(run.run_id)
      ElMessage.success('策略已启动')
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

    if (detailVisible.value && store.current?.run_id === run.run_id) {
      await refreshDetail()
    }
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

function onRunEvent(message: WsMessage): void {
  if (message.type === 'strategy_run' && message.data) {
    store.handleEvent(message.data as StrategyRun)
  }
}

onMounted(async () => {
  wsClient.on('strategy_run', onRunEvent)
  await Promise.all([
    strategyStore.fetchStrategies(),
    store.fetchRuns()
  ])
})

onBeforeUnmount(() => {
  wsClient.off('strategy_run', onRunEvent)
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
  gap: 12px;
  margin: 12px 0;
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
