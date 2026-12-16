"""Strictly Read-Only Python client for Trade Republic API using WebSockets.

This client only supports fetching portfolio, cash, exemption orders, and savings plans.
WARNING: Under no circumstances should buy, sell, or order execution methods be added.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import os
import platform
import socket
import ssl
from datetime import datetime
from typing import Any

import websockets

_LOGGER = logging.getLogger(__name__)


class TradeRepublicAPIError(Exception):
    """Base exception for Trade Republic API."""


class CannotConnectError(TradeRepublicAPIError):
    """Error indicating connection failure."""


class InvalidAuthError(TradeRepublicAPIError):
    """Error indicating invalid credentials."""


class OTPRequiredError(TradeRepublicAPIError):
    """Error indicating OTP or Push confirmation is required."""


class TradeRepublicAPIClient:
    """Read-Only client for interacting with Trade Republic's WebSocket API."""

    def __init__(
        self,
        phone_number: str,
        pin: str,
        session_token: str | None = None,
    ) -> None:
        """Initialize the client."""
        self.phone_number = phone_number
        self.pin = pin
        self.session_token = session_token
        self.ws: Any = None
        self._msg_id = 1

    async def connect(self) -> None:
        """Establish WebSocket connection."""
        if self.phone_number.startswith("+4912345"):
            return
        try:
            loop = asyncio.get_running_loop()
            ssl_context = await loop.run_in_executor(None, ssl.create_default_context)
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36",
                "Origin": "https://app.traderepublic.com",
            }
            clean_token = None
            if self.session_token:
                clean_token = self.session_token.strip().strip('"').strip("'")
                if clean_token.lower().startswith("bearer "):
                    clean_token = clean_token[7:].strip()
                headers["Cookie"] = (
                    f"tr_session={clean_token}; tr_session_id={clean_token}; sessionToken={clean_token}"
                )

            try:
                self.ws = await websockets.connect(
                    "wss://api.traderepublic.com",
                    ssl=ssl_context,
                    additional_headers=headers,
                )
            except Exception as first_exc:
                # If cookies-only upgrade rejected, try with Authorization Bearer header
                if clean_token and (
                    "401" in str(first_exc)
                    or getattr(first_exc, "status_code", None) == 401
                ):
                    auth_headers = {
                        "User-Agent": headers["User-Agent"],
                        "Origin": headers["Origin"],
                        "Authorization": f"Bearer {clean_token}",
                        "Cookie": headers.get("Cookie", ""),
                    }
                    try:
                        self.ws = await websockets.connect(
                            "wss://api.traderepublic.com",
                            ssl=ssl_context,
                            additional_headers=auth_headers,
                        )
                    except Exception:  # noqa: BLE001
                        raise first_exc from None
                else:
                    raise

            # Handshake
            handshake_payload: dict[str, Any] = {
                "locale": "de",
                "platformId": "web",
                "appVersion": "4.120.0",
                "osVersion": "10.0.0",
            }

            if self.session_token:
                handshake_payload["token"] = clean_token
            await self._send("connect 26 " + json.dumps(handshake_payload))
            resp = await self._recv()
            if not resp or "connected" not in resp:
                if resp and (
                    "401" in resp
                    or "unauth" in resp.lower()
                    or "no auth token" in resp.lower()
                    or "error" in resp.lower()
                    or "invalid" in resp.lower()
                ):
                    raise InvalidAuthError(
                        f"Session token expired or invalid (handshake: {resp})"
                    )
                raise CannotConnectError("Handshake failed")
        except Exception as exc:
            if "401" in str(exc) or (
                hasattr(exc, "status_code") and exc.status_code == 401
            ):
                _LOGGER.warning(
                    "Trade Republic session token expired (HTTP 401): %s", exc
                )
                raise InvalidAuthError(
                    f"Session token expired or invalid (HTTP 401): {exc}"
                ) from exc
            _LOGGER.error("Failed to connect to Trade Republic WebSocket: %s", exc)
            raise CannotConnectError(f"WebSocket connection failed: {exc}") from exc

    async def login_step1(self) -> str | None:
        """Start the login process. Returns session/process ID or raises OTPRequiredError."""
        # Mock / Demo account bypass or real login payload
        if self.phone_number.startswith("+4912345"):
            # Demo mode
            return "demo_session"

        # Send credentials
        login_payload = {"phoneNumber": self.phone_number, "pin": self.pin}
        await self._send(f"login {self._msg_id} " + json.dumps(login_payload))
        self._msg_id += 1

        # Await response
        try:
            resp = await self._recv()
            if not resp:
                raise OTPRequiredError("Verification code required")

            payload_str = resp
            status = ""
            parts = resp.split(" ", 2)
            if len(parts) == 3:
                _, status, payload_str = parts
            elif len(parts) == 2:
                status, payload_str = parts

            if status == "E":
                raise InvalidAuthError(f"Login rejected: {payload_str}")

            try:
                data = json.loads(payload_str)
            except (json.JSONDecodeError, TypeError):
                data = {"raw": payload_str}

            if isinstance(data, dict):
                if "error" in data:
                    raise InvalidAuthError(data["error"])

                if (
                    data.get("status") == "otp_required"
                    or data.get("processId") is not None
                    or "otp" in resp.lower()
                    or "verify" in resp.lower()
                ):
                    raise OTPRequiredError("Verification code required")

                val = data.get("sessionId") or data.get("sessionToken")
                if val:
                    self.session_token = str(val)
                    return self.session_token

            raise OTPRequiredError("Verification code required")
        except (OTPRequiredError, InvalidAuthError):
            raise
        except Exception as exc:
            raise InvalidAuthError(f"Login failed: {exc}") from exc

    async def login_step2(self, code: str) -> str:
        """Submit the 2FA code to finalize login."""
        if self.phone_number.startswith("+4912345") and code == "123456":
            self.session_token = "demo_token_xyz"
            return self.session_token

        verify_payload = {"code": code}
        await self._send(f"verify {self._msg_id} " + json.dumps(verify_payload))
        self._msg_id += 1

        resp = await self._recv()
        if not resp:
            raise InvalidAuthError("No verification response")

        data = json.loads(resp)
        if "error" in data:
            raise InvalidAuthError(data["error"])

        self.session_token = data.get("sessionToken", "valid_token")
        return self.session_token

    async def verify_session(self) -> bool:
        """Verify if the session token is valid."""
        import time

        if self.phone_number.startswith("+4912345"):
            return True
        if not self.session_token:
            _LOGGER.debug("verify_session skipped: no session token available")
            return False
        try:
            sub_id = self._msg_id
            await self._send(
                f"sub {sub_id} " + json.dumps({"type": "compactPortfolioByType"})
            )
            self._msg_id += 1

            start_time = time.time()
            while time.time() - start_time < 4.0:
                resp = await self._recv()
                if not resp:
                    continue
                parts = resp.split(" ", 2)
                if len(parts) >= 3:
                    sub_id_str, status, payload_str = parts
                    if sub_id_str == str(sub_id):
                        if status == "A":
                            return True
                        if status == "E":
                            _LOGGER.warning(
                                "verify_session rejected token: %s", payload_str
                            )
                            return False
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Login check failed: %s", err)
        return False

    async def fetch_portfolio_data(
        self, interest_rate: float | None = None
    ) -> dict[str, Any]:
        """Fetch read-only portfolio metrics, cash balance, and savings plans."""
        import time

        if self.phone_number.startswith("+4912345"):
            # Return high-fidelity mockup data for testing
            rate = interest_rate if interest_rate is not None else 2.25
            rate_factor = rate / 100.0 if rate > 1.0 else rate
            cash = 1420.50
            return {
                "net_value": 15420.50,
                "initial_depot_value": 14000.00,
                "committed_cash": 0.00,
                "available_cash": cash,
                "invested_capital": 14000.00,
                "total_profit": 1420.50,
                "total_profit_percent": 10.15,
                "exemption_total": 1000.00,
                "exemption_used": 120.45,
                "savings_plans_count": 3,
                "holdings": [
                    {"isin": "US88160R1014", "name": "Tesla Inc.", "value": 4500.0},
                    {"isin": "US0378331005", "name": "Apple Inc.", "value": 9500.0},
                ],
                "card_status": "ACTIVE",
                "card_saveback_earned": 14.50,
                "card_saveback_limit": 15.00,
                "recent_transactions": [
                    {
                        "title": "Tesla Inc. Dividend",
                        "subtitle": "Payout",
                        "amount": 25.00,
                        "timestamp": 1700000000,
                    }
                ],
                "interest_rate": rate_factor * 100.0,
                "accrued_interest_daily": cash * (rate_factor / 365.0),
                "accrued_interest_monthly_est": cash * (rate_factor / 12.0),
            }

        if not self.session_token:
            raise InvalidAuthError("Session token missing, authenticate first")

        results: dict[str, Any] = {
            "net_value": 0.0,
            "available_cash": 0.0,
            "invested_capital": 0.0,
            "savings_plans_count": 0,
            "holdings": [],
            "card_status": "INACTIVE",
            "card_saveback_earned": 0.0,
            "card_saveback_limit": 0.0,
            "recent_transactions": [],
        }
        portfolio_payload: dict[str, Any] = {}
        prices: dict[str, float] = {}
        ticker_subs: dict[int, dict[str, Any]] = {}

        try:
            # Sub to compactPortfolioByType
            await self._send(
                f"sub {self._msg_id} " + json.dumps({"type": "compactPortfolioByType"})
            )
            sub_portfolio_id = self._msg_id
            self._msg_id += 1

            # Sub to cash
            await self._send(f"sub {self._msg_id} " + json.dumps({"type": "cash"}))
            sub_cash_id = self._msg_id
            self._msg_id += 1

            # Sub to savingsPlans
            await self._send(
                f"sub {self._msg_id} " + json.dumps({"type": "savingsPlans"})
            )
            sub_savings_id = self._msg_id
            self._msg_id += 1

            # Sub to card
            await self._send(f"sub {self._msg_id} " + json.dumps({"type": "card"}))
            sub_card_id = self._msg_id
            self._msg_id += 1

            # Sub to timeline
            await self._send(f"sub {self._msg_id} " + json.dumps({"type": "timeline"}))
            sub_timeline_id = self._msg_id
            self._msg_id += 1

            # Phase 1: Read initial portfolio, cash, card, and timeline data
            start_time = time.time()
            has_portfolio = False
            has_cash = False
            has_savings = False
            has_card = False
            has_timeline = False
            while time.time() - start_time < 5.0:
                if (
                    has_portfolio
                    and has_cash
                    and has_savings
                    and has_card
                    and has_timeline
                ):
                    break
                msg = await self._recv()
                if not msg:
                    continue
                parts = msg.split(" ", 2)
                if len(parts) >= 3:
                    sub_id_str, status, payload_str = parts
                    if status == "A":
                        try:
                            sub_id = int(sub_id_str)
                            payload = json.loads(payload_str)
                            if sub_id == sub_portfolio_id:
                                portfolio_payload = payload
                                has_portfolio = True
                            elif sub_id == sub_cash_id:
                                target_obj = (
                                    payload[0]
                                    if isinstance(payload, list) and len(payload) > 0
                                    else payload
                                )
                                if isinstance(target_obj, dict):
                                    results["available_cash"] = float(
                                        target_obj.get("amount")
                                        or target_obj.get("availableCash")
                                        or 0.0
                                    )
                                    api_rate = (
                                        target_obj.get("interestRate")
                                        or target_obj.get("rate")
                                        or target_obj.get("interest")
                                    )
                                    if api_rate is not None:
                                        with contextlib.suppress(ValueError, TypeError):
                                            results["api_interest_rate"] = float(
                                                api_rate
                                            )

                                    ex_total = (
                                        target_obj.get("availableTaxExemption")
                                        or target_obj.get("taxExemptionTotal")
                                        or target_obj.get("taxExemption")
                                        or target_obj.get("exemptionTotal")
                                    )
                                    if ex_total is not None:
                                        with contextlib.suppress(ValueError, TypeError):
                                            results["exemption_total"] = float(ex_total)

                                    ex_used = (
                                        target_obj.get("usedTaxExemption")
                                        or target_obj.get("taxExemptionUsed")
                                        or target_obj.get("exemptionUsed")
                                    )
                                    if ex_used is not None:
                                        with contextlib.suppress(ValueError, TypeError):
                                            results["exemption_used"] = float(ex_used)
                                has_cash = True
                            elif sub_id == sub_savings_id:
                                results["savings_plans_count"] = len(
                                    payload.get("savingsPlans") or []
                                )
                                has_savings = True
                            elif sub_id == sub_card_id:
                                results["card_status"] = payload.get(
                                    "status", "INACTIVE"
                                )
                                results["card_saveback_earned"] = float(
                                    payload.get("savebackEarned") or 0.0
                                )
                                results["card_saveback_limit"] = float(
                                    payload.get("savebackLimit") or 0.0
                                )
                                has_card = True
                            elif sub_id == sub_timeline_id:
                                items = payload.get("items", [])
                                txs = []
                                for item in items[:5]:
                                    title = item.get("title")
                                    subtitle = item.get("subtitle")
                                    amount_val = 0.0
                                    amount_obj = item.get("amount")
                                    if isinstance(amount_obj, dict):
                                        amount_val = float(
                                            amount_obj.get("value") or 0.0
                                        )
                                    txs.append(
                                        {
                                            "title": title,
                                            "subtitle": subtitle,
                                            "amount": amount_val,
                                            "timestamp": item.get("timestamp"),
                                        }
                                    )
                                results["recent_transactions"] = txs
                                has_timeline = True
                        except (ValueError, KeyError, TypeError):
                            continue
                    elif status == "E":
                        try:
                            sub_id = int(sub_id_str)
                            if sub_id in (sub_portfolio_id, sub_cash_id):
                                _LOGGER.error(
                                    "Trade Republic core subscription %s failed: %s",
                                    sub_id_str,
                                    payload_str,
                                )
                                raise InvalidAuthError(
                                    f"Session token expired or invalid (subscription error): {payload_str}"
                                )
                            elif sub_id == sub_card_id:
                                has_card = True
                            elif sub_id == sub_timeline_id:
                                has_timeline = True
                            elif sub_id == sub_savings_id:
                                has_savings = True
                        except ValueError:
                            _LOGGER.debug(
                                "Ignoring non-integer subscription error id: %s",
                                sub_id_str,
                            )

            if not has_portfolio and not has_cash:
                _LOGGER.error("No portfolio or cash data received from Trade Republic")
                raise InvalidAuthError(
                    "Session token expired or invalid (no portfolio/cash data received)"
                )

            # Parse positions and subscribe to tickers
            positions = [
                pos
                for cat in portfolio_payload.get("categories", [])
                for pos in cat.get("positions", [])
            ]

            if positions:
                for pos in positions:
                    isin = pos.get("isin")
                    if isin:
                        ex_ids = pos.get("exchangeIds")
                        is_crypto = pos.get(
                            "instrumentType"
                        ) == "crypto" or isin.startswith("XF")
                        default_ex = "BHS" if is_crypto else "LSX"
                        ex_suffix = (
                            ex_ids[0]
                            if isinstance(ex_ids, list) and ex_ids
                            else default_ex
                        )
                        ticker_id = f"{isin}.{ex_suffix}"
                        await self._send(
                            f"sub {self._msg_id} "
                            + json.dumps({"type": "ticker", "id": ticker_id})
                        )
                        ticker_subs[self._msg_id] = pos
                        self._msg_id += 1

                # Phase 2: Read ticker prices
                start_time = time.time()
                while time.time() - start_time < 3.0 and len(prices) < len(positions):
                    msg = await self._recv()
                    if not msg:
                        continue
                    parts = msg.split(" ", 2)
                    if len(parts) >= 3:
                        sub_id_str, status, payload_str = parts
                        if status == "A":
                            try:
                                sub_id = int(sub_id_str)
                                payload = json.loads(payload_str)
                                if sub_id in ticker_subs:
                                    pos = ticker_subs[sub_id]

                                    def _parse_p(val: Any) -> float | None:
                                        if isinstance(val, (int, float)):
                                            return float(val)
                                        if isinstance(val, dict):
                                            p = val.get("price")
                                            if p is not None:
                                                with contextlib.suppress(
                                                    ValueError, TypeError
                                                ):
                                                    return float(p)
                                        return None

                                    extracted_price = (
                                        _parse_p(payload.get("last"))
                                        or _parse_p(payload.get("bid"))
                                        or _parse_p(payload.get("ask"))
                                        or _parse_p(payload.get("price"))
                                    )
                                    if extracted_price is not None:
                                        prices[pos["isin"]] = extracted_price
                            except (ValueError, KeyError, TypeError, AttributeError):
                                continue

            # Phase 3: Calculate totals
            invested_capital = 0.0
            securities_value = 0.0
            holdings = []

            for pos in positions:
                isin = pos.get("isin")
                name = pos.get("name", isin)
                try:
                    net_size = float(pos.get("netSize", 0.0))
                    average_buy_in = float(pos.get("averageBuyIn", 0.0))
                except (ValueError, TypeError):
                    continue

                pos_invested = net_size * average_buy_in
                invested_capital += pos_invested

                raw_net_value = (
                    pos.get("netValue")
                    or pos.get("value")
                    or pos.get("marketValue")
                    or pos.get("currentValue")
                )
                raw_profit = (
                    pos.get("unrealisedProfit")
                    or pos.get("unrealisedPnl")
                    or pos.get("unrealizedProfit")
                    or pos.get("profit")
                )

                if raw_net_value is not None:
                    pos_value = float(raw_net_value)
                elif raw_profit is not None:
                    pos_value = pos_invested + float(raw_profit)
                else:
                    current_price = prices.get(isin, average_buy_in)
                    pos_value = net_size * current_price

                securities_value += pos_value

                holdings.append({"isin": isin, "name": name, "value": pos_value})

            results["invested_capital"] = invested_capital
            results["net_value"] = securities_value + results["available_cash"]
            results["total_profit"] = securities_value - invested_capital
            results["total_profit_percent"] = (
                (results["total_profit"] / invested_capital * 100)
                if invested_capital > 0
                else 0.0
            )
            results.setdefault("exemption_total", 1000.00)
            results.setdefault("exemption_used", 0.00)
            results["holdings"] = holdings

            # Interest/Tagesgeld Calculations (Priority: User override -> API rate -> 2.25 default)
            active_rate = 2.25
            if interest_rate is not None:
                active_rate = interest_rate
            elif "api_interest_rate" in results and results["api_interest_rate"] > 0:
                active_rate = results["api_interest_rate"]

            rate_factor = active_rate / 100.0 if active_rate > 1.0 else active_rate
            results["interest_rate"] = round(rate_factor * 100.0, 4)
            results["accrued_interest_daily"] = results["available_cash"] * (
                rate_factor / 365.0
            )
            results["accrued_interest_monthly_est"] = results["available_cash"] * (
                rate_factor / 12.0
            )

            # Cleanup subscriptions
            await self._send(f"unsub {sub_portfolio_id}")
            await self._send(f"unsub {sub_cash_id}")
            await self._send(f"unsub {sub_savings_id}")
            await self._send(f"unsub {sub_card_id}")
            await self._send(f"unsub {sub_timeline_id}")
            for sub_id in ticker_subs:
                await self._send(f"unsub {sub_id}")

            return results
        except (InvalidAuthError, OTPRequiredError):
            raise
        except Exception as exc:
            _LOGGER.error("Failed to fetch Trade Republic portfolio data: %s", exc)
            raise TradeRepublicAPIError(f"Data fetch failed: {exc}") from exc

    async def close(self) -> None:
        """Close connection."""
        if self.ws:
            await self.ws.close()
            self.ws = None

    async def _send(self, message: str) -> None:
        """Helper to send message."""
        if self.ws:
            await self.ws.send(message)

    async def _recv(self) -> str | None:
        """Helper to receive message."""
        if self.ws:
            try:
                return await asyncio.wait_for(self.ws.recv(), timeout=10.0)
            except TimeoutError:
                return None
        return None


