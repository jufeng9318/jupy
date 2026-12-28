/**
 * Shared types of the web frontend.
 */

export interface UserProfile {
  user_id: string
  username: string
  role: string
  trading_enabled: boolean
}

export interface StrategyEntry {
  name: string
  module_name: string
  class_name: string
  file_path: string
  setting: Record<string, any>
}

export interface StrategyParameter {
  type: string
  default: any
}

export interface BacktestTask {
  task_id: string
  strategy_name: string
  kind: string
  optimization_id: string
  status: string
  percent: number
  message: string
  run_id: string
  error: string
  completed: number
  total: number
  queue_position?: number
}

export interface BacktestRun {
  run_id: string
  strategy_name: string
  strategy_class: string
  status: string
  start_time: string
  end_time: string
  total_return: number
  annual_return: number
  max_ddpercent: number
  sharpe_ratio: number
  total_trade_count: number
  lab_name?: string
  optimization_id?: string
  setting?: Record<string, any>
}

export interface MonitorColumn {
  field: string
  display: string
  update: boolean
}

export interface ColumnMeta {
  channel: string
  data_key: string
  columns: MonitorColumn[]
}

/**
 * The columns of a monitoring table.
 */
export type TableColumns = MonitorColumn[]

export type RowData = Record<string, any>

export type BarInterval = 'd' | '1m'

export interface DataOverviewRow {
  vt_symbol: string
  interval: BarInterval
  count: number
  start: string
  end: string
  size: number
}

export interface ContractSetting {
  long_rate: number
  short_rate: number
  size: number
  pricetick: number
  price_limit?: number | null
  slippage?: number | null
}

export interface KlineBar {
  timestamp: number
  datetime: string
  vt_symbol: string
  interval?: string
  open: number
  high: number
  low: number
  close: number
  volume: number
  turnover: number
  open_interest: number
}

export interface GatewayField {
  name: string
  type: string
  value: any
  options: string[]
  secret: boolean
}

export interface GatewayCatalogItem {
  name: string
  display_name: string
  package: string
  class_name: string
  products: string[]
  platforms: string[]
  install_command: string
  account_hint: string
  notes: string
  installed: boolean
  registered: boolean
  ready: boolean
  platform_supported: boolean
  paper?: boolean
  fields: GatewayField[]
  setting?: Record<string, any>
  connect_file?: string
}

export interface GatewayHealth {
  name: string
  connected: boolean
  paper: boolean
  desired: boolean
  reconnecting: boolean
  reconnect_attempts: number
  reconnect_count: number
  last_connected_at: string
  last_disconnected_at: string
  last_reconnect_at: string
  next_reconnect_in: number
  last_error: string
}

export interface TradingStatus {
  trading_enabled: boolean
  trading_halted: boolean
  paper_registered: boolean
  paper_connected: boolean
  gateways: GatewayHealth[]
}

export interface TradeReconciliation {
  consistent: boolean
  order_count: number
  trade_count: number
  anomalies: string[]
}

export interface ReconciliationResult {
  generated_at: string
  trading_halted: boolean
  consistent: boolean
  gateways: Array<Record<string, any>>
  trade_reconciliation?: TradeReconciliation
  paper: Record<string, any> | null
}

export interface PaperRule {
  vt_symbol: string
  symbol: string
  price_limit: number
  slippage: number
  long_rate: number
  short_rate: number
  size: number
  pricetick: number
}

export interface SettingEntry {
  value: any
  type: string
}

export type SettingGroups = Record<string, Record<string, SettingEntry>>

export interface AiConfigView {
  base_url: string
  model: string
  timeout: number
  max_steps: number
  temperature: number
  token_budget: number
  configured: boolean
  api_key_set: boolean
}

export interface AiToolInfo {
  name: string
  description: string
  parameters: Record<string, any>
  access: string
  danger: string
  timeout: number
}

export interface AiSessionSummary {
  session_id: string
  title: string
  user_id: string
  client: string
  model: string
  status: string
  allow_write?: boolean
  created_at: number
  last_message_at: number
  steps: number
}

export interface AiMessage {
  role: string
  content?: string
  reason?: string
  tool_calls?: any[]
  tool_call_id?: string
  name?: string
}

export interface AiSessionDetail extends AiSessionSummary {
  messages: AiMessage[]
  tool_calls: any[]
}

export interface AiProposal {
  proposal_id: string
  kind: string
  status: string
  target_name: string
  class_name?: string
  summary?: string
  diff?: string | { diff: string; added_lines: number; removed_lines: number }
  violations?: any[]
  source_hash?: string
  created_at?: string
  approved_at?: string
  rejected_at?: string
  reason?: string
}

export interface AiChatResult {
  content: string
  reason: string
  steps: number
  tool_calls: any[]
  usage: Record<string, any>
  error?: string | null
}

export interface AiEvent {
  kind: string
  payload: Record<string, any>
}

export interface SupportSuggestion {
  label: string
  path: string
}

export interface SupportQuickQuestion {
  id: string
  label: string
  question: string
}

export interface SupportStatus {
  available: boolean
  configured: boolean
  model: string
  message: string
  quick_questions: SupportQuickQuestion[]
}

export interface SupportToolCall {
  id?: string
  name?: string
  ok?: boolean
  error?: any
  result?: any
}

export interface SupportChatResult {
  session_id: string
  answer: string
  source: string
  topic_id: string
  suggestions: SupportSuggestion[]
  tool_calls: SupportToolCall[]
  reason: string
  steps: number
  usage: Record<string, any>
  warning?: string
}

export interface SupportMessage {
  role: 'user' | 'assistant'
  content: string
  suggestions?: SupportSuggestion[]
  toolNames?: string[]
}

export interface StrategyRunRisk {
  max_order_volume: number
  max_position: number
  max_daily_loss: number
  max_orders_per_minute: number
}

export interface StrategyRunPosition {
  vt_symbol: string
  volume: number
  direction: string
  avg_price: number
  last_price: number
  unrealized_pnl: number
  realized_pnl: number
}

export interface StrategyRunLog {
  time: string
  message: string
}

export interface StrategyRunAlert {
  time: string
  level: string
  message: string
}

export interface StrategyRunRejection {
  time: string
  rule: string
  message: string
  detail?: Record<string, any>
}

export interface StrategyRun {
  run_id: string
  user_id: string
  strategy_name: string
  class_name: string
  interval: string
  lab_name: string
  signal_name: string
  vt_symbols: string[]
  setting: Record<string, any>
  risk: StrategyRunRisk
  status: string
  error: string
  created_at: string
  updated_at: string
  started_at: string
  stopped_at: string
  bars_processed: number
  last_bar_time: string
  gateway_name: string
  paper_connected: boolean
  positions: StrategyRunPosition[]
  realized_pnl: number
  unrealized_pnl: number
  fees: number
  total_pnl: number
  daily_pnl: number
  order_count: number
  trade_count: number
  active_order_count: number
  alert_count: number
  risk_rejection_count: number
  logs?: StrategyRunLog[]
  alerts?: StrategyRunAlert[]
  risk_rejections?: StrategyRunRejection[]
  orders?: Record<string, any>[]
  trades?: Record<string, any>[]
}

export interface StrategyRunReconciliationMatch {
  vt_symbol: string
  strategy_volume: number
  paper_volume: number
  diff: number
}

export interface StrategyRunReconciliation {
  run_id: string
  generated_at: string
  paper_connected: boolean
  consistent: boolean
  skipped?: boolean
  anomalies: string[]
  matches: StrategyRunReconciliationMatch[]
  strategy: Record<string, any> | null
  paper: Record<string, any> | null
}
