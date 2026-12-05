"""Binary sensor entities for BSL-BT Local."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import ALARM_FLAG_KEYS
from .coordinator import BSLDataUpdateCoordinator
from .entity import BSLDeviceEntity


@dataclass(frozen=True, kw_only=True)
class BSLBinarySensorEntityDescription(BinarySensorEntityDescription):
    """Binary sensor description with a value getter."""

    value_fn: Callable[[BSLDataUpdateCoordinator], bool | None]
    attributes_fn: Callable[[BSLDataUpdateCoordinator], dict[str, Any]] | None = None
    always_available: bool = False


def _charge_mos_attributes(
    coordinator: BSLDataUpdateCoordinator,
) -> dict[str, Any]:
    return {"raw_value": coordinator.state.mos.get("chargeSw")}


def _discharge_mos_attributes(
    coordinator: BSLDataUpdateCoordinator,
) -> dict[str, Any]:
    return {"raw_value": coordinator.state.mos.get("dischargeSw")}


_PROBLEM_FLAGS = frozenset(
    {
        "ConnectLineFault",
        "HarnessFault",
        "TempComm",
        "HeatingFault",
        "TempWarning",
        "TempSensorFault",
        "FanFault",
        "HighVolLock",
    }
)
_RUNNING_FLAGS = frozenset({"FanState"})
_DISABLED_BY_DEFAULT_FLAGS = frozenset({"LTC6803_3", "LTC6803_4", "LTC6803_5"})
_FLAG_ICONS = {
    "RelayState": "mdi:electric-switch",
    "EquilibriumState": "mdi:scale-balance",
    "LTC6803_3": "mdi:chip",
    "LTC6803_4": "mdi:chip",
    "LTC6803_5": "mdi:chip",
}


def _flag_descriptions() -> tuple[BSLBinarySensorEntityDescription, ...]:
    descriptions: list[BSLBinarySensorEntityDescription] = []
    for flag in ALARM_FLAG_KEYS:
        if flag in _PROBLEM_FLAGS:
            device_class = BinarySensorDeviceClass.PROBLEM
        elif flag in _RUNNING_FLAGS:
            device_class = BinarySensorDeviceClass.RUNNING
        else:
            device_class = None
        descriptions.append(
            BSLBinarySensorEntityDescription(
                key=f"flag_{flag.lower()}",
                translation_key=f"flag_{flag.lower()}",
                device_class=device_class,
                entity_category=EntityCategory.DIAGNOSTIC,
                entity_registry_enabled_default=flag not in _DISABLED_BY_DEFAULT_FLAGS,
                icon=_FLAG_ICONS.get(flag),
                value_fn=lambda coordinator, key=flag: coordinator.state.alarm_flag(key),
            )
        )
    return tuple(descriptions)


BINARY_SENSOR_DESCRIPTIONS: tuple[BSLBinarySensorEntityDescription, ...] = (
    BSLBinarySensorEntityDescription(
        key="ble_connection",
        translation_key="ble_connection",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator: coordinator.connected,
        always_available=True,
    ),
    BSLBinarySensorEntityDescription(
        key="charge_mos",
        translation_key="charge_mos",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:battery-charging",
        value_fn=lambda coordinator: coordinator.state.charge_mos,
        attributes_fn=_charge_mos_attributes,
    ),
    BSLBinarySensorEntityDescription(
        key="discharge_mos",
        translation_key="discharge_mos",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:battery-minus",
        value_fn=lambda coordinator: coordinator.state.discharge_mos,
        attributes_fn=_discharge_mos_attributes,
    ),
    *_flag_descriptions(),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up BSL binary sensors from a config entry."""
    coordinator: BSLDataUpdateCoordinator = entry.runtime_data
    async_add_entities(
        [BSLBinarySensor(coordinator, description) for description in BINARY_SENSOR_DESCRIPTIONS]
    )


class BSLBinarySensor(BSLDeviceEntity, BinarySensorEntity):
    """A binary sensor backed by the BSL coordinator state."""

    entity_description: BSLBinarySensorEntityDescription

    def __init__(
        self,
        coordinator: BSLDataUpdateCoordinator,
        description: BSLBinarySensorEntityDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.address}_{description.key}"
        self._attr_translation_key = description.translation_key

    @property
    def available(self) -> bool:
        """Return whether the entity is available."""
        if self.entity_description.always_available:
            return True
        return super().available

    @property
    def is_on(self) -> bool | None:
        """Return the binary sensor state."""
        return self.entity_description.value_fn(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra diagnostic attributes."""
        attributes_fn = self.entity_description.attributes_fn
        if attributes_fn is None:
            return None
        return attributes_fn(self.coordinator)
