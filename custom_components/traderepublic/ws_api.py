"""WebSocket API for the Trade Republic embedded panel."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    CannotConnectError,
    InvalidAuthError,
    OTPRequiredError,
    async_web_login_init,
    async_web_login_verify,
)
from .const import (
    AUTH_MODE_NATIVE,
    CONF_ADDON_MIGRATED,
    CONF_AUTH_MODE,
    CONF_PHONE_NUMBER,
    CONF_PIN,
    CONF_REFRESH_TOKEN,
    CONF_SESSION_TOKEN,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

DATA_WS_REGISTERED = f"{DOMAIN}_ws_registered"


def _get_coord(hass: HomeAssistant) -> Any | None:
    for item in hass.data.get(DOMAIN, {}).values():
        if hasattr(item, "config_entry") and hasattr(item, "async_request_refresh"):
            return item
    return None


@callback
def async_setup_ws_api(hass: HomeAssistant) -> None:
    """Register Trade Republic WebSocket commands once."""
    if DATA_WS_REGISTERED in hass.data:
        return
    try:
        from homeassistant.components import websocket_api
    except ImportError:
        return

    @websocket_api.websocket_command({"type": "traderepublic/snapshot"})
    @websocket_api.async_response
    async def ws_snapshot(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        coord = _get_coord(hass)
        if coord is None:
            connection.send_error(msg["id"], "not_ready", "Trade Republic not loaded")
            return
        data = coord.data or {}
        entry = coord.config_entry
        keeper = hass.data.get(DOMAIN, {}).get(f"{entry.entry_id}_keeper")

        def _jwt_ttl(tok: str | None) -> int | None:
            if not tok or tok.count(".") < 2:
                return None
            try:
                import base64
                import json as _json
                import time as _time

                p = tok.split(".")[1]
                p += "=" * (-len(p) % 4)
                exp = _json.loads(base64.urlsafe_b64decode(p)).get("exp")
                return max(0, int(exp) - int(_time.time())) if exp else None
            except Exception:  # noqa: BLE001
                return None

        connection.send_result(
            msg["id"],
            {
                "portfolio_value": float(
                    data.get("net_value") or data.get("portfolio_value") or 0
                ),
                "available_cash": float(data.get("available_cash") or 0),
                "invested_capital": float(data.get("invested_capital") or 0),
                "total_profit": float(data.get("total_profit") or 0),
                "total_profit_percent": float(data.get("total_profit_percent") or 0),
                "exemption_total": float(data.get("exemption_total") or 0),
                "exemption_used": float(data.get("exemption_used") or 0),
                "savings_plans_count": int(data.get("savings_plans_count") or 0),
                "positions": list(data.get("positions") or [])[:30],
                "last_success": data.get("last_success"),
                "auth_mode": entry.data.get(CONF_AUTH_MODE, AUTH_MODE_NATIVE),
                "addon_migrated": bool(entry.data.get(CONF_ADDON_MIGRATED, False)),
                "has_session": bool(entry.data.get(CONF_SESSION_TOKEN)),
                "has_refresh": bool(entry.data.get(CONF_REFRESH_TOKEN)),
                "session_ttl": _jwt_ttl(entry.data.get(CONF_SESSION_TOKEN)),
                "refresh_ttl": _jwt_ttl(entry.data.get(CONF_REFRESH_TOKEN)),
                "keep_alive_ok": bool(getattr(keeper, "last_ok", False)),
            },
        )

    login_init_schema: dict[Any, Any] = {
        "type": "traderepublic/login_init",
        vol.Required("phone_number"): str,
        vol.Required("pin"): str,
    }

    @websocket_api.websocket_command(login_init_schema)
    @websocket_api.require_admin
    @websocket_api.async_response
    async def ws_login_init(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        session = async_get_clientsession(hass)
        try:
            res = await async_web_login_init(session, msg["phone_number"], msg["pin"])
        except (InvalidAuthError, CannotConnectError) as exc:
            _LOGGER.warning("TR panel login_init failed: %s", exc)
            connection.send_error(msg["id"], "login_failed", str(exc))
            return
        connection.send_result(
            msg["id"],
            {
                "process_id": res["processId"],
                "required_action": res.get("requiredAction", "DEVICE_CONFIRMATION"),
                "countdown_in_seconds": res.get("countdownInSeconds", 120),
            },
        )

    login_verify_schema: dict[Any, Any] = {
        "type": "traderepublic/login_verify",
        vol.Required("process_id"): str,
        vol.Optional("code", default=""): str,
        vol.Optional("phone_number"): str,
        vol.Optional("pin"): str,
    }

    @websocket_api.websocket_command(login_verify_schema)
    @websocket_api.require_admin
    @websocket_api.async_response
    async def ws_login_verify(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        coord = _get_coord(hass)
        if coord is None:
            connection.send_error(msg["id"], "not_ready", "Trade Republic not loaded")
            return
        session = async_get_clientsession(hass)
        try:
            tokens = await async_web_login_verify(
                session, msg["process_id"], msg.get("code", "")
            )
        except (OTPRequiredError, InvalidAuthError, CannotConnectError) as exc:
            _LOGGER.warning("TR panel login_verify failed: %s", exc)
            connection.send_error(msg["id"], "verify_failed", str(exc))
            return
        new_data = {
            **coord.config_entry.data,
            CONF_AUTH_MODE: AUTH_MODE_NATIVE,
            CONF_SESSION_TOKEN: tokens["session_token"],
        }
        if tokens.get("refresh_token"):
            new_data[CONF_REFRESH_TOKEN] = tokens["refresh_token"]
        if msg.get("phone_number"):
            new_data[CONF_PHONE_NUMBER] = msg["phone_number"]
        if msg.get("pin"):
            new_data[CONF_PIN] = msg["pin"]
        hass.data.setdefault(DOMAIN, {}).setdefault("_ignore_next_reload", set()).add(
            coord.config_entry.entry_id
        )
        hass.config_entries.async_update_entry(coord.config_entry, data=new_data)
        keeper = hass.data.get(DOMAIN, {}).get(f"{coord.config_entry.entry_id}_keeper")
        if keeper is not None:
            keeper.update_tokens(
                new_data[CONF_SESSION_TOKEN],
                new_data.get(CONF_REFRESH_TOKEN),
            )
        await coord.async_request_refresh()
        connection.send_result(msg["id"], {"ok": True})

    set_cookie_schema: dict[Any, Any] = {
        "type": "traderepublic/set_cookie",
        vol.Required("session_token"): str,
        vol.Optional("refresh_token"): str,
    }

    @websocket_api.websocket_command(set_cookie_schema)
    @websocket_api.require_admin
    @websocket_api.async_response
    async def ws_set_cookie(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        coord = _get_coord(hass)
        if coord is None:
            connection.send_error(msg["id"], "not_ready", "Trade Republic not loaded")
            return
        tok = msg["session_token"].strip().strip('"').strip("'")
        rtok = str(msg.get("refresh_token") or "").strip().strip('"').strip("'")
        new_data = {
            **coord.config_entry.data,
            CONF_AUTH_MODE: AUTH_MODE_NATIVE,
            CONF_SESSION_TOKEN: tok,
        }
        if rtok:
            new_data[CONF_REFRESH_TOKEN] = rtok
        hass.data.setdefault(DOMAIN, {}).setdefault("_ignore_next_reload", set()).add(
            coord.config_entry.entry_id
        )
        hass.config_entries.async_update_entry(coord.config_entry, data=new_data)
        keeper = hass.data.get(DOMAIN, {}).get(f"{coord.config_entry.entry_id}_keeper")
        if keeper is not None:
            keeper.update_tokens(
                new_data[CONF_SESSION_TOKEN],
                new_data.get(CONF_REFRESH_TOKEN),
            )
        await coord.async_request_refresh()
        connection.send_result(msg["id"], {"ok": True})

    @websocket_api.websocket_command({"type": "traderepublic/refresh"})
    @websocket_api.async_response
    async def ws_refresh(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        coord = _get_coord(hass)
        if coord is None:
            connection.send_error(msg["id"], "not_ready", "Trade Republic not loaded")
            return
        await coord.async_request_refresh()
        connection.send_result(msg["id"], {"ok": True})

    websocket_api.async_register_command(hass, ws_snapshot)
    websocket_api.async_register_command(hass, ws_login_init)
    websocket_api.async_register_command(hass, ws_login_verify)
    websocket_api.async_register_command(hass, ws_set_cookie)
    websocket_api.async_register_command(hass, ws_refresh)
    hass.data[DATA_WS_REGISTERED] = True
