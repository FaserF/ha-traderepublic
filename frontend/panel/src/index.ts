import { LitElement, css, html } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { haUiTokens } from "../../shared/ha-ui/tokens.css";
import type { Hass, TRSnapshot } from "../../shared/types";

const eur = (v: number) =>
  new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" }).format(v ?? 0);

const fmtTtl = (sec?: number | null) => {
  if (sec == null) return "—";
  if (sec <= 0) return "Expired";
  if (sec >= 3600) return `${(sec / 3600).toFixed(1)}h`;
  return `${Math.ceil(sec / 60)}m`;
};

@customElement("traderepublic-panel")
export class TradeRepublicPanel extends LitElement {
  @property({ attribute: false }) public hass?: Hass;
  @state() private _snap: TRSnapshot | null = null;
  @state() private _tab: "native" | "cookie" = "native";
  @state() private _phone = "";
  @state() private _pin = "";
  @state() private _code = "";
  @state() private _processId = "";
  @state() private _requiredAction = "DEVICE_CONFIRMATION";
  @state() private _cookie = "";
  @state() private _refreshCookie = "";
  @state() private _busy = false;
  @state() private _msg = "";
  @state() private _error = "";

  static styles = [haUiTokens, css`
    :host {
      display: block;
      min-height: 100%;
      box-sizing: border-box;
      padding: 16px;
      color: var(--primary-text-color, #e5e7eb);
      background: var(--primary-background-color, #111318);
      font-family: var(--paper-font-body1_-_font-family, system-ui, -apple-system, sans-serif);
    }
    * { box-sizing: border-box; }
    .wrap { max-width: 1060px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
    .hero {
      display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
      padding: 16px 18px; border-radius: 14px;
      background: var(--ha-card-background, var(--card-background-color, #1b1f27));
      border: 1px solid var(--divider-color, rgba(255, 255, 255, 0.1));
    }
    .title-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    h1 { margin: 0; font-size: 1.35rem; font-weight: 700; letter-spacing: -0.01em; }
    .pills { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .pill {
      padding: 4px 10px; border-radius: 999px; font-size: 0.78rem; font-weight: 600;
      border: 1px solid transparent;
    }
    .pill.ok { background: rgba(16, 185, 129, 0.16); color: #34d399; border-color: rgba(16, 185, 129, 0.35); }
    .pill.warn { background: rgba(245, 158, 11, 0.16); color: #fbbf24; border-color: rgba(245, 158, 11, 0.35); }
    .pill.err { background: rgba(239, 68, 68, 0.16); color: #f87171; border-color: rgba(239, 68, 68, 0.35); }
    .pill.neutral { background: rgba(148, 163, 184, 0.14); color: var(--secondary-text-color, #9ca3af); border-color: rgba(148, 163, 184, 0.25); }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; }
    .card {
      background: var(--ha-card-background, var(--card-background-color, #1b1f27));
      border: 1px solid var(--divider-color, rgba(255, 255, 255, 0.1));
      border-radius: 14px; padding: 16px;
    }
    .k { font-size: 0.8rem; color: var(--secondary-text-color, #9ca3af); margin-bottom: 6px; font-weight: 500; }
    .v { font-size: 1.45rem; font-weight: 700; letter-spacing: -0.02em; }
    .pos { color: #34d399; }
    .neg { color: #f87171; }
    .sub { font-size: 0.8rem; color: var(--secondary-text-color, #9ca3af); margin-top: 4px; }
    .bar-bg { height: 6px; border-radius: 999px; background: rgba(148, 163, 184, 0.2); overflow: hidden; margin-top: 8px; }
    .bar-fg { height: 100%; background: var(--primary-color, #0ea5e9); border-radius: 999px; }
    .tabs { display: flex; gap: 8px; border-bottom: 1px solid var(--divider-color, rgba(255, 255, 255, 0.1)); padding-bottom: 12px; margin-bottom: 14px; flex-wrap: wrap; }
    .tab {
      background: transparent; color: var(--secondary-text-color, #9ca3af);
      border: 1px solid var(--divider-color, rgba(255, 255, 255, 0.14));
      border-radius: 10px; padding: 8px 14px; font-weight: 600; font-size: 0.85rem; cursor: pointer;
    }
    .tab.active {
      background: rgba(14, 165, 233, 0.16); color: var(--primary-color, #38bdf8);
      border-color: var(--primary-color, #38bdf8);
    }
    .form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; align-items: end; }
    label { display: flex; flex-direction: column; gap: 6px; font-size: 0.8rem; color: var(--secondary-text-color, #9ca3af); font-weight: 500; }
    input {
      width: 100%; padding: 10px 12px; border-radius: 10px; font-size: 0.92rem;
      background: var(--secondary-background-color, rgba(255, 255, 255, 0.06));
      color: var(--primary-text-color, #f3f4f6);
      border: 1px solid var(--divider-color, rgba(255, 255, 255, 0.18));
      outline: none;
    }
    input:focus { border-color: var(--primary-color, #38bdf8); }
    button.btn {
      padding: 10px 16px; border-radius: 10px; font-weight: 600; font-size: 0.9rem;
      border: 1px solid transparent; cursor: pointer; transition: opacity 0.15s;
      background: var(--primary-color, #0284c7); color: #ffffff;
    }
    button.btn:hover:not(:disabled) { opacity: 0.9; }
    button.btn:disabled { opacity: 0.5; cursor: not-allowed; }
    button.btn-sec {
      padding: 9px 14px; border-radius: 10px; font-weight: 600; font-size: 0.85rem; cursor: pointer;
      background: var(--secondary-background-color, rgba(255, 255, 255, 0.08));
      color: var(--primary-text-color, #e5e7eb);
      border: 1px solid var(--divider-color, rgba(255, 255, 255, 0.16));
    }
    .alert { padding: 11px 14px; border-radius: 10px; font-size: 0.88rem; font-weight: 500; }
    .alert.err { background: rgba(239, 68, 68, 0.16); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.35); }
    .alert.ok { background: rgba(16, 185, 129, 0.16); color: #6ee7b7; border: 1px solid rgba(16, 185, 129, 0.35); }
    .hint { font-size: 0.84rem; color: var(--secondary-text-color, #9ca3af); margin: 0 0 12px 0; line-height: 1.45; }
    .actions { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-top: 10px; }
    table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
    th, td { text-align: left; padding: 9px 6px; border-bottom: 1px solid var(--divider-color, rgba(255, 255, 255, 0.08)); }
    th { color: var(--secondary-text-color, #9ca3af); font-weight: 600; font-size: 0.78rem; text-transform: uppercase; }
    .num { text-align: right; font-variant-numeric: tabular-nums; }
  `];

