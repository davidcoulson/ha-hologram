"""Data usage and status of Hologram SIMs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_API_KEY, Platform
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import hot_reload
from .api import HologramClient
from .const import DOMAIN
from .coordinator import HologramCoordinator

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.device_registry import DeviceEntry

    from .coordinator import HologramConfigEntry

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.DEVICE_TRACKER,
    Platform.SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: HologramConfigEntry) -> bool:
    """Set up a Hologram account."""
    hot_reload.async_register(hass)
    client = HologramClient(async_get_clientsession(hass), entry.data[CONF_API_KEY])
    coordinator = HologramCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await hot_reload.async_setup_entry_done(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HologramConfigEntry) -> bool:
    """Unload a Hologram account."""
    if ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hot_reload.unload_entry_done(hass, entry)
    return ok


async def async_remove_config_entry_device(
    _hass: HomeAssistant, entry: HologramConfigEntry, device: DeviceEntry
) -> bool:
    """Let the user delete a SIM that is no longer in the account."""
    return entry.state is ConfigEntryState.LOADED and not any(
        domain == DOMAIN and sim_id in entry.runtime_data.data
        for domain, sim_id in device.identifiers
    )
