import { defineStore } from 'pinia'
import client from '@/api/client'
import wsClient from '@/api/ws'
import type { MonitorColumn, RowData } from '@/api/types'

/**
 * The monitoring tables of the trading platform.
 *
 * The rows are stored per channel and keyed by the primary key of the
 * table, so that the incremental events can be applied in place.
 */
export const useMonitorStore = defineStore('monitor', {
  state: () => ({
    rows: {} as Record<string, Record<string, RowData>>,
    order: {} as Record<string, string[]>,
    columns: {} as Record<string, MonitorColumn[]>,
    logs: [] as RowData[]
  }),

  getters: {
    getRows: state => (channel: string): RowData[] => {
      const keys: string[] = state.order[channel] || []
      return keys.map(key => state.rows[channel]?.[key]).filter(Boolean)
    },

    getColumns: state => (channel: string): MonitorColumn[] => state.columns[channel] || []
  },

  actions: {
    async loadColumns(channel: string): Promise<void> {
      const response = await client.get(`/trading/columns/${channel}`)
      this.columns[channel] = response.data.columns
    },

    loadColumnsFromMeta(meta: any): void {
      this.columns[meta.channel] = meta.columns
    },

    async loadSnapshot(channel: string): Promise<void> {
      const response = await client.get(`/trading/snapshot/${channel}`)
      this.applySnapshot(channel, response.data, '')
    },

    applySnapshot(channel: string, rows: RowData[], dataKey: string): void {
      const map: Record<string, RowData> = {}
      const order: string[] = []

      for (const row of rows) {
        const key: string = dataKey ? String(row[dataKey] ?? '') : String(row.tradeid ?? row.time ?? order.length)
        map[key] = row
        order.unshift(key)
      }

      this.rows[channel] = map
      this.order[channel] = order
    },

    applyUpsert(channel: string, key: string, row: RowData): void {
      if (!this.rows[channel]) {
        this.rows[channel] = {}
      }
      if (!this.order[channel]) {
        this.order[channel] = []
      }

      const existing: number = this.order[channel].indexOf(key)

      if (existing >= 0) {
        this.rows[channel][key] = { ...this.rows[channel][key], ...row }
      } else {
        this.rows[channel][key] = row
        this.order[channel].unshift(key)
      }
    },

    appendLog(rows: RowData[]): void {
      this.logs = [...rows.reverse(), ...this.logs].slice(0, 500)
    },

    subscribe(channels: string[]): void {
      wsClient.subscribe(channels)
    }
  }
})
