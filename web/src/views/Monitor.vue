<template>
  <div class="monitor">
    <el-card shadow="never">
      <template #header>实时监控</template>

      <el-tabs v-model="active" @tab-change="onTabChange">
        <el-tab-pane label="行情" name="tick" />
        <el-tab-pane label="委托" name="order" />
        <el-tab-pane label="成交" name="trade" />
        <el-tab-pane label="持仓" name="position" />
        <el-tab-pane label="资金" name="account" />
        <el-tab-pane label="报价" name="quote" />
        <el-tab-pane label="日志" name="log" />
      </el-tabs>

      <div class="toolbar">
        <el-button size="small" @click="reload">刷新</el-button>
        <el-button size="small" @click="downloadCsv">导出CSV</el-button>
      </div>

      <div class="table-box">
        <DataTable v-if="active !== 'log'" :columns="columns" :rows="rows" />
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
import { useMonitorStore } from '@/stores/monitor'

const monitorStore = useMonitorStore()

const active = ref('tick')

const channels = ['tick', 'order', 'trade', 'position', 'account', 'quote', 'log']

const columns = computed(() => monitorStore.getColumns(active.value))
const rows = computed(() => monitorStore.getRows(active.value))

async function onTabChange(): Promise<void> {
  await monitorStore.loadColumns(active.value)
  await monitorStore.loadSnapshot(active.value)
}

async function reload(): Promise<void> {
  await monitorStore.loadSnapshot(active.value)
  ElMessage.success('已刷新')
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
  gap: 8px;
}

.table-box {
  height: 420px;
}
</style>
