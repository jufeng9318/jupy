<template>
  <el-row :gutter="16">
    <el-col :span="9">
      <el-card shadow="never">
        <template #header>回测配置</template>

        <el-form label-width="100px" size="small">
          <el-form-item label="策略">
            <el-select v-model="form.strategy_name" placeholder="请选择">
              <el-option v-for="item in strategyStore.strategies" :key="item.name" :label="item.name" :value="item.name" />
            </el-select>
          </el-form-item>

          <el-form-item label="数据目录">
            <el-input v-model="form.lab_path" placeholder="AlphaLab 数据目录绝对路径" />
          </el-form-item>

          <el-form-item label="合约列表">
            <el-input v-model="symbolsText" placeholder="空格分隔，如 600000.SSE 600001.SSE" />
          </el-form-item>

          <el-form-item label="K线周期">
            <el-select v-model="form.interval">
              <el-option label="1分钟" value="1m" />
              <el-option label="5分钟" value="5m" />
              <el-option label="15分钟" value="15m" />
              <el-option label="1小时" value="1h" />
              <el-option label="日线" value="d" />
            </el-select>
          </el-form-item>

          <el-form-item label="信号文件">
            <el-input v-model="form.signal_name" placeholder="可留空" />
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
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import wsClient from '@/api/ws'
import { useStrategyStore } from '@/stores/strategy'

const router = useRouter()
const strategyStore = useStrategyStore()

const symbolsText = ref('600000.SSE 600001.SSE')
const running = ref(false)
const percent = ref(0)
const progressMessage = ref('')
const taskId = ref('')

const form = ref<any>({
  strategy_name: '',
  lab_path: '',
  interval: 'd',
  signal_name: '',
  start: '',
  end: '',
  capital: 1000000,
  annual_days: 240,
  benchmark_symbol: ''
})

const progressStatus = computed(() => {
  if (!running.value) {
    return percent.value === 100 ? 'success' : undefined
  }
  return undefined
})

async function onRun(): Promise<void> {
  const vtSymbols: string[] = symbolsText.value.split(/\s+/).filter(Boolean)

  if (!form.value.strategy_name) {
    ElMessage.warning('请选择策略')
    return
  }

  if (!form.value.lab_path) {
    ElMessage.warning('请填写数据目录')
    return
  }

  if (!vtSymbols.length) {
    ElMessage.warning('请填写合约列表')
    return
  }

  running.value = true
  percent.value = 0
  progressMessage.value = '正在启动...'

  try {
    const task: any = await strategyStore.startBacktest({
      ...form.value,
      vt_symbols: vtSymbols,
      setting: strategyStore.strategies.find(item => item.name === form.value.strategy_name)?.setting || {}
    })

    taskId.value = task.task_id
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

function onShowDetail(runId: string): void {
  router.push({ name: 'runs', query: { run_id: runId } })
}

async function onDelete(runId: string): Promise<void> {
  await strategyStore.deleteRun(runId)
  ElMessage.success('已删除')
}

onMounted(async () => {
  await strategyStore.fetchStrategies()
  await strategyStore.fetchRuns()

  const end: Date = new Date()
  const start: Date = new Date(end.getTime() - 3 * 365 * 24 * 3600 * 1000)

  form.value.end = end.toISOString().slice(0, 19)
  form.value.start = start.toISOString().slice(0, 19)

  wsClient.on('backtest_progress', (message: any) => {
    if (message.task_id !== taskId.value) {
      return
    }

    percent.value = message.percent || 0
    progressMessage.value = message.message || ''

    if (message.status === 'finished' || message.status === 'failed') {
      running.value = false
      strategyStore.fetchRuns()
    }
  })
})

onBeforeUnmount(() => {
  running.value = false
})
</script>

<style scoped>
.table-box {
  height: calc(100vh - 200px);
}

.progress-text {
  margin-top: 6px;
  color: #909399;
  font-size: 12px;
}
</style>
