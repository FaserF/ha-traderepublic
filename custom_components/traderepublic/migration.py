"""Automatic migration from legacy Trade Republic add-on to native integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import AddonClient, TradeRepublicAPIClient
from .const import (
    ADDON_SLUGS,
    AUTH_MODE_ADDON,
    AUTH_MODE_NATIVE,
    CONF_ADDON_HOST,
    CONF_ADDON_MIGRATED,
    CONF_ADDON_PORT,
    CONF_ADDON_SLUG,
    CONF_AUTH_MODE,
    CONF_PHONE_NUMBER,
    CONF_PIN,
    CONF_SESSION_TOKEN,
    DEFAULT_ADDON_HOST,
    DEFAULT_ADDON_PORT,
    DOMAIN,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


async def _async_stop_legacy_addon(hass: HomeAssistant, slug: str | None) -> bool:
    """Stop the legacy Trade Republic add-on via Supervisor if running."""
    if not hass.services.has_service("hassio", "addon_stop"):
        return False
    targets = [slug] if slug else list(ADDON_SLUGS)
    for candidate in targets:
        try:
            await hass.services.async_call(
                "hassio", "addon_stop", {"addon": candidate}, blocking=False
            )
            _LOGGER.info("Stopped legacy Trade Republic add-on (%s)", candidate)
            return True
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Could not stop add-on %s: %s", candidate, err)
    return False


async def async_migrate_from_addon(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Pull session token from add-on, verify native WS, switch to native & stop add-on."""
    data: dict[str, Any] = dict(entry.data)
    if data.get(CONF_ADDON_MIGRATED) or data.get(CONF_AUTH_MODE) != AUTH_MODE_ADDON:
        return False

    addon_host = data.get(CONF_ADDON_HOST, DEFAULT_ADDON_HOST)
    addon_port = int(data.get(CONF_ADDON_PORT, DEFAULT_ADDON_PORT))
    client = AddonClient(
        session=async_get_clientsession(hass),
        default_host=addon_host,
        default_port=addon_port,
    )
    try:
        found_host, session_data = await client.fetch_session(
            preferred_host=addon_host, port=addon_port
        )
    finally:
        await client.close()

    token = (session_data or {}).get("session_token") or data.get(CONF_SESSION_TOKEN)
    phone = (session_data or {}).get("phone_number") or data.get(CONF_PHONE_NUMBER, "")
    pin = data.get(CONF_PIN, "")
    if not token:
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"addon_migration_reauth_{entry.entry_id}",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="addon_migration_reauth",
        )
        return False

    # Verify native WebSocket works BEFORE switching & stopping add-on
    ws_client = TradeRepublicAPIClient(phone, pin, session_token=str(token))
    verified = False
    try:
        await ws_client.connect()
        verified = await ws_client.verify_session()
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Native WS verification during migration failed: %s", err)
    finally:
        await ws_client.close()

    if not verified:
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"addon_migration_reauth_{entry.entry_id}",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="addon_migration_reauth",
        )
        return False

    new_data = {
        **data,
        CONF_AUTH_MODE: AUTH_MODE_NATIVE,
        CONF_SESSION_TOKEN: str(token),
        CONF_PHONE_NUMBER: str(phone),
        CONF_ADDON_MIGRATED: True,
    }
    hass.config_entries.async_update_entry(entry, data=new_data)

    slug = data.get(CONF_ADDON_SLUG) or (
        found_host.replace("-", "_")
        if found_host and "traderepublic" in found_host
        else None
    )
    await _async_stop_legacy_addon(hass, slug)
    ir.async_delete_issue(hass, DOMAIN, f"addon_migration_reauth_{entry.entry_id}")
    ir.async_create_issue(
        hass,
        DOMAIN,
        f"addon_migrated_to_native_{entry.entry_id}",
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="addon_migrated_to_native",
    )
    return True
