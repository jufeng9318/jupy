import { defineStore } from 'pinia'
import client from '@/api/client'
import type {
  StrategyRun,
  StrategyRunFlattenResult,
  StrategyRunOverview,
  StrategyRunReconciliation
} from '@/api/types'

/**
 * The live strategy runs of the current user.
 */
export const useStrategyRunStore = defineStore('strategyRun', {
  state: () => ({
    runs: [] as StrategyRun[],
    current: null as StrategyRun | null,
    reconciliation: null as StrategyRunReconciliation | null,
    overview: null as StrategyRunOverview | null,
    loading: false
  }),

  actions: {
    async fetchRuns(): Promise<void> {
      this.loading = true
      try {
        const response = await client.get('/strategy-runs')
        this.runs = response.data
      } finally {
        this.loading = false
      }
    },

    async fetchOverview(): Promise<StrategyRunOverview> {
      const response = await client.get('/strategy-runs/overview')
      this.overview = response.data
      return response.data
    },

    async create(payload: Record<string, any>): Promise<StrategyRun> {
      const response = await client.post('/strategy-runs', payload)
      const snapshot: StrategyRun = response.data
      this.updateRun(snapshot)
      return snapshot
    },

    async createFromBacktest(payload: Record<string, any>): Promise<StrategyRun> {
      const response = await client.post('/strategy-runs/from-backtest', payload)
      const snapshot: StrategyRun = response.data
      this.updateRun(snapshot)
      return snapshot
    },

    async updateConfig(runId: string, payload: Record<string, any>): Promise<StrategyRun> {
      const response = await client.put(`/strategy-runs/${runId}/config`, payload)
      const snapshot: StrategyRun = response.data
      this.updateRun(snapshot)
      return snapshot
    },

    async cloneRun(runId: string, payload: Record<string, any> = {}): Promise<StrategyRun> {
      const response = await client.post(`/strategy-runs/${runId}/clone`, payload)
      const snapshot: StrategyRun = response.data
      this.updateRun(snapshot)
      return snapshot
    },

    async start(runId: string, confirmRestart = false): Promise<StrategyRun> {
      const response = await client.post(`/strategy-runs/${runId}/start`, {
        confirm_restart: confirmRestart
      })
      this.updateRun(response.data)
      return response.data
    },

    async pause(runId: string): Promise<StrategyRun> {
      const response = await client.post(`/strategy-runs/${runId}/pause`)
      this.updateRun(response.data)
      return response.data
    },

    async resume(runId: string): Promise<StrategyRun> {
      const response = await client.post(`/strategy-runs/${runId}/resume`)
      this.updateRun(response.data)
      return response.data
    },

    async stop(runId: string): Promise<StrategyRun> {
      const response = await client.post(`/strategy-runs/${runId}/stop`)
      this.updateRun(response.data)
      return response.data
    },

    async stopWithFlatten(runId: string): Promise<StrategyRunFlattenResult> {
      const response = await client.post(`/strategy-runs/${runId}/stop-with-flatten`)
      const result: StrategyRunFlattenResult = response.data
      this.updateRun(result.run)
      return result
    },

    async ackAlert(runId: string, alertId: string): Promise<void> {
      await client.post(`/strategy-runs/${runId}/alerts/${alertId}/ack`)
      await this.fetchDetail(runId)
    },

    async remove(runId: string): Promise<void> {
      await client.delete(`/strategy-runs/${runId}`)
      this.runs = this.runs.filter(item => item.run_id !== runId)

      if (this.current?.run_id === runId) {
        this.current = null
        this.reconciliation = null
      }
    },

    async fetchDetail(runId: string): Promise<StrategyRun> {
      const response = await client.get(`/strategy-runs/${runId}`)
      const snapshot: StrategyRun = response.data
      this.current = snapshot
      this.updateRun(snapshot)
      return snapshot
    },

    async fetchReconciliation(runId: string): Promise<StrategyRunReconciliation> {
      const response = await client.get(`/strategy-runs/${runId}/reconciliation`)
      this.reconciliation = response.data
      return response.data
    },

    updateRun(snapshot: StrategyRun): void {
      const index: number = this.runs.findIndex(item => item.run_id === snapshot.run_id)

      if (index >= 0) {
        this.runs.splice(index, 1, { ...this.runs[index], ...snapshot })
      } else {
        this.runs.unshift(snapshot)
      }

      if (this.current?.run_id === snapshot.run_id) {
        this.current = snapshot
      }
    },

    handleEvent(snapshot: StrategyRun): void {
      this.updateRun(snapshot)
    }
  }
})
