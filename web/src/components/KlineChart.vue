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

// The series rendered on the chart, used to detect the incremental
// updates of the realtime bars
let rendered: KlineBar[] = []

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

function isIncremental(): boolean {
  // Check whether the new series only appends a bar to the rendered one
  const last = props.bars[props.bars.length - 1]
  const previous = rendered[rendered.length - 1]

  if (!last || !previous) {
    return false
  }

  // The last bar of the same timestamp was updated
  if (props.bars.length === rendered.length && last.timestamp === previous.timestamp) {
    return true
  }

  // A new bar was appended to the end of the series
  return props.bars.length === rendered.length + 1 && last.timestamp > previous.timestamp
}

function render(): void {
  if (!container.value) {
    return
  }

  if (!chart) {
    chart = init(container.value, { styles: { candle: { bar: { upColor: '#ef232a', downColor: '#14b143' } } } })
    chart.applyNewData(toKlineData(props.bars))
    chart.scrollToRealTime()
    rendered = [...props.bars]
    return
  }

  if (isIncremental()) {
    const last = props.bars[props.bars.length - 1]
    chart.updateData(toKlineData([last])[0])
    rendered = [...props.bars]
    return
  }

  chart.applyNewData(toKlineData(props.bars))
  rendered = [...props.bars]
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