  public connectedCallback(): void {
    super.connectedCallback();
    void this._load();
  }

  private async _load(): Promise<void> {
    if (!this.hass) return;
    this._busy = true;
    this._error = "";
    try {
      this._snap = await this.hass.callWS<TRSnapshot>({ type: "traderepublic/snapshot" });
    } catch (err) {
      this._error = err instanceof Error ? err.message : String(err);
    } finally {
      this._busy = false;
    }
  }

  private async _refreshNow(): Promise<void> {
    if (!this.hass) return;
    this._busy = true;
    this._error = "";
    try {
      await this.hass.callWS({ type: "traderepublic/refresh" });
      await this._load();
      this._msg = "Portfolio refreshed.";
    } catch (err) {
      this._error = err instanceof Error ? err.message : String(err);
    } finally {
      this._busy = false;
    }
  }

  private async _init2FA(): Promise<void> {
    if (!this.hass || !this._phone.trim() || !this._pin.trim()) return;
    this._busy = true;
    this._error = "";
    this._msg = "";
    try {
      const res = await this.hass.callWS<{ process_id: string; required_action?: string }>({
        type: "traderepublic/login_init",
        phone_number: this._phone.trim(),
        pin: this._pin.trim(),
      });
      this._processId = res.process_id;
      this._requiredAction = res.required_action ?? "DEVICE_CONFIRMATION";
      this._msg =
        this._requiredAction === "AUTHENTICATOR_VERIFICATION"
          ? "Authenticator code required. Enter the code and click Verify Code."
          : "Push notification sent! Approve the login in your Trade Republic app, then click 'I Approved in App'.";
    } catch (err) {
      this._error = err instanceof Error ? err.message : String(err);
    } finally {
      this._busy = false;
    }
  }

