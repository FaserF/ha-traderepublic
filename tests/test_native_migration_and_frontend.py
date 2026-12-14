"""Tests for Trade Republic native migration, WS keeper, frontend, and LLM API."""

from __future__ import annotations

import sys
import types
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.traderepublic import llm_api, migration, ws_api, ws_keeper
from custom_components.traderepublic.const import (
    AUTH_MODE_ADDON,
    AUTH_MODE_NATIVE,
    CONF_ADDON_MIGRATED,
    CONF_AUTH_MODE,
    CONF_PHONE_NUMBER,
    CONF_PIN,
    CONF_SESSION_TOKEN,
    DOMAIN,
)
from custom_components.traderepublic.frontend import (
    dashboard_bundle,
    panel,
    static_files,
)


async def test_migration_success_stops_addon(hass) -> None:
    """Verify auto-migration pulls token, verifies WS, updates entry, and stops add-on."""
    entry = MagicMock()
    entry.entry_id = "e1"
    entry.data = {CONF_AUTH_MODE: AUTH_MODE_ADDON, CONF_PIN: "1234"}
    stop_calls: list[dict] = []
    hass.services.async_register(
        "hassio", "addon_stop", lambda call: stop_calls.append(dict(call.data))
    )

    addon_mock = MagicMock()
    addon_mock.fetch_session = AsyncMock(
        return_value=(
            "edfe50eb-traderepublic",
            {"session_token": "tok_abc", "phone_number": "+491701234567"},
        )
    )
    addon_mock.close = AsyncMock()

    ws_mock = MagicMock()
    ws_mock.connect = AsyncMock()
    ws_mock.verify_session = AsyncMock(return_value=True)
    ws_mock.close = AsyncMock()

    with (
        patch.object(
            hass.config_entries, "async_update_entry", MagicMock()
        ) as update_entry,
        patch.object(migration, "AddonClient", return_value=addon_mock),
        patch.object(migration, "TradeRepublicAPIClient", return_value=ws_mock),
        patch.object(migration.ir, "async_create_issue"),
        patch.object(migration.ir, "async_delete_issue"),
    ):
        migrated = await migration.async_migrate_from_addon(hass, entry)
        await hass.async_block_till_done()

    assert migrated is True
    updated = update_entry.call_args.kwargs["data"]
    assert updated[CONF_AUTH_MODE] == AUTH_MODE_NATIVE
    assert updated[CONF_SESSION_TOKEN] == "tok_abc"
    assert updated[CONF_PHONE_NUMBER] == "+491701234567"
    assert updated[CONF_ADDON_MIGRATED] is True
    assert stop_calls == [{"addon": "edfe50eb_traderepublic"}]


async def test_migration_does_not_stop_addon_if_ws_fails(hass) -> None:
    """If native WS verification fails, entry stays untouched and add-on is NOT stopped."""
    entry = MagicMock()
    entry.entry_id = "e2"
    entry.data = {CONF_AUTH_MODE: AUTH_MODE_ADDON}
    stop_calls: list[dict] = []
    hass.services.async_register(
        "hassio", "addon_stop", lambda call: stop_calls.append(dict(call.data))
    )

    addon_mock = MagicMock()
    addon_mock.fetch_session = AsyncMock(
        return_value=(
            "localhost",
            {"session_token": "bad_tok", "phone_number": "+49170"},
        )
    )
    addon_mock.close = AsyncMock()

    ws_mock = MagicMock()
    ws_mock.connect = AsyncMock()
    ws_mock.verify_session = AsyncMock(return_value=False)
    ws_mock.close = AsyncMock()

    with (
        patch.object(
            hass.config_entries, "async_update_entry", MagicMock()
        ) as update_entry,
        patch.object(migration, "AddonClient", return_value=addon_mock),
        patch.object(migration, "TradeRepublicAPIClient", return_value=ws_mock),
        patch.object(migration.ir, "async_create_issue") as create_issue,
    ):
        migrated = await migration.async_migrate_from_addon(hass, entry)
        await hass.async_block_till_done()

    assert migrated is False
    update_entry.assert_not_called()
    assert stop_calls == []
    assert create_issue.call_count == 1


async def test_static_files_and_cache_keys(hass, tmp_path: Path) -> None:
    """Static path registers once and cache keys resolve when built."""
    hass.data = {}
    hass.async_add_executor_job = AsyncMock(side_effect=lambda fn, *a: fn(*a))
    tmp_path.mkdir(exist_ok=True)
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()
    http_mod = types.SimpleNamespace(StaticPathConfig=lambda *a, **kw: (a, kw))
    with (
        patch.dict(sys.modules, {"homeassistant.components.http": http_mod}),
        patch.object(static_files, "STATIC_PATH", tmp_path),
    ):
        await static_files.async_setup_static_files(hass)
        await static_files.async_setup_static_files(hass)
        assert hass.http.async_register_static_paths.await_count == 1
        (tmp_path / "panel").mkdir(parents=True)
        (tmp_path / "panel" / panel.PANEL_ENTRY).write_text(
            "console.log(1)", encoding="utf-8"
        )
        (tmp_path / "dashboard").mkdir(parents=True)
        (tmp_path / "dashboard" / "traderepublic.js").write_text(
            "console.log(2)", encoding="utf-8"
        )
        assert panel._panel_cache_key() is not None
        assert dashboard_bundle._bundle_url() is not None


