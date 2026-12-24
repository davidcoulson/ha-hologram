"""Whether a Hologram SIM is connected."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)

from .entity import HologramEntity, add_sim_entities

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import HologramConfigEntry

PARALLEL_UPDATES = 0

CONNECTED = BinarySensorEntityDescription(
    key="connected",
    translation_key="connected",
    device_class=BinarySensorDeviceClass.CONNECTIVITY,
)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: HologramConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the connection of every SIM."""
    add_sim_entities(entry, async_add_entities, HologramConnected, (CONNECTED,))


class HologramConnected(HologramEntity, BinarySensorEntity):
    """On while a SIM's last data session is still open."""

    @property
    def is_on(self) -> bool | None:
        """Return the state from the latest poll."""
        return self.sim.connected
