import { defineStore } from 'pinia'
import client from '@/api/client'
import wsClient from '@/api/ws'
import type { UserProfile } from '@/api/types'

/**
 * The session state of the current user.
 */
export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: localStorage.getItem('vnpy_token') || '',
    profile: null as UserProfile | null
  }),

  getters: {
    isLoggedIn: state => !!state.token,
    tradingEnabled: state => !!state.profile?.trading_enabled
  },

  actions: {
    async login(username: string, password: string): Promise<void> {
      const response = await client.post('/auth/login', { username, password })
      this.token = response.data.token
      localStorage.setItem('vnpy_token', this.token)
      await this.fetchProfile()
      wsClient.connect()
    },

    async register(username: string, password: string): Promise<void> {
      await client.post('/auth/register', { username, password })
      await this.login(username, password)
    },

    async fetchProfile(): Promise<void> {
      const response = await client.get('/auth/me')
      this.profile = response.data
    },

    logout(): void {
      this.token = ''
      this.profile = null
      localStorage.removeItem('vnpy_token')
      wsClient.disconnect()
    }
  }
})
