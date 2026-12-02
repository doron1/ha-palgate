"""Relay mode: latch (any permitted user) and lock (administrator only)."""

from unittest.mock import AsyncMock

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.palgate.api import RELAY_MODES, PalgateApiClient
from custom_components.palgate.select import PalgateRelayModeSelect


def _api(latch_status=False, disabled=False, admin=False, permitted=True):
    """A client whose controller reports the given flags, and records requests."""
    api = PalgateApiClient("GATE123:1", "tok", 1, "+100", 5, 5, 5, False)
    api.flags = {
        "admin": admin,
        "output1Latch": permitted,
        "output1LatchStatus": latch_status,
        "output1Disabled": disabled,
    }
    api.get_device_data = AsyncMock(side_effect=lambda: dict(api.flags))
    api._api_request = AsyncMock()
    return api


def _entity(api):
    entity = PalgateRelayModeSelect(api, "GATE123:1")
    entity.async_write_ha_state = lambda: None
    return entity


def _sent(api):
    return api._api_request.await_args.args[0]


@pytest.mark.parametrize(
    ("latch_status", "disabled", "mode"),
    [
        (False, False, "normal"),
        (True, False, "latched"),  # a regular user's latch
        (True, True, "hold_open"),  # admin lock NC
        (False, True, "hold_closed"),  # admin lock NO
    ],
)
async def test_get_relay_mode(latch_status, disabled, mode):
    api = _api(latch_status, disabled)
    assert await api.get_relay_mode() == mode
    assert (api.relay_latched, api.relay_disabled) == (latch_status, disabled)


async def test_missing_flags_read_as_normal():
    api = _api()
    api.get_device_data = AsyncMock(return_value={})
    assert await api.get_relay_mode() == "normal"
    assert (api.relay_mode_permitted, api.is_admin) == (False, False)


@pytest.mark.parametrize("mode", RELAY_MODES)
async def test_every_mode_reads_back_as_itself(mode):
    latch, dsbl = RELAY_MODES[mode]
    assert await _api(latch, dsbl, admin=True).get_relay_mode() == mode


# --- what is sent --------------------------------------------------------


NORMAL, LATCHED, NC, NO = (False, False), (True, False), (True, True), (False, True)


def _requests(api):
    """Flags of each request sent, as the part of the URL after outputNum."""
    return [c.args[0].split("outputNum=1&")[1] for c in api._api_request.await_args_list]


@pytest.mark.parametrize(
    ("start", "mode", "expected"),
    [
        # A latch is the app's long press: the latch flag alone
        (NORMAL, "latched", ["output1LatchStatus=true"]),
        (LATCHED, "normal", ["output1LatchStatus=false"]),
        (NORMAL, "normal", ["output1LatchStatus=false"]),
        # A lock, or leaving one, is the app's Manager Options: both flags
        (NORMAL, "hold_open", ["output1LatchStatus=true&output1Disabled=true"]),
        (NORMAL, "hold_closed", ["output1LatchStatus=false&output1Disabled=true"]),
        (LATCHED, "hold_open", ["output1LatchStatus=true&output1Disabled=true"]),
        (LATCHED, "hold_closed", ["output1LatchStatus=false&output1Disabled=true"]),
        (NC, "normal", ["output1LatchStatus=false&output1Disabled=false"]),
        (NO, "normal", ["output1LatchStatus=false&output1Disabled=false"]),
        (NC, "hold_closed", ["output1LatchStatus=false&output1Disabled=true"]),
        (NO, "hold_open", ["output1LatchStatus=true&output1Disabled=true"]),
        # The lock call cannot say "latched, not locked": release, then latch
        (
            NC,
            "latched",
            [
                "output1LatchStatus=false&output1Disabled=false",
                "output1LatchStatus=true",
            ],
        ),
        (
            NO,
            "latched",
            [
                "output1LatchStatus=false&output1Disabled=false",
                "output1LatchStatus=true",
            ],
        ),
    ],
)
async def test_admin_requests_are_the_ones_the_app_sends(start, mode, expected):
    api = _api(*start, admin=True)
    await api.get_relay_mode()
    await api.set_relay_mode(mode)
    assert _requests(api) == expected


