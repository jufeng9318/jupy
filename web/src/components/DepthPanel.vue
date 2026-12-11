<template>
  <div class="depth">
    <div class="row ask" v-for="(price, index) in asks" :key="`ask-${index}`">
      <span class="label">卖{{ asks.length - index }}</span>
      <span class="price">{{ format(price) }}</span>
      <span class="volume">{{ format(askVolumes[asks.length - 1 - index]) }}</span>
    </div>

    <div class="row last">
      <span class="label">最新</span>
      <span class="price">{{ format(tick.last_price) }}</span>
      <span class="volume">{{ formatChange }}</span>
    </div>

    <div class="row bid" v-for="(price, index) in bids" :key="`bid-${index}`">
      <span class="label">买{{ index + 1 }}</span>
      <span class="price">{{ format(price) }}</span>
      <span class="volume">{{ format(bidVolumes[index]) }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { RowData } from '@/api/types'

const props = defineProps<{
  tick: RowData
  digits?: number
}>()

const digits = computed(() => props.digits ?? 2)

const asks = computed(() => {
  const values: number[] = []
  for (let i = 5; i >= 1; i--) {
    values.push(Number(props.tick[`ask_price_${i}`] || 0))
  }
  return values
})

const askVolumes = computed(() => {
  const values: number[] = []
  for (let i = 5; i >= 1; i--) {
    values.push(Number(props.tick[`ask_volume_${i}`] || 0))
  }
  return values
})

const bids = computed(() => {
  const values: number[] = []
  for (let i = 1; i <= 5; i++) {
    values.push(Number(props.tick[`bid_price_${i}`] || 0))
  }
  return values
})

const bidVolumes = computed(() => {
  const values: number[] = []
  for (let i = 1; i <= 5; i++) {
    values.push(Number(props.tick[`bid_volume_${i}`] || 0))
  }
  return values
})

const formatChange = computed(() => {
  const last: number = Number(props.tick.last_price || 0)
  const preClose: number = Number(props.tick.pre_close || 0)

  if (!preClose) {
    return '0.00%'
  }

  return `${(((last / preClose) - 1) * 100).toFixed(2)}%`
})

function format(value: number | undefined): string {
  return Number(value || 0).toFixed(digits.value)
}
</script>

<style scoped>
.depth {
  font-family: Consolas, Monaco, monospace;
  font-size: 13px;
}

.row {
  display: grid;
  grid-template-columns: 50px 1fr 1fr;
  padding: 3px 8px;
  gap: 8px;
}

.row .label {
  color: #909399;
}

.row .price {
  text-align: right;
}

.row .volume {
  text-align: right;
  color: #909399;
}

.row.ask .price {
  color: #f56c6c;
}

.row.bid .price {
  color: #67c23a;
}

.row.last {
  background-color: #f5f7fa;
  font-weight: 600;
  margin: 4px 0;
}
</style>
