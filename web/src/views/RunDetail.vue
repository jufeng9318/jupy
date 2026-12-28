<template>
  <div>
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span>回测记录详情</span>
          <div class="card-tools">
            <el-select v-model="runId" placeholder="选择回测记录" style="width: 320px" @change="onSelect">
              <el-option v-for="item in strategyStore.runs" :key="item.run_id" :label="`${item.run_id} (${item.strategy_name})`" :value="item.run_id" />
            </el-select>
            <el-button size="small" :disabled="!runId" @click="onShowSource">查看源码</el-button>
            <el-button size="small" :disabled="!runId" @click="onDownload('orders')">下载委托</el-button>
            <el-button size="small" :disabled="!runId" @click="onDownload('trades')">下载成交</el-button>
            <el-button size="small" :disabled="!runId" @click="onAskAi">AI 解读</el-button>
            <el-button size="small" :disabled="!runId" @click="onOpenPromotion">上线准入</el-button>
            <el-button size="small" type="success" :disabled="!runId" @click="openHandoff">创建策略运行</el-button>
            <el-button size="small" type="primary" :disabled="!runId" @click="onRerun">一键复跑</el-button>
          </div>
        </div>
      </template>

      <el-descriptions v-if="meta.run_id" :column="3" border>
        <el-descriptions-item label="策略">{{ meta.strategy_name }}</el-descriptions-item>
        <el-descriptions-item label="策略类">{{ meta.strategy_class }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{ meta.status }}</el-descriptions-item>
        <el-descriptions-item label="开始时间">{{ meta.start_time }}</el-descriptions-item>
        <el-descriptions-item label="结束时间">{{ meta.end_time }}</el-descriptions-item>
        <el-descriptions-item label="数据目录">{{ meta.lab_name || 'default' }}</el-descriptions-item>
        <el-descriptions-item label="总收益率">{{ format(meta.total_return) }}%</el-descriptions-item>
        <el-descriptions-item label="年化收益">{{ format(meta.annual_return) }}%</el-descriptions-item>
        <el-descriptions-item label="最大回撤">{{ format(meta.max_ddpercent) }}%</el-descriptions-item>
        <el-descriptions-item label="夏普比率">{{ format(meta.sharpe_ratio) }}</el-descriptions-item>
        <el-descriptions-item label="数据指纹">{{ meta.data_hash || '-' }}</el-descriptions-item>
        <el-descriptions-item label="源码哈希">{{ meta.source_hash || '-' }}</el-descriptions-item>
        <el-descriptions-item v-if="meta.optimization_id" label="优化批次">{{ meta.optimization_id }}</el-descriptions-item>
      </el-descriptions>

      <div class="chart-box" v-if="dailyRows.length">
        <PerformanceChart :rows="dailyRows" />
      </div>
    </el-card>

    <el-card shadow="never" class="section">
      <template #header>统计指标</template>
      <el-table :data="statsRows" size="small" border>
        <el-table-column prop="key" label="指标" width="260" />
        <el-table-column prop="value" label="数值" />
      </el-table>
    </el-card>

    <el-card shadow="never" class="section">
      <template #header>
        <div class="card-header">
          <span>逐日数据</span>
          <el-button size="small" :disabled="!dailyRows.length" @click="onExportDaily">导出CSV</el-button>
        </div>
      </template>
      <el-table v-if="dailyRows.length" :data="dailyRows" size="small" border stripe max-height="420">
        <el-table-column v-for="column in dailyColumns" :key="column" :prop="column" :label="column" min-width="120" />
      </el-table>
      <el-empty v-else description="暂无逐日数据" />
    </el-card>

    <el-card shadow="never" class="section">
      <template #header>
        <div class="card-header">
          <span>运行日志</span>
          <el-button size="small" :disabled="!runId" @click="loadLogs">刷新日志</el-button>
        </div>
      </template>
      <pre v-if="logLines.length" class="log-view">{{ logLines.join('\n') }}</pre>
      <el-empty v-else :description="logExists ? '日志为空' : '暂无日志'" />
    </el-card>

    <el-card shadow="never" class="section">
      <template #header>
        <div class="card-header">
          <span>K线图</span>
          <el-select v-model="barSymbol" size="small" style="width: 220px" @change="loadBars">
            <el-option v-for="item in meta.vt_symbols || []" :key="item" :label="item" :value="item" />
          </el-select>
        </div>
      </template>
      <div class="kline-box" v-if="bars.length">
        <KlineChart :bars="bars" />
      </div>
      <el-empty v-else description="暂无K线数据" />
    </el-card>

    <el-card v-if="optimizationRuns.length" shadow="never" class="section">
      <template #header>同一优化批次结果</template>
      <el-table :data="optimizationRuns" size="small" border stripe>
        <el-table-column prop="run_id" label="run_id" width="200" />
        <el-table-column prop="status" label="状态" width="90" />
        <el-table-column prop="total_return" label="总收益率" width="110" />
        <el-table-column prop="annual_return" label="年化收益" width="110" />
        <el-table-column prop="max_ddpercent" label="最大回撤" width="110" />
        <el-table-column prop="sharpe_ratio" label="夏普比率" width="110" />
        <el-table-column label="参数" min-width="220">
          <template #default="{ row }">{{ JSON.stringify(row.setting || {}) }}</template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card shadow="never" class="section">
      <template #header>关联策略运行与上线验收</template>
      <el-descriptions :column="3" border size="small">
        <el-descriptions-item label="关联运行实例">
          {{ linkedRuns.length ? linkedRuns.map(item => item.run_id).join('、') : '-' }}
        </el-descriptions-item>
        <el-descriptions-item label="最近验收决定">
          {{ meta.latest_promotion ? `${meta.latest_promotion.promotion_id} / ${meta.latest_promotion.decision}` : '-' }}
        </el-descriptions-item>
        <el-descriptions-item label="验收目标">
          {{ meta.latest_promotion ? meta.latest_promotion.target : '-' }}
        </el-descriptions-item>
      </el-descriptions>
      <el-table
        v-if="linkedRuns.length"
        :data="linkedRuns"
        size="small"
        border
        stripe
        class="section"
      >
        <el-table-column prop="run_id" label="运行实例" min-width="200" />
        <el-table-column prop="status" label="状态" width="110" />
        <el-table-column prop="strategy_name" label="策略" width="160" />
      </el-table>
    </el-card>

    <el-dialog v-model="handoffVisible" title="从回测创建策略运行" width="620px">
      <el-alert
        v-if="!handoffSupported"
        type="warning"
        :closable="false"
        class="section"
        title="当前回测周期为日线，策略自动运行仅支持 1m/5m/15m/1h，无法从该回测创建运行实例"
      />
      <el-form label-width="120px" size="small">
        <el-form-item label="策略">
          <span>{{ meta.strategy_name }}</span>
        </el-form-item>
        <el-form-item label="合约代码">
          <el-input v-model="handoffForm.vt_symbols_text" placeholder="多个合约用英文逗号分隔" />
        </el-form-item>
        <el-form-item label="K线周期">
          <el-select v-model="handoffForm.interval">
            <el-option label="1分钟" value="1m" />
            <el-option label="5分钟" value="5m" />
            <el-option label="15分钟" value="15m" />
            <el-option label="1小时" value="1h" />
          </el-select>
        </el-form-item>
        <el-form-item label="数据目录">
          <el-input v-model="handoffForm.lab_name" />
        </el-form-item>
        <el-form-item label="信号文件">
          <el-input v-model="handoffForm.signal_name" placeholder="可留空" />
        </el-form-item>
        <el-form-item label="策略参数 JSON">
          <el-input v-model="handoffForm.setting_text" type="textarea" :rows="4" spellcheck="false" />
        </el-form-item>
        <el-form-item label="单笔数量上限">
          <el-input-number v-model="handoffForm.max_order_volume" :min="0" :step="100" controls-position="right" />
        </el-form-item>
        <el-form-item label="总仓上限">
          <el-input-number v-model="handoffForm.max_position" :min="0" :step="100" controls-position="right" />
        </el-form-item>
        <el-form-item label="当日亏损上限">
          <el-input-number v-model="handoffForm.max_daily_loss" :min="0" :step="100" controls-position="right" />
        </el-form-item>
        <el-form-item label="每分钟下单上限">
          <el-input-number v-model="handoffForm.max_orders_per_minute" :min="0" :step="1" controls-position="right" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="handoffVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="handoffCreating"
          :disabled="!handoffSupported"
          @click="onCreateFromBacktest"
        >
          创建并追溯
        </el-button>
      </template>
    </el-dialog>

    <PromotionDialog
      v-model="promotionVisible"
      :backtest-run-id="runId"
      :strategy-name="String(meta.strategy_name || '')"
      :candidate-run-id="linkedRuns.length ? linkedRuns[0].run_id : ''"
      :candidate-options="linkedRuns"
      @saved="onPromotionSaved"
    />

    <el-dialog v-model="sourceVisible" title="策略源码快照" width="80%">
      <pre class="source-view">{{ sourceCode }}</pre>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import client from '@/api/client'
