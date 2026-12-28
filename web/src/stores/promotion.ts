import { defineStore } from 'pinia'
import client from '@/api/client'
import type {
  PromotionEvaluation,
  PromotionRecord,
  PromotionSettings
} from '@/api/types'

/**
 * Promotion readiness evaluation, thresholds and acceptance records.
 */
export const usePromotionStore = defineStore('promotion', {
  state: () => ({
    settings: {
      min_total_return: null,
      min_sharpe_ratio: null,
      max_drawdown_percent: null
    } as PromotionSettings,
    records: [] as PromotionRecord[],
    evaluation: null as PromotionEvaluation | null,
    loading: false
  }),

  actions: {
    async fetchSettings(): Promise<PromotionSettings> {
      const response = await client.get('/promotions/settings')
      this.settings = {
        min_total_return: response.data.min_total_return ?? null,
        min_sharpe_ratio: response.data.min_sharpe_ratio ?? null,
        max_drawdown_percent: response.data.max_drawdown_percent ?? null
      }
      return this.settings
    },

    async saveSettings(payload: Record<string, number | null>): Promise<PromotionSettings> {
      const response = await client.put('/promotions/settings', payload)
      this.settings = {
        min_total_return: response.data.min_total_return ?? null,
        min_sharpe_ratio: response.data.min_sharpe_ratio ?? null,
        max_drawdown_percent: response.data.max_drawdown_percent ?? null
      }
      return this.settings
    },

    async evaluate(payload: Record<string, any>): Promise<PromotionEvaluation> {
      const response = await client.post('/promotions/checks', payload)
      this.evaluation = response.data
      return response.data
    },

    async createRecord(payload: Record<string, any>): Promise<PromotionRecord> {
      const response = await client.post('/promotions', payload)
      const record: PromotionRecord = response.data
      this.records.unshift(record)
      return record
    },

    async fetchRecords(filters: Record<string, string> = {}): Promise<PromotionRecord[]> {
      this.loading = true
      try {
        const response = await client.get('/promotions', { params: filters })
        this.records = response.data
        return response.data
      } finally {
        this.loading = false
      }
    },

    async fetchRecord(promotionId: string): Promise<PromotionRecord> {
      const response = await client.get(`/promotions/${promotionId}`)
      return response.data
    }
  }
})
