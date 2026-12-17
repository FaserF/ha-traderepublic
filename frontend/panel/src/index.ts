import { LitElement, html, nothing, svg } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import repoMeta from "virtual:ha-repo-meta";
import {
  type AboutViewState,
  type ConfigHassApi,
  type ConfigViewState,
  type HaNavItem,
  fetchOpenGitHubIssues,
  haAboutStyles,
  haConfigStyles,
  haControlStyles,
  haPanelShellStyles,
  haUiPrimitiveStyles,
  haUiTokens,
  loadIntegrationOptionsFlow,
  renderAboutView,
  renderConfigView,
  renderHaNav,
  renderHaTopBar,
  renderSegmentedControl,
  renderSkeletonCards,
  renderToast,
  submitIntegrationOptionsFlow,
} from "../../shared/ha-ui";
import type { Hass, TRSnapshot } from "../../shared/types";
import { renderTRPortfolio } from "./portfolio-view";

type TabId = "portfolio" | "auth" | "system";

@customElement("traderepublic-panel")
export class TradeRepublicPanel extends LitElement {
  static styles = [haUiTokens, haPanelShellStyles, haUiPrimitiveStyles, haControlStyles, haAboutStyles, haConfigStyles];

  @property({ attribute: false }) public hass?: Hass & ConfigHassApi;
  @state() private _tab: TabId = "portfolio";
  @state() private _authMode: "native" | "cookie" = "native";
  @state() private _sysTab: "config" | "about" = "config";
  @state() private _snap: TRSnapshot | null = null;
  @state() private _query = "";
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
  @state() private _about: AboutViewState = { subTab: "overview", readmeSectionId: repoMeta.readmeSections[0]?.id ?? "overview" };
  @state() private _cfg: ConfigViewState = { values: {} };

