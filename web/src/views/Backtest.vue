<template>
  <el-row :gutter="16">
    <el-col :span="9">
      <el-card shadow="never">
        <template #header>回测配置</template>

        <el-form label-width="100px" size="small">
          <el-form-item label="策略">
            <el-select v-model="form.strategy_name" placeholder="请选择" @change="onStrategyChange">
              <el-option v-for="item in strategyStore.strategies" :key="item.name" :label="item.name" :value="item.name" />
            </el-select>
          </el-form-item>

          <el-form-item label="数据目录">
            <el-input v-model="form.lab_name" placeholder="AlphaLab 名称，默认 default" @change="loadLabData" />
          </el-form-item>

          <el-form-item label="K线周期">
            <el-select v-model="form.interval" @change="loadLabData">
              <el-option label="1分钟" value="1m" />
              <el-option label="5分钟" value="5m" />
              <el-option label="15分钟" value="15m" />
              <el-option label="1小时" value="1h" />
              <el-option label="日线" value="d" />
            </el-select>
          </el-form-item>

          <el-form-item label="合约列表">
            <el-select
              v-model="form.vt_symbols"
              multiple
              filterable
              allow-create
              default-first-option
              placeholder="从数据目录选择，或直接输入"
              style="width: 100%"
            >
              <el-option v-for="item in dataSymbols" :key="item" :label="item" :value="item" />
            </el-select>
          </el-form-item>

          <el-form-item label="信号文件">
            <el-select v-model="form.signal_name" clearable placeholder="可留空">
              <el-option v-for="item in signals" :key="item" :label="item" :value="item" />
            </el-select>
          </el-form-item>

          <el-form-item label="开始日期">
            <el-date-picker v-model="form.start" type="date" value-format="YYYY-MM-DDTHH:mm:ss" />
          </el-form-item>

          <el-form-item label="结束日期">
            <el-date-picker v-model="form.end" type="date" value-format="YYYY-MM-DDTHH:mm:ss" />
          </el-form-item>

          <el-form-item label="初始资金">
            <el-input v-model="form.capital" />
          </el-form-item>

          <el-form-item label="年化天数">
            <el-input v-model="form.annual_days" />
          </el-form-item>

          <el-form-item label="基准合约">
            <el-input v-model="form.benchmark_symbol" placeholder="可留空" />
          </el-form-item>

          <el-form-item label="超时(秒)">
            <el-input v-model="form.timeout" placeholder="0 表示使用服务默认配置" />
          </el-form-item>

          <el-form-item>
            <el-button type="primary" :loading="running" @click="onRun">开始回测</el-button>
            <el-button :disabled="!running" @click="onCancel">取消</el-button>
          </el-form-item>
        </el-form>

        <el-progress :percentage="percent" :status="progressStatus" />
        <div class="progress-text">{{ progressMessage }}</div>
      </el-card>
    </el-col>

    <el-col :span="15">
      <el-card shadow="never">
        <template #header>回测记录</template>
        <div class="table-box">
          <el-table :data="strategyStore.runs" size="small" border stripe>
            <el-table-column prop="run_id" label="run_id" width="200" />
            <el-table-column prop="strategy_name" label="策略" width="130" />
            <el-table-column prop="status" label="状态" width="90" />
            <el-table-column prop="start_time" label="开始时间" width="200" />
            <el-table-column prop="total_return" label="总收益率" width="110" />
            <el-table-column prop="annual_return" label="年化收益" width="110" />
            <el-table-column prop="max_ddpercent" label="最大回撤" width="110" />
            <el-table-column prop="sharpe_ratio" label="夏普比率" width="110" />
            <el-table-column prop="total_trade_count" label="成交笔数" width="100" />
            <el-table-column label="操作" width="150">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="onShowDetail(row.run_id)">详情</el-button>
                <el-button link type="danger" size="small" @click="onDelete(row.run_id)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </el-card>
    </el-col>
  </el-row>

  <el-card shadow="never" class="section">
    <template #header>
      <div class="card-header">
        <span>参数优化</span>
        <el-tag v-if="optimizationId" size="small">optimization_id: {{ optimizationId }}</el-tag>
      </div>
    </template>

    <el-form label-width="100px" size="small" class="optimization-form">
      <el-form-item label="优化目标">
        <el-select v-model="optimizationTarget">
          <el-option label="总收益率" value="total_return" />
          <el-option label="年化收益" value="annual_return" />
          <el-option label="夏普比率" value="sharpe_ratio" />
          <el-option label="最大回撤" value="max_ddpercent" />
        </el-select>
      </el-form-item>

      <el-form-item label="参数范围">
        <div class="parameter-box">
          <div v-for="name in Object.keys(strategyStore.parameters)" :key="name" class="parameter-row">
            <span class="parameter-name">{{ name }}</span>
            <el-input
              v-model="optimizationValues[name]"
              placeholder="多个值用英文逗号分隔，留空表示不参与"
            />
          </div>
          <el-empty v-if="!Object.keys(strategyStore.parameters).length" description="请先选择策略" :image-size="60" />
        </div>
      </el-form-item>

      <el-form-item>
        <el-button type="primary" :loading="optimizing" @click="onOptimize">开始优化</el-button>
      </el-form-item>
    </el-form>

    <el-progress :percentage="optimizationPercent" />
    <div class="progress-text">{{ optimizationMessage }}</div>

    <el-table v-if="optimizationRuns.length" :data="optimizationRuns" size="small" border stripe class="section">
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
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import client from '@/api/client'
import wsClient from '@/api/ws'
import { useStrategyStore } from '@/stores/strategy'
import type { BacktestRun } from '@/api/types'

