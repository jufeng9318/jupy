import { defineStore } from 'pinia'
import client from '@/api/client'
import type { RowData } from '@/api/types'

/**
 * The trading state of the platform.
 */
export const useTradingStore = defineStore('trading', {
  state: () => ({
    gateways: [] as string[],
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
    priceDigits: 2
  }),

  actions: {
    async loadGateways(): Promise<void> {
      const response = await client.get('/trading/gateways')
      this.gateways = response.data
    },

    async loadExchanges(): Promise<void> {
      const response = await client.get('/trading/exchanges')
      this.exchanges = response.data
    },

    async loadContracts(): Promise<void> {
      const response = await client.get('/trading/contracts')
      this.contracts = response.data
    },

    async loadContract(vtSymbol: string): Promise<void> {
      const response = await client.get(`/trading/contracts/${vtSymbol}`)
      this.priceDigits = response.data.price_digits ?? 2
    },

    async connect(gatewayName: string, setting: any): Promise<void> {
      await client.post('/trading/connect', { gateway_name: gatewayName, setting })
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
