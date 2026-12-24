"""Base entity: one device per SIM."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HologramCoordinator

if TYPE_CHECKING:
    from collections.abc import Iterable

    from homeassistant.helpers.entity import EntityDescription
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .api import Sim
    from .coordinator import HologramConfigEntry


def add_sim_entities(
    entry: HologramConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    entity_class: type[HologramEntity],
    descriptions: Iterable[EntityDescription],
) -> None:
    """Add entities for the SIMs there are, and for new ones as they appear."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new_sims() -> None:
        new = coordinator.data.keys() - known
        known.update(new)
        async_add_entities(
            entity_class(coordinator, sim_id, description)
            for sim_id in new
            for description in descriptions
        )

    add_new_sims()
    entry.async_on_unload(coordinator.async_add_listener(add_new_sims))


class HologramEntity(CoordinatorEntity[HologramCoordinator]):
    """An entity of one SIM."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: HologramCoordinator,
        sim_id: str,
        description: EntityDescription,
    ) -> None:
        """Attach the entity to its SIM's device."""
        super().__init__(coordinator)
        self.entity_description = description
        self._sim_id = sim_id
        self._attr_unique_id = f"{sim_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, sim_id)},
            name=self.sim.name,
            manufacturer="Hologram",
            model="SIM",
            serial_number=self.sim.iccid,
            configuration_url="https://dashboard.hologram.io",
        )

    @property
    def sim(self) -> Sim:
        """Return the SIM's latest data."""
        return self.coordinator.data[self._sim_id]

    @property
    def available(self) -> bool:
        """Return False when the SIM has left the account."""
        return super().available and self._sim_id in self.coordinator.data
