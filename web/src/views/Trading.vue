<template>
  <div>
    <el-card shadow="never" class="section">
      <template #header>
        <div class="card-header">
          <span>交易接口</span>
          <span class="header-hint">已添加 {{ trading.gateways.length }} / {{ trading.catalog.length }} 个接口</span>
        </div>
      </template>

      <el-alert
        type="info"
        :closable="false"
        class="gateway-result"
        title="只需添加要用的接口，不必安装全部。选中 CTP、HTS 等接口后点击“添加”，系统会自动安装并加载，无需重启。"
      />

      <el-table
        :data="trading.catalog"
        size="small"
        border
        stripe
        max-height="280"
        highlight-current-row
        empty-text="暂无接口目录"
        @current-change="onSelectCatalog"
      >
        <el-table-column prop="name" label="接口" width="120" />
        <el-table-column prop="display_name" label="名称" width="150" />
        <el-table-column label="交易品种" min-width="160">
          <template #default="{ row }">{{ (row.products || []).join('、') || '-' }}</template>
        </el-table-column>
        <el-table-column label="支持系统" width="160">
          <template #default="{ row }">{{ (row.platforms || []).join(' / ') || '-' }}</template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-tag v-if="row.ready" type="success" size="small">已就绪</el-tag>
            <el-tag v-else-if="row.registered" type="warning" size="small">已添加</el-tag>
            <el-tag v-else-if="row.installed" type="info" size="small">已安装未添加</el-tag>
            <el-tag v-else size="small">未添加</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100">
          <template #default="{ row }">
            <el-button
              size="small"
              type="primary"
              link
              :disabled="row.registered || adding"
              @click.stop="onAddGateway(row)"
            >
              {{ row.registered ? '已添加' : '添加' }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="selectedGateway" class="gateway-detail">
        <el-descriptions :column="2" border size="small" class="gateway-guide">
          <el-descriptions-item label="接口">{{ selectedGateway.display_name }}（{{ selectedGateway.name }}）</el-descriptions-item>
          <el-descriptions-item label="安装包">{{ selectedGateway.package || '-' }}</el-descriptions-item>
          <el-descriptions-item label="安装命令">
            <code v-if="selectedGateway.install_command">{{ selectedGateway.install_command }}</code>
            <span v-else>-</span>
          </el-descriptions-item>
          <el-descriptions-item label="配置文件">{{ selectedGateway.connect_file || '-' }}</el-descriptions-item>
          <el-descriptions-item label="账号说明" :span="2">{{ selectedGateway.account_hint || '-' }}</el-descriptions-item>
          <el-descriptions-item v-if="selectedGateway.notes" label="注意事项" :span="2">{{ selectedGateway.notes }}</el-descriptions-item>
        </el-descriptions>

        <el-alert
          v-if="!selectedGateway.platform_supported"
          type="warning"
          :closable="false"
          class="gateway-result"
          :title="`${selectedGateway.display_name} 不支持当前操作系统，请在 ${(selectedGateway.platforms || []).join(' / ')} 上连接`"
        />

        <el-alert
          v-else-if="!selectedGateway.registered"
          type="info"
          :closable="false"
          class="gateway-result"
          :title="`点击下方“添加”即可启用 ${selectedGateway.display_name}。若尚未安装，服务器会自动安装 ${selectedGateway.package}。`"
        />

        <el-form label-width="120px" size="small" class="gateway-form">
          <el-form-item v-for="field in connectFields" :key="field.name" :label="field.name">
            <el-select v-if="field.type === 'list'" v-model="connectSetting[field.name]" :disabled="!selectedGateway.registered">
              <el-option v-for="option in field.options" :key="option" :label="option" :value="option" />
            </el-select>
            <el-input
              v-else
              v-model="connectSetting[field.name]"
              :type="field.secret ? 'password' : 'text'"
              :show-password="field.secret"
              :disabled="!selectedGateway.registered"
            />
          </el-form-item>

          <el-form-item>
            <el-button
              type="success"
              :loading="adding"
              :disabled="selectedGateway.registered || !selectedGateway.platform_supported"
              @click="onAddGateway(selectedGateway)"
            >
              添加
            </el-button>
            <el-button
              type="primary"
              :loading="connecting"
              :disabled="!auth.tradingEnabled || !selectedGateway.registered"
              @click="onConnect"
            >
              连接
            </el-button>
            <el-button
              type="danger"
              :loading="disconnecting"
              :disabled="!auth.tradingEnabled || !selectedGateway.registered"
              @click="onDisconnect"
            >
              断开
            </el-button>
          </el-form-item>
        </el-form>

        <el-alert v-if="gatewayResult" :type="gatewayResult.type" :closable="false" :title="gatewayResult.message" class="gateway-result" />
        <el-alert v-if="!auth.tradingEnabled" type="warning" :closable="false" title="实盘交易未开启，可查看连接方式，但无法真正连接交易接口" />
      </div>
    </el-card>

    <el-card shadow="never" class="section">
      <template #header>
        <div class="card-header">
          <span>合约查询</span>
          <div class="card-tools">
            <el-input
              v-model="contractKeyword"
              size="small"
              placeholder="按代码/名称过滤，如 rb 或 600000"
              style="width: 240px"
              clearable
              @keyup.enter="onSearchContracts"
            />
            <el-button size="small" type="primary" :loading="contractLoading" @click="onSearchContracts">查询</el-button>
          </div>
        </div>
      </template>

      <el-table :data="trading.contracts" size="small" border stripe max-height="260" empty-text="暂无合约">
        <el-table-column prop="vt_symbol" label="合约代码" width="170" />
        <el-table-column prop="name" label="名称" min-width="140" />
        <el-table-column prop="exchange" label="交易所" width="100" />
        <el-table-column prop="pricetick" label="最小变动价位" width="120" />
        <el-table-column prop="size" label="合约乘数" width="100" />
        <el-table-column prop="min_volume" label="最小下单量" width="110" />
        <el-table-column label="操作" width="150">
          <template #default="{ row }">
            <el-button size="small" link type="primary" @click="onShowContract(row)">详情</el-button>
            <el-button size="small" link type="primary" @click="onApplyContract(row)">填入下单</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="contractVisible" title="合约详情" width="560px">
      <el-descriptions v-if="currentContract" :column="2" border size="small">
        <el-descriptions-item v-for="field in contractFields" :key="field.key" :label="field.label">
          {{ currentContract[field.key] }}
        </el-descriptions-item>
      </el-descriptions>
    </el-dialog>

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

    <Monitor class="monitor-section" @fill-close="onFillClose" />
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import KlineChart from '@/components/KlineChart.vue'
import Monitor from '@/views/Monitor.vue'
import wsClient from '@/api/ws'
import type { GatewayCatalogItem, GatewayField, RowData } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { useBarStore } from '@/stores/bar'
import { useTradingStore } from '@/stores/trading'

const auth = useAuthStore()
const barStore = useBarStore()
const trading = useTradingStore()

const connectGateway = ref('')
const connectSetting = ref<Record<string, any>>({})
const connectFields = ref<GatewayField[]>([])
const selectedGateway = ref<GatewayCatalogItem | null>(null)
const connecting = ref(false)
const disconnecting = ref(false)
const adding = ref(false)
const gatewayResult = ref<{ type: 'success' | 'warning' | 'error'; message: string } | null>(null)

const contractKeyword = ref('')
const contractLoading = ref(false)
const contractVisible = ref(false)
const currentContract = ref<RowData | null>(null)

const contractFields: { key: string; label: string }[] = [
  { key: 'vt_symbol', label: '合约代码' },
  { key: 'symbol', label: '代码' },
  { key: 'exchange', label: '交易所' },
  { key: 'name', label: '名称' },
  { key: 'product', label: '类型' },
  { key: 'size', label: '合约乘数' },
  { key: 'pricetick', label: '最小变动价位' },
  { key: 'price_digits', label: '价格小数位' },
  { key: 'min_volume', label: '最小下单量' },
  { key: 'gateway_name', label: '接口' }
]

async function onSelectCatalog(row: GatewayCatalogItem | null): Promise<void> {
  if (!row) {
    return
  }

  connectGateway.value = row.name
  gatewayResult.value = null

  const form: GatewayCatalogItem = await trading.loadGatewayForm(row.name)
  selectedGateway.value = form
  connectFields.value = form.fields || []
  connectSetting.value = { ...(form.setting || {}) }
}

async function refreshGatewayView(gatewayName: string): Promise<void> {
  await trading.loadGateways()
  await trading.loadCatalog()
  await trading.loadExchanges()

  const current: GatewayCatalogItem | undefined = trading.catalog.find(item => item.name === gatewayName)
  if (current) {
    await onSelectCatalog(current)
  }
}

async function onAddGateway(row: GatewayCatalogItem): Promise<void> {
  if (row.registered) {
    ElMessage.info(`${row.display_name}已经添加`)
    return
  }

  if (!row.platform_supported) {
    ElMessage.warning(`${row.display_name}不支持当前操作系统`)
    return
  }

  try {
    await ElMessageBox.confirm(
      `将添加${row.display_name}。若尚未安装，服务器会自动安装 ${row.package}。只需添加要用的接口，不必安装全部。`,
      '添加交易接口',
      { type: 'info', confirmButtonText: '添加', cancelButtonText: '取消' }
    )
  } catch (error) {
    return
  }

  adding.value = true
  gatewayResult.value = { type: 'warning', message: `正在添加${row.display_name}，安装接口包可能需要几分钟` }

  try {
    const message: string = await trading.addGateway(row.name)
    await refreshGatewayView(row.name)
    gatewayResult.value = { type: 'success', message }
    ElMessage.success(message)
  } catch (error) {
    gatewayResult.value = { type: 'error', message: `添加${row.display_name}失败，请查看提示信息` }
  } finally {
    adding.value = false
  }
}

async function onConnect(): Promise<void> {
  if (!connectGateway.value) {
    ElMessage.warning('请选择网关')
    return
  }

  connecting.value = true

  try {
    const message: string = await trading.connect(connectGateway.value, connectSetting.value)
    gatewayResult.value = { type: 'success', message }
    ElMessage.success(message)
  } catch (error) {
    gatewayResult.value = { type: 'error', message: `连接${connectGateway.value}失败，请查看日志确认原因` }
  } finally {
    connecting.value = false
  }
}

async function onDisconnect(): Promise<void> {
  if (!connectGateway.value) {
    ElMessage.warning('请选择网关')
    return
  }

  disconnecting.value = true

  try {
    const message: string = await trading.disconnect(connectGateway.value)
    gatewayResult.value = { type: 'success', message }
    ElMessage.success(message)
  } catch (error) {
    gatewayResult.value = { type: 'error', message: `断开${connectGateway.value}失败，请查看日志确认原因` }
  } finally {
    disconnecting.value = false
  }
}

async function onSearchContracts(): Promise<void> {
  contractLoading.value = true

  try {
    await trading.loadContracts(contractKeyword.value.trim())
  } catch (error) {
    // The error is already reported by the http interceptor
  } finally {
    contractLoading.value = false
  }
}

function onShowContract(row: RowData): void {
  currentContract.value = row
  contractVisible.value = true
}

function onApplyContract(row: RowData): void {
  trading.symbol = String(row.symbol || '')
  trading.exchange = String(row.exchange || '')
  ElMessage.success('已填入下单代码与交易所')
}

function onFillClose(payload: RowData): void {
  trading.symbol = String(payload.symbol || '')
  trading.exchange = String(payload.exchange || '')
  trading.direction = String(payload.direction || '多')
  trading.offset = String(payload.offset || '平')
  trading.volume = String(payload.volume || '')
  trading.gatewayName = String(payload.gateway_name || trading.gatewayName)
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
  await trading.loadCatalog()
  await trading.loadExchanges()
  await trading.loadContracts()

  const preferred: GatewayCatalogItem | undefined =
    trading.catalog.find(item => item.registered) || trading.catalog.find(item => item.name === 'CTP') || trading.catalog[0]

  if (preferred) {
    await onSelectCatalog(preferred)
  }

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
  max-width: 640px;
  margin-top: 16px;
}

.gateway-detail {
  margin-top: 16px;
}

.gateway-guide {
  margin-bottom: 12px;
}

.header-hint {
  color: #909399;
  font-size: 13px;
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

.gateway-result {
  margin-bottom: 8px;
}

.monitor-section {
  display: block;
  margin-top: 16px;
}
</style>