async def test_llm_api_and_ws_keeper(hass) -> None:
    """LLM API skips cleanly when unsupported and WS keeper stops cleanly."""
    hass.data = {}
    with patch.object(llm_api, "_is_supported", return_value=False):
        assert await llm_api.async_setup_llm_api(hass) is None

    keeper = ws_keeper.TradeRepublicWSKeeper(hass, "+4912345", "0000", "tok")
    await keeper.async_stop()
    ws_api.async_setup_ws_api(hass)
    assert f"{DOMAIN}_ws_registered" in hass.data


async def test_refresh_session_and_jwt_expiry(hass) -> None:
    """Verify JWT expiry check and tr_refresh rotation persistence."""
    import base64
    import json as _json
    import time

    from custom_components.traderepublic.api import (
        async_refresh_session,
        is_jwt_expired,
    )

    expired_payload = (
        base64.urlsafe_b64encode(_json.dumps({"exp": int(time.time()) - 60}).encode())
        .decode()
        .rstrip("=")
    )
    fresh_payload = (
        base64.urlsafe_b64encode(_json.dumps({"exp": int(time.time()) + 300}).encode())
        .decode()
        .rstrip("=")
    )

    assert is_jwt_expired(f"h.{expired_payload}.s") is True
    assert is_jwt_expired(f"h.{fresh_payload}.s") is False

    entry = MagicMock()
    entry.data = {
        CONF_SESSION_TOKEN: f"h.{expired_payload}.s",
        "refresh_token": "ref_1",
    }
    keeper = ws_keeper.TradeRepublicWSKeeper(
        hass,
        "+4912345",
        "0000",
        f"h.{expired_payload}.s",
        entry=entry,
        refresh_token="ref_1",
    )
    with (
        patch.object(
            ws_keeper,
            "async_refresh_session",
            AsyncMock(
                return_value={"session_token": "new_sess", "refresh_token": "ref_2"}
            ),
        ),
        patch.object(hass.config_entries, "async_update_entry", MagicMock()) as upd,
    ):
        ok = await keeper.async_rotate_now()
    assert ok is True
    assert upd.call_args.kwargs["data"][CONF_SESSION_TOKEN] == "new_sess"
    assert upd.call_args.kwargs["data"]["refresh_token"] == "ref_2"
    demo = await async_refresh_session(None, "tok", "demo_refresh_xyz")
    assert demo["session_token"] == "demo_token_xyz"


@pytest.mark.asyncio
async def test_reauth_native_uses_reauth_confirm_native_and_persists_refresh_token(
    hass: HomeAssistant, mock_config_entry
) -> None:
    """Native reauth must render reauth_confirm_native (no addon_host) and save refresh_token."""
    from custom_components.traderepublic.config_flow import TradeRepublicConfigFlow
    from custom_components.traderepublic.const import (
        AUTH_MODE_NATIVE,
        CONF_AUTH_MODE,
        CONF_PHONE_NUMBER,
        CONF_REFRESH_TOKEN,
    )

    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={
            **mock_config_entry.data,
            CONF_AUTH_MODE: AUTH_MODE_NATIVE,
            CONF_PHONE_NUMBER: "+491701234567",
        },
    )
    flow = TradeRepublicConfigFlow()
    flow.hass = hass
    flow.context = {"entry_id": mock_config_entry.entry_id}

    res_form = await flow.async_step_reauth(mock_config_entry.data)
    assert res_form["type"] == "form"
    assert res_form["step_id"] == "reauth_confirm_native"

    with (
        patch(
            "custom_components.traderepublic.config_flow.async_get_clientsession",
            return_value=MagicMock(),
        ),
        patch(
            "custom_components.traderepublic.config_flow.async_web_login_init",
            AsyncMock(return_value={"processId": "proc_123"}),
        ),
        patch(
            "custom_components.traderepublic.config_flow.async_web_login_verify",
            AsyncMock(
                return_value={
                    "session_token": "sess_native_1",
                    "refresh_token": "ref_native_1",
                }
            ),
        ),
        patch.object(hass.config_entries, "async_reload", AsyncMock()),
    ):
        res_mfa = await flow.async_step_reauth_confirm_native(
            user_input={CONF_PHONE_NUMBER: "+491701234567", "pin": "1234"}
        )
        assert res_mfa["type"] == "form"
        assert res_mfa["step_id"] == "mfa_push"

        res_done = await flow.async_step_mfa_push(user_input={"code": ""})
        assert res_done["type"] == "abort"
        assert res_done["reason"] == "reauth_successful"
        assert mock_config_entry.data[CONF_AUTH_MODE] == AUTH_MODE_NATIVE
        assert mock_config_entry.data[CONF_SESSION_TOKEN] == "sess_native_1"
        assert mock_config_entry.data[CONF_REFRESH_TOKEN] == "ref_native_1"