@pytest.mark.parametrize(("mode", "value"), [("latched", "true"), ("normal", "false")])
async def test_regular_user_sends_only_the_latch(mode, value):
    """The server ignores the lock flag from non-admins; do not send it."""
    api = _api(latch_status=(mode == "normal"))
    await api.get_relay_mode()
    await api.set_relay_mode(mode)
    assert _sent(api).endswith(f"&output1LatchStatus={value}")
    assert "Disabled" not in _sent(api)


@pytest.mark.parametrize("mode", ["hold_open", "hold_closed"])
async def test_regular_user_cannot_lock(mode):
    """Never turn a lock request into a silent latch (issue 40)."""
    api = _api()
    await api.get_relay_mode()
    with pytest.raises(HomeAssistantError, match="administrator"):
        await api.set_relay_mode(mode)
    api._api_request.assert_not_awaited()


@pytest.mark.parametrize("mode", ["normal", "latched"])
@pytest.mark.parametrize("locked", [(True, True), (False, True)])
async def test_regular_user_cannot_change_an_admin_lock(mode, locked):
    api = _api(*locked)
    await api.get_relay_mode()
    with pytest.raises(HomeAssistantError, match="disabled"):
        await api.set_relay_mode(mode)
    api._api_request.assert_not_awaited()


async def test_admin_can_release_a_lock():
    api = _api(True, True, admin=True)
    await api.get_relay_mode()
    await api.set_relay_mode("normal")
    api._api_request.assert_awaited_once()


# --- the select entity ---------------------------------------------------


async def test_options_for_an_admin():
    entity = _entity(_api(admin=True))
    await entity.async_update()
    assert entity.options == ["normal", "latched", "hold_open", "hold_closed"]


async def test_options_for_a_regular_user():
    entity = _entity(_api())
    await entity.async_update()
    assert entity.options == ["normal", "latched"]


@pytest.mark.parametrize(("flags", "shown"), [((True, True), "hold_open"), ((False, True), "hold_closed")])
async def test_a_lock_stays_visible_to_a_regular_user(flags, shown):
    entity = _entity(_api(*flags))
    await entity.async_update()
    assert entity.current_option == shown
    assert shown in entity.options
    assert entity.state == shown  # HA shows no state for an option not listed


async def test_unavailable_without_the_latch_permission():
    entity = _entity(_api(permitted=False))
    await entity.async_update()
    assert entity.available is False


async def test_latch_shows_as_latched_not_normal():
    """Issue 40: the refresh right after selecting must keep the latch."""
    api = _api()
    entity = _entity(api)
    await entity.async_update()

    api.flags["output1LatchStatus"] = True  # what the controller does
    await entity.async_select_option("latched")
    assert entity.current_option == "latched"


async def test_latch_can_be_released_by_a_regular_user():
    api = _api(latch_status=True)
    entity = _entity(api)
    await entity.async_update()
    assert entity.current_option == "latched"

    api.flags["output1LatchStatus"] = False
    await entity.async_select_option("normal")
    assert entity.current_option == "normal"
    assert _sent(api).endswith("&output1LatchStatus=false")


async def test_a_mode_the_controller_did_not_apply_is_reported():
    api = _api()  # the controller ignores the request: flags stay as they are
    entity = _entity(api)
    await entity.async_update()
    with pytest.raises(HomeAssistantError, match="normal, not latched"):
        await entity.async_select_option("latched")
    assert entity.current_option == "normal"  # the truth, not what was asked


async def test_failure_to_read_back_is_reported():
    api = _api()
    entity = _entity(api)
    await entity.async_update()
    api.get_device_data = AsyncMock(side_effect=HomeAssistantError("boom"))
    with pytest.raises(HomeAssistantError, match="Could not verify"):
        await entity.async_select_option("latched")
    assert entity.available is False


async def test_attributes_expose_the_flags():
    entity = _entity(_api(True, False, admin=True))
    await entity.async_update()
    assert entity.extra_state_attributes == {
        "isadmin": True,
        "latch_permitted": True,
        "latch_status": True,
        "disabled": False,
    }
