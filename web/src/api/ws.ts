import { ElMessage } from 'element-plus'

/**
 * The websocket client of the web frontend.
 *
 * The connection is re-established with an exponential backoff, and the
 * server sends a full snapshot after every successful connection, so the
 * tables stay consistent with the state of the server.
 */
export type WsMessage = {
  type: string
  channel?: string
  key?: string
  data?: any
  rows?: any[]
  data_key?: string
  task_id?: string
  status?: string
  percent?: number
  message?: string
  run_id?: string
  error?: string
  ts?: number
}

type Handler = (message: WsMessage) => void

const HEARTBEAT_TIMEOUT: number = 10000
const MAX_RETRY_DELAY: number = 30000

class WebSocketClient {
  private socket: WebSocket | null = null
  private handlers: Map<string, Set<Handler>> = new Map()
  private channels: string[] = []
  private symbols: string[] = []
  private retryDelay: number = 1000
  private timer: number | null = null
  private lastReceived: number = Date.now()
  private manualClose: boolean = false

  connect(): void {
    const token: string = localStorage.getItem('vnpy_token') || ''
    if (!token) {
      return
    }

    const protocol: string = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const url: string = `${protocol}://${window.location.host}/ws?token=${encodeURIComponent(token)}`

    this.manualClose = false
    this.socket = new WebSocket(url)

    this.socket.onopen = () => {
      this.retryDelay = 1000
      this.lastReceived = Date.now()
      this.sendSubscription()
      this.startHeartbeat()
    }

    this.socket.onmessage = event => {
      this.lastReceived = Date.now()

      try {
        const message: WsMessage = JSON.parse(event.data)
        this.emit(message)
      } catch (error) {
        console.error('WebSocket message parse failed', error)
      }
    }

    this.socket.onclose = () => {
      this.stopHeartbeat()
      this.socket = null

      if (!this.manualClose) {
        this.scheduleReconnect()
      }
    }

    this.socket.onerror = () => {
      this.socket?.close()
    }
  }

  disconnect(): void {
    this.manualClose = true
    this.stopHeartbeat()

    if (this.timer) {
      window.clearTimeout(this.timer)
      this.timer = null
    }

    this.socket?.close()
    this.socket = null
  }

  subscribe(channels: string[], symbols: string[] = []): void {
    this.channels = Array.from(new Set([...this.channels, ...channels]))
    this.symbols = Array.from(new Set([...this.symbols, ...symbols]))
    this.sendSubscription()
  }

  unsubscribe(channels: string[]): void {
    this.channels = this.channels.filter(item => !channels.includes(item))
    this.send({ op: 'unsubscribe', channels, symbols: [] })
  }

  on(type: string, handler: Handler): void {
    if (!this.handlers.has(type)) {
      this.handlers.set(type, new Set())
    }
    this.handlers.get(type)!.add(handler)
  }

  off(type: string, handler: Handler): void {
    this.handlers.get(type)?.delete(handler)
  }

  private sendSubscription(): void {
    this.send({
      op: 'subscribe',
      channels: this.channels,
      symbols: this.symbols
    })
  }

  private send(payload: any): void {
    if (this.socket && this.socket.readyState === WebSocket.OPEN) {
      this.socket.send(JSON.stringify(payload))
    }
  }

  private emit(message: WsMessage): void {
    const handlers: Set<Handler> | undefined = this.handlers.get(message.type)
    handlers?.forEach(handler => handler(message))

    const wildcard: Set<Handler> | undefined = this.handlers.get('*')
    wildcard?.forEach(handler => handler(message))
  }

  private startHeartbeat(): void {
    this.stopHeartbeat()

    this.timer = window.setInterval(() => {
      if (Date.now() - this.lastReceived > HEARTBEAT_TIMEOUT) {
        this.socket?.close()
        return
      }

      this.send({ op: 'ping', ts: Date.now() })
    }, HEARTBEAT_TIMEOUT / 2)
  }

  private stopHeartbeat(): void {
    if (this.timer) {
      window.clearInterval(this.timer)
      this.timer = null
    }
  }

  private scheduleReconnect(): void {
    if (this.timer) {
      window.clearTimeout(this.timer)
    }

    this.timer = window.setTimeout(() => {
      this.connect()
      this.retryDelay = Math.min(this.retryDelay * 2, MAX_RETRY_DELAY)
    }, this.retryDelay)
  }
}

const wsClient = new WebSocketClient()

export { ElMessage }
export default wsClient
