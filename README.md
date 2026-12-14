> [!CAUTION]
> # ⚠️ DEPRECATED — Merged into [FaserF/ha-finance-hub](https://github.com/FaserF/ha-finance-hub)
>
> This standalone integration has been consolidated into **[FaserF/ha-finance-hub](https://github.com/FaserF/ha-finance-hub)** (`finance_hub` / **Finance & Banking Hub**).
> Existing entries are **automatically migrated** on startup when `ha-finance-hub` is installed. Please install `FaserF/ha-finance-hub` via HACS and do not open new issues here.

---

# ⚠️ DEPRECATED — Merged into `FaserF/ha-fints`

> [!CAUTION]
> **This standalone integration is deprecated and has been merged into [`FaserF/ha-fints` (Finance & Banking Hub)](https://github.com/FaserF/ha-fints).**
> Consolidating Trade Republic into `ha-fints` simplifies maintenance and unifies FinTS 3.0, Open Banking (PSD2), and Native Trade Republic API inside one integration and **Finance Copilot** UI.
> Existing `traderepublic` entries are **automatically migrated** into `ha-fints` (and disabled to avoid duplicate polling) once `ha-fints` is installed.

---

# Trade Republic (for Home Assistant)

<!-- ha-marketplace:exclude-start -->
[![GitHub Release](https://img.shields.io/github/release/FaserF/ha-traderepublic.svg?style=flat-square)](https://github.com/FaserF/ha-traderepublic/releases)
[![Downloads (Current release)](https://img.shields.io/github/downloads/FaserF/ha-traderepublic/latest/traderepublic.zip?label=Downloads%20(Current%20release)&style=flat-square)](https://github.com/FaserF/ha-traderepublic/releases)
[![License](https://img.shields.io/github/license/FaserF/ha-traderepublic.svg?style=flat-square)](LICENSE)
[![Home Assistant Marketplace (fka HACS)](https://img.shields.io/badge/Home%20Assistant-Marketplace-blue.svg?style=flat-square)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FFaserF%2Fha-traderepublic)
[![Add to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=traderepublic)
[![CI](https://github.com/FaserF/ha-traderepublic/actions/workflows/ci.yml/badge.svg)](https://github.com/FaserF/ha-traderepublic/actions/workflows/ci.yml)
<!-- ha-marketplace:exclude-end -->

A **Home Assistant custom integration** for **Trade Republic**. It securely fetches your portfolio values, cash balance, profits/losses, and savings plan details.

> [!IMPORTANT]
> **Strictly Read-Only:** This integration does not have any execution, order placing, or funds transfer capabilities. Your credentials and sessions are handled strictly to retrieve portfolio metrics.

---

## 🧭 Quick Links

- [✨ Features](#-features)
- [⚖️ ha-traderepublic vs. ha-fints](#️-ha-traderepublic-vs-ha-fints)
- [📦 Installation](#-installation)
- [⚙️ Configuration & Native Mode](#️-configuration--native-mode)
- [📡 Entities](#-entities)
- [🛡️ Anti-Ban / Rate-Limit Protection](#️-anti-ban--rate-limit-protection)

---

## ⚖️ `ha-traderepublic` vs. `ha-fints`

Looking for multi-bank support (ING, DKB, Sparkasse, Revolut, N26) or a unified Wealth & Cashflow Hub? Check out **[FaserF/ha-fints](https://github.com/FaserF/ha-fints)**! Both integrations complement each other — `ha-fints` automatically discovers `ha-traderepublic` in Home Assistant and merges your Trade Republic depot into the central Wealth & Portfolio Hub.

| Feature | `ha-traderepublic` (This Integration) | `ha-fints` (via Enable Banking PSD2) |
|---|---|---|
| **Auth Method** | Native TR v2 Push/2FA + WebSocket Keep-Alive (no add-on needed) | Official PSD2 OAuth2 (90-day consent renewal) |
| **Cash Balance & ECB Interest** | Yes | Yes (Cash/Tagesgeld only) |
| **Full Depot & Positions (ETFs, Stocks, Crypto)** | **Yes** (ISIN, pieces, buy-in, PnL) | No (PSD2 only covers cash accounts) |
| **Savings Plans (`Sparpläne`)** | **Yes** | No |
| **Exemption Order (`Freistellungsauftrag`)** | **Yes** | No |
| **Other Banks (ING, DKB, Revolut, N26, 2,500+)** | No (Trade Republic only) | **Yes** (FinTS 3.0 + PSD2 Open Banking) |
| **Cashflow, Budgets & Wealth Hub** | Basic | **Yes** (auto-discovers `ha-traderepublic`) |

---

## ✨ Features

- 📊 **Portfolio Value** — Total value of your assets + cash.
- 🏦 **Cash Balance** — Available cash balance in your settlement account.
- 📈 **Return & Performance** — Total return/profit absolute (EUR) and percentage (%).
- 🏷️ **Exemption allowance** — Exemption order limit and current usage.
- 💼 **Active Savings Plans** — Active savings plans count.
- 📱 **Native v2 Push / 2FA & Embedded Panel (`/traderepublic`)** — Sign in directly via Trade Republic App Push Confirmation (or Authenticator code), view portfolio/positions/exemption in the built-in sidebar panel & Lovelace dashboard card, or import cookies as fallback.
- 🔄 **Auto-Migration & Keep-Alive** — Automatically migrates existing legacy add-on sessions to `native` mode, stops the deprecated add-on, and rotates `tr_session` via `tr_refresh` across restarts.
- 🛡️ **Anti-ban protection** — Built-in random jitter (5–30s) before calls, domain-wide serialisation, and exponential backoff on HTTP 403/429 limits.

---

<!-- ha-marketplace:exclude-start -->
## 📦 Installation

### Via Home Assistant Marketplace (fka HACS) (Recommended)

1. Open Home Assistant → **Settings** → **Marketplace** (or **Integrations**)
2. Click the three dots (⋮) in the top-right corner → **Custom repositories**
3. Add `https://github.com/FaserF/ha-traderepublic` with category **Integration**
4. Search for **Trade Republic** and click **Install**
5. Restart Home Assistant

---
<!-- ha-marketplace:exclude-end -->

## ⚙️ Configuration & Native Mode

Adding and authenticating the integration works **100% natively** inside Home Assistant (no external add-on required):

1. Navigate to **Settings → Devices & Services** in Home Assistant, click **Add Integration**, and search for **Trade Republic**.
2. **Native Sign-In (Recommended):** Enter your international phone number (e.g. `+491701234567`) and 4-digit Trade Republic PIN, then approve the **App Push** notification in your Trade Republic smartphone app (or enter your Authenticator code if prompted).
3. **Embedded Sidebar Panel (`/traderepublic`):** Monitor your total account value, cash, return, tax exemption progress, positions, and session TTLs, or trigger a fresh **App Push / 2FA** login or **Manual `tr_session`/`tr_refresh` Cookie Import** anytime.
4. **Automatic Legacy Add-on Migration:** Existing installations using the deprecated `traderepublic` add-on automatically migrate their active session to `native` mode and stop the old add-on via Supervisor. Perform one native App Push sign-in afterwards so `tr_refresh` is stored for automatic Home Assistant restart survival (valid up to Trade Republic's 24h `tr_refresh` lifetime).

---

## 📡 Entities

The following sensors are created under the **Trade Republic** device:

| Sensor | Unit | Description | Default Status |
|---|---|---|---|
| `sensor.portfolio_value` | EUR | Total portfolio value (including cash) | **Enabled** |
| `sensor.cash_balance` | EUR | Available cash balance (Tagesgeld) | **Enabled** |
| `sensor.invested_capital` | EUR | Invested capital in securities | *Disabled* (available as attribute) |
| `sensor.total_return` | EUR | Profit or loss amount | *Disabled* (available as attribute) |
| `sensor.total_return_percent` | % | Return in percent | *Disabled* (available as attribute) |
| `sensor.exemption_limit` | EUR | Exemption order limit | *Disabled* (available as attribute) |
| `sensor.exemption_used` | EUR | Used exemption allowance | *Disabled* (available as attribute) |
| `sensor.active_savings_plans` | plans | Number of active savings plans | *Disabled* (available as attribute) |

> [!NOTE]
> To keep your Home Assistant clean, only the **Total Portfolio Value** and **Cash Balance** are enabled as entities by default. The values of the other metrics (along with your detailed asset holdings) are exposed directly as state attributes under the `sensor.portfolio_value` entity. You can always enable the individual sensors manually in the Home Assistant entity settings if needed.

---

## 🛡️ Anti-Ban / Rate-Limit Protection

To protect your account from WAF blocks or temporary bans, this integration implements several safeguards:

1. **Random Jitter:** A random sleep of 5–30 seconds is added before each request.
2. **Domain-wide Lock:** Serialises concurrent updates from multiple instances.
3. **Restart-Resistance:** Cached data is saved in HA storage. Upon restart, the integration serves cached data first instead of hammering the API.
4. **Exponential Backoff:** If the API returns a rate limit (HTTP 429/403), the integration backs off up to 24 hours.

---

## 🔌 Recommended Hardware & Ecosystem Links

| Device / Service | Integration Use Case | Link |
| :--- | :--- | :--- |
| **Trade Republic (Interest & Fee-free ETF Savings Plans)** | Compatible with Home Assistant portfolio & cashflow sensors | [Official Device Page →](https://fabiseitz.de/go/tr) |
| **Finanzfluss Copilot Dashboard** | Automated account, portfolio & tax-allowance synchronization | [Official Device Page →](https://fabiseitz.de/go/finanzfluss) |
