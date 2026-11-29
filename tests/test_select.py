"""Select entity tests."""

import logging
import re
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.palgate import redact
from custom_components.palgate.select import PalgateRelayModeSelect


# The tag's hex digits depend on the key, so run over several keys: for some
# of them the tag happens to start with a digit that also appears in ":2".
@pytest.mark.parametrize("key", [f"k{i}".encode() for i in range(16)])
async def test_relay_mode_error_log_does_not_leak_the_device_id(
    caplog, monkeypatch, key
):
    """The error log names the gate by tag, never by its controller id."""
    monkeypatch.setattr(redact, "_REDACT_KEY", key)
    api = MagicMock()
    api.get_relay_mode = AsyncMock(side_effect=HomeAssistantError("boom"))
    entity = PalgateRelayModeSelect(api, "GATEXYZ789:2")

    with caplog.at_level(logging.ERROR, logger="custom_components.palgate"):
        await entity.async_update()

    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "GATEXYZ789" not in logged
    # Tag, then the output number outside it, then the error text
    assert re.search(r"relay mode for <redacted:[0-9a-f]{6}>:2: boom", logged)
    assert entity.available is False
