"""Relay mode through Home Assistant's real select service.

The Palgate cloud is replaced by a small fake controller behind the HTTP mock,
so the real integration setup, entity and service handling run. The fake
follows what was observed on real gates: only an administrator can set the
"disabled" flag (the server ignores it from anyone else), a regular user can
not change a locked relay, and the device data reports the resulting flags.
"""

import re
from urllib.parse import parse_qs

import pytest
from homeassistant.const import CONF_DEVICE_ID, CONF_TOKEN
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)

from custom_components.palgate.const import (
    CONF_ADVANCED,
    CONF_GATE_NAME,
    CONF_PHONE_NUMBER,
    CONF_TOKEN_TYPE,
    DOMAIN,
)

SELECT = "select.gate_relay_mode"


class FakeController:
    def __init__(self, admin, latched=False, disabled=False):
        self.requests = []
        self.admin = admin
        self.latched = latched
        self.disabled = disabled

    async def __call__(self, method, url, data):
        if "/open-gate" not in url.path:
            return AiohttpClientMockResponse(method, url, json=self._device())
        self.requests.append(url.query_string.split("outputNum=1&")[-1])
        query = {k: v[0] == "true" for k, v in parse_qs(url.query_string).items()
                 if v[0] in ("true", "false")}
        if "output1LatchStatus" in query and (self.admin or not self.disabled):
            self.latched = query["output1LatchStatus"]
            if self.admin and "output1Disabled" in query:
                self.disabled = query["output1Disabled"]
        return AiohttpClientMockResponse(
            method, url, json={"status": "ok", "msg": "Gate status updated"}
        )

    def _device(self):
        return {
            "status": "ok",
            "device": {
                "admin": self.admin,
                "output1Latch": True,
                "output1LatchStatus": self.latched,
                "output1Disabled": self.disabled,
            },
        }


async def _setup(hass, aioclient_mock, controller):
    aioclient_mock.get(re.compile(".*"), side_effect=controller)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=3,
        unique_id="GATE1",
        data={
            CONF_DEVICE_ID: "GATE1",
            CONF_GATE_NAME: "Gate",
            CONF_PHONE_NUMBER: "972501234567",
            CONF_TOKEN: "00" * 16,
            CONF_TOKEN_TYPE: 1,
            CONF_ADVANCED: {
                "seconds_to_open": 5,
                "seconds_open": 5,
                "seconds_to_close": 5,
                "allow_invert_as_stop": False,
            },
        },
    )
    entry.add_to_hass(hass)
    # The select entity is disabled by default; enable it up front
    er.async_get(hass).async_get_or_create(
        "select", DOMAIN, "GATE1_relay_mode",
        config_entry=entry, suggested_object_id="gate_relay_mode", disabled_by=None,
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _select(hass, option):
    await hass.services.async_call(
        "select", "select_option", {"entity_id": SELECT, "option": option}, blocking=True
    )


async def test_regular_user_latches_and_releases(hass, aioclient_mock):
    """Issue 40: the state right after the call must be latched, not normal."""
    controller = FakeController(admin=False)
    await _setup(hass, aioclient_mock, controller)
    assert hass.states.get(SELECT).state == "normal"

    await _select(hass, "latched")
    assert controller.latched is True
    assert hass.states.get(SELECT).state == "latched"

    await _select(hass, "normal")
    assert controller.latched is False
    assert hass.states.get(SELECT).state == "normal"


async def test_regular_user_cannot_lock(hass, aioclient_mock):
    controller = FakeController(admin=False)
    await _setup(hass, aioclient_mock, controller)
    with pytest.raises(HomeAssistantError):
        await _select(hass, "hold_open")
    assert controller.latched is False
    assert hass.states.get(SELECT).state == "normal"


async def test_regular_user_sees_but_cannot_change_an_admin_lock(hass, aioclient_mock):
    controller = FakeController(admin=False, latched=True, disabled=True)
    await _setup(hass, aioclient_mock, controller)
    assert hass.states.get(SELECT).state == "hold_open"

    with pytest.raises(HomeAssistantError, match="disabled"):
        await _select(hass, "normal")
    assert hass.states.get(SELECT).state == "hold_open"


@pytest.mark.parametrize("lock", ["hold_open", "hold_closed"])
async def test_admin_locks_and_releases(hass, aioclient_mock, lock):
    controller = FakeController(admin=True)
    await _setup(hass, aioclient_mock, controller)

    await _select(hass, lock)
    assert hass.states.get(SELECT).state == lock
    assert controller.disabled is True

    await _select(hass, "normal")
    assert hass.states.get(SELECT).state == "normal"
    assert (controller.latched, controller.disabled) == (False, False)


async def test_admin_moves_from_a_lock_to_a_latch(hass, aioclient_mock):
    """Two steps, as the app would: release the lock, then latch."""
    controller = FakeController(admin=True, latched=True, disabled=True)
    await _setup(hass, aioclient_mock, controller)
    assert hass.states.get(SELECT).state == "hold_open"

    await _select(hass, "latched")
    assert (controller.latched, controller.disabled) == (True, False)
    assert hass.states.get(SELECT).state == "latched"
    assert controller.requests == [
        "output1LatchStatus=false&output1Disabled=false",
        "output1LatchStatus=true",
    ]


async def test_admin_can_latch(hass, aioclient_mock):
    controller = FakeController(admin=True)
    await _setup(hass, aioclient_mock, controller)
    await _select(hass, "latched")
    assert (controller.latched, controller.disabled) == (True, False)
    assert hass.states.get(SELECT).state == "latched"
    assert controller.requests == ["output1LatchStatus=true"]  # like the app


async def test_a_change_the_controller_ignores_is_reported(hass, aioclient_mock):
    """If the controller does not apply the mode, say so instead of showing it."""
    controller = FakeController(admin=False)
    await _setup(hass, aioclient_mock, controller)
    controller.disabled = True  # an admin locks the gate behind our back
    controller.latched = True
    # Our view is stale (normal, not admin-locked), so the request goes out
    with pytest.raises(HomeAssistantError, match="hold_open, not latched"):
        await _select(hass, "latched")
    assert hass.states.get(SELECT).state == "hold_open"
