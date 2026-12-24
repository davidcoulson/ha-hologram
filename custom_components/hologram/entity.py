"""Base entity: one device per SIM."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HologramCoordinator

if TYPE_CHECKING:
    from homeassistant.helpers.entity import EntityDescription

    from .api import Sim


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
