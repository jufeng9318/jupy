import { defineStore } from 'pinia'
import client from '@/api/client'
import type {
  AiChatResult,
  AiConfigView,
  AiEvent,
  AiMessage,
  AiProposal,
  AiSessionDetail,
  AiSessionSummary,
  AiToolInfo
} from '@/api/types'

/**
 * The state of the AI assistant panel.
 *
 * The assistant is read-only by default, write tools are only exposed
 * after the user explicitly enables them for the turn.
 */
export const useAiStore = defineStore('ai', {
  state: () => ({
    enabled: false,
    configured: false,
    message: '',
    config: null as AiConfigView | null,
    tools: [] as AiToolInfo[],
    sessions: [] as AiSessionSummary[],
    currentId: '',
    messages: [] as AiMessage[],
    toolCalls: [] as any[],
    proposals: [] as AiProposal[],
    events: [] as AiEvent[],
    loading: false,
    allowWrite: false
  }),

  actions: {
    async fetchStatus(): Promise<void> {
      const response = await client.get('/ai/status')
      this.enabled = response.data.enabled
      this.configured = response.data.configured
      this.message = response.data.message
      this.config = response.data.config
    },

    async fetchTools(): Promise<void> {
      const response = await client.get('/ai/tools')
      this.tools = response.data
    },

    async saveConfig(data: Record<string, any>): Promise<void> {
      const response = await client.put('/ai/settings', data)
      this.config = response.data
      this.configured = Boolean(response.data.configured)
    },

    async fetchSessions(): Promise<void> {
      const response = await client.get('/ai/sessions')
      this.sessions = response.data
    },

    async createSession(title = ''): Promise<AiSessionSummary> {
      const response = await client.post('/ai/sessions', {
        title,
        allow_write: this.allowWrite
      })
      await this.fetchSessions()
      return response.data
    },

    async selectSession(sessionId: string): Promise<void> {
      this.currentId = sessionId
      this.events = []

      const response = await client.get(`/ai/sessions/${sessionId}`)
      const detail: AiSessionDetail = response.data
      this.messages = detail.messages || []
      this.toolCalls = detail.tool_calls || []
      this.allowWrite = Boolean(detail.allow_write)

      await this.fetchProposals(sessionId)
    },

    async refreshSession(): Promise<void> {
      if (!this.currentId) {
        return
      }

      const response = await client.get(`/ai/sessions/${this.currentId}`)
      const detail: AiSessionDetail = response.data
      this.messages = detail.messages || []
      this.toolCalls = detail.tool_calls || []

      await this.fetchProposals(this.currentId)
    },

    async deleteSession(sessionId: string): Promise<void> {
      await client.delete(`/ai/sessions/${sessionId}`)
      await this.fetchSessions()

      if (this.currentId === sessionId) {
        this.currentId = ''
        this.messages = []
        this.toolCalls = []
        this.proposals = []
        this.events = []
      }
    },

    async fetchProposals(sessionId: string): Promise<void> {
      const response = await client.get(`/ai/sessions/${sessionId}/proposals`)
      this.proposals = response.data
    },

    async send(message: string, context = ''): Promise<AiChatResult> {
      if (!this.currentId) {
        const session = await this.createSession(message.slice(0, 30))
        this.currentId = session.session_id
      }

      this.loading = true
      this.events = []

      try {
        const response = await client.post(
          `/ai/sessions/${this.currentId}/chat`,
          {
            message,
            allow_write: this.allowWrite,
            context
          },
          { timeout: 300000 }
        )

        await this.refreshSession()
        return response.data
      } finally {
        this.loading = false
      }
    },

    async approve(proposalId: string): Promise<void> {
      await client.post(
        `/ai/sessions/${this.currentId}/proposals/${proposalId}/approve`
      )
      await this.fetchProposals(this.currentId)
    },

    async reject(proposalId: string, reason = ''): Promise<void> {
      await client.post(
        `/ai/sessions/${this.currentId}/proposals/${proposalId}/reject`,
        { reason }
      )
      await this.fetchProposals(this.currentId)
    },

    pushEvent(event: AiEvent): void {
      this.events.push(event)
    }
  }
})
