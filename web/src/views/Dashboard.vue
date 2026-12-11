<template>
  <div>
    <el-row :gutter="16">
      <el-col :span="6" v-for="item in cards" :key="item.label">
        <el-card shadow="never">
          <div class="card-label">{{ item.label }}</div>
          <div class="card-value">{{ item.value }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="section">
      <template #header>接口信息</template>
      <el-descriptions :column="2" border>
        <el-descriptions-item label="VeighNa 版本">{{ info.vnpy_version || '-' }}</el-descriptions-item>
        <el-descriptions-item label="Python 版本">{{ info.python_version || '-' }}</el-descriptions-item>
        <el-descriptions-item label="FastAPI 版本">{{ info.fastapi_version || '-' }}</el-descriptions-item>
        <el-descriptions-item label="当前用户">{{ auth.profile?.username || '-' }}</el-descriptions-item>
        <el-descriptions-item label="实盘交易">{{ auth.tradingEnabled ? '已开启' : '未开启' }}</el-descriptions-item>
        <el-descriptions-item label="用户角色">{{ auth.profile?.role || '-' }}</el-descriptions-item>
      </el-descriptions>
    </el-card>

    <el-card shadow="never" class="section">
      <template #header>最近回测记录</template>
      <el-table :data="strategyStore.runs.slice(0, 10)" size="small" empty-text="暂无回测记录">
        <el-table-column prop="strategy_name" label="策略" width="160" />
        <el-table-column prop="status" label="状态" width="100" />
        <el-table-column prop="start_time" label="开始时间" width="220" />
        <el-table-column prop="total_return" label="总收益率" width="120" />
        <el-table-column prop="sharpe_ratio" label="夏普比率" width="120" />
      </el-table>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, computed } from 'vue'
import client from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { useStrategyStore } from '@/stores/strategy'

const auth = useAuthStore()
const strategyStore = useStrategyStore()

const info = ref<any>({})

const gateways = ref<string[]>([])
const contracts = ref<any[]>([])

const cards = computed(() => [
  { label: '策略数量', value: strategyStore.strategies.length },
  { label: '回测记录', value: strategyStore.runs.length },
  { label: '交易接口', value: gateways.value.length },
  { label: '合约数量', value: contracts.value.length }
])

onMounted(async () => {
  const response = await client.get('/about')
  info.value = response.data

  await strategyStore.fetchStrategies()
  await strategyStore.fetchRuns()

  gateways.value = (await client.get('/trading/gateways')).data
  contracts.value = (await client.get('/trading/contracts')).data
})
</script>

<style scoped>
.card-label {
  color: #909399;
  font-size: 13px;
}

.card-value {
  font-size: 24px;
  font-weight: 600;
  margin-top: 8px;
}

.section {
  margin-top: 16px;
}
</style>
