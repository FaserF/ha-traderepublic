"""Serve built Trade Republic frontend assets."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Final

from ..const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

STATIC_PATH: Final = Path(__file__).resolve().parent.parent / "static"
STATIC_URL: Final = f"/api/{DOMAIN}/static"
DATA_STATIC_SERVED: Final = f"{DOMAIN}_static_files_served"


async def async_setup_static_files(hass: HomeAssistant) -> None:
    """Register static path once per HA process if built assets exist."""
    if hass.http is None or DATA_STATIC_SERVED in hass.data:
        return
    if not await hass.async_add_executor_job(STATIC_PATH.is_dir):
        return
    from homeassistant.components.http import StaticPathConfig

    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(STATIC_PATH), cache_headers=True)]
    )
    hass.data[DATA_STATIC_SERVED] = True
