"""Select platform for Palgate relay mode."""

from __future__ import annotations

import logging

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_DEVICE_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import PalgateApiClient
from .const import DOMAIN as PALGATE_DOMAIN
from .const import *
from .redact import Redacted, redact_tag

_LOGGER = logging.getLogger(__name__)

# HA reads this module-level name for the platform's poll interval
SCAN_INTERVAL = SELECT_SCAN_INTERVAL

async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add Palgate mode select entity from a config entry."""

    device_id = entry.data[CONF_DEVICE_ID]

    api = hass.data[PALGATE_DOMAIN][entry.entry_id][DATA_API]

    async_add_entities([PalgateRelayModeSelect(api, device_id)], update_before_add=True)


class PalgateRelayModeSelect(SelectEntity):
    """Select entity for the Palgate output relay mode."""

    _attr_has_entity_name                 = True
    # _attr_icon                            = "mdi:boom-gate-up"
    _attr_entity_registry_enabled_default = False
    translation_key                       = "relay_mode"

    def __init__(
        self,
        api: PalgateApiClient,
        device_id: str,
    ) -> None:
        """Initialize."""
        self.api = api
        self._device_id = device_id
        self._attr_unique_id   = f"{device_id}_relay_mode"
        self._attr_device_info = DeviceInfo(
            identifiers={(PALGATE_DOMAIN, device_id)},
        )
        self._attr_current_option: str | None = None
        self._attr_available: bool = False

    @property
    def options(self) -> list[str]:
        """Modes the user may choose; an administrator also gets the locks."""

        options = [GATE_MODE_NORMAL, GATE_MODE_LATCHED]
        if self.api.is_admin:
            options += [GATE_MODE_LOCKED_OPEN, GATE_MODE_LOCKED_CLOSED]
        # An admin lock must stay visible to a user who cannot set it
        if self._attr_current_option and self._attr_current_option not in options:
            options.append(self._attr_current_option)
        return options

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "isadmin":         self.api.is_admin,
            "latch_permitted": self.api.relay_mode_permitted,
            "latch_status":    self.api.relay_latched,
            "disabled":        self.api.relay_disabled,
        }

    async def async_update(self) -> None:
        """Fetch current relay mode and permission flag from the device."""

        try:
            self._attr_current_option = await self.api.get_relay_mode()
            self._attr_available      = self.api.relay_mode_permitted

        except Exception as exc:
            _LOGGER.error(
                "Failed to fetch relay mode for %s: %s",
                Redacted(self._device_id, redact_tag), exc,
            )
            self._attr_available = False

    async def async_select_option(self, option: str) -> None:
        """Handle user selecting a new relay mode, and check that it took."""
        await self.api.set_relay_mode(option)
        await self.async_update()  # what the controller reports, not what we sent
        self.async_write_ha_state()
        if not self.available:
            raise HomeAssistantError(f"Could not verify relay mode {option}")
        if self._attr_current_option != option:
            raise HomeAssistantError(
                f"Relay mode is {self._attr_current_option}, not {option}"
            )

    @property
    def icon(self) -> str:
        if self._attr_current_option in (GATE_MODE_LOCKED_OPEN, GATE_MODE_LOCKED_CLOSED):
            return "mdi:block-helper"
        return "mdi:boom-gate-up"  # normal / default
