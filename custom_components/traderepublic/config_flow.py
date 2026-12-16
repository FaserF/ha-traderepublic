"""Config flow for Trade Republic integration."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.hassio import HassioServiceInfo

from .api import (
    AddonClient,
    CannotConnectError,
    InvalidAuthError,
    OTPRequiredError,
    TradeRepublicAPIClient,
    async_web_login_init,
    async_web_login_verify,
)
from .config_flow_base import BaseConfigFlow, BaseOptionsFlow
from .const import (
    AUTH_MODE_ADDON,
    AUTH_MODE_MANUAL,
    AUTH_MODE_NATIVE,
    CONF_ADDON_HOST,
    CONF_ADDON_PORT,
    CONF_AUTH_MODE,
    CONF_INTEREST_RATE,
    CONF_PHONE_NUMBER,
    CONF_PIN,
    CONF_REFRESH_TOKEN,
    CONF_SCAN_INTERVAL,
    CONF_SESSION_TOKEN,
    DEFAULT_ADDON_HOST,
    DEFAULT_ADDON_PORT,
    DEFAULT_INTEREST_RATE,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


class TradeRepublicConfigFlow(BaseConfigFlow, domain=DOMAIN):  # type: ignore[call-arg]
    """Handle a config flow for Trade Republic."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> TradeRepublicOptionsFlow:
        """Return the options flow handler."""
        return TradeRepublicOptionsFlow()

    def __init__(self) -> None:
        """Initialize the flow."""
        self._phone_number: str | None = None
        self._pin: str | None = None
        self._client: TradeRepublicAPIClient | None = None
        self._auth_mode: str = AUTH_MODE_MANUAL
        self._addon_host: str = DEFAULT_ADDON_HOST
        self._addon_port: int = DEFAULT_ADDON_PORT
        self._addon_2fa_timed_out: bool = False
        self._rest_process_id: str | None = None
        self._rest_required_action: str = "DEVICE_CONFIRMATION"

    async def _async_finish_addon_auth(
        self, token: str, phone: str, host: str, port: int
    ) -> ConfigFlowResult:
        """Persist add-on session token for either reauth or initial setup."""
        clean_tok = token.strip().strip('"').strip("'")
        entry = self.hass.config_entries.async_get_entry(
            self.context.get("entry_id", "")
        )
        if entry:
            try:
                from homeassistant.helpers import issue_registry as ir

                ir.async_delete_issue(
                    self.hass,
                    DOMAIN,
                    f"reauth_required_{entry.entry_id}",
                )
            except Exception as exc:  # noqa: BLE001
                _LOGGER.debug("Failed to delete reauth repair issue: %s", exc)

            self.hass.config_entries.async_update_entry(
                entry,
                data={
                    **entry.data,
                    CONF_PHONE_NUMBER: phone or entry.data.get(CONF_PHONE_NUMBER, ""),
                    CONF_SESSION_TOKEN: clean_tok,
                    CONF_AUTH_MODE: AUTH_MODE_ADDON,
                    CONF_ADDON_HOST: host,
                    CONF_ADDON_PORT: port,
                },
            )
            await self.hass.config_entries.async_reload(entry.entry_id)
            return self.async_abort(reason="reauth_successful")

        await self.async_set_unique_id(phone.lower() if phone else "traderepublic")
        self._abort_if_unique_id_configured()
        return await self.async_finish_with_privacy(
            title=f"Trade Republic ({phone})" if phone else "Trade Republic",
            data={
                CONF_PHONE_NUMBER: phone,
                CONF_PIN: "",
                CONF_SESSION_TOKEN: clean_tok,
                CONF_AUTH_MODE: AUTH_MODE_ADDON,
                CONF_ADDON_HOST: host,
                CONF_ADDON_PORT: port,
            },
        )

    async def async_step_hassio(  # type: ignore[override]
        self, discovery_info: HassioServiceInfo
    ) -> ConfigFlowResult:
        """Handle Home Assistant Supervisor auto-discovery."""
        _LOGGER.info(
            "Supervisor auto-discovered Trade Republic Addon: %s", discovery_info
        )
        if self._async_current_entries():
            return self.async_abort(reason="already_configured")
        await self.async_set_unique_id("traderepublic_addon")
        self._abort_if_unique_id_configured()
        self._auth_mode = AUTH_MODE_ADDON
        self._addon_host = discovery_info.config.get("host", DEFAULT_ADDON_HOST)
        self._addon_port = int(discovery_info.config.get("port", DEFAULT_ADDON_PORT))
        return await self._async_connect_addon(self._addon_host, self._addon_port)

    async def async_step_discovery(
        self, discovery_info: dict[str, Any]
    ) -> ConfigFlowResult:
        """Handle generic discovery of Trade Republic addon."""
        _LOGGER.info("Discovered Trade Republic Addon: %s", discovery_info)
        if self._async_current_entries():
            return self.async_abort(reason="already_configured")
        await self.async_set_unique_id("traderepublic_addon")
        self._abort_if_unique_id_configured()
        self._auth_mode = AUTH_MODE_ADDON
        self._addon_host = discovery_info.get("host", DEFAULT_ADDON_HOST)
        self._addon_port = int(discovery_info.get("port", DEFAULT_ADDON_PORT))
        return await self._async_connect_addon(self._addon_host, self._addon_port)

    async def async_step_addon_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm setup via discovered Trade Republic Add-on."""
        errors: dict[str, str] = {}
        if user_input is not None:
            return await self._async_connect_addon(self._addon_host, self._addon_port)

        return self.async_show_form(
            step_id="addon_confirm",
            description_placeholders={"host": self._addon_host},
            errors=errors,
        )

    async def async_step_addon(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure via Trade Republic Add-on manually."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._addon_host = user_input.get(CONF_ADDON_HOST, DEFAULT_ADDON_HOST)
            self._addon_port = int(user_input.get(CONF_ADDON_PORT, DEFAULT_ADDON_PORT))
            return await self._async_connect_addon(self._addon_host, self._addon_port)

        return self.async_show_form(
            step_id="addon",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDON_HOST, default=DEFAULT_ADDON_HOST): str,
                    vol.Required(CONF_ADDON_PORT, default=DEFAULT_ADDON_PORT): int,
                }
            ),
            errors=errors,
        )

    async def _async_connect_addon(self, host: str, port: int) -> ConfigFlowResult:
        """Connect to the Trade Republic Addon and fetch session token."""
        errors: dict[str, str] = {}
        addon_client = AddonClient(default_host=host, default_port=port)
        try:
            candidate, data = await addon_client.fetch_session(
                preferred_host=host, port=port
            )
            if candidate and data:
                token = data.get("session_token")
                phone = data.get("phone_number") or ""
                is_logged_in = data.get("is_logged_in", True)

                if phone:
                    self._phone_number = phone

                # If token exists and Addon marks session active, create entry directly
                if token and is_logged_in:
                    clean_tok = token.strip().strip('"').strip("'")
                    entry = self.hass.config_entries.async_get_entry(
                        self.context.get("entry_id", "")
                    )
                    if entry:
                        self.hass.config_entries.async_update_entry(
                            entry,
                            data={
                                **entry.data,
                                CONF_PHONE_NUMBER: phone
                                or entry.data.get(CONF_PHONE_NUMBER, ""),
                                CONF_SESSION_TOKEN: clean_tok,
                                CONF_AUTH_MODE: AUTH_MODE_ADDON,
                                CONF_ADDON_HOST: candidate,
                                CONF_ADDON_PORT: port,
                            },
                        )
                        await self.hass.config_entries.async_reload(entry.entry_id)
                        return self.async_abort(reason="reauth_successful")

                    await self.async_set_unique_id(
                        phone.lower() if phone else "traderepublic"
                    )
                    self._abort_if_unique_id_configured()
                    return await self.async_finish_with_privacy(
                        title=f"Trade Republic ({phone})"
                        if phone
                        else "Trade Republic",
                        data={
                            CONF_PHONE_NUMBER: phone,
                            CONF_PIN: "",
                            CONF_SESSION_TOKEN: clean_tok,
                            CONF_AUTH_MODE: AUTH_MODE_ADDON,
                            CONF_ADDON_HOST: candidate,
                            CONF_ADDON_PORT: port,
                        },
                    )

                # Addon reachable but session missing or expired -> forward to QR code login (Prio 1) in HA
                self._addon_host = candidate
                self._addon_port = port
                return await self.async_step_addon_scan()
        finally:
            await addon_client.close()

        errors["base"] = "cannot_connect_addon"

        return self.async_show_form(
            step_id="addon",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDON_HOST, default=host): str,
                    vol.Required(CONF_ADDON_PORT, default=port): int,
                }
            ),
            errors=errors,
        )

    async def async_step_addon_scan(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Display unified login: credentials (phone + PIN) first, or QR code if PIN omitted."""
        errors: dict[str, str] = {}
        if user_input is not None:
            raw_phone = (
                (user_input.get(CONF_PHONE_NUMBER) or "")
                .strip()
                .replace(" ", "")
                .replace("-", "")
                .replace("/", "")
            )
            raw_pin = (user_input.get(CONF_PIN) or "").strip()

            if raw_pin:
                # PIN provided -> credentials login
                if raw_phone.startswith("00"):
                    self._phone_number = "+" + raw_phone[2:]
                elif raw_phone.startswith("+"):
                    self._phone_number = raw_phone
                elif raw_phone.startswith("0") and len(raw_phone) >= 9:
                    self._phone_number = "+49" + raw_phone[1:]
                elif raw_phone:
                    self._phone_number = "+" + raw_phone
                else:
                    self._phone_number = ""

                digits_only = "".join(filter(str.isdigit, self._phone_number))
                if not self._phone_number.startswith("+") or not (
                    7 <= len(digits_only) <= 15
                ):
                    errors[CONF_PHONE_NUMBER] = "invalid_phone"

                self._pin = raw_pin
                if not self._pin.isdigit() or not (4 <= len(self._pin) <= 6):
                    errors[CONF_PIN] = "invalid_pin"

                if not errors:
                    import aiohttp

                    url_init = f"http://{self._addon_host}:{self._addon_port}/api/v1/login/init"
                    try:
                        async with aiohttp.ClientSession() as session:
                            async with session.post(
                                url_init,
                                json={
                                    "phone_number": self._phone_number,
                                    "pin": self._pin,
                                },
                                timeout=aiohttp.ClientTimeout(total=45),
                            ) as resp:
                                if resp.status == 200:
                                    data = await resp.json()
                                    if data.get("success"):
                                        return await self.async_step_addon_2fa()
                                    errors["base"] = "addon_api_error"
                                elif resp.status == 400:
                                    err_data = await resp.json()
                                    err_raw = str(err_data.get("detail", "")).lower()
                                    if (
                                        "missing" in err_raw
                                        or "header" in err_raw
                                        or "waf" in err_raw
                                    ):
                                        errors["base"] = "addon_api_error"
                                    else:
                                        errors["base"] = "invalid_auth"
                                elif resp.status == 426:
                                    errors["base"] = "addon_api_outdated"
                                elif resp.status == 405:
                                    errors["base"] = "addon_api_error"
                                else:
                                    errors["base"] = "addon_api_error"
                    except aiohttp.ClientConnectorError:
                        errors["base"] = "cannot_connect_addon"
                    except Exception:  # noqa: BLE001
                        errors["base"] = "cannot_connect_addon"
            else:
                # No PIN entered (even if phone is pre-filled) -> check/continue with QR login
                addon_client = AddonClient(
                    default_host=self._addon_host, default_port=self._addon_port
                )
                try:
                    candidate, data = await addon_client.fetch_session(
                        preferred_host=self._addon_host, port=self._addon_port
                    )
                    if candidate and data:
                        token = data.get("session_token")
                        phone = data.get("phone_number") or ""
                        is_logged_in = data.get("is_logged_in", True)
                        if token and is_logged_in:
                            return await self._async_finish_addon_auth(
                                token, phone, candidate, self._addon_port
                            )
                finally:
                    await addon_client.close()
                return await self.async_step_addon_qr()

        phone_field = (
            vol.Optional(CONF_PHONE_NUMBER, default=self._phone_number)
            if self._phone_number
            else vol.Optional(CONF_PHONE_NUMBER)
        )
        return self.async_show_form(
            step_id="addon_scan",
            data_schema=vol.Schema(
                {
                    phone_field: str,
                    vol.Optional(CONF_PIN): str,
                }
            ),
            errors=errors,
        )

    async def async_step_addon_qr(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Display QR code login step after phone/PIN form."""
        errors: dict[str, str] = {}
        addon_client = AddonClient(
            default_host=self._addon_host, default_port=self._addon_port
        )
        try:
            if user_input is not None:
                candidate, data = await addon_client.fetch_session(
                    preferred_host=self._addon_host, port=self._addon_port
                )
                if candidate and data:
                    token = data.get("session_token")
                    phone = data.get("phone_number") or ""
                    is_logged_in = data.get("is_logged_in", True)
                    if token and is_logged_in:
                        return await self._async_finish_addon_auth(
                            token, phone, candidate, self._addon_port
                        )
                errors["base"] = "qr_not_confirmed"

            qr_image = None
            for attempt in range(3):
                candidate, qr_data, is_logged_in = await addon_client.fetch_qr_code(
                    preferred_host=self._addon_host,
                    port=self._addon_port,
                    refresh=(attempt == 1),
                )
                if candidate:
                    self._addon_host = candidate
                if is_logged_in:
                    candidate, data = await addon_client.fetch_session(
                        preferred_host=self._addon_host, port=self._addon_port
                    )
                    if data and data.get("session_token"):
                        token = data.get("session_token")
                        phone = data.get("phone_number") or ""
                        return await self._async_finish_addon_auth(
                            token,
                            phone,
                            candidate or self._addon_host,
                            self._addon_port,
                        )
                if qr_data:
                    qr_image = qr_data
                    break
                await asyncio.sleep(1)

            loading_placeholder = "data:image/svg+xml;base64,PHN2ZyB4bWxucz0naHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmcnIHdpZHRoPScyMjAnIGhlaWdodD0nMjIwJyB2aWV3Qm94PScwIDAgMjIwIDIyMCc+PHJlY3Qgd2lkdGg9JzIyMCcgaGVpZ2h0PScyMjAnIGZpbGw9JyMxZTI5M2InIHJ4PScxMicvPjx0ZXh0IHg9JzUwJScgeT0nNDUlJyBkb21pbmFudC1iYXNlbGluZT0nbWlkZGxlJyB0ZXh0LWFuY2hvcj0nbWlkZGxlJyBmaWxsPScjOTRhM2I4JyBmYW1pbHktZmFtaWx5PSdzYW5zLXNlcmlmJyBmb250LXNpemU9JzE0Jz5RUi1Db2RlIHdpcmQgZ2VsYWRlbi4uLjwvdGV4dD48dGV4dCB4PSc1MCUnIHk9JzYwJScgZG9taW5hbnQtYmFzZWxpbmU9J21pZGRsZScgdGV4dC1hbmNob3I9J21pZGRsZScgZmlsbD0nIzY0NzQ4YicgZmFtaWx5LWZhbWlseT0nc2Fucy1zZXJpZicgZm9udC1zaXplPScxMic+Qml0dGUga3VyeiB3YXJ0ZW4gb2RlciBBYnNlbmRlbiBrbGlja2VuPC90ZXh0Pjwvc3ZnPg=="

            return self.async_show_form(
                step_id="addon_qr",
                data_schema=vol.Schema({}),
                description_placeholders={
                    "qr_image": qr_image or loading_placeholder,
                },
                errors=errors,
            )
        finally:
            await addon_client.close()

    async def async_step_addon_login(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Trigger login on Trade Republic App directly from HA integration."""
        errors: dict[str, str] = {}
        if user_input is not None:
            raw_phone = (
                user_input.get(CONF_PHONE_NUMBER, "")
                .strip()
                .replace(" ", "")
                .replace("-", "")
                .replace("/", "")
            )
            if raw_phone.startswith("00"):
                self._phone_number = "+" + raw_phone[2:]
            elif raw_phone.startswith("+"):
                self._phone_number = raw_phone
            elif raw_phone.startswith("0") and len(raw_phone) >= 9:
                self._phone_number = "+49" + raw_phone[1:]
            else:
                self._phone_number = "+" + raw_phone

            digits_only = "".join(filter(str.isdigit, self._phone_number))
            if not self._phone_number.startswith("+") or not (
                7 <= len(digits_only) <= 15
            ):
                errors[CONF_PHONE_NUMBER] = "invalid_phone"

            self._pin = (user_input.get(CONF_PIN) or "").strip()
            if not self._pin.isdigit() or not (4 <= len(self._pin) <= 6):
                errors[CONF_PIN] = "invalid_pin"

            if not errors:
                import aiohttp

                url = f"http://{self._addon_host}:{self._addon_port}/api/v1/login/init"
                try:
                    async with (
                        aiohttp.ClientSession() as session,
                        session.post(
                            url,
                            json={"phone_number": self._phone_number, "pin": self._pin},
                            timeout=aiohttp.ClientTimeout(total=25),
                        ) as resp,
                    ):
                        if resp.status == 200:
                            data = await resp.json()
                            if data.get("success"):
                                return await self.async_step_addon_2fa()
                            err_raw = str(data.get("error", "")).lower()
                            if (
                                "missing_required_header" in err_raw
                                or "header" in err_raw
                            ):
                                # Add-on is missing the X-aws-waf-token in its TR API call.
                                # This is an add-on-side bug — the integration cannot fix it.
                                errors["base"] = "addon_api_error"
                            elif (
                                "invalid" in err_raw
                                or "pin" in err_raw
                                or "number" in err_raw
                            ):
                                errors["base"] = "invalid_auth"
                            else:
                                errors["base"] = "invalid_auth"
                        elif resp.status == 426:
                            # TR returned 426 CLIENT_VERSION_OUTDATED for the v1 login endpoint.
                            # The add-on needs to be updated to use the v2 push-approval flow.
                            errors["base"] = "addon_api_outdated"
                        elif resp.status == 405:
                            # AWS WAF rejected the request (missing/invalid WAF token).
                            errors["base"] = "addon_api_error"
                        else:
                            _LOGGER.error(
                                "Trade Republic App returned unexpected status %s for login/init",
                                resp.status,
                            )
                            errors["base"] = "addon_api_error"
                except aiohttp.ClientConnectorError as exc:
                    _LOGGER.error(
                        "Cannot reach Trade Republic App at %s:%s: %s",
                        self._addon_host,
                        self._addon_port,
                        exc,
                    )
                    errors["base"] = "cannot_connect_addon"
                except Exception as exc:  # noqa: BLE001
                    _LOGGER.error("Failed to init login on Trade Republic App: %s", exc)
                    errors["base"] = "cannot_connect_addon"

        return self.async_show_form(
            step_id="addon_login",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_PHONE_NUMBER, default=self._phone_number or ""
                    ): str,
                    vol.Required(CONF_PIN, default=self._pin or ""): str,
                }
            ),
            errors=errors,
        )

    async def async_step_addon_2fa(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Wait for in-app approval on the Trade Republic smartphone app.

        Trade Republic deprecated the v1 4-digit-code flow (now returns 426
        CLIENT_VERSION_OUTDATED). The current flow is v2 push-approval only:
        the user must approve the login prompt in the TR mobile app. There is
        no code to enter.
        """
        errors: dict[str, str] = {}
        if user_input is not None:
            import aiohttp

            input_code = str(user_input.get("code") or "").strip()

            if self._addon_2fa_timed_out:
                # Session expired — re-initiate login automatically and show the
                # 2FA waiting screen again so the user can approve the new prompt.
                self._addon_2fa_timed_out = False
                if self._phone_number and self._pin:
                    url_init = f"http://{self._addon_host}:{self._addon_port}/api/v1/login/init"
                    try:
                        async with (
                            aiohttp.ClientSession() as session,
                            session.post(
                                url_init,
                                json={
                                    "phone_number": self._phone_number,
                                    "pin": self._pin,
                                },
                                timeout=aiohttp.ClientTimeout(total=20),
                            ) as resp,
                        ):
                            if resp.status == 200:
                                data = await resp.json()
                                if data.get("success"):
                                    return self.async_show_form(
                                        step_id="addon_2fa",
                                        data_schema=vol.Schema(
                                            {vol.Optional("code"): str}
                                        ),
                                        errors={},
                                    )
                                _LOGGER.warning(
                                    "Re-initiate login after timeout returned error: %s",
                                    data.get("error"),
                                )
                            elif resp.status == 426:
                                errors["base"] = "addon_api_outdated"
                                return self.async_show_form(
                                    step_id="addon_2fa",
                                    data_schema=vol.Schema({vol.Optional("code"): str}),
                                    errors=errors,
                                )
                    except Exception as exc:  # noqa: BLE001
                        _LOGGER.error("Failed to restart login after timeout: %s", exc)
                return await self.async_step_addon_login()

            addon_client = AddonClient(
                default_host=self._addon_host, default_port=self._addon_port
            )
            candidate_hosts = addon_client.get_candidate_hosts(self._addon_host)
            try:
                async with aiohttp.ClientSession() as http_session:
                    token: str | None = None

                    # Poll the add-on's verify endpoint across candidate hosts.
                    # The add-on polls TR internally and returns the token once the
                    # user has approved the login in the TR mobile app or entered the 4-digit code.
                    for attempt in range(4):
                        for host in candidate_hosts:
                            url = (
                                f"http://{host}:{self._addon_port}/api/v1/login/verify"
                            )
                            session_url = (
                                f"http://{host}:{self._addon_port}/api/v1/session"
                            )
                            try:
                                async with http_session.post(
                                    url,
                                    json={"code": input_code},
                                    timeout=aiohttp.ClientTimeout(total=15),
                                ) as resp:
                                    if resp.status == 200:
                                        data = await resp.json()
                                        token = data.get("session_token")
                                        if token:
                                            self._addon_host = host
                                            break
                                        err_msg = str(data.get("error", "")).lower()
                                        if (
                                            "timeout" in err_msg
                                            or "expired" in err_msg
                                            or "2 minutes" in err_msg
                                        ):
                                            self._addon_2fa_timed_out = True
                                            errors["base"] = "timeout_expired"
                                            break
                                        if (
                                            "missing_required_header" in err_msg
                                            or "header" in err_msg
                                        ):
                                            errors["base"] = "addon_api_error"
                                            break
                                    elif resp.status == 426:
                                        errors["base"] = "addon_api_outdated"
                                        break
                                    elif resp.status in (405, 422):
                                        errors["base"] = "addon_api_error"
                                        break
                            except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001
                                _LOGGER.debug(
                                    "Verify attempt against %s failed: %s", host, exc
                                )

                            if token or errors:
                                break

                            # Fallback: check if the add-on already has an active session
                            try:
                                async with http_session.get(
                                    session_url,
                                    timeout=aiohttp.ClientTimeout(total=2),
                                ) as s_resp:
                                    if s_resp.status == 200:
                                        s_data = await s_resp.json()
                                        if s_data.get("session_token") and s_data.get(
                                            "is_logged_in", True
                                        ):
                                            token = s_data.get("session_token")
                                            self._addon_host = host
                                            break
                            except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001
                                _LOGGER.debug(
                                    "Session fallback check against %s failed: %s",
                                    host,
                                    exc,
                                )

                        if token or errors:
                            break

                        if attempt < 3:
                            await asyncio.sleep(1.5)

                    if token:
                        phone = self._phone_number or "+49_addon_user"
                        entry = self.hass.config_entries.async_get_entry(
                            self.context.get("entry_id", "")
                        )
                        if entry:
                            try:
                                from homeassistant.helpers import issue_registry as ir

                                ir.async_delete_issue(
                                    self.hass,
                                    DOMAIN,
                                    f"reauth_required_{entry.entry_id}",
                                )
                            except Exception as issue_err:  # noqa: BLE001
                                _LOGGER.debug(
                                    "Could not delete reauth issue: %s", issue_err
                                )

                            self.hass.config_entries.async_update_entry(
                                entry,
                                data={
                                    **entry.data,
                                    CONF_PHONE_NUMBER: phone,
                                    CONF_SESSION_TOKEN: token,
                                    CONF_AUTH_MODE: AUTH_MODE_ADDON,
                                    CONF_ADDON_HOST: self._addon_host,
                                    CONF_ADDON_PORT: self._addon_port,
                                },
                            )
                            await self.hass.config_entries.async_reload(entry.entry_id)
                            return self.async_abort(reason="reauth_successful")

                        await self.async_set_unique_id(phone.lower())
                        self._abort_if_unique_id_configured()
                        return await self.async_finish_with_privacy(
                            title=f"Trade Republic ({phone})",
                            data={
                                CONF_PHONE_NUMBER: phone,
                                CONF_PIN: "",
                                CONF_SESSION_TOKEN: token,
                                CONF_AUTH_MODE: AUTH_MODE_ADDON,
                                CONF_ADDON_HOST: self._addon_host,
                                CONF_ADDON_PORT: self._addon_port,
                            },
                        )

                    if not errors:
                        errors["base"] = "approval_pending"
            except aiohttp.ClientConnectorError as exc:
                _LOGGER.error(
                    "Cannot reach Trade Republic App at %s:%s during 2FA: %s",
                    self._addon_host,
                    self._addon_port,
                    exc,
                )
                errors["base"] = "cannot_connect_addon"
            except Exception as exc:  # noqa: BLE001
                _LOGGER.error("Failed to verify 2FA on Trade Republic App: %s", exc)
                errors["base"] = "cannot_connect_addon"

        return self.async_show_form(
            step_id="addon_2fa",
            data_schema=vol.Schema({vol.Optional("code"): str}),
            errors=errors,
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle Step 1: Select connection method with dynamic add-on detection."""
        if user_input is not None:
            self._auth_mode = user_input.get(CONF_AUTH_MODE, AUTH_MODE_ADDON)
            if self._auth_mode == AUTH_MODE_ADDON:
                return await self._async_connect_addon(
                    self._addon_host, self._addon_port
                )
            return await self.async_step_manual()

        # Dynamic add-on detection
        addon_client = AddonClient(
            default_host=self._addon_host, default_port=self._addon_port
        )
        try:
            detected_host, _ = await addon_client.fetch_session(
                preferred_host=self._addon_host, port=self._addon_port
            )
        finally:
            await addon_client.close()

        is_de = getattr(
            getattr(self.hass, "config", None), "language", "en"
        ).startswith("de")
        if detected_host:
            self._addon_host = detected_host
            addon_detection_info = (
                f"✅ **Trade Republic Home Assistant Add-on erkannt** unter `{detected_host}:{self._addon_port}`.\n\n"
                "Die Nutzung des Add-ons wird empfohlen, um Sitzungen ohne manuelle Tokens dauerhaft aktiv zu halten."
                if is_de
                else f"✅ **Trade Republic Home Assistant Add-on detected** at `{detected_host}:{self._addon_port}`.\n\n"
                "Using the Add-on is recommended to keep sessions active automatically without manual tokens."
            )
        else:
            addon_detection_info = (
                "ℹ️ **Trade Republic Home Assistant Add-on nicht gefunden.**\n\n"
                "Die Nutzung des Home Assistant Add-ons wird **dringend empfohlen**, um WAF-Challenges automatisch im Hintergrund zu lösen "
                "und Sitzungen dauerhaft aktiv zu halten.\n\n"
                "👉 [Trade Republic Add-on im Repository öffnen & installieren](https://github.com/FaserF/hassio-addons)"
                if is_de
                else "ℹ️ **Trade Republic Home Assistant Add-on not found.**\n\n"
                "Using the Home Assistant Add-on is **strongly recommended** to automatically solve bot challenges "
                "and keep sessions permanently alive without manual tokens.\n\n"
                "👉 [Open & install Add-on from repository](https://github.com/FaserF/hassio-addons)"
            )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_AUTH_MODE,
                        default=AUTH_MODE_ADDON if detected_host else AUTH_MODE_MANUAL,
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                AUTH_MODE_NATIVE,
                                AUTH_MODE_MANUAL,
                                AUTH_MODE_ADDON,
                            ],
                            mode=selector.SelectSelectorMode.LIST,
                            translation_key="auth_mode",
                        )
                    ),
                }
            ),
            description_placeholders={
                "addon_detection_info": addon_detection_info,
            },
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle Step 2 (Manual Mode): Enter phone, PIN and optional session token."""
        errors: dict[str, str] = {}
        entry = self.hass.config_entries.async_get_entry(
            self.context.get("entry_id", "")
        )

        if user_input is not None:
            raw_phone = (
                (user_input.get(CONF_PHONE_NUMBER) or "")
                .strip()
                .replace(" ", "")
                .replace("-", "")
                .replace("/", "")
            )
            if raw_phone.startswith("00"):
                self._phone_number = "+" + raw_phone[2:]
            elif raw_phone.startswith("+"):
                self._phone_number = raw_phone
            elif raw_phone.startswith("0") and len(raw_phone) >= 9:
                self._phone_number = "+49" + raw_phone[1:]
            else:
                self._phone_number = "+" + raw_phone

            self._pin = (user_input.get(CONF_PIN) or "").strip()
            session_token = user_input.get(CONF_SESSION_TOKEN)

            digits_only = "".join(filter(str.isdigit, self._phone_number))
            if not self._phone_number.startswith("+") or not (
                7 <= len(digits_only) <= 15
            ):
                errors[CONF_PHONE_NUMBER] = "invalid_phone"
            else:
                if not entry:
                    await self.async_set_unique_id(self._phone_number.lower())
                    self._abort_if_unique_id_configured()

                if self._pin and (
                    not self._pin.isdigit() or not (4 <= len(self._pin) <= 6)
                ):
                    errors[CONF_PIN] = "invalid_pin"

                if not errors:
                    clean_token = (
                        session_token.strip().strip('"').strip("'")
                        if session_token
                        else None
                    )
                    self._client = TradeRepublicAPIClient(
                        self._phone_number, self._pin or "", clean_token
                    )
                    keep_client_open = False
                    try:
                        await self._client.connect()
                        if clean_token:
                            if await self._client.verify_session():
                                if entry:
                                    return await self._async_finish_manual_reauth(
                                        entry, clean_token
                                    )
                                return await self.async_finish_with_privacy(
                                    title=self._phone_number or "Trade Republic",
                                    data={
                                        CONF_PHONE_NUMBER: self._phone_number,
                                        CONF_PIN: self._pin or "",
                                        CONF_SESSION_TOKEN: clean_token,
                                        CONF_AUTH_MODE: AUTH_MODE_MANUAL,
                                    },
                                )
                            else:
                                errors["base"] = "invalid_auth"
                        else:
                            if not self._pin:
                                errors["base"] = "invalid_auth"
                            else:
                                await self._client.login_step1()
                    except OTPRequiredError:
                        keep_client_open = True
                        return await self.async_step_mfa()
                    except CannotConnectError as exc:
                        _LOGGER.warning("Native reauth init connection error: %s", exc)
                        errors["base"] = "cannot_connect"
                    except InvalidAuthError as exc:
                        _LOGGER.warning("Native reauth init auth error: %s", exc)
                        errors["base"] = "invalid_auth"
                    except Exception as exc:  # noqa: BLE001
                        _LOGGER.error("Unexpected error during login step 1: %s", exc)
                        errors["base"] = "unknown"
                    else:
                        if not clean_token:
                            if entry:
                                return await self._async_finish_manual_reauth(
                                    entry, self._client.session_token or ""
                                )
                            return await self.async_finish_with_privacy(
                                title=self._phone_number or "Trade Republic",
                                data={
                                    CONF_PHONE_NUMBER: self._phone_number,
                                    CONF_PIN: self._pin or "",
                                    CONF_SESSION_TOKEN: self._client.session_token,
                                    CONF_AUTH_MODE: AUTH_MODE_MANUAL,
                                },
                            )
                    finally:
                        if not keep_client_open and self._client:
                            await self._client.close()
                            self._client = None

        phone_field = (
            vol.Required(CONF_PHONE_NUMBER, default=self._phone_number)
            if self._phone_number
            else vol.Required(CONF_PHONE_NUMBER)
        )
        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(
                {
                    phone_field: str,
                    vol.Optional(CONF_PIN): str,
                    vol.Optional(CONF_SESSION_TOKEN): str,
                }
            ),
            errors=errors,
        )

    async def _async_finish_manual_reauth(
        self, entry: config_entries.ConfigEntry, token: str
    ) -> ConfigFlowResult:
        """Persist manual session token on an existing config entry during reauth."""
        try:
            from homeassistant.helpers import issue_registry as ir

            ir.async_delete_issue(
                self.hass,
                DOMAIN,
                f"reauth_required_{entry.entry_id}",
            )
        except Exception as exc:  # noqa: BLE001
            _LOGGER.debug("Failed to delete reauth repair issue: %s", exc)

        self.hass.config_entries.async_update_entry(
            entry,
            data={
                **entry.data,
                CONF_PHONE_NUMBER: self._phone_number
                or entry.data.get(CONF_PHONE_NUMBER, ""),
                CONF_PIN: self._pin or entry.data.get(CONF_PIN, ""),
                CONF_SESSION_TOKEN: token,
                CONF_AUTH_MODE: AUTH_MODE_MANUAL,
            },
        )
        await self.hass.config_entries.async_reload(entry.entry_id)
        return self.async_abort(reason="reauth_successful")

    async def async_step_mfa(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the multi-factor/OTP code verification step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            code = str(user_input.get("code") or "").strip()
            if self._rest_process_id:
                try:
                    tokens = await async_web_login_verify(
                        async_get_clientsession(self.hass),
                        self._rest_process_id,
                        code,
                    )
                    self._rest_process_id = None
                    session_token = tokens["session_token"]
                    refresh_token = tokens.get("refresh_token")
                    if "entry_id" in self.context:
                        entry = self.hass.config_entries.async_get_entry(
                            self.context["entry_id"]
                        )
                        if entry:
                            updated_data: dict[str, Any] = {
                                **entry.data,
                                CONF_AUTH_MODE: AUTH_MODE_NATIVE,
                                CONF_SESSION_TOKEN: session_token,
                            }
                            if self._phone_number:
                                updated_data[CONF_PHONE_NUMBER] = self._phone_number
                            if self._pin:
                                updated_data[CONF_PIN] = self._pin
                            if refresh_token:
                                updated_data[CONF_REFRESH_TOKEN] = refresh_token
                            self.hass.config_entries.async_update_entry(
                                entry,
                                data=updated_data,
                            )
                            await self.hass.config_entries.async_reload(entry.entry_id)
                            return self.async_abort(reason="reauth_successful")
                    data_out: dict[str, Any] = {
                        CONF_PHONE_NUMBER: self._phone_number,
                        CONF_PIN: self._pin or "",
                        CONF_AUTH_MODE: AUTH_MODE_NATIVE,
                        CONF_SESSION_TOKEN: session_token,
                    }
                    if refresh_token:
                        data_out[CONF_REFRESH_TOKEN] = refresh_token
                    return await self.async_finish_with_privacy(
                        title=self._phone_number or "Trade Republic",
                        data=data_out,
                    )
                except InvalidAuthError:
                    errors["base"] = "invalid_code"
                except CannotConnectError:
                    errors["base"] = "cannot_connect"
                except Exception as exc:  # noqa: BLE001
                    _LOGGER.error(
                        "Unexpected error during REST MFA verification: %s", exc
                    )
                    errors["base"] = "unknown"
            elif self._client:
                try:
                    session_token = await self._client.login_step2(code)
                    await self._client.close()
                    if "entry_id" in self.context:
                        entry = self.hass.config_entries.async_get_entry(
                            self.context["entry_id"]
                        )
                        if entry:
                            self.hass.config_entries.async_update_entry(
                                entry,
                                data={
                                    **entry.data,
                                    CONF_PIN: self._pin or "",
                                    CONF_SESSION_TOKEN: session_token,
                                },
                            )
                            await self.hass.config_entries.async_reload(entry.entry_id)
                            return self.async_abort(reason="reauth_successful")
                    return await self.async_finish_with_privacy(
                        title=self._phone_number or "Trade Republic",
                        data={
                            CONF_PHONE_NUMBER: self._phone_number,
                            CONF_PIN: self._pin or "",
                            CONF_SESSION_TOKEN: session_token,
                        },
                    )
                except InvalidAuthError:
                    errors["base"] = "invalid_code"
                except Exception as exc:  # noqa: BLE001
                    _LOGGER.error("Unexpected error during MFA verification: %s", exc)
                    errors["base"] = "unknown"

        step = (
            "mfa_push"
            if (
                self._rest_process_id
                and self._rest_required_action != "AUTHENTICATOR_VERIFICATION"
            )
            else "mfa"
        )
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema({vol.Optional("code", default=""): str}),
            errors=errors,
        )

    async def async_step_mfa_push(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle app push-approval step (optional fallback code)."""
        return await self.async_step_mfa(user_input)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle reauthorization request from the user."""
        self._phone_number = entry_data.get(CONF_PHONE_NUMBER)
        return await self.async_step_reauth_confirm()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a reconfiguration flow initialized by the user."""
        entry = self.hass.config_entries.async_get_entry(
            self.context.get("entry_id", "")
        )
        if entry:
            self._phone_number = entry.data.get(CONF_PHONE_NUMBER)
        return await self.async_step_reauth_confirm(user_input)

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm reauth."""
        errors: dict[str, str] = {}
        entry = self.hass.config_entries.async_get_entry(
            self.context.get("entry_id", "")
        )
        auth_mode = (
            entry.data.get(CONF_AUTH_MODE, AUTH_MODE_MANUAL)
            if entry
            else AUTH_MODE_MANUAL
        )
        self._addon_host = (
            entry.data.get(CONF_ADDON_HOST, DEFAULT_ADDON_HOST)
            if entry
            else DEFAULT_ADDON_HOST
        )
        self._addon_port = (
            entry.data.get(CONF_ADDON_PORT, DEFAULT_ADDON_PORT)
            if entry
            else DEFAULT_ADDON_PORT
        )

        if entry and not self._phone_number:
            self._phone_number = entry.data.get(CONF_PHONE_NUMBER)
        # If in Add-on mode, present choices: sync active session, open Ingress Web UI, log in in HA, or manual token
        if auth_mode == AUTH_MODE_ADDON:
            if user_input is not None:
                action = user_input.get("reauth_action")
                if action == "sync":
                    addon_client = AddonClient(
                        default_host=self._addon_host, default_port=self._addon_port
                    )
                    try:
                        candidate, data = await addon_client.fetch_session(
                            preferred_host=self._addon_host, port=self._addon_port
                        )
                        if candidate and data:
                            token = data.get("session_token")
                            phone = data.get("phone_number") or ""
                            is_logged_in = data.get("is_logged_in", True)
                            if token and is_logged_in and entry:
                                return await self._async_finish_addon_auth(
                                    token, phone, candidate, self._addon_port
                                )
                        errors["base"] = "addon_no_session"
                    except Exception as exc:  # noqa: BLE001
                        _LOGGER.debug(
                            "Could not auto-restore session from Trade Republic Add-on: %s",
                            exc,
                        )
                        errors["base"] = "cannot_connect_addon"
                    finally:
                        await addon_client.close()

                elif action == "ingress":
                    return await self.async_step_reauth_ingress()

                elif action == "in_ha":
                    return await self.async_step_addon_scan()

                elif action == "manual":
                    return await self.async_step_manual()

            # Dynamic check of add-on reachability and session state for reauth display
            addon_client = AddonClient(
                default_host=self._addon_host, default_port=self._addon_port
            )
            try:
                detected_host, detected_data = await addon_client.fetch_session(
                    preferred_host=self._addon_host, port=self._addon_port
                )
            finally:
                await addon_client.close()

            has_active_session = bool(
                detected_data
                and detected_data.get("session_token")
                and detected_data.get("is_logged_in", False)
            )
            if detected_host:
                self._addon_host = detected_host
                if has_active_session:
                    step_id = "reauth_confirm"
                    default_action = "sync"
                else:
                    step_id = "reauth_confirm_no_session"
                    default_action = "in_ha"
            else:
                step_id = "reauth_confirm_offline"
                default_action = "in_ha"

            return self.async_show_form(
                step_id=step_id,
                data_schema=vol.Schema(
                    {
                        vol.Required(
                            "reauth_action",
                            default=default_action,
                        ): selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=["sync", "ingress", "in_ha", "manual"],
                                mode=selector.SelectSelectorMode.LIST,
                                translation_key="reauth_action",
                            )
                        ),
                    }
                ),
                description_placeholders={
                    "addon_host": self._addon_host,
                    "addon_port": str(self._addon_port),
                },
                errors=errors,
            )

        if user_input is not None:
            phone_input = user_input.get(CONF_PHONE_NUMBER)
            if isinstance(phone_input, str) and phone_input.strip():
                self._phone_number = phone_input.strip()
            self._pin = user_input.get(CONF_PIN)
            session_token = user_input.get(CONF_SESSION_TOKEN)

            # PIN validation check: must be 4-6 digits, only numbers
            if self._pin:
                pin_stripped = self._pin.strip()
                if not pin_stripped.isdigit() or not (4 <= len(pin_stripped) <= 6):
                    errors[CONF_PIN] = "invalid_pin"

            if not errors:
                clean_token = (
                    session_token.strip().strip('"').strip("'")
                    if session_token
                    else None
                )
                if clean_token:
                    self._client = TradeRepublicAPIClient(
                        self._phone_number or "", self._pin or "", clean_token
                    )
                    try:
                        await self._client.connect()
                        if await self._client.verify_session():
                            if entry:
                                updated_data = {
                                    **entry.data,
                                    CONF_SESSION_TOKEN: clean_token,
                                }
                                if self._phone_number:
                                    updated_data[CONF_PHONE_NUMBER] = self._phone_number
                                if self._pin:
                                    updated_data[CONF_PIN] = self._pin
                                self.hass.config_entries.async_update_entry(
                                    entry,
                                    data=updated_data,
                                )
                                await self.hass.config_entries.async_reload(
                                    entry.entry_id
                                )
                                return self.async_abort(reason="reauth_successful")
                        else:
                            errors["base"] = "invalid_auth"
                    except CannotConnectError:
                        errors["base"] = "cannot_connect"
                    except InvalidAuthError:
                        errors["base"] = "invalid_auth"
                    except Exception as exc:  # noqa: BLE001
                        _LOGGER.error("Unexpected error during reauth: %s", exc)
                        errors["base"] = "unknown"
                    finally:
                        if self._client:
                            await self._client.close()
                            self._client = None
                elif self._pin:
                    try:
                        res = await async_web_login_init(
                            async_get_clientsession(self.hass),
                            self._phone_number or "",
                            self._pin.strip(),
                        )
                        self._rest_process_id = str(res["processId"])
                        self._rest_required_action = str(
                            res.get("requiredAction") or "DEVICE_CONFIRMATION"
                        )
                        if self._rest_required_action == "AUTHENTICATOR_VERIFICATION":
                            return await self.async_step_mfa()
                        return await self.async_step_mfa_push()
                    except CannotConnectError:
                        errors["base"] = "cannot_connect"
                    except InvalidAuthError:
                        errors["base"] = "invalid_auth"
                    except Exception as exc:  # noqa: BLE001
                        _LOGGER.error("Unexpected error during native reauth: %s", exc)
                        errors["base"] = "unknown"
                else:
                    errors["base"] = "invalid_auth"

        return self.async_show_form(
            step_id="reauth_confirm_native",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_PHONE_NUMBER, default=self._phone_number or ""
                    ): str,
                    vol.Optional(CONF_PIN): str,
                    vol.Optional(CONF_SESSION_TOKEN): str,
                }
            ),
            errors=errors,
        )

    async def async_step_reauth_confirm_native(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle native/manual reauth confirmation without add-on placeholders."""
        return await self.async_step_reauth_confirm(user_input)

    async def async_step_reauth_confirm_no_session(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reauth confirmation when add-on is running without an active session."""
        return await self.async_step_reauth_confirm(user_input)

    async def async_step_reauth_confirm_offline(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reauth confirmation when add-on is unreachable."""
        return await self.async_step_reauth_confirm(user_input)

    async def async_step_reauth_ingress(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Open Trade Republic Ingress Web UI in a new tab for re-authentication."""
        errors: dict[str, str] = {}
        entry = self.hass.config_entries.async_get_entry(
            self.context.get("entry_id", "")
        )
        slug = "edfe50eb_traderepublic"
        if "605cee21" in str(self._addon_host):
            slug = "605cee21_traderepublic"
        ingress_url = f"/hassio/ingress/{slug}"

        if user_input is not None:
            # User completed Ingress authentication and clicked Next
            addon_client = AddonClient(
                default_host=self._addon_host, default_port=self._addon_port
            )
            try:
                candidate, data = await addon_client.fetch_session(
                    preferred_host=self._addon_host, port=self._addon_port
                )
                if candidate and data:
                    token = data.get("session_token")
                    phone = data.get("phone_number") or ""
                    is_logged_in = data.get("is_logged_in", True)
                    if token and is_logged_in and entry:
                        return await self._async_finish_addon_auth(
                            token, phone, candidate, self._addon_port
                        )
                errors["base"] = "addon_no_session"
            except Exception as exc:  # noqa: BLE001
                _LOGGER.debug(
                    "Could not verify session from Trade Republic Add-on: %s", exc
                )
                errors["base"] = "cannot_connect_addon"
            finally:
                await addon_client.close()

        return self.async_show_form(
            step_id="reauth_ingress",
            data_schema=vol.Schema({}),
            description_placeholders={"ingress_url": ingress_url},
            errors=errors,
        )


class TradeRepublicOptionsFlow(BaseOptionsFlow):
    """Handle options flow for changing settings."""

    def __init__(self) -> None:
        """Initialize options flow."""
        super().__init__()

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        auth_mode = self.config_entry.data.get(CONF_AUTH_MODE, AUTH_MODE_ADDON)
        min_interval = 15 if auth_mode == AUTH_MODE_ADDON else MIN_SCAN_INTERVAL
        default_interval = 60 if auth_mode == AUTH_MODE_ADDON else DEFAULT_SCAN_INTERVAL

        if user_input is not None:
            if user_input.get("trigger_reauth"):
                return await self.hass.config_entries.flow.async_init(
                    DOMAIN,
                    context={
                        "source": config_entries.SOURCE_REAUTH,
                        "entry_id": self.config_entry.entry_id,
                    },
                    data=self.config_entry.data,
                )
            return self.async_create_entry(
                title="",
                data={
                    CONF_SCAN_INTERVAL: user_input.get(
                        CONF_SCAN_INTERVAL, default_interval
                    ),
                    CONF_INTEREST_RATE: user_input.get(
                        CONF_INTEREST_RATE, DEFAULT_INTEREST_RATE
                    ),
                },
            )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_SCAN_INTERVAL,
                        default=self.config_entry.options.get(
                            CONF_SCAN_INTERVAL,
                            self.config_entry.data.get(
                                CONF_SCAN_INTERVAL, default_interval
                            ),
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=min_interval)),
                    vol.Optional(
                        CONF_INTEREST_RATE,
                        default=self.config_entry.options.get(
                            CONF_INTEREST_RATE,
                            self.config_entry.data.get(
                                CONF_INTEREST_RATE, DEFAULT_INTEREST_RATE
                            ),
                        ),
                    ): vol.All(vol.Coerce(float), vol.Range(min=0.0, max=100.0)),
                    vol.Optional("trigger_reauth", default=False): bool,
                }
            ),
        )
