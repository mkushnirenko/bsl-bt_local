"""Sensor entities for BSL-BT Local."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import EXPECTED_CELL_COUNT, EXPECTED_TEMPERATURE_COUNT
from .coordinator import BSLDataUpdateCoordinator
from .entity import BSLDeviceEntity
from .state import BSLState


@dataclass(frozen=True, kw_only=True)
class BSLSensorEntityDescription(SensorEntityDescription):
    """Sensor description with a value getter."""

    value_fn: Callable[[BSLState], Any]
    attributes_fn: Callable[[BSLState], dict[str, Any]] | None = None
    placeholders: dict[str, str] | None = None


def _power_attributes(state: BSLState) -> dict[str, Any]:
    return {"direction": state.power_direction}


def _fault_attributes(state: BSLState) -> dict[str, Any]:
    return {"raw_value": state.fault, "set_bits": state.fault_bits}


def _protection_attributes(state: BSLState) -> dict[str, Any]:
    return {"raw_value": state.protection_raw}


def _balance_attributes(state: BSLState) -> dict[str, Any]:
    return {"raw_value": state.balance_raw, "equilibrium_state": state.equilibrium_raw}


def _balance_value(state: BSLState) -> str | None:
    balancing = state.balancing
    if balancing is None:
        return None
    return "balancing" if balancing else "idle"


def _last_packet_attributes(state: BSLState) -> dict[str, Any]:
    return {
        "first_packet_at": (state.first_packet_at.isoformat() if state.first_packet_at else None),
        "last_packet_at": (state.last_packet_at.isoformat() if state.last_packet_at else None),
        "last_identifier": state.last_identifier,
        "gateway_serial": state.gateway_serial,
        "packet_count": state.packet_count,
        "unknown_packet_count": state.unknown_packet_count,
        "unknown_identifiers": dict(state.unknown_identifiers),
        "known_identifiers": dict(state.packet_identifiers),
    }


def _min_cell_attributes(state: BSLState) -> dict[str, Any]:
    return {
        "cell_voltage_mv": state.min_cell_voltage_mv,
        "cell_voltage_v": state.min_cell_voltage_v,
    }


def _max_cell_attributes(state: BSLState) -> dict[str, Any]:
    return {
        "cell_voltage_mv": state.max_cell_voltage_mv,
        "cell_voltage_v": state.max_cell_voltage_v,
    }


def _cell_descriptions() -> tuple[BSLSensorEntityDescription, ...]:
    descriptions: list[BSLSensorEntityDescription] = []
    for index in range(1, EXPECTED_CELL_COUNT + 1):
        descriptions.append(
            BSLSensorEntityDescription(
                key=f"cell_{index:02d}",
                translation_key="cell_voltage",
                placeholders={"number": str(index)},
                device_class=SensorDeviceClass.VOLTAGE,
                state_class=SensorStateClass.MEASUREMENT,
                native_unit_of_measurement=UnitOfElectricPotential.VOLT,
                suggested_display_precision=3,
                icon="mdi:battery-plus-variant",
                value_fn=lambda state, cell=index: state.cell_voltage_v(cell),
            )
        )
    return tuple(descriptions)


def _temperature_descriptions() -> tuple[BSLSensorEntityDescription, ...]:
    descriptions: list[BSLSensorEntityDescription] = []
    for index in range(1, EXPECTED_TEMPERATURE_COUNT + 1):
        descriptions.append(
            BSLSensorEntityDescription(
                key=f"temperature_{index}",
                translation_key="temperature",
                placeholders={"number": str(index)},
                device_class=SensorDeviceClass.TEMPERATURE,
                state_class=SensorStateClass.MEASUREMENT,
                native_unit_of_measurement=UnitOfTemperature.CELSIUS,
                suggested_display_precision=1,
                value_fn=lambda state, sensor=index: state.temperature_c(sensor),
            )
        )
    return tuple(descriptions)


SENSOR_DESCRIPTIONS: tuple[BSLSensorEntityDescription, ...] = (
    BSLSensorEntityDescription(
        key="soc",
        translation_key="soc",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        value_fn=lambda state: state.soc,
    ),
    BSLSensorEntityDescription(
        key="soh",
        translation_key="soh",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        icon="mdi:battery-heart-variant",
        value_fn=lambda state: state.soh,
    ),
    BSLSensorEntityDescription(
        key="voltage",
        translation_key="voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=2,
        value_fn=lambda state: state.voltage_v,
    ),
    BSLSensorEntityDescription(
        key="current",
        translation_key="current",
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        suggested_display_precision=2,
        value_fn=lambda state: state.current_a,
    ),
    BSLSensorEntityDescription(
        key="power",
        translation_key="power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        suggested_display_precision=2,
        value_fn=lambda state: state.power_w,
        attributes_fn=_power_attributes,
    ),
    BSLSensorEntityDescription(
        key="remaining_capacity",
        translation_key="remaining_capacity",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="Ah",
        suggested_display_precision=2,
        icon="mdi:battery-50",
        value_fn=lambda state: state.remaining_capacity_ah,
    ),
    BSLSensorEntityDescription(
        key="full_capacity",
        translation_key="full_capacity",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="Ah",
        suggested_display_precision=2,
        icon="mdi:battery",
        value_fn=lambda state: state.full_capacity_ah,
    ),
    BSLSensorEntityDescription(
        key="board_temperature",
        translation_key="board_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        value_fn=lambda state: state.board_temperature_c,
    ),
    BSLSensorEntityDescription(
        key="environment_temperature",
        translation_key="environment_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        value_fn=lambda state: state.environment_temperature_c,
    ),
    BSLSensorEntityDescription(
        key="min_cell_voltage",
        translation_key="min_cell_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=3,
        icon="mdi:battery-arrow-down-outline",
        value_fn=lambda state: state.min_cell_voltage_v,
        attributes_fn=_min_cell_attributes,
    ),
    BSLSensorEntityDescription(
        key="max_cell_voltage",
        translation_key="max_cell_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=3,
        icon="mdi:battery-arrow-up-outline",
        value_fn=lambda state: state.max_cell_voltage_v,
        attributes_fn=_max_cell_attributes,
    ),
    BSLSensorEntityDescription(
        key="cell_voltage_delta",
        translation_key="cell_voltage_delta",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.MILLIVOLT,
        suggested_display_precision=0,
        icon="mdi:vector-difference",
        value_fn=lambda state: state.cell_voltage_delta_mv,
    ),
    BSLSensorEntityDescription(
        key="min_cell_index",
        translation_key="min_cell_index",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:numeric-1-circle-outline",
        value_fn=lambda state: state.min_cell_index,
    ),
    BSLSensorEntityDescription(
        key="max_cell_index",
        translation_key="max_cell_index",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:numeric-16-circle-outline",
        value_fn=lambda state: state.max_cell_index,
    ),
    BSLSensorEntityDescription(
        key="fault_code",
        translation_key="fault_code",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:alert-circle-outline",
        value_fn=lambda state: state.fault,
        attributes_fn=_fault_attributes,
    ),
    BSLSensorEntityDescription(
        key="protection_state",
        translation_key="protection_state",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:shield-alert-outline",
        value_fn=lambda state: state.protection,
        attributes_fn=_protection_attributes,
    ),
    BSLSensorEntityDescription(
        key="balance_state",
        translation_key="balance_state",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.ENUM,
        options=["idle", "balancing"],
        icon="mdi:scale-balance",
        value_fn=_balance_value,
        attributes_fn=_balance_attributes,
    ),
    BSLSensorEntityDescription(
        key="pack_serial",
        translation_key="pack_serial",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:barcode",
        value_fn=lambda state: state.pack_serial,
    ),
    BSLSensorEntityDescription(
        key="firmware_version",
        translation_key="firmware_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:chip",
        value_fn=lambda state: state.firmware_version,
    ),
    BSLSensorEntityDescription(
        key="inverter_protocol",
        translation_key="inverter_protocol",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:solar-power",
        value_fn=lambda state: state.inverter_protocol,
    ),
    BSLSensorEntityDescription(
        key="last_packet",
        translation_key="last_packet",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:clock-check-outline",
        value_fn=lambda state: state.last_packet_at,
        attributes_fn=_last_packet_attributes,
    ),
    *_cell_descriptions(),
    *_temperature_descriptions(),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up BSL sensors from a config entry."""
    coordinator: BSLDataUpdateCoordinator = entry.runtime_data
    async_add_entities([BSLSensor(coordinator, description) for description in SENSOR_DESCRIPTIONS])


class BSLSensor(BSLDeviceEntity, SensorEntity):
    """A sensor backed by the BSL coordinator state."""

    entity_description: BSLSensorEntityDescription

    def __init__(
        self,
        coordinator: BSLDataUpdateCoordinator,
        description: BSLSensorEntityDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.address}_{description.key}"
        self._attr_translation_key = description.translation_key
        if description.placeholders:
            self._attr_translation_placeholders = dict(description.placeholders)

    @property
    def native_value(self) -> Any:
        """Return the current sensor value."""
        return self.entity_description.value_fn(self.coordinator.state)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra diagnostic attributes."""
        attributes_fn = self.entity_description.attributes_fn
        if attributes_fn is None:
            return None
        return attributes_fn(self.coordinator.state)
