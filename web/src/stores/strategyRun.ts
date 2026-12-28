import { defineStore } from 'pinia'
import client from '@/api/client'
import type {
  StrategyRun,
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

    async create(payload: Record<string, any>): Promise<StrategyRun> {
      const response = await client.post('/strategy-runs', payload)
      const snapshot: StrategyRun = response.data
      this.updateRun(snapshot)
      return snapshot
    },

    async start(runId: string): Promise<StrategyRun> {
      const response = await client.post(`/strategy-runs/${runId}/start`)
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
        this.runs.splice(index, 1, snapshot)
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
