"""Native async WebSocket keep-alive for Trade Republic sessions."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
from typing import TYPE_CHECKING

from .api import TradeRepublicAPIClient

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


class TradeRepublicWSKeeper:
    """Maintains periodic WebSocket heartbeat to keep native tr_session fresh."""

    def __init__(
        self,
        hass: HomeAssistant,
        phone_number: str,
        pin: str,
        session_token: str,
        *,
        interval_seconds: int = 240,
    ) -> None:
        self._hass = hass
        self._phone = phone_number
        self._pin = pin
        self._token = session_token
        self._interval = max(120, interval_seconds)
        self._task: asyncio.Task[None] | None = None
        self.last_ok: bool = False

    def start(self) -> None:
        """Start background keep-alive loop if not already running."""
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

    async def _run(self) -> None:
        backoff = self._interval
        while True:
            try:
                client = TradeRepublicAPIClient(
                    self._phone, self._pin, session_token=self._token
                )
                try:
                    await client.connect()
                    self.last_ok = await client.verify_session()
                    backoff = self._interval
                finally:
                    await client.close()
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                self.last_ok = False
                _LOGGER.debug("WS keep-alive heartbeat failed: %s", err)
                backoff = min(backoff * 2, 1800)
            await asyncio.sleep(backoff + random.randint(5, 25))
