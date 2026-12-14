import { LitElement, css, html } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import type { HassLike } from "../../shared/types";

const eur = (n: number): string =>
  new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR", maximumFractionDigits: 2 }).format(n);

@customElement("traderepublic-portfolio-card")
export class TradeRepublicPortfolioCard extends LitElement {
  @property({ attribute: false }) public hass?: HassLike;
  @state() private _config: Record<string, unknown> = {};

  static styles = css`
    ha-card { padding: 16px; display: block; }
    .hdr { display: flex; justify-content: space-between; align-items: center; }
    .hero { font-size: 1.6rem; font-weight: 700; color: var(--primary-color); margin: 8px 0 12px; }
    .grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; }
    .box { background: var(--secondary-background-color); border-radius: 10px; padding: 8px 10px; }
    .k { font-size: 0.75rem; color: var(--secondary-text-color); }
    .v { font-weight: 600; font-size: 0.95rem; }
    a { color: var(--primary-color); text-decoration: none; font-size: 0.85rem; font-weight: 500; }
  `;

  public setConfig(config: Record<string, unknown>): void {
    this._config = config ?? {};
  }

  private _num(suffix: string): number {
    const states = this.hass?.states ?? {};
    const k = Object.keys(states).find((id) => id.startsWith("sensor.") && id.includes("trade_republic") && id.endsWith(suffix));
    const n = k ? Number(states[k].state) : 0;
    return Number.isFinite(n) ? n : 0;
  }

  protected render() {
    return html`
      <ha-card>
        <div class="hdr">
          <span style="font-weight:600;">${(this._config.title as string) || "Trade Republic"}</span>
          <a href="/traderepublic">Open Panel</a>
        </div>
        <div class="hero">${eur(this._num("_portfolio_value"))}</div>
        <div class="grid">
          <div class="box"><div class="k">Cash</div><div class="v">${eur(this._num("_available_cash"))}</div></div>
          <div class="box"><div class="k">Profit</div><div class="v">${eur(this._num("_total_profit"))}</div></div>
        </div>
      </ha-card>
    `;
  }
}

@customElement("traderepublic-session-badge")
export class TradeRepublicSessionBadge extends LitElement {
  static styles = css`a { display: inline-flex; padding: 4px 10px; border-radius: 999px; background: var(--primary-color); color: var(--text-primary-color, #fff); font-size: 0.8rem; font-weight: 600; text-decoration: none; }`;
  protected render() {
    return html`<a href="/traderepublic">Trade Republic Native</a>`;
  }
}

class TradeRepublicPortfolioStrategy extends HTMLElement {
  static async generate() {
    return {
      title: "Trade Republic",
      views: [{ title: "Portfolio", path: "portfolio", type: "sections", sections: [{ type: "grid", cards: [{ type: "custom:traderepublic-portfolio-card" }] }] }]
    };
  }
}

if (typeof window !== "undefined") {
  if (!customElements.get("ll-strategy-dashboard-traderepublic-portfolio")) {
    customElements.define("ll-strategy-dashboard-traderepublic-portfolio", TradeRepublicPortfolioStrategy);
  }
  const w = window as unknown as { customCards?: unknown[]; customStrategies?: unknown[] };
  w.customCards ??= [];
  w.customCards.push({ type: "traderepublic-portfolio-card", name: "Trade Republic Portfolio", description: "Compact Trade Republic net value, cash & profit card" });
  if (!Array.isArray(w.customStrategies)) w.customStrategies = [];
  w.customStrategies.push({ type: "traderepublic-portfolio", strategyType: "dashboard", name: "Trade Republic Portfolio" });
}
