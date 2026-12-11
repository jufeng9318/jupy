<template>
  <div ref="container" class="kline-chart"></div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { init, dispose } from 'klinecharts'
import type { KlineBar } from '@/api/types'

const props = defineProps<{
  bars: KlineBar[]
}>()

const container = ref<HTMLDivElement | null>(null)
let chart: any = null

function toKlineData(bars: KlineBar[]): any[] {
  return bars.map(bar => ({
    timestamp: bar.timestamp,
    open: bar.open,
    high: bar.high,
    low: bar.low,
    close: bar.close,
    volume: bar.volume,
    turnover: bar.turnover
  }))
}

function render(): void {
  if (!container.value) {
    return
  }

  if (!chart) {
    chart = init(container.value, { styles: { candle: { bar: { upColor: '#ef232a', downColor: '#14b143' } } } })
    chart.applyNewData(toKlineData(props.bars))
    chart.scrollToRealTime()
    return
  }

  chart.applyNewData(toKlineData(props.bars))
}

onMounted(render)

watch(() => props.bars, render, { deep: true })

onBeforeUnmount(() => {
  if (chart) {
    dispose(chart)
    chart = null
  }
})
</script>

<style scoped>
.kline-chart {
  width: 100%;
  height: 100%;
  min-height: 480px;
}
</style>