const route = useRoute()
const router = useRouter()
const strategyStore = useStrategyStore()

const dataSymbols = ref<string[]>([])
const signals = ref<string[]>([])

const running = ref(false)
const percent = ref(0)
const progressMessage = ref('')
const taskId = ref('')

const optimizing = ref(false)
const optimizationPercent = ref(0)
const optimizationMessage = ref('')
const optimizationId = ref('')
const optimizationTarget = ref('total_return')
const optimizationValues = ref<Record<string, string>>({})
const optimizationRuns = ref<BacktestRun[]>([])
const optimizationTaskId = ref('')

const form = ref<any>({
  strategy_name: '',
  lab_name: 'default',
  vt_symbols: [] as string[],
  interval: 'd',
  signal_name: '',
  start: '',
  end: '',
  capital: 1000000,
  annual_days: 240,
  benchmark_symbol: '',
  timeout: 0
})

const progressStatus = computed(() => {
  if (!running.value) {
    return percent.value === 100 ? 'success' : undefined
  }
  return undefined
})

async function loadLabData(): Promise<void> {
  const labName: string = form.value.lab_name || 'default'
  const baseInterval: string = form.value.interval === 'd' ? 'd' : '1m'

  try {
    const symbolResponse = await client.get('/lab/bars', {
      params: { lab_name: labName, interval: form.value.interval }
    })
    dataSymbols.value = symbolResponse.data
  } catch (error) {
    dataSymbols.value = []
  }

  try {
    const overview: any[] = (await client.get('/lab/overview', { params: { lab_name: labName } })).data
    const rows = overview.filter(item => item.interval === baseInterval && item.start && item.end)

    if (rows.length) {
      const starts = rows.map(item => item.start).sort()
      const ends = rows.map(item => item.end).sort()

      if (!form.value.start) {
        form.value.start = starts[0].slice(0, 19)
      }

      if (!form.value.end) {
        form.value.end = ends[ends.length - 1].slice(0, 19)
      }
    }
  } catch (error) {
    // The lab may not exist yet, the user can still fill the dates manually
  }

  try {
    const signalResponse = await client.get('/lab/signals', { params: { lab_name: labName } })
    signals.value = signalResponse.data
  } catch (error) {
    signals.value = []
  }
}

async function onStrategyChange(): Promise<void> {
  if (!form.value.strategy_name) {
    return
  }

  await strategyStore.select(form.value.strategy_name)
  optimizationValues.value = {}
}

async function onRun(): Promise<void> {
  if (!form.value.strategy_name) {
    ElMessage.warning('请选择策略')
    return
  }

  if (!form.value.vt_symbols.length) {
    ElMessage.warning('请选择合约')
    return
  }

  running.value = true
  percent.value = 0
  progressMessage.value = '正在启动...'

  try {
    const task: any = await strategyStore.startBacktest({
      ...form.value,
      vt_symbols: form.value.vt_symbols,
      setting: strategyStore.strategies.find(item => item.name === form.value.strategy_name)?.setting || {}
    })

    taskId.value = task.task_id

    if (task.status === 'pending') {
      percent.value = task.percent || 0
      progressMessage.value = task.message || `排队中（第${task.queue_position || 1}位）`
    }
  } catch (error) {
    running.value = false
    progressMessage.value = '启动失败'
  }
}

