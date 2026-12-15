"""Native async token rotation & WebSocket keep-alive for Trade Republic."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
from typing import TYPE_CHECKING

from homeassistant.helpers import storage

from .api import (
    InvalidAuthError,
    TradeRepublicAPIClient,
    async_refresh_session,
    is_jwt_expired,
)
from .const import CONF_REFRESH_TOKEN, CONF_SESSION_TOKEN, DOMAIN

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


class TradeRepublicWSKeeper:
    """Rotates tr_session via tr_refresh every ~240s and keeps WS session alive."""

    def __init__(
        self,
        hass: HomeAssistant,
        phone_number: str,
        pin: str,
        session_token: str,
        *,
        entry: ConfigEntry | None = None,
        refresh_token: str = "",
        interval_seconds: int = 240,
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._phone = phone_number
        self._pin = pin
        self._token = session_token
        self._refresh_token = refresh_token
        self._interval = max(120, min(interval_seconds, 220))
        self._task: asyncio.Task[None] | None = None
        self._rotate_lock = asyncio.Lock()
        self.last_ok: bool = False
        self._token_store: storage.Store[dict[str, str]] | None = (
            storage.Store(hass, 1, f"{DOMAIN}_tokens_{entry.entry_id}")
            if entry is not None
            else None
        )

    def update_tokens(
        self, session_token: str, refresh_token: str | None = None
    ) -> None:
        """Update in-memory tokens and persist to HA Storage."""
        self._token = session_token
        if refresh_token is not None:
            self._refresh_token = refresh_token
        if self._token_store is not None:
            self._hass.async_create_task(self.async_save_tokens())

    async def async_save_tokens(self) -> None:
        """Persist current tokens to HA Storage immediately."""
        if self._token_store is None:
            return
        with contextlib.suppress(Exception):
            await self._token_store.async_save(
                {
                    CONF_SESSION_TOKEN: self._token,
                    CONF_REFRESH_TOKEN: self._refresh_token,
                }
            )

    def start(self) -> None:
        """Start background keep-alive/rotation loop if not already running."""
        if self._task is None or self._task.done():
            self._task = self._hass.async_create_background_task(
                self._run(), name="traderepublic_ws_keeper"
            )

    async def async_stop(self) -> None:
        """Cancel background keep-alive loop cleanly."""
        if self._task is not None and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._task = None

    async def async_rotate_now(self) -> bool:
        """Rotate tr_session via tr_refresh and persist into ConfigEntry."""
        if not self._refresh_token:
            return False
        async with self._rotate_lock:
            tokens = await async_refresh_session(None, self._token, self._refresh_token)
            self._token = tokens["session_token"]
            if tokens.get("refresh_token"):
                self._refresh_token = tokens["refresh_token"]
            if self._token_store is not None:
                with contextlib.suppress(Exception):
                    await self._token_store.async_save(
                        {
                            CONF_SESSION_TOKEN: self._token,
                            CONF_REFRESH_TOKEN: self._refresh_token,
                        }
                    )
            if self._entry is not None:
                self._hass.data.setdefault(DOMAIN, {}).setdefault(
                    "_ignore_next_reload", set()
                ).add(self._entry.entry_id)
                new_data = {
                    **self._entry.data,
                    CONF_SESSION_TOKEN: self._token,
                    CONF_REFRESH_TOKEN: self._refresh_token,
                }
                self._hass.config_entries.async_update_entry(self._entry, data=new_data)
            return True

    async def async_load_tokens(self) -> None:
        """Restore persisted rotated tokens if newer than ConfigEntry."""
        if self._token_store is None:
            return
        saved = await self._token_store.async_load()
        if not isinstance(saved, dict):
            return
        if saved.get(CONF_REFRESH_TOKEN):
            self._refresh_token = saved[CONF_REFRESH_TOKEN]
        if saved.get(CONF_SESSION_TOKEN):
            self._token = saved[CONF_SESSION_TOKEN]

    async def _run(self) -> None:
        await self.async_load_tokens()
        # Immediately rotate on startup if tr_session expired while HA was down
        if self._refresh_token and is_jwt_expired(self._token, leeway_seconds=90):
            with contextlib.suppress(Exception):
                await self.async_rotate_now()

        backoff = self._interval
        cycle = 0
        while True:
            try:
                if self._refresh_token and is_jwt_expired(
                    self._token, leeway_seconds=60
                ):
                    await self.async_rotate_now()
                if not self.last_ok or cycle % 2 == 0:
                    client = TradeRepublicAPIClient(
                        self._phone, self._pin, session_token=self._token
                    )
                    try:
                        await client.connect()
                        self.last_ok = await client.verify_session()
                    finally:
                        await client.close()
                backoff = self._interval
                cycle += 1
            except asyncio.CancelledError:
                raise
            except InvalidAuthError as err:
                self.last_ok = False
                _LOGGER.warning("Trade Republic session refresh rejected: %s", err)
                backoff = 3600
            except Exception as err:  # noqa: BLE001
                self.last_ok = False
                _LOGGER.debug("WS keep-alive heartbeat failed: %s", err)
                backoff = min(backoff * 2, 1800)
            await asyncio.sleep(backoff + random.randint(5, 20))
