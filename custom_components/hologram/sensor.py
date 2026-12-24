"""Sensors of a Hologram SIM."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfInformation
from homeassistant.core import callback

from .entity import HologramEntity

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
    from homeassistant.helpers.typing import StateType

    from .api import Sim
    from .coordinator import HologramConfigEntry

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class HologramSensorDescription(SensorEntityDescription):
    """A sensor and how to read it from a SIM."""

    value_fn: Callable[[Sim], StateType | datetime]


SENSORS = (
    HologramSensorDescription(
        key="data_used",
        translation_key="data_used",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.MEGABYTES,
        suggested_display_precision=2,
        value_fn=lambda sim: sim.usage and sim.usage.data_used,
    ),
    HologramSensorDescription(
        key="last_report",
        translation_key="last_report",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda sim: sim.usage and sim.usage.last_report,
    ),
    HologramSensorDescription(
        key="status",
        translation_key="status",
        value_fn=lambda sim: sim.status,
    ),
    HologramSensorDescription(
        key="network",
        translation_key="network",
        value_fn=lambda sim: sim.network,
    ),
    HologramSensorDescription(
        key="last_connected",
        translation_key="last_connected",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda sim: sim.last_connected,
    ),
    HologramSensorDescription(
        key="billing_period_end",
        translation_key="billing_period_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda sim: sim.usage and sim.usage.billing_period_end,
    ),
)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: HologramConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add sensors for the SIMs there are, and for new ones as they appear."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new_sims() -> None:
        new = coordinator.data.keys() - known
        known.update(new)
        async_add_entities(
            HologramSensor(coordinator, sim_id, description)
            for sim_id in new
            for description in SENSORS
        )

    add_new_sims()
    entry.async_on_unload(coordinator.async_add_listener(add_new_sims))


class HologramSensor(HologramEntity, SensorEntity):
    """A sensor of one SIM."""

    entity_description: HologramSensorDescription

    @property
    def native_value(self) -> StateType | datetime:
        """Return the value from the latest poll."""
        return self.entity_description.value_fn(self.sim)
