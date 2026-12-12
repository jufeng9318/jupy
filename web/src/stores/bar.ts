import { defineStore } from 'pinia'
import client from '@/api/client'
import wsClient from '@/api/ws'
import type { KlineBar } from '@/api/types'

/**
 * The candle series shown in the trading page.
 *
 * The history is loaded from the rest interface, while the realtime
 * bars are pushed by the websocket and merged into the same series.
 */
export const useBarStore = defineStore('bar', {
  state: () => ({
    vtSymbol: '',
    interval: '1m',
    source: 'lab',
    labName: 'default',
    bars: [] as KlineBar[],
    loading: false
  }),

  getters: {
    hasData: state => state.bars.length > 0
  },

  actions: {
    async loadHistory(vtSymbol: string, interval?: string, source?: string): Promise<void> {
      if (!vtSymbol) {
        this.vtSymbol = ''
        this.bars = []
        return
      }

      this.loading = true
      this.vtSymbol = vtSymbol

      if (interval) {
        this.interval = interval
      }

      if (source) {
        this.source = source
      }

      try {
        const response = await client.get(`/trading/bars/${vtSymbol}`, {
          params: {
            interval: this.interval,
            source: this.source,
            lab_name: this.labName,
            count: 1000
          }
        })

        this.bars = response.data
      } finally {
        this.loading = false
      }
    },

    applyBar(bar: KlineBar): void {
      const last = this.bars[this.bars.length - 1]

      if (!last || bar.timestamp > last.timestamp) {
        this.bars = [...this.bars, bar]
        return
      }

      if (bar.timestamp === last.timestamp) {
        const bars = [...this.bars]
        bars[bars.length - 1] = bar
        this.bars = bars
      }
    },

    subscribe(): void {
      // The symbols of a websocket connection are shared by all the
      // channels, so the bars of every contract are received and the
      // ones of the current contract are picked by the frontend
      wsClient.subscribe(['bar'])
    },

    unsubscribe(): void {
      wsClient.unsubscribe(['bar'])
    }
  }
})
