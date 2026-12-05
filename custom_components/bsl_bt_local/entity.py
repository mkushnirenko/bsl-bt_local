"""Shared entity base for BSL-BT Local."""

from __future__ import annotations

from homeassistant.helpers.device_registry import (
    CONNECTION_BLUETOOTH,
    DeviceInfo,
)
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import BSLDataUpdateCoordinator


class BSLDeviceEntity(CoordinatorEntity[BSLDataUpdateCoordinator]):
    """Base entity tied to one BSL logger device."""

    _attr_has_entity_name = True

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information for the logger."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.address)},
            connections={(CONNECTION_BLUETOOTH, self.coordinator.address)},
            manufacturer=MANUFACTURER,
            model=MODEL,
            name=self.coordinator.device_name,
            serial_number=self.coordinator.state.gateway_serial,
            sw_version=self.coordinator.state.firmware_version,
        )

    @property
    def available(self) -> bool:
        """Return whether the logger is connected."""
        return self.coordinator.connected
