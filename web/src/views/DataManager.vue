<template>
  <div>
    <el-card shadow="never" class="toolbar-card">
      <el-form inline size="small">
        <el-form-item label="数据目录">
          <el-input v-model="labName" placeholder="default" style="width: 200px" @keyup.enter="refresh" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="loading" @click="refresh">刷新</el-button>
        </el-form-item>
      </el-form>
      <div class="hint">目录对应服务端用户数据区 lab/&lt;数据目录&gt;，默认 default</div>
    </el-card>

    <el-tabs v-model="activeTab">
      <el-tab-pane label="数据浏览" name="browse">
        <el-card shadow="never">
          <el-table v-if="overview.length" :data="overview" size="small" border stripe>
            <el-table-column prop="vt_symbol" label="合约" min-width="150" />
            <el-table-column label="周期" width="90">
              <template #default="{ row }">{{ row.interval === '1m' ? '分钟线' : '日线' }}</template>
            </el-table-column>
            <el-table-column prop="count" label="记录数" width="100" />
            <el-table-column label="开始时间" min-width="170">
              <template #default="{ row }">{{ formatTime(row.start) }}</template>
            </el-table-column>
            <el-table-column label="结束时间" min-width="170">
              <template #default="{ row }">{{ formatTime(row.end) }}</template>
            </el-table-column>
            <el-table-column label="大小" width="100">
              <template #default="{ row }">{{ formatSize(row.size) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="190">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="onView(row)">查看</el-button>
                <el-button link type="primary" size="small" @click="onExport(row)">导出</el-button>
                <el-button link type="danger" size="small" @click="onDelete(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-else description="暂无数据，请先下载或导入" />
        </el-card>

        <el-card v-if="previewTitle" shadow="never" class="section">
          <template #header>{{ previewTitle }}</template>
          <div class="kline-box">
            <KlineChart :bars="bars" />
          </div>
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="下载与导入" name="transfer">
        <el-row :gutter="16">
          <el-col :span="12">
            <el-card shadow="never">
              <template #header>下载历史数据</template>

              <el-form label-width="90px" size="small">
                <el-form-item label="合约代码">
                  <el-input v-model="downloadForm.vt_symbol" placeholder="如 IF888.CFFEX" />
                </el-form-item>

                <el-form-item label="K线周期">
                  <el-select v-model="downloadForm.interval">
                    <el-option label="日线" value="d" />
                    <el-option label="分钟线" value="1m" />
                  </el-select>
                </el-form-item>

                <el-form-item label="开始日期">
                  <el-date-picker v-model="downloadForm.start" type="date" value-format="YYYY-MM-DD" />
                </el-form-item>

                <el-form-item label="结束日期">
                  <el-date-picker v-model="downloadForm.end" type="date" value-format="YYYY-MM-DD" />
                </el-form-item>

                <el-form-item>
                  <el-button type="primary" :loading="downloading" @click="onDownload">下载</el-button>
                </el-form-item>
              </el-form>

              <div class="hint">使用全局配置中的数据服务，大数据量下载可能需要数分钟</div>
            </el-card>
          </el-col>

          <el-col :span="12">
            <el-card shadow="never">
              <template #header>导入 CSV</template>

              <el-form label-width="90px" size="small">
                <el-form-item label="合约代码">
                  <el-input v-model="importForm.vt_symbol" placeholder="如 600000.SSE" />
                </el-form-item>

                <el-form-item label="K线周期">
                  <el-select v-model="importForm.interval">
                    <el-option label="日线" value="d" />
                    <el-option label="分钟线" value="1m" />
                  </el-select>
                </el-form-item>

                <el-form-item label="CSV 文件">
                  <el-upload
                    ref="uploadRef"
                    :auto-upload="false"
                    :limit="1"
                    accept=".csv"
                    @change="onFileChange"
                    @remove="onFileRemove"
                  >
                    <el-button size="small">选择文件</el-button>
                  </el-upload>
                </el-form-item>

                <el-form-item>
                  <el-button type="primary" :loading="importing" @click="onImport">导入</el-button>
                </el-form-item>
              </el-form>

              <div class="hint">字段：datetime, open, high, low, close, volume, turnover, open_interest</div>
            </el-card>
          </el-col>
        </el-row>
      </el-tab-pane>

      <el-tab-pane label="合约参数" name="contracts">
        <el-card shadow="never">
          <template #header>已有合约参数</template>

          <el-table v-if="contractRows.length" :data="contractRows" size="small" border stripe>
            <el-table-column prop="vt_symbol" label="合约" width="160" />
            <el-table-column prop="long_rate" label="多头费率" />
            <el-table-column prop="short_rate" label="空头费率" />
            <el-table-column prop="size" label="合约乘数" />
            <el-table-column prop="pricetick" label="最小变动价位" />
            <el-table-column prop="price_limit" label="涨跌停比例" />
            <el-table-column prop="slippage" label="滑点" />
          </el-table>
          <el-empty v-else description="暂无合约参数" />
        </el-card>

        <el-card shadow="never" class="section">
          <template #header>新增或修改</template>

          <el-form inline size="small">
            <el-form-item label="合约">
              <el-input v-model="contractForm.vt_symbol" placeholder="如 IF888.CFFEX" />
            </el-form-item>

            <el-form-item label="多头费率">
              <el-input-number v-model="contractForm.long_rate" :step="0.0001" :precision="4" :min="0" />
            </el-form-item>

            <el-form-item label="空头费率">
              <el-input-number v-model="contractForm.short_rate" :step="0.0001" :precision="4" :min="0" />
            </el-form-item>

            <el-form-item label="合约乘数">
              <el-input-number v-model="contractForm.size" :step="1" :min="1" />
            </el-form-item>

            <el-form-item label="最小变动价位">
              <el-input-number v-model="contractForm.pricetick" :step="0.01" :precision="4" :min="0" />
            </el-form-item>

            <el-form-item label="涨跌停比例">
              <el-input-number
                v-model="contractForm.price_limit"
                :step="0.01"
                :precision="2"
                :min="0"
                :value-on-clear="null"
                placeholder="默认 0.10"
              />
            </el-form-item>

            <el-form-item label="滑点">
              <el-input-number
                v-model="contractForm.slippage"
                :step="0.0001"
                :precision="4"
                :min="0"
                :value-on-clear="null"
                placeholder="默认 0"
              />
            </el-form-item>

            <el-form-item>
              <el-button type="primary" @click="onSaveContract">保存</el-button>
            </el-form-item>
          </el-form>

          <div class="hint">涨跌停比例与滑点留空时使用默认值（涨跌停 0.10，滑点 0）；涨跌停比例设为 0 表示不限制。</div>
        </el-card>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { UploadFile, UploadInstance } from 'element-plus'
