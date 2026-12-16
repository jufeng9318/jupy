<template>
  <el-table
    :data="rows"
    size="small"
    border
    stripe
    height="100%"
    highlight-current-row
    empty-text="暂无数据"
    @row-click="onRowClick"
  >
    <el-table-column
      v-for="column in columns"
      :key="column.field"
      :prop="column.field"
      :label="column.display"
      :min-width="widthOf(column.field)"
      show-overflow-tooltip
    />
  </el-table>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { MonitorColumn, RowData } from '@/api/types'

const props = defineProps<{
  columns: MonitorColumn[]
  rows: RowData[]
}>()

const emit = defineEmits<{
  (e: 'row-click', row: RowData): void
}>()

function onRowClick(row: RowData): void {
  emit('row-click', row)
}

const widths: Record<string, number> = {
  datetime: 110,
  time: 110,
  gateway_name: 100,
  exchange: 90,
  direction: 80,
  offset: 80,
  status: 100,
  type: 90
}

function widthOf(field: string): number {
  return widths[field] || 120
}

const rows = computed(() => props.rows)
</script>