async function onCancel(): Promise<void> {
  if (!taskId.value) {
    return
  }

  await strategyStore.cancelTask(taskId.value)
  progressMessage.value = '正在取消...'
}

function convertValues(name: string, text: string): any[] {
  const type: string = strategyStore.parameters[name]?.type || ''
  const items: string[] = text.split(',').map(item => item.trim()).filter(Boolean)

  if (type === 'int' || type === 'float') {
    return items.map(item => Number(item)).filter(item => !Number.isNaN(item))
  }

  if (type === 'bool') {
    return items.map(item => item.toLowerCase() === 'true')
  }

  return items
}

async function onOptimize(): Promise<void> {
  if (!form.value.strategy_name) {
    ElMessage.warning('请选择策略')
    return
  }

  if (!form.value.vt_symbols.length) {
    ElMessage.warning('请选择合约')
    return
  }

  const params: Record<string, any[]> = {}

  for (const [name, text] of Object.entries(optimizationValues.value)) {
    if (!text) {
      continue
    }

    const values: any[] = convertValues(name, text)

    if (values.length) {
      params[name] = values
    }
  }

  if (!Object.keys(params).length) {
    ElMessage.warning('请至少填写一个参数范围')
    return
  }

  optimizing.value = true
  optimizationPercent.value = 0
  optimizationMessage.value = '正在启动...'
  optimizationRuns.value = []
  optimizationId.value = ''

  try {
    const task: any = await strategyStore.startOptimization({
      ...form.value,
      setting: strategyStore.strategies.find(item => item.name === form.value.strategy_name)?.setting || {},
      target_name: optimizationTarget.value,
      params
    })

    optimizationTaskId.value = task.task_id
    optimizationId.value = task.optimization_id || ''

    if (task.status === 'pending') {
      optimizationPercent.value = task.percent || 0
      optimizationMessage.value = task.message || `排队中（第${task.queue_position || 1}位）`
    }
  } catch (error) {
    optimizing.value = false
    optimizationMessage.value = '启动失败'
  }
}

function onShowDetail(runId: string): void {
  router.push({ name: 'runs', query: { run_id: runId } })
}

async function onDelete(runId: string): Promise<void> {
  await strategyStore.deleteRun(runId)
  ElMessage.success('已删除')
}

function applyProgress(message: any): void {
  if (message.task_id === taskId.value) {
    percent.value = message.percent || 0
    progressMessage.value = message.message || ''
  }

  if (message.task_id === optimizationTaskId.value) {
    optimizationPercent.value = message.percent || 0
    optimizationMessage.value = message.message || ''
  }

  if (message.status === 'finished' || message.status === 'failed' || message.status === 'cancelled') {
    if (message.task_id === taskId.value) {
      running.value = false
    }

    if (message.task_id === optimizationTaskId.value) {
      optimizing.value = false
    }

    strategyStore.fetchRuns()

    if (message.status === 'failed' && message.error) {
      ElMessage.error(String(message.error).slice(0, 200))
    }

    if (message.status === 'finished' && message.optimization_id) {
      strategyStore.fetchOptimization(message.optimization_id).then(runs => {
        optimizationRuns.value = runs
      })
    }
  }
}

onMounted(async () => {
  await strategyStore.fetchStrategies()
  await strategyStore.fetchRuns()

  wsClient.on('backtest_progress', applyProgress)

  const taskQuery: string = String(route.query.task_id || '')
  if (taskQuery) {
    try {
      const task: any = await strategyStore.fetchTask(taskQuery)
      taskId.value = task.task_id
      percent.value = task.percent
      progressMessage.value = task.message
      running.value = task.status === 'pending' || task.status === 'running'

      if (task.strategy_name) {
        form.value.strategy_name = task.strategy_name
        await onStrategyChange()
      }
    } catch (error) {
      // The task may belong to another session, ignore it
    }
  }

  await loadLabData()
})

onBeforeUnmount(() => {
  running.value = false
})
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.table-box {
  height: calc(100vh - 200px);
}

.progress-text {
  margin-top: 6px;
  color: #909399;
  font-size: 12px;
}

.section {
  margin-top: 16px;
}

.optimization-form {
  max-width: 720px;
}

.parameter-box {
  width: 100%;
}

.parameter-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}

.parameter-name {
  width: 140px;
  color: #606266;
}
</style>
