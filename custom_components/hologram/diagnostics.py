"""Diagnostics for Hologram."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .coordinator import HologramConfigEntry

TO_REDACT = {
    CONF_API_KEY,
    "sim_id",
    "org_id",
    "device_id",
    "name",
    "iccid",
    "imei",
    "location",
}


async def async_get_config_entry_diagnostics(
    _hass: HomeAssistant, entry: HologramConfigEntry
) -> dict[str, Any]:
    """Return the last poll, without anything that identifies a SIM."""
    # runtime_data is missing when setup failed or the entry is unloaded
    coordinator = getattr(entry, "runtime_data", None)
    sims = [asdict(sim) for sim in coordinator.data.values()] if coordinator else []
    return async_redact_data({"entry": dict(entry.data), "sims": sims}, TO_REDACT)
