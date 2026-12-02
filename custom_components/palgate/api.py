"""Palgate library."""

from http import HTTPStatus
from typing import Any, Optional

from datetime import datetime, timedelta

import aiohttp
import logging
from homeassistant.exceptions import HomeAssistantError

from .pylgate.token_generator import generate_token
from .redact import Redacted, redact_url
from .const import *

_LOGGER: logging.Logger = logging.getLogger(__name__)

# Output relay modes: maps friendly name -> (output#LatchStatus, output#Disabled)
# LatchStatus: the output is latched open (any user with the Latch permission).
# Disabled:    an administrator locked the relay, NC (open) or NO (closed), and
#              nobody else can operate the gate until the admin resets it.
RELAY_MODES: dict[str, tuple[bool, bool]] = {
    GATE_MODE_NORMAL:        (False, False),
    GATE_MODE_LATCHED:       (True,  False),
    GATE_MODE_LOCKED_OPEN:   (True,  True),
    GATE_MODE_LOCKED_CLOSED: (False, True),
}
RELAY_MODES_INVERSE: dict[tuple[bool, bool], str] = {
    v: k for k, v in RELAY_MODES.items()
}

class PalgateApiClient:
    """Main class for handling connection with."""

    def __init__(
        self,
        device_id: str,
        token: str,
        token_type: str,
        phone_number: str,
        seconds_to_open: int,
        seconds_open: int,
        seconds_to_close: int,
        allow_invert_as_stop: bool,
        session: Optional[aiohttp.client.ClientSession] = None,
    ) -> None:
        """Initialize connection with Palgate."""

        self._session = session
        self.device_id: str = device_id
        self.token: str = token
        self.token_type: str = token_type
        self.phone_number: str = phone_number
        self.seconds_to_open: int = seconds_to_open
        self.seconds_open: int = seconds_open
        self.seconds_to_close: int = seconds_to_close
        self.allow_invert_as_stop: bool = allow_invert_as_stop
        self.next_open: datetime = datetime.now()
        self.next_closing: datetime = datetime.now()
        self.next_closed: datetime = datetime.now()
        # Updated by get_relay_mode()
        self.relay_mode_permitted: bool = False  # user may latch this output
        self.is_admin: bool = False
        self.relay_latched: bool = False
        self.relay_disabled: bool = False        # locked by an administrator

    def _parsed_device_id(self) -> tuple[str, int]:
        """Return (base_device_id, output_num), parsing any ':N' suffix."""
        device_id = self.device_id
        output_num = 1  # default

        if ':' in device_id:
            base_id, output = device_id.rsplit(':', 1)
            if output.isdigit():
                device_id = base_id
                output_num = int(output)

        return device_id, output_num

    @property
    def output_num(self) -> int:
        """Relay output this client controls (1 unless ':N' suffix)."""
        return self._parsed_device_id()[1]

    def _open_url(self) -> str:
        """Build the base open-gate URL."""
        device_id, output_num = self._parsed_device_id()
        return (
            f"{BASE_URL}/device/{device_id}"
            f"/open-gate?openBy=100&outputNum={output_num}"
        )

    def _headers(self) -> dict:
        """Get headers. Token generates dynamically as it includes a timestamp"""

        return {
            "Accept": "*/*",
            "Accept-Encoding": "gzip, deflate, br",
            "Accept-Language": "en-us",
            "Connection": "keep-alive",
            "Content-Type": "application/json",
            "User-Agent": "BlueGate/115 CFNetwork/1128.0.1 Darwin/19.6.0",
            "x-bt-token": f"{generate_token(bytes.fromhex(self.token),
                            int(self.phone_number),
                            int(self.token_type))}",
        }

    async def _api_request(self, url: str) -> dict:
        """Execute a GET to any Palgate API URL, handle HTTP and API errors, return parsed JSON."""
        async with self._session.get(url=url, headers=self._headers()) as resp:
            _LOGGER.debug("API request. URL: %s", Redacted(resp.url, redact_url))
            if resp.status == HTTPStatus.UNAUTHORIZED:
                raise HomeAssistantError(f"Unauthorized. {resp.status}")
            if resp.status != HTTPStatus.OK:
                raise HomeAssistantError(f"Not OK {resp.status} {await resp.text()}")
            reply = await resp.json()

        _LOGGER.debug("API response: %s", Redacted(reply))
        if reply.get("err"):
            raise HomeAssistantError(f"API Request Error: {reply.get('msg') or reply.get('err')}")
        
        return reply

    async def _api_post(self, url: str, body: dict) -> dict:
        """POST to a Palgate API URL with a JSON body."""
        async with self._session.post(url=url, headers=self._headers(), json=body) as resp:
            _LOGGER.debug("API POST %s", Redacted(resp.url, redact_url))
            if resp.status == HTTPStatus.UNAUTHORIZED:
                raise HomeAssistantError(f"Unauthorized. {resp.status}")
            if resp.status != HTTPStatus.OK:
                raise HomeAssistantError(f"Not OK {resp.status} {await resp.text()}")
            reply = await resp.json()

        _LOGGER.debug("API response: %s", Redacted(reply))
        if reply.get("err"):
            raise HomeAssistantError(f"API Request Error: {reply.get('msg') or reply.get('err')}")
        return reply

    async def _api_put(self, url: str, body: dict) -> dict:
        """PUT to a Palgate API URL with a JSON body."""
        async with self._session.put(url=url, headers=self._headers(), json=body) as resp:
            _LOGGER.debug("API PUT %s", Redacted(resp.url, redact_url))
            if resp.status == HTTPStatus.UNAUTHORIZED:
                raise HomeAssistantError(f"Unauthorized. {resp.status}")
            if resp.status != HTTPStatus.OK:
                raise HomeAssistantError(f"Not OK {resp.status} {await resp.text()}")
            reply = await resp.json()

        _LOGGER.debug("API response: %s", Redacted(reply))
        if reply.get("err"):
            raise HomeAssistantError(f"API Request Error: {reply.get('msg') or reply.get('err')}")
        return reply

    async def _api_delete(self, url: str) -> dict:
        """DELETE a Palgate API URL."""
        async with self._session.delete(url=url, headers=self._headers()) as resp:
            _LOGGER.debug("API DELETE %s", Redacted(resp.url, redact_url))
            if resp.status == HTTPStatus.UNAUTHORIZED:
                raise HomeAssistantError(f"Unauthorized. {resp.status}")
            if resp.status != HTTPStatus.OK:
                raise HomeAssistantError(f"Not OK {resp.status} {await resp.text()}")
            reply = await resp.json()

        _LOGGER.debug("API response: %s", Redacted(reply))
        if reply.get("err"):
            raise HomeAssistantError(f"API Request Error: {reply.get('msg') or reply.get('err')}")
        return reply

    def is_opening(self) -> bool:
        """Current state of gate is opening."""
        
        return True if (self.next_open > datetime.now()) else False

    def is_closing(self) -> bool:
        """Current state of gate is closing."""
        
        return True if (self.next_closed > datetime.now() and self.next_closing < datetime.now()) else False

    def is_closed(self) -> bool:
        """Current state of gate is open."""

        return False if (self.next_closed > datetime.now()) else True

    async def open_gate(self) -> Any:
        """Open Palgate device."""

        reply = await self._api_request(self._open_url())
        self.next_open    = datetime.now() + timedelta(seconds=self.seconds_to_open)
        self.next_closing = datetime.now() + timedelta(seconds=(self.seconds_to_open + self.seconds_open))
        self.next_closed  = datetime.now() + timedelta(seconds=(self.seconds_to_open + self.seconds_open + self.seconds_to_close))
        return reply

    async def invert_gate(self) -> Any:
        """Trigger the Palgate device again during open"""

        if self.allow_invert_as_stop and self.is_opening():
            reply = await self._api_request(self._open_url())
            self.next_open = self.next_closing = datetime.now()
            self.next_closed  = datetime.now() + timedelta(seconds=self.seconds_to_close)  # Best guess
            return reply

    async def get_device_data(self) -> dict:
        """Fetch full device data from the API."""
        device_id, _ = self._parsed_device_id()
        url = f"{BASE_URL}/device/{device_id}"
        data = await self._api_request(url)
        return data.get("device", data)
        
    async def get_relay_mode(self) -> str:
        device_id, output_num = self._parsed_device_id()

        device = await self.get_device_data()

        self.relay_mode_permitted = bool(device.get(f"output{output_num}Latch", False))
        self.is_admin       = bool(device.get("admin", False))
        self.relay_latched  = bool(device.get(f"output{output_num}LatchStatus", False))
        self.relay_disabled = bool(device.get(f"output{output_num}Disabled",    False))
        return RELAY_MODES_INVERSE[(self.relay_latched, self.relay_disabled)]

    async def _send_relay_flags(self, latch: bool, dsbl: bool | None = None) -> None:
        """Send relay flags the way the Palgate app does.

        The app's latch action (long press on the gate) sends the latch flag
        only. Its Manager Options action (Normal / NC / NO) sends both.
        """

        device_id, output_num = self._parsed_device_id()
        url = f"{self._open_url()}&output{output_num}LatchStatus={str(latch).lower()}"
        if dsbl is not None:
            url += f"&output{output_num}Disabled={str(dsbl).lower()}"
        await self._api_request(url)

    async def set_relay_mode(self, mode: str) -> None:
        """Set the output relay mode. mode must be a key in RELAY_MODES.

        Only an administrator can lock (disable) the relay or change a locked one.
        The server silently ignores the disable flag from other users, so refuse
        here rather than latch the gate when a disable is asked for.
        """

        latch, dsbl = RELAY_MODES[mode]
        if not self.is_admin:
            if dsbl:
                raise HomeAssistantError("Only a gate administrator can lock the relay")
            if self.relay_disabled:
                raise HomeAssistantError("The gate relay is disabled by a gate administrator")

        if dsbl or self.relay_disabled:
            # Lock or release: the Manager Options action. Standard app does not allow
            # latch directly from disabled, so a latch from disabled is a release first.
            await self._send_relay_flags(latch and dsbl, dsbl)
            if latch and not dsbl:
                await self._send_relay_flags(True)
        else:
            await self._send_relay_flags(latch)

    # ------------------------------------------------------------------
    # User management
    # ------------------------------------------------------------------

    async def get_users_page(self, skip: int = 0, limit: int = 50) -> dict:
        """Fetch one page of authorized users. Returns raw response dict."""
        device_id, _ = self._parsed_device_id()
        url = f"{BASE_URL}/device/{device_id}/users-v2?skip={skip}&limit={limit}"
        return await self._api_request(url)

    async def get_user(self, phone: str) -> dict:
        """Fetch a single user by E.164 phone number. Returns raw user dict."""
        device_id, _ = self._parsed_device_id()
        url  = f"{BASE_URL}/device/{device_id}/user?pn={phone}"
        data = await self._api_request(url)
        user = data.get("user")
        if not user:
            raise HomeAssistantError(f"User {phone} not found on this device")
        return user

    async def add_user(self, phone: str, settings: dict | None = None) -> dict:
        """Add a new authorized user. phone is E.164 and serves as the user ID."""
        device_id, _ = self._parsed_device_id()
        url  = f"{BASE_URL}/device/{device_id}/user"
        body = {"id": phone, **(settings or {})}
        return await self._api_post(url, body)

    async def remove_user(self, phone: str) -> dict:
        """Remove an authorized user by E.164 phone number."""
        device_id, _ = self._parsed_device_id()
        url = f"{BASE_URL}/device/{device_id}/user?pn={phone}"
        return await self._api_delete(url)

    async def set_user_settings(self, phone: str, settings: dict | None = None) -> dict:
        """Update settings for an existing user. phone is E.164 and serves as the user ID."""
        device_id, _ = self._parsed_device_id()
        url  = f"{BASE_URL}/device/{device_id}/user"
        body = {"id": phone, **(settings or {})}
        return await self._api_put(url, body)

    async def get_device_log(self) -> dict:
        """Fetch the gate access log for this device."""
        device_id, _ = self._parsed_device_id()
        url = f"{BASE_URL}/user/log?id={device_id}"
        return await self._api_request(url)