  willUpdate(changed: Map<string, unknown>): void {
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

  private async _refreshNow(): Promise<void> {
    if (!this.hass) return;
    this._busy = true;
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
    try {
      const res = await this.hass.callWS<{ process_id: string; required_action?: string }>({
        type: "traderepublic/login_init",
        phone_number: this._phone.trim(),
        pin: this._pin.trim(),
      });
      this._processId = res.process_id;
      this._requiredAction = res.required_action ?? "DEVICE_CONFIRMATION";
      this._msg = this._requiredAction === "AUTHENTICATOR_VERIFICATION" ? "Enter authenticator code." : "Approve push in Trade Republic app.";
    } catch (err) {
      this._error = err instanceof Error ? err.message : String(err);
    } finally {
      this._busy = false;
    }
  }

  private async _verify2FA(): Promise<void> {
    if (!this.hass || !this._processId) return;
    this._busy = true;
    try {
      await this.hass.callWS({ type: "traderepublic/login_verify", process_id: this._processId, code: this._code.trim(), phone_number: this._phone.trim(), pin: this._pin.trim() });
      this._processId = "";
      this._code = "";
      this._msg = "Session verified & saved.";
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
    try {
      await this.hass.callWS({ type: "traderepublic/set_cookie", session_token: this._cookie.trim(), ...(this._refreshCookie.trim() ? { refresh_token: this._refreshCookie.trim() } : {}) });
      this._cookie = "";
      this._refreshCookie = "";
      this._msg = "Session cookie saved.";
      await this._load();
    } catch (err) {
      this._error = err instanceof Error ? err.message : String(err);
    } finally {
      this._busy = false;
    }
  }

  private _openSystem(sub: "config" | "about" = "config"): void {
    this._tab = "system";
    this._sysTab = sub;
    if (sub === "config" && this.hass && !this._cfg.entries && !this._cfg.loading) void this._loadConfig();
    if (sub === "about" && this._about.subTab === "issues" && !this._about.issues && !this._about.issuesLoading) void this._loadIssues();
  }

  private async _loadConfig(entryId?: string): Promise<void> {
    if (!this.hass) return;
    this._cfg = { ...this._cfg, loading: true, error: "", savedMsg: "" };
    try {
      this._cfg = { ...this._cfg, ...(await loadIntegrationOptionsFlow(this.hass, repoMeta.domain, entryId)) };
    } catch (err) {
      this._cfg = { ...this._cfg, loading: false, error: err instanceof Error ? err.message : String(err) };
    }
  }

  private async _saveConfig(): Promise<void> {
    const flowId = this._cfg.flow?.flow_id;
    if (!this.hass || !flowId) return;
    this._cfg = { ...this._cfg, saving: true, error: "", savedMsg: "" };
    try {
      await submitIntegrationOptionsFlow(this.hass, flowId, this._cfg.values);
      this._cfg = { ...this._cfg, saving: false, savedMsg: "Options saved." };
    } catch (err) {
      this._cfg = { ...this._cfg, saving: false, error: err instanceof Error ? err.message : String(err) };
    }
  }

  private async _loadIssues(): Promise<void> {
    this._about = { ...this._about, issuesLoading: true, issuesError: "" };
    try {
      this._about = { ...this._about, issues: await fetchOpenGitHubIssues(repoMeta.githubRepo), issuesLoading: false };
    } catch (err) {
      this._about = { ...this._about, issuesLoading: false, issuesError: err instanceof Error ? err.message : String(err) };
    }
  }

  private _renderAuth() {
    return html`
      <div class="ha-tab-enter ha-glass-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:14px">
          <div>
            <div class="ha-hero-eyebrow">Session & 2FA</div>
            <strong style="font-size:1.05rem">Trade Republic Authentication</strong>
          </div>
          ${renderSegmentedControl([{ id: "native", label: "App Push / 2FA" }, { id: "cookie", label: "Cookie Import" }], this._authMode, (m) => (this._authMode = m))}
        </div>
        ${this._authMode === "native"
          ? !this._processId
            ? html`
                <div class="ha-cfg-field"><label class="ha-cfg-label">Phone Number</label><input class="ha-cfg-input" placeholder="+49170..." .value=${this._phone} @input=${(e: Event) => (this._phone = (e.target as HTMLInputElement).value)} /></div>
                <div class="ha-cfg-field"><label class="ha-cfg-label">4-Digit PIN</label><input class="ha-cfg-input" type="password" placeholder="PIN" .value=${this._pin} @input=${(e: Event) => (this._pin = (e.target as HTMLInputElement).value)} /></div>
                <button class="ha-ui-btn primary" ?disabled=${this._busy} @click=${this._init2FA}>Sign In (App Push / 2FA)</button>
              `
            : html`
                <p style="font-size:0.86rem;color:var(--muted)">${this._requiredAction === "AUTHENTICATOR_VERIFICATION" ? "Enter 6-digit authenticator code." : "Approve the login in your Trade Republic app, then click below."}</p>
                <div class="ha-cfg-field"><label class="ha-cfg-label">Verification Code</label><input class="ha-cfg-input" placeholder="Optional for App Push" .value=${this._code} @input=${(e: Event) => (this._code = (e.target as HTMLInputElement).value)} /></div>
                <div style="display:flex;gap:8px">
                  <button class="ha-ui-btn primary" ?disabled=${this._busy} @click=${this._verify2FA}>Complete Sign-In</button>
                  <button class="ha-ui-btn" ?disabled=${this._busy} @click=${() => (this._processId = "")}>Cancel</button>
                </div>
              `
          : html`
              <div class="ha-cfg-field"><label class="ha-cfg-label">tr_session JWT</label><input class="ha-cfg-input" type="password" .value=${this._cookie} @input=${(e: Event) => (this._cookie = (e.target as HTMLInputElement).value)} /></div>
              <div class="ha-cfg-field"><label class="ha-cfg-label">tr_refresh Cookie (optional)</label><input class="ha-cfg-input" type="password" .value=${this._refreshCookie} @input=${(e: Event) => (this._refreshCookie = (e.target as HTMLInputElement).value)} /></div>
              <button class="ha-ui-btn primary" ?disabled=${this._busy} @click=${this._saveCookie}>Save Cookie</button>
            `}
      </div>
    `;
  }

  protected render() {
    const tabs: HaNavItem<"portfolio" | "auth">[] = [
      { id: "portfolio", label: "Portfolio", badge: this._snap?.positions?.length || undefined, icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M3.5 18.49l6-6.01 4 4L22 6.92l-1.41-1.41-7.09 7.97-4-4L2 16.99z"/></svg>` },
      { id: "auth", label: "Auth", icon: svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M18 8h-1V6c0-2.76-2.24-5-5-5S7 3.24 7 6v2H6c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V10c0-1.1-.9-2-2-2zm-6 9c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2zm3.1-9H8.9V6c0-1.71 1.39-3.1 3.1-3.1 1.71 0 3.1 1.39 3.1 3.1v2z"/></svg>` },
    ];
    const icon = svg`<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M3.5 18.49l6-6.01 4 4L22 6.92l-1.41-1.41-7.09 7.97-4-4L2 16.99z"/></svg>`;
    return html`
      ${renderHaTopBar({ host: this, title: "Trade Republic", icon, showBack: this._tab !== "portfolio", onBack: () => (this._tab = "portfolio") })}
      <div class="ha-content">
        ${this._tab === "portfolio"
          ? !this._snap ? renderSkeletonCards(4, 90) : renderTRPortfolio(this._snap, this._query, this._busy, (q) => (this._query = q), () => void this._refreshNow())
          : this._tab === "auth"
            ? this._renderAuth()
            : html`
                <div class="ha-subtabs">
                  <button class="ha-subtab ${this._sysTab === "config" ? "active" : ""}" @click=${() => this._openSystem("config")}>Integration Config</button>
                  <button class="ha-subtab ${this._sysTab === "about" ? "active" : ""}" @click=${() => this._openSystem("about")}>About & README</button>
                </div>
                ${this._sysTab === "config"
                  ? renderConfigView(repoMeta.domain, this._cfg, (k, v) => (this._cfg = { ...this._cfg, values: { ...this._cfg.values, [k]: v } }), () => void this._saveConfig(), (eid) => void this._loadConfig(eid), this)
                  : renderAboutView(repoMeta, this._about, (patch) => {
                      this._about = { ...this._about, ...patch };
                      if (patch.subTab === "issues" && !this._about.issues && !this._about.issuesLoading) void this._loadIssues();
                    }, () => void this._loadIssues())}
              `}
      </div>
      ${renderHaNav(tabs, this._tab === "system" ? "portfolio" : this._tab, (id) => (this._tab = id), "Trade Republic sections", {
        active: this._tab === "system",
        label: "Config & About",
        onClick: () => this._openSystem(this._sysTab),
      })}
      ${renderToast(this._error || this._msg, this._error ? "err" : "ok", undefined, undefined, () => { this._error = ""; this._msg = ""; })}
    `;
  }
}
