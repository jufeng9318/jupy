<template>
  <div>
    <el-card shadow="never" class="section risk-card">
      <div class="risk-bar">
        <div class="risk-status">
          <el-tag :type="trading.status.trading_halted ? 'danger' : 'success'" size="small">
            {{ trading.status.trading_halted ? '紧急停止中' : '交易正常' }}
          </el-tag>
          <el-tag type="info" size="small">
            {{ auth.tradingEnabled ? '实盘开关已开启' : '实盘开关未开启' }}
          </el-tag>
          <el-tag :type="trading.status.paper_connected ? 'success' : 'info'" size="small">
            模拟盘{{ trading.status.paper_connected ? '已连接' : '未连接' }}
          </el-tag>
        </div>
        <div class="card-tools">
          <el-button
            v-if="trading.status.trading_halted"
            size="small"
            type="success"
            :loading="resuming"
            @click="onEmergencyResume"
          >
            解除紧急停止
          </el-button>
          <el-button
            v-else
            size="small"
            type="danger"
            :loading="stopping"
            @click="onEmergencyStop"
          >
            紧急停止
          </el-button>
        </div>
      </div>
      <el-alert
        v-if="trading.status.trading_halted"
        type="error"
        :closable="false"
        class="gateway-result emergency-alert"
        title="已触发紧急停止：活动委托已全部撤销，运行中的策略已自动暂停，当前禁止新委托与连接网关；撤单、断开与模拟盘重置仍然可用。"
      />
    </el-card>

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
        title="只需添加要用的接口，不必安装全部。选中 CTP、HTS 等接口后点击“添加”，系统会自动安装并加载，无需重启；内置模拟盘 PAPER 开箱即用。"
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
          v-else-if="!selectedGateway.registered && selectedGateway.paper"
          type="info"
          :closable="false"
          class="gateway-result"
          title="点击下方“添加”即可启用内置模拟盘，无需安装接口包。"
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
              :disabled="!canConnectSelected"
              @click="onConnect"
            >
              连接
            </el-button>
            <el-button
              type="danger"
              :loading="disconnecting"
              :disabled="!canDisconnectSelected"
              @click="onDisconnect"
            >
              断开
            </el-button>
          </el-form-item>
        </el-form>

        <el-alert v-if="gatewayResult" :type="gatewayResult.type" :closable="false" :title="gatewayResult.message" class="gateway-result" />
        <el-alert
          v-if="!auth.tradingEnabled && !selectedGateway.paper"
          type="warning"
          :closable="false"
          title="实盘交易未开启，实盘接口无法连接；可使用内置模拟盘（PAPER）进行模拟交易"
        />
      </div>
    </el-card>

    <el-card v-if="paperAvailable" shadow="never" class="section">
      <template #header>
        <div class="card-header">
          <span>模拟盘行情与账户</span>
          <el-tag :type="trading.status.paper_connected ? 'success' : 'warning'" size="small">
            {{ trading.status.paper_connected ? '模拟盘已连接' : '模拟盘未连接，请先在上方连接 PAPER' }}
          </el-tag>
        </div>
      </template>

      <el-form :inline="true" size="small" class="paper-form">
        <el-form-item label="合约代码">
          <el-input v-model="paperTick.symbol" placeholder="如 600000" style="width: 140px" />
        </el-form-item>
        <el-form-item label="交易所">
          <el-select v-model="paperTick.exchange" style="width: 120px">
            <el-option v-for="item in trading.exchanges" :key="item" :label="item" :value="item" />
          </el-select>
        </el-form-item>
        <el-form-item label="最新价">
          <el-input v-model="paperTick.price" placeholder="如 10.5" style="width: 120px" />
        </el-form-item>
        <el-form-item>
          <el-button
            type="primary"
            :loading="pushingTick"
            :disabled="!trading.status.paper_connected"
            @click="onPushPaperTick"
          >
            推送模拟行情
          </el-button>
          <el-button type="warning" plain :loading="resettingPaper" @click="onResetPaper">
            重置模拟账户
          </el-button>
          <el-button size="small" plain @click="openPaperRule">合约规则</el-button>
        </el-form-item>
      </el-form>

      <div class="paper-summary">
        <span>初始资金：{{ formatMoney(trading.reconciliation?.paper?.initial_capital) }}</span>
        <span>可用资金：{{ formatMoney(trading.reconciliation?.paper?.available) }}</span>
        <span>冻结资金：{{ formatMoney(trading.reconciliation?.paper?.frozen) }}</span>
        <span>累计手续费：{{ formatMoney(trading.reconciliation?.paper?.fees) }}</span>
        <el-tag :type="trading.reconciliation?.consistent === false ? 'danger' : 'success'" size="small">
          对账{{ trading.reconciliation?.consistent === false ? '异常' : '一致' }}
        </el-tag>
      </div>

      <el-alert
        type="info"
        :closable="false"
        class="gateway-result"
        title="模拟行情默认买一/卖一价等于最新价；下单后可按该行情成交，未成交挂单会在下一次推送行情时重新撮合。涨跌停、滑点与双边费率可在“合约规则”中配置。"
      />
    </el-card>

    <el-dialog v-model="paperRuleVisible" title="模拟盘合约规则" width="520px">
      <el-alert
        type="info"
        :closable="false"
        class="gateway-result"
        title="A 股默认涨跌停 ±10%，其他品种默认不限制；滑点默认 0，多/空费率默认等于模拟盘手续费率。留空字段保持不变。"
      />
      <el-form label-width="120px" size="small">
        <el-form-item label="合约代码">
          <el-input v-model="paperRuleForm.vt_symbol" placeholder="如 600000.SSE" />
        </el-form-item>
        <el-form-item label="涨跌停比例">
          <el-input v-model="paperRuleForm.price_limit" placeholder="如 0.1，0 表示关闭" />
        </el-form-item>
        <el-form-item label="滑点比例">
          <el-input v-model="paperRuleForm.slippage" placeholder="如 0.01" />
        </el-form-item>
        <el-form-item label="多头费率">
          <el-input v-model="paperRuleForm.long_rate" placeholder="如 0.001" />
        </el-form-item>
        <el-form-item label="空头费率">
          <el-input v-model="paperRuleForm.short_rate" placeholder="如 0.002" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="paperRuleVisible = false">取消</el-button>
        <el-button type="primary" :loading="paperRuleSaving" @click="onSavePaperRule">保存规则</el-button>
      </template>
    </el-dialog>

    <el-card shadow="never" class="section">
      <template #header>
        <div class="card-header">
          <span>网关连接监控与成交回报对账</span>
          <el-button size="small" @click="refreshStatus">刷新</el-button>
        </div>
      </template>

      <el-table
        :data="trading.status.gateways"
        size="small"
        border
        stripe
        empty-text="暂无网关"
      >
        <el-table-column prop="name" label="网关" width="120" />
        <el-table-column label="类型" width="90">
          <template #default="{ row }">
            <el-tag :type="row.paper ? 'info' : 'danger'" size="small">
              {{ row.paper ? '模拟盘' : '实盘' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="连接" width="100">
          <template #default="{ row }">
            <el-tag :type="row.connected ? 'success' : 'warning'" size="small">
              {{ row.connected ? '已连接' : '未连接' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="重连状态" width="130">
          <template #default="{ row }">
            <el-tag v-if="row.reconnecting" type="warning" size="small">自动重连中</el-tag>
            <span v-else>{{ row.desired ? '期望连接' : '未请求连接' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="重连次数" width="90">
          <template #default="{ row }">{{ row.reconnect_count }}</template>
        </el-table-column>
        <el-table-column label="最近重连" width="170">
          <template #default="{ row }">{{ formatTime(row.last_reconnect_at) || '-' }}</template>
        </el-table-column>
        <el-table-column prop="last_error" label="最近错误" min-width="180" />
      </el-table>

      <div class="paper-summary">
        <el-tag
          :type="trading.reconciliation?.trade_reconciliation?.consistent === false ? 'danger' : 'success'"
          size="small"
        >
          成交回报{{ trading.reconciliation?.trade_reconciliation?.consistent === false ? '异常' : '一致' }}
        </el-tag>
        <span>委托：{{ trading.reconciliation?.trade_reconciliation?.order_count ?? '-' }}</span>
        <span>成交：{{ trading.reconciliation?.trade_reconciliation?.trade_count ?? '-' }}</span>
      </div>

      <el-alert
        v-for="(item, index) in (trading.reconciliation?.trade_reconciliation?.anomalies || [])"
        :key="index"
        type="error"
        :closable="false"
        class="gateway-result"
        :title="item"
      />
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
              <el-button type="primary" :disabled="!canSendOrder" @click="onSendOrder">委托</el-button>
              <el-button :disabled="!canCancelAll" @click="onCancelAll">全撤</el-button>
            </el-form-item>

            <el-alert v-if="!canSendOrder" type="warning" :closable="false" :title="orderBlockedMessage" />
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
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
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
const stopping = ref(false)
const resuming = ref(false)
const pushingTick = ref(false)
const resettingPaper = ref(false)
const paperRuleVisible = ref(false)
const paperRuleSaving = ref(false)
const paperRuleForm = ref({
  vt_symbol: '600000.SSE',
  price_limit: '',
  slippage: '',
  long_rate: '',
  short_rate: ''
})
const gatewayResult = ref<{ type: 'success' | 'warning' | 'error'; message: string } | null>(null)

const paperTick = ref({
  symbol: '600000',
  exchange: 'SSE',
  price: ''
})

const paperAvailable = computed<boolean>(() =>
  trading.status.paper_registered
  || trading.catalog.some(item => Boolean(item.paper) && item.registered)
)

const selectedPaper = computed<boolean>(() => Boolean(selectedGateway.value?.paper))

const canConnectSelected = computed<boolean>(() => {
  if (!selectedGateway.value || !selectedGateway.value.registered) {
    return false
  }
  if (trading.status.trading_halted) {
    return false
  }
  return selectedPaper.value || auth.tradingEnabled
})

const canDisconnectSelected = computed<boolean>(() => {
  if (!selectedGateway.value || !selectedGateway.value.registered) {
    return false
  }
  if (selectedPaper.value) {
    return true
  }
  return auth.tradingEnabled || trading.status.trading_halted
})

function isPaperGatewayName(gatewayName: string): boolean {
  if (!gatewayName) {
    return false
  }
  if (gatewayName === 'PAPER') {
    return true
  }
  return Boolean(trading.catalog.find(item => item.name === gatewayName)?.paper)
}

const selectedOrderPaper = computed<boolean>(() => isPaperGatewayName(trading.gatewayName))

const canSendOrder = computed<boolean>(() =>
  !trading.status.trading_halted && (auth.tradingEnabled || selectedOrderPaper.value)
)

const canCancelAll = computed<boolean>(() =>
  auth.tradingEnabled || selectedOrderPaper.value || trading.status.trading_halted
)

const orderBlockedMessage = computed<string>(() => {
  if (trading.status.trading_halted) {
    return '紧急停止中，禁止新委托'
  }
  return '实盘交易未开启，请选择内置模拟盘 PAPER 进行模拟下单，或仅查看行情'
})

function formatMoney(value: any): string {
  if (typeof value !== 'number' || Number.isNaN(value)) {
    return '-'
  }
  return value.toFixed(2)
}

function formatTime(value: string | undefined | null): string {
  if (!value) {
    return ''
  }
  return value.replace('T', ' ').slice(0, 19)
}

function openPaperRule(): void {
  paperRuleForm.value = {
    vt_symbol: '600000.SSE',
    price_limit: '',
    slippage: '',
    long_rate: '',
    short_rate: ''
  }
  paperRuleVisible.value = true
}

async function onSavePaperRule(): Promise<void> {
  const vtSymbol: string = paperRuleForm.value.vt_symbol.trim()
  if (!vtSymbol) {
    ElMessage.warning('请输入合约代码')
    return
  }

  const payload: Record<string, any> = { vt_symbol: vtSymbol }
  const fields: Array<'price_limit' | 'slippage' | 'long_rate' | 'short_rate'> = [
    'price_limit',
    'slippage',
    'long_rate',
    'short_rate'
  ]

  for (const field of fields) {
    const raw: string = paperRuleForm.value[field].trim()
    if (raw === '') {
      continue
    }

    const value: number = Number(raw)
    if (!Number.isFinite(value) || value < 0) {
      ElMessage.warning(`${field} 必须是不小于 0 的数字`)
      return
    }
    payload[field] = value
  }

  paperRuleSaving.value = true

  try {
    const rule = await trading.setPaperRule(payload)
    ElMessage.success(
      `已保存 ${rule.vt_symbol} 规则：涨跌停${rule.price_limit}，滑点${rule.slippage}，多/空费率${rule.long_rate}/${rule.short_rate}`
    )
    paperRuleVisible.value = false
  } catch (error) {
    // The error is already reported by the http interceptor
  } finally {
    paperRuleSaving.value = false
  }
}

async function confirmLiveAction(title: string, phrase: string, message: string): Promise<boolean> {
  try {
    await ElMessageBox.prompt(message, title, {
      type: 'warning',
      confirmButtonText: '确认',
      cancelButtonText: '取消',
      inputPlaceholder: phrase,
      inputValidator: (value: string) => value === phrase || `请输入“${phrase}”`
    })
    return true
  } catch (error) {
    return false
  }
}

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
    let confirmToken: string = ''

    if (!isPaperGatewayName(connectGateway.value)) {
      const confirmed: boolean = await confirmLiveAction(
        '实盘连接二次确认',
        '确认实盘连接',
        `连接实盘接口 ${connectGateway.value} 将进入真实交易环境，请输入“确认实盘连接”继续。`
      )
      if (!confirmed) {
        return
      }

      const confirmation = await trading.issueLiveConfirm('connect', connectGateway.value)
      confirmToken = confirmation.token
    }

    const message: string = await trading.connect(
      connectGateway.value,
      connectSetting.value,
      confirmToken
    )
    gatewayResult.value = { type: 'success', message }
    ElMessage.success(message)
    await refreshStatus()
  } catch (error) {
    gatewayResult.value = { type: 'error', message: `连接${connectGateway.value}失败，请查看日志确认原因` }
  } finally {
    connecting.value = false
  }
}

async function refreshStatus(): Promise<void> {
  await trading.loadStatus()
  await trading.loadReconciliation()
}

async function onEmergencyStop(): Promise<void> {
  try {
    await ElMessageBox.confirm(
      '紧急停止将撤销所有网关的活动委托、自动暂停运行中的策略，并禁止新的委托与网关连接，确认继续？',
      '紧急停止',
      { type: 'warning', confirmButtonText: '立即停止', cancelButtonText: '取消' }
    )
  } catch (error) {
    return
  }

  stopping.value = true

  try {
    const result: { count: number; message: string } = await trading.emergencyStop()
    await trading.loadReconciliation()
    ElMessage.warning(result.message)
  } catch (error) {
    // The error is already reported by the http interceptor
  } finally {
    stopping.value = false
  }
}

async function onEmergencyResume(): Promise<void> {
  resuming.value = true

  try {
    const message: string = await trading.emergencyResume()
    await trading.loadReconciliation()
    ElMessage.success(message)
  } catch (error) {
    // The error is already reported by the http interceptor
  } finally {
    resuming.value = false
  }
}

async function onPushPaperTick(): Promise<void> {
  const symbol: string = paperTick.value.symbol.trim()
  const exchange: string = paperTick.value.exchange
  const price: number = Number(paperTick.value.price)

  if (!symbol || !exchange) {
    ElMessage.warning('请填写模拟行情的合约代码与交易所')
    return
  }

  if (!Number.isFinite(price) || price <= 0) {
    ElMessage.warning('请输入大于 0 的模拟行情价格')
    return
  }

  pushingTick.value = true

  try {
    await trading.paperTick({ symbol, exchange, price })
    await trading.loadReconciliation()
    ElMessage.success(`已推送模拟行情：${symbol}.${exchange} @ ${price}`)
  } catch (error) {
    // The error is already reported by the http interceptor
  } finally {
    pushingTick.value = false
  }
}

async function onResetPaper(): Promise<void> {
  try {
    await ElMessageBox.confirm(
      '重置模拟账户将清空模拟盘的委托、成交与持仓，并恢复初始资金，确认继续？',
      '重置模拟账户',
      { type: 'warning', confirmButtonText: '重置', cancelButtonText: '取消' }
    )
  } catch (error) {
    return
  }

  resettingPaper.value = true

  try {
    await trading.paperReset()
    await trading.loadReconciliation()
    ElMessage.success('模拟账户已重置')
  } catch (error) {
    // The error is already reported by the http interceptor
  } finally {
    resettingPaper.value = false
  }
}

async function onDisconnect(): Promise<void> {
  if (!connectGateway.value) {
    ElMessage.warning('请选择网关')
    return
  }

  if (!isPaperGatewayName(connectGateway.value)) {
    try {
      await ElMessageBox.confirm(
        `断开实盘网关 ${connectGateway.value} 不会自动平仓，确认继续？`,
        '断开实盘网关',
        { type: 'warning', confirmButtonText: '断开', cancelButtonText: '取消' }
      )
    } catch (error) {
      return
    }
  }

  disconnecting.value = true

  try {
    const message: string = await trading.disconnect(connectGateway.value)
    gatewayResult.value = { type: 'success', message }
    ElMessage.success(message)
    await refreshStatus()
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
    let confirmToken: string = ''

    if (!selectedOrderPaper.value) {
      const confirmed: boolean = await confirmLiveAction(
        '实盘下单二次确认',
        '确认实盘下单',
        `将向实盘接口 ${trading.gatewayName} 发送委托：${trading.symbol} ${trading.direction} ${trading.volume} @ ${trading.price || '市价'}，请输入“确认实盘下单”继续。`
      )
      if (!confirmed) {
        return
      }

      const confirmation = await trading.issueLiveConfirm('order', trading.gatewayName, {
        symbol: trading.symbol,
        exchange: trading.exchange,
        direction: trading.direction,
        offset: trading.offset,
        volume: Number(trading.volume),
        price: Number(trading.price || 0)
      })
      confirmToken = confirmation.token
    }

    const vtOrderid: string = await trading.sendOrder(confirmToken)
    ElMessage.success(`委托已发送：${vtOrderid}`)
    await trading.loadReconciliation()
  } catch (error) {
    // The error is already reported by the http interceptor
  }
}

async function onCancelAll(): Promise<void> {
  const count: number = await trading.cancelAll()
  ElMessage.success(`已撤销 ${count} 笔委托`)
  await trading.loadReconciliation()
}

onMounted(async () => {
  await trading.loadGateways()
  await trading.loadCatalog()
  await trading.loadExchanges()
  await trading.loadContracts()
  await trading.loadStatus()
  await trading.loadReconciliation()

  if (!trading.gatewayName) {
    if (trading.gateways.includes('PAPER')) {
      trading.gatewayName = 'PAPER'
    } else if (trading.gateways.length) {
      trading.gatewayName = trading.gateways[0]
    }
  }

  if (!trading.exchange) {
    trading.exchange = trading.exchanges.includes('SSE') ? 'SSE' : (trading.exchanges[0] || '')
  }

  if (trading.exchanges.length && !trading.exchanges.includes(paperTick.value.exchange)) {
    paperTick.value.exchange = trading.exchanges.includes('SSE') ? 'SSE' : trading.exchanges[0]
  }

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

.risk-card {
  margin-top: 0;
}

.risk-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.risk-status {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.emergency-alert {
  margin-top: 12px;
  margin-bottom: 0;
}

.paper-form {
  margin-bottom: 4px;
}

.paper-summary {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 12px;
  color: #606266;
  font-size: 13px;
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
