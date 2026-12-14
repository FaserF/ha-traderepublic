"""Runtime-guarded read-only LLM API for Trade Republic (HA 2026.10+)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.core import callback

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant

DATA_LLM_UNLOAD = f"{DOMAIN}_llm_unload"
DATA_LLM_REFS = f"{DOMAIN}_llm_refs"
DATA_LLM_LOCK = f"{DOMAIN}_llm_lock"


def _is_supported() -> bool:
    try:
        from homeassistant.helpers import llm
    except ImportError:
        return False
    return hasattr(llm, "ToolResult")


async def async_setup_llm_api(hass: HomeAssistant) -> CALLBACK_TYPE | None:
    """Register ref-counted read-only Trade Republic LLM API."""
    if not _is_supported():
        return None
    from homeassistant.helpers import llm

    class _GetPortfolioTool(llm.Tool):
        name = "traderepublic_get_portfolio"
        description = "Get Trade Republic portfolio value, invested capital, profit, and savings plans."
        parameters: Any = vol.Schema({})

        async def async_call(
            self,
            hass: HomeAssistant,
            tool_input: llm.ToolInput,
            llm_context: llm.LLMContext,
        ) -> Any:
            for item in hass.data.get(DOMAIN, {}).values():
                if hasattr(item, "data") and isinstance(item.data, dict):
                    d = item.data
                    return {
                        "portfolio_value": d.get("portfolio_value", 0),
                        "invested_capital": d.get("invested_capital", 0),
                        "total_profit": d.get("total_profit", 0),
                        "total_profit_percent": d.get("total_profit_percent", 0),
                        "savings_plans_count": d.get("savings_plans_count", 0),
                    }
            return {"error": "not_ready"}

    class _GetCashTool(llm.Tool):
        name = "traderepublic_get_cash"
        description = "Get Trade Republic available cash and tax exemption order usage."
        parameters: Any = vol.Schema({})

        async def async_call(
            self,
            hass: HomeAssistant,
            tool_input: llm.ToolInput,
            llm_context: llm.LLMContext,
        ) -> Any:
            for item in hass.data.get(DOMAIN, {}).values():
                if hasattr(item, "data") and isinstance(item.data, dict):
                    d = item.data
                    return {
                        "available_cash": d.get("available_cash", 0),
                        "exemption_total": d.get("exemption_total", 0),
                        "exemption_used": d.get("exemption_used", 0),
                    }
            return {"error": "not_ready"}

    class _TradeRepublicAPI(llm.API):
        async def async_get_api_instance(
            self, llm_context: llm.LLMContext
        ) -> llm.APIInstance:
            return llm.APIInstance(
                api=self,
                api_prompt="Read-only tools for Trade Republic portfolio and cash balances.",
                llm_context=llm_context,
                tools=[_GetPortfolioTool(), _GetCashTool()],
            )

    lock = hass.data.setdefault(DATA_LLM_LOCK, asyncio.Lock())
    async with lock:
        refs = hass.data.get(DATA_LLM_REFS, 0)
        if refs == 0:
            hass.data[DATA_LLM_UNLOAD] = llm.async_register_api(
                hass, _TradeRepublicAPI(hass=hass, id=DOMAIN, name="Trade Republic")
            )
        hass.data[DATA_LLM_REFS] = refs + 1

    @callback
    def _async_release() -> None:
        remaining = max(0, hass.data.get(DATA_LLM_REFS, 1) - 1)
        hass.data[DATA_LLM_REFS] = remaining
        if (
            remaining == 0
            and (unload := hass.data.pop(DATA_LLM_UNLOAD, None)) is not None
        ):
            unload()

    return _async_release
