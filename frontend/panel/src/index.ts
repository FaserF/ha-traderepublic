import { LitElement, css, html } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import type { HassLike, TRSnapshot } from "../../shared/types";

const eur = (n: number): string =>
  new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR", maximumFractionDigits: 2 }).format(n || 0);

@customElement("traderepublic-panel")
export class TradeRepublicPanel extends LitElement {
  @property({ attribute: false }) public hass?: HassLike;
  @state() private _snap?: TRSnapshot;
  @state() private _phone = "";
  @state() private _pin = "";
  @state() private _processId = "";
  @state() private _requiredAction = "DEVICE_CONFIRMATION";
  @state() private _code = "";
  @state() private _cookie = "";
  @state() private _refreshCookie = "";
  @state() private _msg = "";
  @state() private _error = "";
  @state() private _busy = false;

  static styles = css`
    :host { display: block; min-height: 100vh; background: var(--primary-background-color); color: var(--primary-text-color); font-family: var(--paper-font-body1_-_font-family, sans-serif); }
    .wrap { max-width: 1040px; margin: 0 auto; padding: 20px; }
    header { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 16px; flex-wrap: wrap; }
    h1 { margin: 0; font-size: 1.4rem; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-bottom: 16px; }
    .card { background: var(--card-background-color); border: 1px solid var(--divider-color); border-radius: 12px; padding: 14px; margin-bottom: 14px; }
    .k { font-size: 0.78rem; color: var(--secondary-text-color); }
    .v { font-size: 1.35rem; font-weight: 700; color: var(--primary-color); margin-top: 2px; }
    .row { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 8px; }
    input { flex: 1; min-width: 140px; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--divider-color); background: var(--secondary-background-color); color: var(--primary-text-color); font: inherit; }
    button { border: 1px solid var(--divider-color); border-radius: 8px; padding: 8px 14px; cursor: pointer; background: var(--primary-color); color: var(--text-primary-color, #fff); font: inherit; }
    button.ghost { background: var(--secondary-background-color); color: var(--primary-text-color); }
    .badge { padding: 3px 9px; border-radius: 999px; font-size: 0.78rem; font-weight: 600; background: rgba(16,185,129,0.15); color: #10b981; }
    .err { color: var(--error-color, #ef4444); margin-bottom: 10px; }
    .ok { color: #10b981; margin-bottom: 10px; }
  `;

  protected updated(changed: Map<string, unknown>): void {
    if (changed.has("hass") && this.hass && !this._snap && !this._busy) void this._load();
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

  private async _init2FA(): Promise<void> {
    if (!this.hass || !this._phone || !this._pin) return;
    this._busy = true;
    this._error = "";
    this._msg = "";
    try {
      const res = await this.hass.callWS<{ process_id: string; required_action?: string }>({
        type: "traderepublic/login_init",
        phone_number: this._phone.trim(),
        pin: this._pin.trim()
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
        pin: this._pin.trim()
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
      await this.hass.callWS({ type: "traderepublic/set_cookie", session_token: this._cookie.trim(), ...(this._refreshCookie.trim() ? { refresh_token: this._refreshCookie.trim() } : {}) });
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
    return html`
      <div class="wrap">
        <header>
          <h1>Trade Republic</h1>
          <div style="display:flex;gap:8px;align-items:center;">
            <span class="badge">${s?.auth_mode ?? "native"} · ${s?.keep_alive_ok ? "WS Keep-Alive OK" : s?.has_session ? "Session Loaded" : "Needs Sign-In"}</span>
            <button class="ghost" @click=${() => this.hass?.callWS({ type: "traderepublic/refresh" }).then(() => this._load())}>Refresh</button>
          </div>
        </header>
        ${this._error ? html`<div class="err">${this._error}</div>` : ""}
        ${this._msg ? html`<div class="ok">${this._msg}</div>` : ""}
        <div class="grid">
          <div class="card"><div class="k">Portfolio Value</div><div class="v">${eur(s?.portfolio_value ?? 0)}</div></div>
          <div class="card"><div class="k">Available Cash</div><div class="v">${eur(s?.available_cash ?? 0)}</div></div>
          <div class="card"><div class="k">Total Profit</div><div class="v">${eur(s?.total_profit ?? 0)} (${(s?.total_profit_percent ?? 0).toFixed(2)}%)</div></div>
          <div class="card"><div class="k">Savings Plans / Exemption</div><div class="v">${s?.savings_plans_count ?? 0} · ${eur(s?.exemption_used ?? 0)} / ${eur(s?.exemption_total ?? 0)}</div></div>
        </div>
        <div class="card">
          <strong>Native 2FA Login (No Add-on Required)</strong>
          ${!this._processId
            ? html`<div class="row"><input placeholder="+49..." .value=${this._phone} @input=${(e: Event) => (this._phone = (e.target as HTMLInputElement).value)} /><input type="password" placeholder="4-digit PIN" .value=${this._pin} @input=${(e: Event) => (this._pin = (e.target as HTMLInputElement).value)} /><button @click=${this._init2FA} ?disabled=${this._busy}>Sign In (App Push / 2FA)</button></div>`
            : this._requiredAction === "AUTHENTICATOR_VERIFICATION"
              ? html`<div class="row"><input placeholder="Authenticator / 2FA Code" .value=${this._code} @input=${(e: Event) => (this._code = (e.target as HTMLInputElement).value)} /><button @click=${this._verify2FA} ?disabled=${this._busy}>Verify Code</button><button class="ghost" @click=${() => { this._processId = ""; this._code = ""; }} ?disabled=${this._busy}>Cancel</button></div>`
              : html`<div class="row"><button @click=${this._verify2FA} ?disabled=${this._busy}>I Approved in App</button><input placeholder="Optional code (only if app shows one)" .value=${this._code} @input=${(e: Event) => (this._code = (e.target as HTMLInputElement).value)} /><button class="ghost" @click=${() => { this._processId = ""; this._code = ""; }} ?disabled=${this._busy}>Cancel</button></div>`}
        </div>
        <div class="card">
          <strong>Manual tr_session Cookie Fallback (If WAF-Challenged)</strong>
          <div class="row">
            <input type="password" placeholder="Paste tr_session JWT..." .value=${this._cookie} @input=${(e: Event) => (this._cookie = (e.target as HTMLInputElement).value)} />
            <input type="password" placeholder="Optional tr_refresh cookie (survives restarts)" .value=${this._refreshCookie} @input=${(e: Event) => (this._refreshCookie = (e.target as HTMLInputElement).value)} />
            <button class="ghost" @click=${this._saveCookie} ?disabled=${this._busy}>Save Cookie</button>
          </div>
        </div>
      </div>
    `;
  }
}