  private async _verify2FA(): Promise<void> {
    if (!this.hass || !this._processId) return;
    this._busy = true;
    this._error = "";
    try {
      await this.hass.callWS({
        type: "traderepublic/login_verify",
        process_id: this._processId,
        code: this._code.trim(),
        phone_number: this._phone.trim(),
        pin: this._pin.trim(),
      });
      this._processId = "";
      this._code = "";
      this._msg = "Native session verified & saved.";
      await this._load();
    } catch (err) {
      this._error = err instanceof Error ? err.message : String(err);
    } finally {
      this._busy = false;
    }
  }

  private async _saveCookie(): Promise<void> {
    if (!this.hass || !this._cookie.trim()) return;
    this._busy = true;
    this._error = "";
    try {
      await this.hass.callWS({
        type: "traderepublic/set_cookie",
        session_token: this._cookie.trim(),
        ...(this._refreshCookie.trim() ? { refresh_token: this._refreshCookie.trim() } : {}),
      });
      this._refreshCookie = "";
      this._cookie = "";
      this._msg = "Session cookie saved & refreshed.";
      await this._load();
    } catch (err) {
      this._error = err instanceof Error ? err.message : String(err);
    } finally {
      this._busy = false;
    }
  }

  protected render() {
    const s = this._snap;
    const profitCls = (s?.total_profit ?? 0) >= 0 ? "pos" : "neg";
    const exTotal = s?.exemption_total ?? 0;
    const exUsed = s?.exemption_used ?? 0;
    const exPct = exTotal > 0 ? Math.min(100, Math.round((exUsed / exTotal) * 100)) : 0;
    const statusCls = s?.keep_alive_ok ? "ok" : s?.has_session ? "warn" : "err";
    const statusLabel = s?.keep_alive_ok
      ? "Keep-Alive OK"
      : s?.has_session
        ? "Session Loaded"
        : "Needs Sign-In";

    return html`
      <div class="wrap">
        <div class="hero">
          <div class="title-row">
            <h1>📈 Trade Republic</h1>
            <span class="pill ${statusCls}">${s?.auth_mode ?? "native"} · ${statusLabel}</span>
            ${s?.has_refresh
              ? html`<span class="pill neutral">Refresh TTL: ${fmtTtl(s.refresh_ttl)}</span>`
              : ""}
            ${s?.has_session
              ? html`<span class="pill neutral">Session TTL: ${fmtTtl(s.session_ttl)}</span>`
              : ""}
          </div>
          <div class="pills">
            <button class="btn-sec" @click=${this._refreshNow} ?disabled=${this._busy}>
              ${this._busy ? "Loading..." : "↻ Refresh"}
            </button>
          </div>
        </div>

        ${this._error ? html`<div class="alert err">${this._error}</div>` : ""}
        ${this._msg ? html`<div class="alert ok">${this._msg}</div>` : ""}

        <div class="grid">
          <div class="card">
            <div class="k">Total Account Value</div>
            <div class="v">${eur(s?.portfolio_value ?? 0)}</div>
            <div class="sub">Invested: ${eur(s?.invested_capital ?? 0)}</div>
          </div>
          <div class="card">
            <div class="k">Available Cash</div>
            <div class="v">${eur(s?.available_cash ?? 0)}</div>
            <div class="sub">Active Savings Plans: ${s?.savings_plans_count ?? 0}</div>
          </div>
          <div class="card">
            <div class="k">Total Return</div>
            <div class="v ${profitCls}">${eur(s?.total_profit ?? 0)}</div>
            <div class="sub ${profitCls}">${(s?.total_profit_percent ?? 0).toFixed(2)}%</div>
          </div>
          <div class="card">
            <div class="k">Tax Exemption (Freistellungsauftrag)</div>
            <div class="v">${eur(exUsed)}</div>
            <div class="sub">of ${eur(exTotal)} (${exPct}%)</div>
            <div class="bar-bg"><div class="bar-fg" style="width:${exPct}%"></div></div>
          </div>
        </div>

        ${s?.positions && s.positions.length > 0
          ? html`
              <div class="card">
                <div class="k" style="margin-bottom:10px;">Positions (${s.positions.length})</div>
                <table>
                  <thead>
                    <tr><th>Asset</th><th class="num">Qty</th><th class="num">Value</th><th class="num">Return</th></tr>
                  </thead>
                  <tbody>
                    ${s.positions.map(
                      (p) => html`
                        <tr>
                          <td>${p.name || p.isin || "—"}</td>
                          <td class="num">${(p.quantity ?? 0).toFixed(2)}</td>
                          <td class="num">${eur(p.value ?? 0)}</td>
                          <td class="num ${(p.profit ?? 0) >= 0 ? "pos" : "neg"}">
                            ${eur(p.profit ?? 0)} (${(p.profit_percent ?? 0).toFixed(1)}%)
                          </td>
                        </tr>
                      `,
                    )}
                  </tbody>
                </table>
              </div>
            `
          : ""}

        <div class="card">
          <div class="tabs">
            <button class="tab ${this._tab === "native" ? "active" : ""}" @click=${() => (this._tab = "native")}>
              Native Login (App Push / 2FA)
            </button>
            <button class="tab ${this._tab === "cookie" ? "active" : ""}" @click=${() => (this._tab = "cookie")}>
              Manual Cookie Import
            </button>
          </div>

          ${this._tab === "native"
            ? !this._processId
              ? html`
                  <p class="hint">
                    Sign in natively without the legacy add-on. Approving the push notification stores both
                    <code>tr_session</code> and <code>tr_refresh</code> so Home Assistant survives restarts automatically.
                  </p>
                  <div class="form-grid">
                    <label>
                      Phone Number
                      <input placeholder="+49170..." .value=${this._phone} @input=${(e: Event) => (this._phone = (e.target as HTMLInputElement).value)} />
                    </label>
                    <label>
                      Trade Republic PIN
                      <input type="password" placeholder="4-digit PIN" .value=${this._pin} @input=${(e: Event) => (this._pin = (e.target as HTMLInputElement).value)} />
                    </label>
                    <button class="btn" @click=${this._init2FA} ?disabled=${this._busy}>Sign In (App Push / 2FA)</button>
                  </div>
                `
              : this._requiredAction === "AUTHENTICATOR_VERIFICATION"
                ? html`
                    <p class="hint">Enter the 6-digit verification code from your Authenticator app.</p>
                    <div class="form-grid">
                      <label>
                        Authenticator Code
                        <input placeholder="123456" .value=${this._code} @input=${(e: Event) => (this._code = (e.target as HTMLInputElement).value)} />
                      </label>
                    </div>
                    <div class="actions">
                      <button class="btn" @click=${this._verify2FA} ?disabled=${this._busy}>Verify Code</button>
                      <button class="btn-sec" @click=${() => { this._processId = ""; this._code = ""; }} ?disabled=${this._busy}>Cancel</button>
                    </div>
                  `
                : html`
                    <p class="hint">
                      1. Open the <strong>Trade Republic app</strong> on your phone.<br />
                      2. Tap <strong>Confirm / Approve</strong> on the login prompt.<br />
                      3. Click <strong>I Approved in App</strong> below (no code needed).
                    </p>
                    <div class="form-grid">
                      <label>
                        Optional Code (only if app shows one)
                        <input placeholder="Leave empty for App Push" .value=${this._code} @input=${(e: Event) => (this._code = (e.target as HTMLInputElement).value)} />
                      </label>
                    </div>
                    <div class="actions">
                      <button class="btn" @click=${this._verify2FA} ?disabled=${this._busy}>I Approved in App</button>
                      <button class="btn-sec" @click=${() => { this._processId = ""; this._code = ""; }} ?disabled=${this._busy}>Cancel</button>
                    </div>
                  `
            : html`
                <p class="hint">
                  Optional fallback: paste <code>tr_session</code> (and <code>tr_refresh</code> if available) from
                  <code>app.traderepublic.com</code> browser cookies.
                </p>
                <div class="form-grid">
                  <label>
                    tr_session JWT
                    <input type="password" placeholder="Paste tr_session JWT..." .value=${this._cookie} @input=${(e: Event) => (this._cookie = (e.target as HTMLInputElement).value)} />
                  </label>
                  <label>
                    tr_refresh Cookie (optional)
                    <input type="password" placeholder="Paste tr_refresh cookie..." .value=${this._refreshCookie} @input=${(e: Event) => (this._refreshCookie = (e.target as HTMLInputElement).value)} />
                  </label>
                  <button class="btn" @click=${this._saveCookie} ?disabled=${this._busy}>Save Cookie</button>
                </div>
              `}
        </div>
      </div>
    `;
  }
}
