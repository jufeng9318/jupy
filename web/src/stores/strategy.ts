import { defineStore } from 'pinia'
import client from '@/api/client'
import type { BacktestRun, BacktestTask, StrategyEntry, StrategyParameter } from '@/api/types'

/**
 * The strategy management state of the current user.
 */
export const useStrategyStore = defineStore('strategy', {
  state: () => ({
    strategies: [] as StrategyEntry[],
    current: '' ,
    source: '',
    parameters: {} as Record<string, StrategyParameter>,
    runs: [] as BacktestRun[],
    task: null as BacktestTask | null
  }),

  actions: {
    async fetchStrategies(): Promise<void> {
      const response = await client.get('/strategies')
      this.strategies = response.data
    },

    async select(name: string): Promise<void> {
      this.current = name

      const response = await client.get(`/strategies/${name}/source`)
      this.source = response.data.source

      await this.fetchParameters()
    },

    async fetchParameters(): Promise<void> {
      if (!this.current) {
        this.parameters = {}
        return
      }

      const response = await client.get(`/strategies/${this.current}/parameters`)
      this.parameters = response.data
    },

    async saveSource(source: string): Promise<void> {
      await client.put(`/strategies/${this.current}/source`, { source })
      this.source = source
    },

    async checkSource(source: string): Promise<any> {
      return (await client.post(`/strategies/${this.current}/source/check`, { source })).data
    },

    async reload(): Promise<void> {
      await client.post(`/strategies/${this.current}/reload`)
      await this.fetchParameters()
    },

    async updateSetting(setting: Record<string, any>): Promise<void> {
      await client.put(`/strategies/${this.current}/setting`, { setting })
      await this.fetchStrategies()
    },

    async create(name: string, source: string): Promise<void> {
      await client.post('/strategies', { name, source })
      await this.fetchStrategies()
    },

    async importStrategy(name: string, source: string): Promise<void> {
      await client.post('/strategies/import', { name, source })
      await this.fetchStrategies()
    },

    async remove(name: string): Promise<void> {
      await client.delete(`/strategies/${name}`)
      await this.fetchStrategies()

      if (this.current === name) {
        this.current = ''
        this.source = ''
        this.parameters = {}
      }
    },

    async fetchRuns(): Promise<void> {
      const response = await client.get('/backtests/runs')
      this.runs = response.data
    },

    async startBacktest(payload: any): Promise<BacktestTask> {
      const response = await client.post('/backtests', payload)
      this.task = response.data
      return response.data
    },

    async startOptimization(payload: any): Promise<BacktestTask> {
      const response = await client.post('/backtests/optimize', payload)
      this.task = response.data
      return response.data
    },

    async fetchOptimization(optimizationId: string): Promise<BacktestRun[]> {
      const response = await client.get(`/backtests/optimizations/${optimizationId}`)
      return response.data.runs
    },

    async rerun(runId: string): Promise<BacktestTask> {
      const response = await client.post(`/backtests/runs/${runId}/rerun`)
      this.task = response.data
      return response.data
    },

    async fetchRunSource(runId: string): Promise<string> {
      const response = await client.get(`/backtests/runs/${runId}/source`)
      return response.data.source
    },

    async fetchTask(taskId: string): Promise<BacktestTask> {
      const response = await client.get(`/backtests/tasks/${taskId}`)
      this.task = response.data
      return response.data
    },

    async cancelTask(taskId: string): Promise<void> {
      await client.post(`/backtests/tasks/${taskId}/cancel`)
    },

    async deleteRun(runId: string): Promise<void> {
      await client.delete(`/backtests/runs/${runId}`)
      await this.fetchRuns()
    }
  }
})
