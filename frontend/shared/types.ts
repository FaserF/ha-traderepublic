export interface TRPosition {
  isin?: string;
  name?: string;
  quantity?: number;
  value?: number;
  profit?: number;
  profit_percent?: number;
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
  positions?: TRPosition[];
  last_success?: string | null;
  auth_mode: string;
  addon_migrated: boolean;
  has_session: boolean;
  has_refresh?: boolean;
  session_ttl?: number | null;
  refresh_ttl?: number | null;
  keep_alive_ok: boolean;
}

export interface Hass {
  callWS<T = unknown>(msg: Record<string, unknown>): Promise<T>;
}

export interface HassLike extends Hass {
  states?: Record<string, { state?: string; attributes?: Record<string, unknown> }>;
}
