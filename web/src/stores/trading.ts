import { defineStore } from 'pinia'
import client from '@/api/client'
import type {
  GatewayCatalogItem,
  PaperRule,
  ReconciliationResult,
  RowData,
  TradingStatus
} from '@/api/types'

/**
 * The trading state of the platform.
 */
export const useTradingStore = defineStore('trading', {
  state: () => ({
    gateways: [] as string[],
    catalog: [] as GatewayCatalogItem[],
    exchanges: [] as string[],
    contracts: [] as RowData[],
    gatewayName: '',
    symbol: '',
    exchange: '',
    direction: '多',
    offset: '',
    orderType: '限价',
    price: '',
    volume: '',
    status: {
      trading_enabled: false,
      trading_halted: false,
      paper_registered: false,
      paper_connected: false,
      gateways: []
    } as TradingStatus,
    reconciliation: null as ReconciliationResult | null
  }),

  actions: {
    async loadGateways(): Promise<void> {
      const response = await client.get('/trading/gateways')
      this.gateways = response.data
    },

    async loadCatalog(): Promise<void> {
      const response = await client.get('/trading/gateway-catalog')
      this.catalog = response.data
    },

    async loadGatewayForm(gatewayName: string): Promise<GatewayCatalogItem> {
      const response = await client.get(`/trading/gateways/${encodeURIComponent(gatewayName)}/form`)
      return response.data
    },

    async addGateway(gatewayName: string): Promise<string> {
      const response = await client.post(
        `/trading/gateways/${encodeURIComponent(gatewayName)}/add`,
        {},
        { timeout: 600000 }
      )
      return response.data.message
    },

    async loadExchanges(): Promise<void> {
      const response = await client.get('/trading/exchanges')
      this.exchanges = response.data
    },

    async loadContracts(flt: string = ''): Promise<void> {
      const response = await client.get('/trading/contracts', { params: { flt } })
      this.contracts = response.data
    },

    async connect(gatewayName: string, setting: any, confirmToken: string = ''): Promise<string> {
      const response = await client.post('/trading/connect', {
        gateway_name: gatewayName,
        setting,
        confirm_token: confirmToken
      })
      return response.data.message
    },

    async issueLiveConfirm(
      action: string,
      gatewayName: string,
      detail: Record<string, any> = {}
    ): Promise<{ token: string; expires_at: string }> {
      const response = await client.post('/trading/live/confirm', {
        action,
        gateway_name: gatewayName,
        detail
      })
      return response.data
    },

    async disconnect(gatewayName: string): Promise<string> {
      const response = await client.post('/trading/disconnect', { gateway_name: gatewayName })
      return response.data.message
    },

    async cancelOrder(vtOrderId: string): Promise<void> {
      await client.post(`/trading/orders/${encodeURIComponent(vtOrderId)}/cancel`, {
        vt_orderid: vtOrderId
      })
    },

    async defaultSetting(gatewayName: string): Promise<any> {
      const response = await client.get(`/trading/gateways/${gatewayName}/default-setting`)
      return response.data
    },

    async subscribe(): Promise<void> {
      await client.post('/trading/subscribe', {
        symbol: this.symbol,
        exchange: this.exchange,
        gateway_name: this.gatewayName
      })
    },

    async sendOrder(confirmToken: string = ''): Promise<string> {
      const response = await client.post('/trading/order', {
        symbol: this.symbol,
        exchange: this.exchange,
        direction: this.direction,
        type: this.orderType,
        volume: Number(this.volume),
        price: Number(this.price || 0),
        offset: this.offset,
        gateway_name: this.gatewayName,
        confirm_token: confirmToken
      })
      return response.data.vt_orderid
    },

    async cancelAll(): Promise<number> {
      const response = await client.post('/trading/orders/cancel-all', {})
      return response.data.count
    },

    async closePosition(vtSymbol: string): Promise<any> {
      const response = await client.post('/trading/close-position', {
        vt_symbol: vtSymbol,
        volume: 0
      })
      return response.data
    },

    async loadStatus(): Promise<TradingStatus> {
      const response = await client.get('/trading/status')
      this.status = response.data
      return this.status
    },

    async emergencyStop(): Promise<{ count: number; message: string }> {
      const response = await client.post('/trading/emergency-stop', {})
      await this.loadStatus()
      return response.data
    },

    async emergencyResume(): Promise<string> {
      const response = await client.post('/trading/emergency-resume', {})
      await this.loadStatus()
      return response.data.message
    },

    async paperTick(payload: {
      symbol: string
      exchange: string
      price: number
      bid_price?: number | null
      ask_price?: number | null
      bid_volume?: number
      ask_volume?: number
    }): Promise<RowData> {
      const response = await client.post('/trading/paper/tick', payload)
      return response.data
    },

    async paperReset(initialCapital?: number | null): Promise<RowData> {
      const response = await client.post('/trading/paper/reset', {
        initial_capital: initialCapital ?? null
      })
      await this.loadStatus()
      return response.data
    },

    async loadPaperRules(): Promise<PaperRule[]> {
      const response = await client.get('/trading/paper/rules')
      return response.data
    },

    async setPaperRule(payload: Record<string, any>): Promise<PaperRule> {
      const response = await client.post('/trading/paper/rules', payload)
      return response.data
    },

    async loadReconciliation(): Promise<ReconciliationResult> {
      const response = await client.get('/trading/reconciliation')
      this.reconciliation = response.data
      return this.reconciliation as ReconciliationResult
    }
  }
})
