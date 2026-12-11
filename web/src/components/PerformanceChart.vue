<template>
  <div ref="container" class="performance-chart"></div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'

const props = defineProps<{
  rows: Record<string, any>[]
}>()

const container = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null

function render(): void {
  if (!container.value) {
    return
  }

  if (!chart) {
    chart = echarts.init(container.value)
  }

  const dates: string[] = props.rows.map(row => String(row.date || ''))
  const balance: number[] = props.rows.map(row => Number(row.balance || 0))
  const drawdown: number[] = props.rows.map(row => Number(row.drawdown || 0))
  const netPnl: number[] = props.rows.map(row => Number(row.net_pnl || 0))

  chart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['权益', '回撤', '当日盈亏'] },
    grid: { left: 60, right: 30, top: 40, bottom: 40 },
    xAxis: { type: 'category', data: dates },
    yAxis: [
      { type: 'value', name: '权益' },
      { type: 'value', name: '盈亏' }
    ],
    series: [
      { name: '权益', type: 'line', data: balance, smooth: true },
      { name: '回撤', type: 'line', data: drawdown, areaStyle: { opacity: 0.2 } },
      { name: '当日盈亏', type: 'bar', yAxisIndex: 1, data: netPnl }
    ]
  })
}

onMounted(render)

watch(() => props.rows, render, { deep: true })

onBeforeUnmount(() => {
  chart?.dispose()
  chart = null
})
</script>

<style scoped>
.performance-chart {
  width: 100%;
  height: 100%;
  min-height: 420px;
}
</style>