import PerformanceChart from '@/components/PerformanceChart.vue'
import KlineChart from '@/components/KlineChart.vue'
import PromotionDialog from '@/components/PromotionDialog.vue'
import { useStrategyRunStore } from '@/stores/strategyRun'
import { useStrategyStore } from '@/stores/strategy'
import type { BacktestRun, KlineBar } from '@/api/types'

const route = useRoute()
const router = useRouter()
const strategyStore = useStrategyStore()
const strategyRunStore = useStrategyRunStore()

const runId = ref('')
const handoffVisible = ref(false)
const handoffCreating = ref(false)
const promotionVisible = ref(false)
const handoffForm = ref({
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
const meta = ref<any>({})
const stats = ref<any>({})
const dailyRows = ref<any[]>([])
const bars = ref<KlineBar[]>([])
const barSymbol = ref('')
const optimizationRuns = ref<BacktestRun[]>([])
const sourceVisible = ref(false)
const sourceCode = ref('')
const logLines = ref<string[]>([])
const logExists = ref(false)

const statsRows = computed(() => Object.entries(stats.value).map(([key, value]) => ({ key, value })))
const dailyColumns = computed(() => (dailyRows.value.length ? Object.keys(dailyRows.value[0]) : []))
const linkedRuns = ref<any[]>([])
const handoffSupported = computed<boolean>(() => meta.value.interval !== 'd')

function format(value: any): string {
  const number: number = Number(value || 0)
  return number.toFixed(4)
}

async function loadBars(): Promise<void> {
  if (!barSymbol.value) {
    bars.value = []
    return
  }

  const labName: string = meta.value.lab_name || 'default'
  const interval: string = meta.value.interval || '1m'

  try {
    const response = await client.get(`/lab/bars/${barSymbol.value}`, {
      params: {
        lab_name: labName,
        interval,
        start: meta.value.start,
        end: meta.value.end
      }
    })
    bars.value = response.data
  } catch (error) {
    bars.value = []
  }
}

async function loadLogs(): Promise<void> {
  if (!runId.value) {
    logLines.value = []
    logExists.value = false
    return
  }

  try {
    const response = await client.get(`/backtests/runs/${runId.value}/logs`)
    logExists.value = Boolean(response.data.exists)
    logLines.value = response.data.lines || []
  } catch (error) {
    logExists.value = false
    logLines.value = []
  }
}

function onAskAi(): void {
  if (!runId.value) {
    return
  }

  router.push({ path: '/ai', query: { context: `回测记录 ${runId.value}` } })
}

async function loadDetail(): Promise<void> {
  if (!runId.value) {
    return
  }

  meta.value = (await client.get(`/backtests/runs/${runId.value}`)).data
  linkedRuns.value = meta.value.strategy_runs || []
  stats.value = (await client.get(`/backtests/runs/${runId.value}/stats`)).data

  const daily: any[] = (await client.get(`/backtests/runs/${runId.value}/daily`)).data
  dailyRows.value = daily
  await loadLogs()

  const vtSymbols: string[] = meta.value.vt_symbols || []
  barSymbol.value = vtSymbols.length ? vtSymbols[0] : ''
  await loadBars()

  optimizationRuns.value = []
  if (meta.value.optimization_id) {
    try {
      optimizationRuns.value = await strategyStore.fetchOptimization(meta.value.optimization_id)
    } catch (error) {
      optimizationRuns.value = []
    }
  }
}

function openHandoff(): void {
  if (!runId.value) {
    return
  }

  const supportedIntervals: string[] = ['1m', '5m', '15m', '1h']
  const interval: string = supportedIntervals.includes(String(meta.value.interval || ''))
    ? String(meta.value.interval)
    : '1m'
  handoffForm.value = {
    vt_symbols_text: (meta.value.vt_symbols || []).join(','),
    interval,
    lab_name: String(meta.value.lab_name || 'default'),
    signal_name: String(meta.value.signal_name || ''),
    setting_text: JSON.stringify(meta.value.setting || {}, null, 2),
    max_order_volume: 0,
    max_position: 0,
    max_daily_loss: 0,
    max_orders_per_minute: 0
  }
  handoffVisible.value = true
}

async function onCreateFromBacktest(): Promise<void> {
  const vtSymbols: string[] = handoffForm.value.vt_symbols_text
    .split(/[,，\s]+/)
    .map(item => item.trim())
    .filter(item => item.length > 0)
  if (!vtSymbols.length) {
    ElMessage.warning('请至少填写一个合约代码')
    return
  }

  let setting: Record<string, any> = {}
  try {
    const parsed: any = JSON.parse(handoffForm.value.setting_text || '{}')
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      ElMessage.error('策略参数必须是 JSON 对象')
      return
    }
    setting = parsed
  } catch (error) {
    ElMessage.error('策略参数 JSON 格式错误')
    return
  }

  const payload: Record<string, any> = {
    backtest_run_id: runId.value,
    setting,
    risk: {
      max_order_volume: Number(handoffForm.value.max_order_volume || 0),
      max_position: Number(handoffForm.value.max_position || 0),
      max_daily_loss: Number(handoffForm.value.max_daily_loss || 0),
      max_orders_per_minute: Number(handoffForm.value.max_orders_per_minute || 0)
    }
  }

  handoffCreating.value = true
  try {
    try {
      const snapshot = await strategyRunStore.createFromBacktest(payload)
      handoffVisible.value = false
      ElMessage.success(`策略运行实例已创建：${snapshot.run_id}`)
      await loadDetail()
      return
    } catch (error: any) {
      const detail: string = String(error?.response?.data?.detail || '')
      if (error?.response?.status === 400 && detail.includes('源码') && detail.includes('不一致')) {
        try {
          await ElMessageBox.confirm(detail, '源码不一致', {
            type: 'warning',
            confirmButtonText: '覆盖并创建',
            cancelButtonText: '取消'
          })
        } catch (confirmError) {
          return
        }
        const snapshot = await strategyRunStore.createFromBacktest({
          ...payload,
          ignore_source_mismatch: true
        })
        handoffVisible.value = false
        ElMessage.success(`策略运行实例已创建：${snapshot.run_id}`)
        await loadDetail()
      }
    }
  } finally {
    handoffCreating.value = false
  }
}

function onOpenPromotion(): void {
  if (!runId.value) {
    return
  }
  if (!linkedRuns.value.length) {
    ElMessage.warning('请先基于该回测创建策略运行实例，再执行上线准入检查')
    return
  }
  promotionVisible.value = true
}

async function onPromotionSaved(): Promise<void> {
  await loadDetail()
}

async function onShowSource(): Promise<void> {
  sourceCode.value = await strategyStore.fetchRunSource(runId.value)
  sourceVisible.value = true
}

async function onDownload(kind: 'orders' | 'trades'): Promise<void> {
  if (!runId.value) {
    return
  }

  try {
    const response = await client.get(`/backtests/runs/${runId.value}/${kind}`, { responseType: 'blob' })
    saveBlob(response.data, `${runId.value}_${kind}.csv`)
  } catch (error) {
    // The error is already reported by the http interceptor
  }
}

function onExportDaily(): void {
  if (!runId.value || !dailyRows.value.length) {
    return
  }

  const columns: string[] = dailyColumns.value
  const lines: string[] = [columns.join(',')]

  for (const row of dailyRows.value) {
    lines.push(columns.map(column => escapeCell(row[column])).join(','))
  }

  saveBlob(new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' }), `${runId.value}_daily.csv`)
}

function escapeCell(value: any): string {
  if (value === null || value === undefined) {
    return ''
  }

  const text: string = typeof value === 'object' ? JSON.stringify(value) : String(value)
  if (text.includes(',') || text.includes('"') || text.includes('\n')) {
    return `"${text.replace(/"/g, '""')}"`
  }

  return text
}

function saveBlob(data: Blob | string, filename: string): void {
  const blob: Blob = typeof data === 'string' ? new Blob([data], { type: 'text/csv;charset=utf-8' }) : data
  const url: string = URL.createObjectURL(blob)
  const link: HTMLAnchorElement = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

async function onRerun(): Promise<void> {
  try {
    const task = await strategyStore.rerun(runId.value)
    ElMessage.success('已提交复跑任务')
    router.push({ name: 'backtest', query: { task_id: task.task_id } })
  } catch (error) {
    // The error is already reported by the http interceptor
  }
}

function onSelect(): void {
  loadDetail()
}

watch(() => route.query.run_id, value => {
  if (value) {
    runId.value = String(value)
    loadDetail()
  }
})

onMounted(async () => {
  await strategyStore.fetchRuns()

  const queryRunId: string = String(route.query.run_id || '')
  if (queryRunId) {
    runId.value = queryRunId
    await loadDetail()
  } else if (strategyStore.runs.length) {
    runId.value = strategyStore.runs[0].run_id
    await loadDetail()
  }
})
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.card-tools {
  display: flex;
  gap: 8px;
}

.chart-box {
  height: 420px;
  margin-top: 16px;
}

.kline-box {
  height: 480px;
}

.section {
  margin-top: 16px;
}

.source-view {
  max-height: 60vh;
  overflow: auto;
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
}

.log-view {
  max-height: 320px;
  overflow: auto;
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
