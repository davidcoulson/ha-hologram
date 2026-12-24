"""Where a Hologram SIM is, roughly."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.device_tracker import (
    TrackerEntity,
    TrackerEntityDescription,
)

from .entity import HologramEntity, add_sim_entities

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import HologramConfigEntry

PARALLEL_UPDATES = 0

LOCATION = TrackerEntityDescription(
    key="location",
    translation_key="location",
    entity_registry_enabled_default=False,
)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: HologramConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the location of every SIM."""
    add_sim_entities(entry, async_add_entities, HologramLocation, (LOCATION,))


class HologramLocation(HologramEntity, TrackerEntity):
    """The approximate location of one SIM."""

    @property
    def latitude(self) -> float | None:
        """Return the latitude from the latest poll."""
        return self.sim.location and self.sim.location.latitude

    @property
    def longitude(self) -> float | None:
        """Return the longitude from the latest poll."""
        return self.sim.location and self.sim.location.longitude

    @property
    def location_accuracy(self) -> float:
        """Return the accuracy in metres."""
        return self.sim.location.accuracy if self.sim.location else 0
