import { html, nothing, type TemplateResult } from "lit";
import {
  renderDataTableOrCards,
  renderEmptyState,
  renderHeroCard,
  renderProgressBar,
  renderSearchFilterBar,
  renderStatusPill,
} from "../../shared/ha-ui";
import type { TRSnapshot } from "../../shared/types";

const eur = (v: number) =>
  new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" }).format(v ?? 0);

export function renderTRPortfolio(
  s: TRSnapshot,
  query: string,
  busy: boolean,
  onQueryChange: (q: string) => void,
  onRefresh: () => void,
): TemplateResult {
  const profitTone = (s.total_profit ?? 0) >= 0 ? "pos" : "neg";
  const exTotal = s.exemption_total ?? 0;
  const exUsed = s.exemption_used ?? 0;
  const exPct = exTotal > 0 ? Math.min(100, Math.round((exUsed / exTotal) * 100)) : 0;
  const q = query.trim().toLowerCase();
  const positions = (s.positions ?? []).filter(
    (p) => !q || `${p.name || ""} ${p.isin || ""}`.toLowerCase().includes(q),
  );

  return html`
    <div class="ha-tab-enter">
      ${renderHeroCard({
        eyebrow: "Total Account Value",
        value: eur(s.portfolio_value ?? 0),
        subtitle: `Invested: ${eur(s.invested_capital ?? 0)} · Return: ${eur(s.total_profit ?? 0)} (${(s.total_profit_percent ?? 0).toFixed(2)}%)`,
        badge: renderStatusPill(s.keep_alive_ok ? "Keep-Alive OK" : s.has_session ? "Session Loaded" : "Needs Sign-In", s.keep_alive_ok ? "pos" : s.has_session ? "warn" : "neg"),
        actions: html`
          <button class="ha-ui-btn primary" ?disabled=${busy} @click=${onRefresh}>
            ${busy ? "Refreshing..." : "Refresh"}
          </button>
        `,
      })}

      <div class="ha-kpi-grid">
        <div class="ha-glass-card">
          <div class="ha-hero-eyebrow">Available Cash</div>
          <div style="font-size:1.35rem;font-weight:800;margin-top:4px">${eur(s.available_cash ?? 0)}</div>
          <div class="ha-hero-sub">Savings plans: ${s.savings_plans_count ?? 0}</div>
        </div>
        <div class="ha-glass-card">
          <div class="ha-hero-eyebrow">Total Return</div>
          <div style="font-size:1.35rem;font-weight:800;margin-top:4px;color:var(--${profitTone})">${eur(s.total_profit ?? 0)}</div>
          <div class="ha-hero-sub">${(s.total_profit_percent ?? 0).toFixed(2)}%</div>
        </div>
        <div class="ha-glass-card">
          <div class="ha-hero-eyebrow">Tax Exemption</div>
          <div style="font-size:1.2rem;font-weight:800;margin:4px 0 6px">${eur(exUsed)} / ${eur(exTotal)}</div>
          ${renderProgressBar(exPct, exPct >= 95 ? "warn" : "accent")}
        </div>
      </div>

      ${(s.positions?.length ?? 0) > 0
        ? html`
            ${renderSearchFilterBar({
              query,
              placeholder: "Search positions by name or ISIN...",
              onQueryChange,
              countLabel: `${positions.length} assets`,
            })}
            <div class="ha-glass-card">
              ${positions.length === 0
                ? renderEmptyState({ title: "No Matching Assets", subtitle: "Clear your search filter." })
                : renderDataTableOrCards(
                    positions,
                    [
                      { key: "asset", label: "Asset", render: (p) => html`<strong>${p.name || p.isin || "—"}</strong>` },
                      { key: "qty", label: "Qty", render: (p) => (p.quantity ?? 0).toFixed(2) },
                      { key: "val", label: "Value", render: (p) => eur(p.value ?? 0) },
                      {
                        key: "ret",
                        label: "Return",
                        render: (p) => renderStatusPill(`${eur(p.profit ?? 0)} (${(p.profit_percent ?? 0).toFixed(1)}%)`, (p.profit ?? 0) >= 0 ? "pos" : "neg"),
                      },
                    ],
                    (p) => html`
                      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
                        <strong>${p.name || p.isin || "—"}</strong>
                        ${renderStatusPill(`${(p.profit_percent ?? 0).toFixed(1)}%`, (p.profit ?? 0) >= 0 ? "pos" : "neg")}
                      </div>
                      <div style="display:flex;justify-content:space-between;margin-top:6px;font-size:0.82rem;color:var(--muted)">
                        <span>Qty ${(p.quantity ?? 0).toFixed(2)}</span>
                        <span>${eur(p.value ?? 0)}</span>
                      </div>
                    `,
                  )}
            </div>
          `
        : nothing}
    </div>
  `;
}
