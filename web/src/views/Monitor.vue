<template>
  <div class="monitor">
    <el-card shadow="never">
      <template #header>实时监控</template>

      <el-tabs v-model="active" @tab-change="onTabChange">
        <el-tab-pane label="行情" name="tick" />
        <el-tab-pane label="委托" name="order" />
        <el-tab-pane label="活动委托" name="active_order" />
        <el-tab-pane label="成交" name="trade" />
        <el-tab-pane label="持仓" name="position" />
        <el-tab-pane label="资金" name="account" />
        <el-tab-pane label="报价" name="quote" />
        <el-tab-pane label="日志" name="log" />
      </el-tabs>

      <div class="toolbar">
        <el-button size="small" @click="reload">刷新</el-button>
        <el-button size="small" @click="downloadCsv">导出CSV</el-button>

        <el-button
          v-if="active === 'order' || active === 'active_order'"
          size="small"
          type="danger"
          :disabled="!canCancelSelected"
          @click="onCancelOrder"
        >
          撤选中委托
        </el-button>

        <el-button
          v-if="active === 'position'"
          size="small"
          type="warning"
          :disabled="!canCloseSelected"
          @click="onClosePosition"
        >
          平选中持仓
        </el-button>

        <span v-if="active === 'order' || active === 'active_order' || active === 'position'" class="selection-tip">
          点击行选中记录
        </span>
      </div>

      <div v-if="!auth.tradingEnabled && (active === 'order' || active === 'active_order' || active === 'position')" class="disabled-tip">
        <el-alert type="warning" :closable="false" title="实盘交易未开启，仅可对内置模拟盘（PAPER）的委托与持仓执行撤单或平仓" />
      </div>

      <div class="table-box">
        <DataTable v-if="active !== 'log'" :columns="columns" :rows="rows" @row-click="onRowClick" />
        <el-table v-else :data="monitorStore.logs" size="small" border stripe height="100%" empty-text="暂无日志">
          <el-table-column prop="time" label="时间" width="200" />
          <el-table-column prop="gateway_name" label="接口" width="120" />
          <el-table-column prop="msg" label="信息" />
        </el-table>
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { ElMessage } from 'element-plus'
import DataTable from '@/components/DataTable.vue'
import wsClient from '@/api/ws'
import type { RowData } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { useMonitorStore } from '@/stores/monitor'
import { useTradingStore } from '@/stores/trading'

const emit = defineEmits<{
  (e: 'fill-close', payload: RowData): void
}>()

const auth = useAuthStore()
const monitorStore = useMonitorStore()
const trading = useTradingStore()

const active = ref('tick')
const selectedRow = ref<RowData | null>(null)

const channels = ['tick', 'order', 'trade', 'position', 'account', 'quote', 'log']

const ACTIVE_STATUSES: string[] = ['提交中', '未成交', '部分成交']

const columns = computed(() => {
  if (active.value === 'active_order') {
    return monitorStore.getColumns('order')
  }

  return monitorStore.getColumns(active.value)
})

const rows = computed(() => {
  if (active.value === 'active_order') {
    return monitorStore.getRows('order').filter(row => ACTIVE_STATUSES.includes(String(row.status)))
  }

  return monitorStore.getRows(active.value)
})

function isPaperRow(row: RowData | null): boolean {
  if (!row) {
    return false
  }

  if (row.gateway_name === 'PAPER') {
    return true
  }

  return Boolean(trading.catalog.find(item => item.name === row.gateway_name)?.paper)
}

const canCancelSelected = computed<boolean>(() => {
  if (!selectedRow.value) {
    return false
  }

  return auth.tradingEnabled || isPaperRow(selectedRow.value)
})

const canCloseSelected = computed<boolean>(() => {
  if (!selectedRow.value || trading.status.trading_halted) {
    return false
  }

  return auth.tradingEnabled || isPaperRow(selectedRow.value)
})

function onRowClick(row: RowData): void {
  selectedRow.value = row
}

async function onTabChange(): Promise<void> {
  selectedRow.value = null

  if (active.value === 'active_order') {
    await monitorStore.loadColumns('order')
    await monitorStore.loadSnapshot('order')
    return
  }

  await monitorStore.loadColumns(active.value)
  await monitorStore.loadSnapshot(active.value)
}

async function reload(): Promise<void> {
  if (active.value === 'active_order') {
    await monitorStore.loadSnapshot('order')
  } else {
    await monitorStore.loadSnapshot(active.value)
  }

  selectedRow.value = null
  ElMessage.success('已刷新')
}

async function onCancelOrder(): Promise<void> {
  const vtOrderId: string = String(selectedRow.value?.vt_orderid || '')

  if (!vtOrderId) {
    ElMessage.warning('所选委托缺少委托号')
    return
  }

  try {
    await trading.cancelOrder(vtOrderId)
    ElMessage.success(`已提交撤单请求：${vtOrderId}`)
    selectedRow.value = null
  } catch (error) {
    // The error is already reported by the http interceptor
  }
}

async function onClosePosition(): Promise<void> {
  const vtSymbol: string = String(selectedRow.value?.vt_symbol || '')

  if (!vtSymbol) {
    ElMessage.warning('所选持仓缺少合约代码')
    return
  }

  try {
    const payload: RowData = await trading.closePosition(vtSymbol)
    emit('fill-close', payload)
    ElMessage.success('已回填平仓委托，请确认价格后下单')
  } catch (error) {
    // The error is already reported by the http interceptor
  }
}

function downloadCsv(): void {
  if (!columns.value.length) {
    return
  }

  const header: string[] = columns.value.map(column => column.display)
  const lines: string[] = [header.join(',')]

  for (const row of rows.value) {
    const values: string[] = columns.value.map(column => {
      const value: any = row[column.field]
      return value === undefined || value === null ? '' : String(value).replace(/,/g, ' ')
    })
    lines.push(values.join(','))
  }

  const blob = new Blob(['\uFEFF' + lines.join('\n')], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)

  const link = document.createElement('a')
  link.href = url
  link.download = `${active.value}.csv`
  link.click()

  URL.revokeObjectURL(url)
}

onMounted(async () => {
  await trading.loadStatus()

  for (const channel of channels) {
    await monitorStore.loadColumns(channel)
  }

  await monitorStore.loadSnapshot(active.value)

  monitorStore.subscribe(channels)

  wsClient.on('snapshot', (message: any) => {
    monitorStore.applySnapshot(message.channel, message.rows, message.data_key)
  })

  wsClient.on('tick', (message: any) => {
    monitorStore.applyUpsert('tick', message.key, message.data)
  })

  wsClient.on('order', (message: any) => {
    monitorStore.applyUpsert('order', message.key, message.data)
  })

  wsClient.on('position', (message: any) => {
    monitorStore.applyUpsert('position', message.key, message.data)
  })

  wsClient.on('account', (message: any) => {
    monitorStore.applyUpsert('account', message.key, message.data)
  })

  wsClient.on('quote', (message: any) => {
    monitorStore.applyUpsert('quote', message.key, message.data)
  })

  wsClient.on('trade', (message: any) => {
    monitorStore.applyUpsert('trade', message.key, message.data)
  })

  wsClient.on('log_batch', (message: any) => {
    monitorStore.appendLog(message.rows)
  })
})

onBeforeUnmount(() => {
  wsClient.unsubscribe(channels)
})
</script>

<style scoped>
.toolbar {
  margin-bottom: 8px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.selection-tip {
  color: #909399;
  font-size: 12px;
}

.disabled-tip {
  margin-bottom: 8px;
}

.table-box {
  height: 420px;
}
</style>
