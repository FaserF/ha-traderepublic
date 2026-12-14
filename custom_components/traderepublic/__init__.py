"""The Trade Republic integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import AddonClient
from .const import (
    AUTH_MODE_NATIVE,
    CONF_ADDON_HOST,
    CONF_ADDON_PORT,
    CONF_AUTH_MODE,
    CONF_PHONE_NUMBER,
    CONF_PIN,
    CONF_REFRESH_TOKEN,
    CONF_SESSION_TOKEN,
    DEFAULT_ADDON_HOST,
    DEFAULT_ADDON_PORT,
    DOMAIN,
)
from .coordinator import TradeRepublicDataUpdateCoordinator
from .frontend import async_setup_frontend
from .llm_api import async_setup_llm_api
from .migration import async_migrate_from_addon
from .ws_api import async_setup_ws_api
from .ws_keeper import TradeRepublicWSKeeper

PLATFORMS: list[Platform] = [Platform.SENSOR]

SERVICE_GET_TRANSACTIONS = "get_transactions"

SERVICE_GET_TRANSACTIONS_SCHEMA = vol.Schema(
    {
        vol.Optional("limit", default=50): cv.positive_int,
        vol.Optional("search"): cv.string,
    }
)


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Set up global Trade Republic WebSocket API."""
    async_setup_ws_api(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Trade Republic from a config entry."""
    async_setup_ws_api(hass)
    ir.async_delete_issue(hass, DOMAIN, f"reauth_required_{entry.entry_id}")
    await async_migrate_from_addon(hass, entry)
    coordinator = TradeRepublicDataUpdateCoordinator(hass, entry)

    # Load cache (anti-ban restart resistance)
    await coordinator.async_load_cache()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_create_background_task(
        hass,
        coordinator.async_refresh(),
        f"{DOMAIN}_first_refresh_{entry.entry_id}",
    )

    # Register get_transactions service once per domain
    if not hass.services.has_service(DOMAIN, SERVICE_GET_TRANSACTIONS):

        async def async_handle_get_transactions(call: ServiceCall) -> dict[str, Any]:
            """Handle get_transactions service call."""
            limit = call.data.get("limit", 50)
            search = call.data.get("search")

            # Find active coordinator
            domain_entries = hass.data.get(DOMAIN, {})
            active_coord = None
            for item in domain_entries.values():
                if isinstance(item, TradeRepublicDataUpdateCoordinator):
                    active_coord = item
                    break

            if not active_coord:
                return {
                    "error": "No active Trade Republic coordinator found",
                    "transactions": [],
                }

            addon_host = active_coord.config_entry.data.get(
                CONF_ADDON_HOST, DEFAULT_ADDON_HOST
            )
            addon_port = active_coord.config_entry.data.get(
                CONF_ADDON_PORT, DEFAULT_ADDON_PORT
            )
            client = AddonClient(
                session=async_get_clientsession(hass),
                default_host=addon_host,
                default_port=addon_port,
            )
            try:
                cand, result = await client.fetch_timeline(
                    preferred_host=addon_host,
                    port=addon_port,
                    limit=limit,
                    search=search,
                )
                if result and "transactions" in result:
                    return result
            finally:
                await client.close()

            # Fallback to in-memory recent transactions if addon timeline endpoint unavailable
            cached_data = active_coord.data or {}
            fallback_txs = cached_data.get("recent_transactions", [])
            if search:
                s_lower = search.strip().lower()
                fallback_txs = [
                    tx
                    for tx in fallback_txs
                    if s_lower in str(tx.get("title", "")).lower()
                    or s_lower in str(tx.get("subtitle", "")).lower()
                ]

            return {
                "transactions": fallback_txs[:limit],
                "total_count": len(fallback_txs),
                "count": min(len(fallback_txs), limit),
            }

        hass.services.async_register(
            DOMAIN,
            SERVICE_GET_TRANSACTIONS,
            async_handle_get_transactions,
            schema=SERVICE_GET_TRANSACTIONS_SCHEMA,  # type: ignore[arg-type]
            supports_response=SupportsResponse.ONLY,
        )

    entry.async_on_unload(await async_setup_frontend(hass))
    if (unload_llm := await async_setup_llm_api(hass)) is not None:
        entry.async_on_unload(unload_llm)

    if entry.data.get(CONF_AUTH_MODE) == AUTH_MODE_NATIVE and entry.data.get(
        CONF_SESSION_TOKEN
    ):
        keeper = TradeRepublicWSKeeper(
            hass,
            str(entry.data.get(CONF_PHONE_NUMBER, "")),
            str(entry.data.get(CONF_PIN, "")),
            str(entry.data.get(CONF_SESSION_TOKEN, "")),
            entry=entry,
            refresh_token=str(entry.data.get(CONF_REFRESH_TOKEN, "")),
        )
        hass.data[DOMAIN][f"{entry.entry_id}_keeper"] = keeper
        keeper.start()
        entry.async_on_unload(keeper.async_stop)

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when options are updated (skip background token rotations)."""
    ignore_set = hass.data.get(DOMAIN, {}).get("_ignore_next_reload")
    if isinstance(ignore_set, set) and entry.entry_id in ignore_set:
        ignore_set.discard(entry.entry_id)
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if (
        unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    ) and DOMAIN in hass.data:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        hass.data[DOMAIN].pop(f"{entry.entry_id}_keeper", None)

        # Unregister service if no coordinators remain
        remaining = [
            v
            for v in hass.data[DOMAIN].values()
            if isinstance(v, TradeRepublicDataUpdateCoordinator)
        ]
        if not remaining and hass.services.has_service(
            DOMAIN, SERVICE_GET_TRANSACTIONS
        ):
            hass.services.async_remove(DOMAIN, SERVICE_GET_TRANSACTIONS)

    return unload_ok