import client from '@/api/client'
import KlineChart from '@/components/KlineChart.vue'
import type { BarInterval, ContractSetting, DataOverviewRow, KlineBar } from '@/api/types'

const labName = ref('default')
const activeTab = ref('browse')
const loading = ref(false)
const overview = ref<DataOverviewRow[]>([])

const bars = ref<KlineBar[]>([])
const previewTitle = ref('')

const downloadForm = ref<{ vt_symbol: string; interval: BarInterval; start: string; end: string }>({
  vt_symbol: '',
  interval: 'd',
  start: '',
  end: ''
})
const downloading = ref(false)

const importForm = ref<{ vt_symbol: string; interval: BarInterval }>({
  vt_symbol: '',
  interval: 'd'
})
const importFile = ref<UploadFile | null>(null)
const uploadRef = ref<UploadInstance | null>(null)
const importing = ref(false)

const contracts = ref<Record<string, ContractSetting>>({})
const contractRows = computed(() => Object.entries(contracts.value).map(([vt_symbol, setting]) => ({ vt_symbol, ...setting })))
const contractForm = ref<{
  vt_symbol: string
  long_rate: number
  short_rate: number
  size: number
  pricetick: number
  price_limit: number | null
  slippage: number | null
}>({
  vt_symbol: '',
  long_rate: 0.0003,
  short_rate: 0.0003,
  size: 10,
  pricetick: 0.01,
  price_limit: null,
  slippage: null
})

function toLocalIso(value: Date): string {
  const pad = (number: number): string => String(number).padStart(2, '0')

  return [
    value.getFullYear(),
    '-', pad(value.getMonth() + 1),
    '-', pad(value.getDate()),
    'T', pad(value.getHours()),
    ':', pad(value.getMinutes()),
    ':', pad(value.getSeconds())
  ].join('')
}

function recentRange(days: number): { start: string; end: string } {
  const end: Date = new Date()
  const start: Date = new Date(end.getTime() - days * 24 * 3600 * 1000)

  return { start: toLocalIso(start), end: toLocalIso(end) }
}

function formatTime(value: string): string {
  return value ? value.replace('T', ' ') : '-'
}

