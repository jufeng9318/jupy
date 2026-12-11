<template>
  <div>
    <el-row :gutter="16">
      <el-col :span="9">
      <el-card shadow="never">
        <template #header>交易下单</template>

        <el-form label-width="90px" size="small">
          <el-form-item label="交易所">
            <el-select v-model="trading.exchange" placeholder="请选择">
              <el-option v-for="item in trading.exchanges" :key="item" :label="item" :value="item" />
            </el-select>
          </el-form-item>

          <el-form-item label="代码">
            <el-input v-model="trading.symbol" placeholder="如 rb2410" @keyup.enter="onSymbolChange" />
          </el-form-item>

          <el-form-item label="方向">
            <el-radio-group v-model="trading.direction">
              <el-radio-button label="多" />
              <el-radio-button label="空" />
            </el-radio-group>
          </el-form-item>

          <el-form-item label="开平">
            <el-select v-model="trading.offset" placeholder="请选择">
              <el-option label="开" value="开" />
              <el-option label="平" value="平" />
              <el-option label="平今" value="平今" />
              <el-option label="平昨" value="平昨" />
            </el-select>
          </el-form-item>

          <el-form-item label="类型">
            <el-select v-model="trading.orderType" placeholder="请选择">
              <el-option label="限价" value="限价" />
              <el-option label="市价" value="市价" />
              <el-option label="STOP" value="STOP" />
              <el-option label="FAK" value="FAK" />
              <el-option label="FOK" value="FOK" />
            </el-select>
          </el-form-item>

          <el-form-item label="价格">
            <el-input v-model="trading.price" placeholder="市价可留空" />
          </el-form-item>

          <el-form-item label="数量">
            <el-input v-model="trading.volume" placeholder="请输入数量" />
          </el-form-item>

          <el-form-item label="接口">
            <el-select v-model="trading.gatewayName" placeholder="请选择">
              <el-option v-for="item in trading.gateways" :key="item" :label="item" :value="item" />
            </el-select>
          </el-form-item>

          <el-form-item>
            <el-button type="primary" :disabled="!auth.tradingEnabled" @click="onSendOrder">委托</el-button>
            <el-button :disabled="!auth.tradingEnabled" @click="onCancelAll">全撤</el-button>
          </el-form-item>

          <el-alert v-if="!auth.tradingEnabled" type="warning" :closable="false" title="实盘交易未开启，仅可查看行情" />
        </el-form>
      </el-card>

      <el-card shadow="never" class="depth-card">
        <template #header>五档行情</template>
        <DepthPanel :tick="tick" :digits="trading.priceDigits" />
      </el-card>
      </el-col>

      <el-col :span="15">
      <el-card shadow="never">
        <template #header>当前委托</template>
        <div class="table-box">
          <DataTable :columns="orderColumns" :rows="orderRows" />
        </div>
      </el-card>
      </el-col>
    </el-row>

    <Monitor class="monitor-section" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import DataTable from '@/components/DataTable.vue'
import DepthPanel from '@/components/DepthPanel.vue'
import Monitor from '@/views/Monitor.vue'
import { useAuthStore } from '@/stores/auth'
import { useTradingStore } from '@/stores/trading'
import { useMonitorStore } from '@/stores/monitor'

const auth = useAuthStore()
const trading = useTradingStore()
const monitorStore = useMonitorStore()

const tick = ref<any>({})

const orderColumns = computed(() => monitorStore.getColumns('order'))
const orderRows = computed(() => monitorStore.getRows('order'))

async function onSymbolChange(): Promise<void> {
  if (!trading.symbol || !trading.exchange) {
    return
  }

  const vtSymbol: string = `${trading.symbol}.${trading.exchange}`

  await trading.loadContract(vtSymbol)
  await trading.subscribe()
}

async function onSendOrder(): Promise<void> {
  try {
    const vtOrderid: string = await trading.sendOrder()
    ElMessage.success(`委托已发送：${vtOrderid}`)
  } catch (error) {
    // The error is already reported by the http interceptor
  }
}

async function onCancelAll(): Promise<void> {
  const count: number = await trading.cancelAll()
  ElMessage.success(`已撤销 ${count} 笔委托`)
}

onMounted(async () => {
  await trading.loadGateways()
  await trading.loadExchanges()
  await trading.loadContracts()
  await monitorStore.loadColumns('order')
  await monitorStore.loadSnapshot('order')
  await monitorStore.loadColumns('tick')
  await monitorStore.loadSnapshot('tick')

  monitorStore.subscribe(['tick', 'order'])
})
</script>

<style scoped>
.depth-card {
  margin-top: 16px;
}

.table-box {
  height: 420px;
}

.monitor-section {
  display: block;
  margin-top: 16px;
}
</style>
