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

export interface SettingEntry {
  value: any
  type: string
}

export type SettingGroups = Record<string, Record<string, SettingEntry>>
