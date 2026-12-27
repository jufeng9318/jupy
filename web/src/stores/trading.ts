import { defineStore } from 'pinia'
import client from '@/api/client'
import type { GatewayCatalogItem, RowData } from '@/api/types'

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
    volume: ''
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

    async connect(gatewayName: string, setting: any): Promise<string> {
      const response = await client.post('/trading/connect', { gateway_name: gatewayName, setting })
      return response.data.message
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

    async sendOrder(): Promise<string> {
      const response = await client.post('/trading/order', {
        symbol: this.symbol,
        exchange: this.exchange,
        direction: this.direction,
        type: this.orderType,
        volume: Number(this.volume),
        price: Number(this.price || 0),
        offset: this.offset,
        gateway_name: this.gatewayName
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
    }
  }
})