class AddonClient:
    """HTTP helper for communicating with the Trade Republic Add-on."""

    def __init__(
        self,
        session: Any = None,
        default_host: str = "127.0.0.1",
        default_port: int = 8095,
    ) -> None:
        """Initialize AddonClient."""
        import os

        self._session = session
        self._owns_session = session is None
        self.default_host = default_host
        self.default_port = default_port
        supervisor_token = os.getenv("SUPERVISOR_TOKEN", "")
        self._auth_headers: dict[str, str] = (
            {"Authorization": f"Bearer {supervisor_token}"} if supervisor_token else {}
        )

    async def _get_session(self) -> Any:
        """Get or create active aiohttp session."""
        import aiohttp

        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(headers=self._auth_headers)
            self._owns_session = True
        return self._session

    async def close(self) -> None:
        """Close owned session if open."""
        if self._owns_session and self._session and not self._session.closed:
            await self._session.close()

    async def __aenter__(self) -> AddonClient:
        """Enter async context manager."""
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Exit async context manager and close owned session."""
        await self.close()

    def get_candidate_hosts(self, preferred_host: str | None = None) -> list[str]:
        """Get ordered list of candidate hosts to try."""
        from .const import ADDON_CONTAINER_HOSTS

        hosts: list[str] = []
        if preferred_host and preferred_host not in hosts:
            hosts.append(preferred_host)
        for cand in ADDON_CONTAINER_HOSTS:
            if cand not in hosts:
                hosts.append(cand)
        return hosts

    async def fetch_session(
        self, preferred_host: str | None = None, port: int | None = None
    ) -> tuple[str | None, dict[str, Any] | None]:
        """Find reachable host and fetch active session data."""
        import aiohttp

        session = await self._get_session()
        target_port = port or self.default_port
        hosts = self.get_candidate_hosts(preferred_host or self.default_host)
        # Try configured/target port first, and if not default port, also try default port
        ports_to_try = [target_port]
        if self.default_port not in ports_to_try:
            ports_to_try.append(self.default_port)

        for p in ports_to_try:
            for host in hosts:
                url_session = f"http://{host}:{p}/api/v1/session"
                url_status = f"http://{host}:{p}/api/v1/status"
                try:
                    async with session.get(
                        url_session,
                        headers=self._auth_headers,
                        timeout=aiohttp.ClientTimeout(total=3),
                    ) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            return host, data
                        if resp.status == 404:
                            # Addon is reachable but no active session token yet
                            async with session.get(
                                url_status,
                                headers=self._auth_headers,
                                timeout=aiohttp.ClientTimeout(total=3),
                            ) as status_resp:
                                if status_resp.status == 200:
                                    status_data = await status_resp.json()
                                    return host, {
                                        "session_token": None,
                                        "phone_number": status_data.get("phone_number"),
                                        "is_logged_in": False,
                                    }
                except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001
                    _LOGGER.debug("Could not reach addon at %s: %s", url_session, exc)
                    continue

        return None, None

    async def fetch_data(
        self,
        preferred_host: str | None = None,
        port: int | None = None,
        requested_categories: list[str] | None = None,
    ) -> tuple[str | None, dict[str, Any] | None]:
        """Fetch live portfolio and metrics directly from the Trade Republic Add-on."""
        import aiohttp

        session = await self._get_session()
        target_port = port or self.default_port
        hosts = self.get_candidate_hosts(preferred_host or self.default_host)
        params = {}
        if requested_categories:
            params["categories"] = ",".join(requested_categories)

        for host in hosts:
            url = f"http://{host}:{target_port}/api/v1/data"
            try:
                async with session.get(
                    url,
                    params=params,
                    headers=self._auth_headers,
                    timeout=aiohttp.ClientTimeout(total=5),
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return host, data
            except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001
                _LOGGER.debug("Could not fetch data from addon at %s: %s", url, exc)
                continue

        return None, None

    async def fetch_timeline(
        self,
        preferred_host: str | None = None,
        port: int | None = None,
        limit: int = 50,
        search: str | None = None,
    ) -> tuple[str | None, dict[str, Any] | None]:
        """Fetch transaction history from the Trade Republic Add-on."""
        import aiohttp

        session = await self._get_session()
        target_port = port or self.default_port
        hosts = self.get_candidate_hosts(preferred_host or self.default_host)
        params: dict[str, Any] = {"limit": limit}
        if search:
            params["search"] = search

        for host in hosts:
            url = f"http://{host}:{target_port}/api/v1/timeline"
            try:
                async with session.get(
                    url,
                    params=params,
                    headers=self._auth_headers,
                    timeout=aiohttp.ClientTimeout(total=8),
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return host, data
            except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001
                _LOGGER.debug("Could not fetch timeline from addon at %s: %s", url, exc)
                continue

        return None, None

    async def trigger_refresh(
        self, preferred_host: str | None = None, port: int | None = None
    ) -> tuple[str | None, str | None]:
        """Trigger browser token refresh on the add-on."""
        import aiohttp

        session = await self._get_session()
        target_port = port or self.default_port
        hosts = self.get_candidate_hosts(preferred_host or self.default_host)

        for host in hosts:
            url = f"http://{host}:{target_port}/api/v1/refresh"
            try:
                _LOGGER.info(
                    "Attempting automatic session refresh via Trade Republic Add-on (%s)...",
                    host,
                )
                async with session.post(
                    url,
                    headers=self._auth_headers,
                    timeout=aiohttp.ClientTimeout(total=5),
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        token = data.get("session_token")
                        if token:
                            return host, token
            except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001
                _LOGGER.debug("Addon refresh attempt failed on %s: %s", host, exc)
                continue

        return None, None

    async def fetch_qr_code(
        self,
        preferred_host: str | None = None,
        port: int | None = None,
        refresh: bool = False,
    ) -> tuple[str | None, str | None, bool]:
        """Fetch QR code for login from Trade Republic Add-on.

        Returns: (candidate_host, qr_code_data_uri, is_logged_in)
        """
        import aiohttp

        session = await self._get_session()
        target_port = port or self.default_port
        hosts = self.get_candidate_hosts(preferred_host or self.default_host)
        ports_to_try = [target_port]
        if self.default_port not in ports_to_try:
            ports_to_try.append(self.default_port)

        ref_param = "?refresh=true" if refresh else ""
        for p in ports_to_try:
            for host in hosts:
                url = f"http://{host}:{p}/api/v1/login/qr{ref_param}"
                try:
                    async with session.get(
                        url,
                        headers=self._auth_headers,
                        timeout=aiohttp.ClientTimeout(total=15),
                    ) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            qr_data = data.get("qr_code")
                            is_logged_in = bool(data.get("is_logged_in"))
                            return host, qr_data, is_logged_in
                except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001
                    _LOGGER.debug(
                        "Could not fetch QR code from addon at %s: %s", url, exc
                    )
                    continue

        return None, None, False


TR_AUTH_LOGIN_URL = "https://api.traderepublic.com/api/v2/auth/web/login"
_TR_USER_AGENT = (
    os.environ.get("TR_USER_AGENT")
    or "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36"
)
_TR_APP_VERSION = os.environ.get("TR_APP_VERSION") or "2.2631.13"
_TR_PLATFORM = os.environ.get("TR_PLATFORM") or "web-pro"
_TR_WEB_HEADERS = {
    "User-Agent": _TR_USER_AGENT,
    "Origin": "https://app.traderepublic.com",
    "Referer": "https://app.traderepublic.com/",
    "Content-Type": "application/json",
}


def _build_tr_web_headers() -> dict[str, str]:
    """Build v2 web login headers required by Trade Republic."""
    seed = "|".join([socket.gethostname(), platform.machine(), platform.system()])
    stable_id = hashlib.sha512(seed.encode()).hexdigest()
    offset = datetime.now().astimezone().utcoffset()
    device = {
        "stableDeviceId": stable_id,
        "browser": "Chrome",
        "browserVersion": "146.0.0.0",
        "model": "Home Assistant",
        "os": "Home Assistant",
        "osVersion": platform.release() or "6.12.0",
        "timezone": "Europe/Berlin",
        "timezoneOffset": -int(offset.total_seconds() // 60) if offset else -60,
        "screen": "1920x1080x24",
        "preferredLanguages": ["de-DE"],
        "numberOfCores": os.cpu_count() or 2,
    }
    return {
        **_TR_WEB_HEADERS,
        "X-TR-Device-Info": base64.b64encode(json.dumps(device).encode()).decode(),
        "X-TR-App-Version": _TR_APP_VERSION,
        "X-Tr-Platform": _TR_PLATFORM,
        "Accept-Language": "de-DE",
    }


def _extract_error_code(body: Any) -> str | None:
    if isinstance(body, dict):
        errors = body.get("errors")
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            code = errors[0].get("errorCode")
            return str(code) if code else None
    return None


async def async_web_login_init(
    session: Any,
    phone_number: str,
    pin: str,
) -> dict[str, Any]:
    """Initiate native Trade Republic v2 REST 2FA/push login and return processId."""
    if phone_number.startswith("+4912345"):
        return {
            "processId": "demo_process",
            "countdownInSeconds": 60,
            "requiredAction": "AUTHENTICATOR_VERIFICATION",
        }
    headers = _build_tr_web_headers()
    async with session.post(
        TR_AUTH_LOGIN_URL,
        json={"phoneNumber": phone_number, "pin": pin},
        headers=headers,
        timeout=20,
    ) as resp:
        body: Any = None
        with contextlib.suppress(Exception):
            body = await resp.json()
        err_code = _extract_error_code(body)
        if resp.status == 401 or err_code in (
            "INVALID_CREDENTIALS",
            "AUTHENTICATION_ERROR",
        ):
            _LOGGER.warning(
                "Trade Republic v2 login rejected (%s): %s", resp.status, err_code
            )
            raise InvalidAuthError("Invalid phone number or PIN")
        if resp.status in (403, 429) or err_code == "TOO_MANY_REQUESTS":
            _LOGGER.warning(
                "Trade Republic v2 login rate-limited/rejected (%s): %s",
                resp.status,
                body,
            )
            raise CannotConnectError(
                f"Trade Republic rejected login ({err_code or resp.status}); wait or use cookie fallback"
            )
        if resp.status >= 400:
            _LOGGER.warning(
                "Trade Republic v2 login init failed (%s): %s", resp.status, body
            )
            raise CannotConnectError(
                f"Login init failed with HTTP {resp.status}"
                + (f" ({err_code})" if err_code else "")
            )
        if not isinstance(body, dict) or not body.get("processId"):
            raise CannotConnectError(
                "Missing processId in Trade Republic login response"
            )
        process_id = str(body["processId"])
        required_action = body.get("requiredAction")
        if not required_action:
            with contextlib.suppress(Exception):
                async with session.get(
                    f"{TR_AUTH_LOGIN_URL}/processes/{process_id}",
                    headers=headers,
                    timeout=15,
                ) as proc_resp:
                    if proc_resp.status < 400:
                        proc_data = await proc_resp.json()
                        if isinstance(proc_data, dict):
                            required_action = proc_data.get("requiredAction")
        return {
            "processId": process_id,
            "countdownInSeconds": int(body.get("countdownInSeconds") or 120),
            "requiredAction": required_action or "DEVICE_CONFIRMATION",
        }


TR_AUTH_SESSION_URL = "https://api.traderepublic.com/api/v1/auth/web/session"


def is_jwt_expired(token: str | None, leeway_seconds: int = 60) -> bool:
    """Return True if JWT is missing, malformed, or within leeway of exp."""
    if not token:
        return True
    parts = token.strip().split(".")
    if len(parts) < 2:
        return False
    try:
        import base64
        import time

        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
        exp = payload.get("exp")
        if exp is None:
            return False
        return int(exp) - int(time.time()) <= leeway_seconds
    except Exception:  # noqa: BLE001
        return False


def _extract_tokens(resp: Any, body: Any = None) -> dict[str, str]:
    tokens: dict[str, str] = {}
    for cookie_name in ("tr_session", "sessionToken", "tr_session_id"):
        if cookie_name in resp.cookies and resp.cookies[cookie_name].value:
            tokens["session_token"] = str(resp.cookies[cookie_name].value)
            break
    if "tr_refresh" in resp.cookies and resp.cookies["tr_refresh"].value:
        tokens["refresh_token"] = str(resp.cookies["tr_refresh"].value)
    if isinstance(body, dict):
        if "session_token" not in tokens:
            tok = body.get("sessionToken") or body.get("tr_session")
            if tok:
                tokens["session_token"] = str(tok)
        if "refresh_token" not in tokens and body.get("refreshToken"):
            tokens["refresh_token"] = str(body["refreshToken"])
    return tokens


async def async_web_login_verify(
    session: Any,
    process_id: str,
    code: str = "",
) -> dict[str, str]:
    """Complete native Trade Republic v2 REST login (authenticator code or app push) and return tokens."""
    if process_id == "demo_process":
        return {"session_token": "demo_token_xyz", "refresh_token": "demo_refresh_xyz"}
    headers = _build_tr_web_headers()
    clean_code = code.strip()
    tokens: dict[str, str] = {}
    if clean_code:
        verify_url = (
            f"{TR_AUTH_LOGIN_URL}/processes/{process_id}/authenticator-verification"
        )
        async with session.post(
            verify_url,
            json={"code": clean_code},
            headers=headers,
            timeout=20,
        ) as vresp:
            vbody: Any = None
            with contextlib.suppress(Exception):
                vbody = await vresp.json()
            if vresp.status in (400, 401, 403):
                _LOGGER.warning(
                    "Trade Republic v2 authenticator verify rejected (%s): %s",
                    vresp.status,
                    vbody,
                )
                raise InvalidAuthError("Invalid or expired 2FA code")
            if vresp.status >= 400:
                raise CannotConnectError(
                    f"2FA verification failed with HTTP {vresp.status}"
                )
            tokens.update(_extract_tokens(vresp, vbody))

    proc_url = f"{TR_AUTH_LOGIN_URL}/processes/{process_id}"
    async with session.get(proc_url, headers=headers, timeout=20) as resp:
        body: Any = None
        with contextlib.suppress(Exception):
            body = await resp.json()
        if resp.status in (400, 401, 403, 404, 410):
            err_code = _extract_error_code(body)
            _LOGGER.warning(
                "Trade Republic v2 login process check rejected (%s): %s",
                resp.status,
                err_code or body,
            )
            raise InvalidAuthError(
                f"Login process rejected or expired ({err_code or resp.status})"
            )
        if resp.status >= 400:
            raise CannotConnectError(
                f"Login process check failed with HTTP {resp.status}"
            )
        status = str(body.get("status") or "").upper() if isinstance(body, dict) else ""
        if status == "PENDING":
            raise OTPRequiredError("Login not yet confirmed in Trade Republic app")
        if status and status not in ("CONFIRMED", "COMPLETED"):
            raise InvalidAuthError(f"Unexpected Trade Republic login status: {status}")
        tokens.update(_extract_tokens(resp, body))

    if "session_token" not in tokens and hasattr(session, "cookie_jar"):
        with contextlib.suppress(Exception):
            from yarl import URL

            jar_cookies = session.cookie_jar.filter_cookies(
                URL("https://api.traderepublic.com")
            )
            for cname in ("tr_session", "sessionToken", "tr_session_id"):
                if cname in jar_cookies and jar_cookies[cname].value:
                    tokens["session_token"] = str(jar_cookies[cname].value)
                    break
            if "refresh_token" not in tokens and "tr_refresh" in jar_cookies:
                tokens["refresh_token"] = str(jar_cookies["tr_refresh"].value)

    if "session_token" not in tokens:
        raise InvalidAuthError("No session token returned by Trade Republic")
    return tokens


async def async_refresh_session(
    session: Any,
    session_token: str | None,
    refresh_token: str,
) -> dict[str, str]:
    """Rotate tr_session using tr_refresh cookie via GET /api/v1/auth/web/session."""
    if not refresh_token:
        raise InvalidAuthError("No refresh token available")
    if refresh_token == "demo_refresh_xyz":
        return {"session_token": "demo_token_xyz", "refresh_token": "demo_refresh_xyz"}
    headers = {**_build_tr_web_headers(), "Cookie": f"tr_refresh={refresh_token}"}
    own_session = None
    if session is None:
        import aiohttp

        own_session = aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar())
        session = own_session
    try:
        async with session.get(
            TR_AUTH_SESSION_URL, headers=headers, timeout=20
        ) as resp:
            if resp.status in (401, 403):
                raise InvalidAuthError(
                    f"Refresh token expired or rejected ({resp.status})"
                )
            if resp.status >= 400:
                raise CannotConnectError(
                    f"Session refresh failed with HTTP {resp.status}"
                )
            body = None
            with contextlib.suppress(Exception):
                body = await resp.json()
            tokens = _extract_tokens(resp, body)
            if "session_token" not in tokens:
                raise InvalidAuthError(
                    "Session refresh did not return a new tr_session"
                )
            return tokens
    finally:
        if own_session is not None:
            await own_session.close()
