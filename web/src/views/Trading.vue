<template>
  <div>
    <el-card shadow="never" class="section">
      <template #header>交易接口</template>

      <el-form label-width="90px" size="small" class="gateway-form">
        <el-form-item label="接口">
          <el-select v-model="connectGateway" placeholder="请选择网关" @change="onGatewayChange">
            <el-option v-for="item in trading.gateways" :key="item" :label="item" :value="item" />
          </el-select>
        </el-form-item>

        <el-form-item v-for="key in Object.keys(connectSetting)" :key="key" :label="key">
          <el-input v-model="connectSetting[key]" />
        </el-form-item>

        <el-form-item>
          <el-button type="primary" :loading="connecting" :disabled="!auth.tradingEnabled" @click="onConnect">
            连接
          </el-button>
        </el-form-item>

        <el-alert v-if="!auth.tradingEnabled" type="warning" :closable="false" title="实盘交易未开启，无法连接交易接口" />
      </el-form>
    </el-card>

    <el-row :gutter="16" class="section">
      <el-col :span="8">
        <el-card shadow="never" class="order-card">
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
      </el-col>

      <el-col :span="16">
        <el-card shadow="never">
          <template #header>
            <div class="card-header">
              <span>K线行情</span>
              <div class="card-tools">
                <el-select v-model="barStore.interval" size="small" style="width: 100px" @change="onIntervalChange">
                  <el-option label="1分钟" value="1m" />
                  <el-option label="5分钟" value="5m" />
                  <el-option label="15分钟" value="15m" />
                  <el-option label="1小时" value="1h" />
                  <el-option label="日线" value="d" />
                </el-select>
                <el-select v-model="barStore.source" size="small" style="width: 120px" @change="onSourceChange">
                  <el-option label="用户数据" value="lab" />
                  <el-option label="平台数据库" value="database" />
                </el-select>
                <el-button size="small" :loading="barStore.loading" @click="refreshBars">刷新</el-button>
              </div>
            </div>
          </template>

          <div v-loading="barStore.loading" class="kline-box">
            <KlineChart v-if="barStore.hasData" :bars="barStore.bars" />
            <el-empty v-else description="暂无K线数据" />
          </div>
        </el-card>
      </el-col>
    </el-row>

    <Monitor class="monitor-section" />
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import KlineChart from '@/components/KlineChart.vue'
import Monitor from '@/views/Monitor.vue'
import wsClient from '@/api/ws'
import { useAuthStore } from '@/stores/auth'
import { useBarStore } from '@/stores/bar'
import { useTradingStore } from '@/stores/trading'

const auth = useAuthStore()
const barStore = useBarStore()
const trading = useTradingStore()

const connectGateway = ref('')
const connectSetting = ref<Record<string, any>>({})
const connecting = ref(false)

async function onGatewayChange(): Promise<void> {
  if (!connectGateway.value) {
    connectSetting.value = {}
    return
  }

  connectSetting.value = await trading.defaultSetting(connectGateway.value)
}

async function onConnect(): Promise<void> {
  if (!connectGateway.value) {
    ElMessage.warning('请选择网关')
    return
  }

  connecting.value = true

  try {
    const message: string = await trading.connect(connectGateway.value, connectSetting.value)
    ElMessage.success(message)
  } catch (error) {
    // The error is already reported by the http interceptor
  } finally {
    connecting.value = false
  }
}

function currentVtSymbol(): string {
  if (!trading.symbol || !trading.exchange) {
    return ''
  }

  return `${trading.symbol}.${trading.exchange}`
}

async function refreshBars(): Promise<void> {
  const vtSymbol: string = currentVtSymbol()

  if (!vtSymbol) {
    ElMessage.warning('请先选择交易所并输入合约代码')
    return
  }

  await barStore.loadHistory(vtSymbol)
  barStore.subscribe()
}

async function onSymbolChange(): Promise<void> {
  if (!trading.symbol || !trading.exchange) {
    return
  }

  await trading.subscribe()
  await refreshBars()
}

async function onIntervalChange(): Promise<void> {
  await barStore.loadHistory(currentVtSymbol())
}

async function onSourceChange(): Promise<void> {
  await barStore.loadHistory(currentVtSymbol())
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

  wsClient.on('bar', (message: any) => {
    if (message.data.interval !== barStore.interval) {
      return
    }

    if (message.data.vt_symbol !== barStore.vtSymbol) {
      return
    }

    barStore.applyBar(message.data)
  })
})

onBeforeUnmount(() => {
  barStore.unsubscribe()
})
</script>

<style scoped>
.section {
  margin-top: 16px;
}

.gateway-form {
  max-width: 560px;
}

.order-card {
  height: 100%;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.card-tools {
  display: flex;
  gap: 8px;
}

.kline-box {
  height: 420px;
}

.monitor-section {
  display: block;
  margin-top: 16px;
}
</style>