function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) {
    return `${(bytes / 1024 / 1024).toFixed(2)} MB`
  }

  if (bytes >= 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }

  return `${bytes} B`
}

async function refresh(): Promise<void> {
  loading.value = true

  try {
    const response = await client.get('/lab/overview', { params: { lab_name: labName.value } })
    overview.value = response.data
  } finally {
    loading.value = false
  }
}

async function fetchContracts(): Promise<void> {
  const response = await client.get('/lab/contracts', { params: { lab_name: labName.value } })
  contracts.value = response.data
}

async function onView(row: DataOverviewRow): Promise<void> {
  const days: number = row.interval === '1m' ? 30 : 365 * 3
  const range = recentRange(days)

  const response = await client.get(`/lab/bars/${row.vt_symbol}`, {
    params: {
      lab_name: labName.value,
      interval: row.interval,
      start: range.start,
      end: range.end
    }
  })

  bars.value = response.data
  previewTitle.value = `${row.vt_symbol} ${row.interval === '1m' ? '分钟线' : '日线'}（最近${row.interval === '1m' ? '30天' : '3年'}）`
}

async function onExport(row: DataOverviewRow): Promise<void> {
  const response = await client.get(`/lab/bars/${row.vt_symbol}/export`, {
    params: { lab_name: labName.value, interval: row.interval },
    responseType: 'blob'
  })

  const url: string = URL.createObjectURL(new Blob([response.data], { type: 'text/csv;charset=utf-8' }))
  const link: HTMLAnchorElement = document.createElement('a')

  link.href = url
  link.download = `${row.vt_symbol}_${row.interval}.csv`
  link.click()
  URL.revokeObjectURL(url)
}

async function onDelete(row: DataOverviewRow): Promise<void> {
  const label: string = row.interval === '1m' ? '分钟线' : '日线'

  await ElMessageBox.confirm(`确认删除 ${row.vt_symbol} 的${label}数据？`, '提示', { type: 'warning' })
  await client.delete(`/lab/bars/${row.vt_symbol}`, {
    params: { lab_name: labName.value, interval: row.interval }
  })

  ElMessage.success('已删除')

  if (previewTitle.value.startsWith(row.vt_symbol)) {
    bars.value = []
    previewTitle.value = ''
  }

  await refresh()
}

async function onDownload(): Promise<void> {
  if (!downloadForm.value.vt_symbol) {
    ElMessage.warning('请输入合约代码')
    return
  }

  downloading.value = true

  try {
    const response = await client.post('/lab/download', downloadForm.value, {
      params: { lab_name: labName.value },
      timeout: 600000
    })

    ElMessage.success(`下载完成：${response.data.vt_symbol} 共 ${response.data.count} 条`)
    downloadForm.value.vt_symbol = ''
    await refresh()
  } finally {
    downloading.value = false
  }
}

function onFileChange(file: UploadFile): void {
  importFile.value = file
}

function onFileRemove(): void {
  importFile.value = null
}

async function onImport(): Promise<void> {
  if (!importForm.value.vt_symbol) {
    ElMessage.warning('请输入合约代码')
    return
  }

  const raw = importFile.value?.raw
  if (!raw) {
    ElMessage.warning('请选择 CSV 文件')
    return
  }

  importing.value = true

  try {
    const formData: FormData = new FormData()
    formData.append('file', raw)

    const response = await client.post(`/lab/bars/${encodeURIComponent(importForm.value.vt_symbol)}/import`, formData, {
      params: { lab_name: labName.value, interval: importForm.value.interval },
      timeout: 120000
    })

    ElMessage.success(`导入完成：共 ${response.data.count} 条`)
    uploadRef.value?.clearFiles()
    importFile.value = null
    await refresh()
  } finally {
    importing.value = false
  }
}

async function onSaveContract(): Promise<void> {
  if (!contractForm.value.vt_symbol) {
    ElMessage.warning('请输入合约代码')
    return
  }

  await client.post('/lab/contracts', contractForm.value, {
    params: { lab_name: labName.value }
  })

  ElMessage.success('已保存')
  await fetchContracts()
}

onMounted(async () => {
  const range = recentRange(365)

  downloadForm.value.start = range.start.slice(0, 10)
  downloadForm.value.end = range.end.slice(0, 10)

  await refresh()
  await fetchContracts()
})
</script>

<style scoped>
.toolbar-card {
  margin-bottom: 16px;
}

.section {
  margin-top: 16px;
}

.kline-box {
  height: 520px;
}

.hint {
  color: #909399;
  font-size: 12px;
}
</style>
