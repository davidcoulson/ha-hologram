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

from .entity import HologramEntity, add_sim_entities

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
    HologramSensorDescription(
        key="data_limit",
        translation_key="data_limit",
        device_class=SensorDeviceClass.DATA_SIZE,
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.MEGABYTES,
        suggested_display_precision=0,
        value_fn=lambda sim: sim.data_limit,
    ),
    HologramSensorDescription(
        key="radio_type",
        translation_key="radio_type",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda sim: sim.radio_type,
    ),
    HologramSensorDescription(
        key="modem",
        translation_key="modem",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda sim: sim.modem,
    ),
    HologramSensorDescription(
        key="imei",
        translation_key="imei",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda sim: sim.imei,
    ),
)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: HologramConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of every SIM."""
    add_sim_entities(entry, async_add_entities, HologramSensor, SENSORS)


class HologramSensor(HologramEntity, SensorEntity):
    """A sensor of one SIM."""

    entity_description: HologramSensorDescription

    @property
    def native_value(self) -> StateType | datetime:
        """Return the value from the latest poll."""
        return self.entity_description.value_fn(self.sim)
