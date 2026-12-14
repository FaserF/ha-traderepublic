export interface HassLike {
  callWS<T = unknown>(msg: Record<string, unknown>): Promise<T>;
  states?: Record<string, { state: string; attributes: Record<string, unknown> }>;
}

export interface TRSnapshot {
  portfolio_value: number;
  available_cash: number;
  invested_capital: number;
  total_profit: number;
  total_profit_percent: number;
  exemption_total: number;
  exemption_used: number;
  savings_plans_count: number;
  positions: Array<{ name?: string; isin?: string; value?: number; profit_percent?: number }>;
  auth_mode: string;
  addon_migrated: boolean;
  has_session: boolean;
  keep_alive_ok: boolean;
}
