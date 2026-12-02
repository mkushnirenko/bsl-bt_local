"""Bluetooth helpers for BSL battery loggers."""

from __future__ import annotations

import logging
from collections.abc import Callable

from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_ble_device_from_address,
)
from homeassistant.core import HomeAssistant

from .const import (
    ADVERTISED_SERVICE_UUIDS,
    CHARACTERISTIC_UUID_DATA,
    CONNECT_TIMEOUT,
    LOCAL_NAME_PREFIX,
    SERVICE_UUID_DATA,
)

_LOGGER = logging.getLogger(__name__)


class BSLBluetoothError(Exception):
    """Base error for BSL Bluetooth operations."""


class BSLDeviceNotFound(BSLBluetoothError):
    """The Bluetooth device could not be located."""


class BSLConnectionError(BSLBluetoothError):
    """The Bluetooth connection failed."""


class BSLNotSupported(BSLBluetoothError):
    """The device does not expose the expected BSL service."""


class BSLNotifyError(BSLBluetoothError):
    """Subscribing to notifications failed."""


def normalize_address(address: str) -> str:
    """Normalize a Bluetooth address for comparisons."""
    return address.strip().upper()


def is_supported_service_info(info: BluetoothServiceInfoBleak) -> bool:
    """Return True if advertisement data looks like a BSL logger."""
    service_uuids = {uuid.lower() for uuid in (info.service_uuids or [])}
    if service_uuids.intersection(ADVERTISED_SERVICE_UUIDS):
        return True
    name = (info.name or "").strip().lower()
    return name.startswith(LOCAL_NAME_PREFIX)


def find_data_characteristic(
    client: BleakClientWithServiceCache,
) -> BleakGATTCharacteristic | None:
    """Locate the BSL data characteristic on a connected client."""
    services = client.services
    if services is None:
        return None
    for service in services:
        if service.uuid.lower() != SERVICE_UUID_DATA:
            continue
        for characteristic in service.characteristics:
            if characteristic.uuid.lower() == CHARACTERISTIC_UUID_DATA:
                return characteristic
    return None


async def async_disconnect(client: BleakClientWithServiceCache) -> None:
    """Disconnect a client without raising."""
    try:
        await client.disconnect()
    except Exception:
        _LOGGER.debug("Error while disconnecting BSL client", exc_info=True)


async def async_connect(
    hass: HomeAssistant,
    address: str,
    name: str,
    disconnected_callback: Callable[[BleakClientWithServiceCache], None],
) -> tuple[BleakClientWithServiceCache, BleakGATTCharacteristic]:
    """Connect to a BSL logger and return the client and data characteristic."""
    _LOGGER.debug("Looking up connectable BLE device %s", address)
    device = async_ble_device_from_address(hass, address, connectable=True)
    if device is None:
        _LOGGER.debug("No connectable BLE device found for %s", address)
        raise BSLDeviceNotFound(f"Bluetooth device {address} was not found")

    _LOGGER.debug("Connecting to BSL device %s (%s)", address, name)
    try:
        client = await establish_connection(
            BleakClientWithServiceCache,
            device,
            name,
            disconnected_callback=disconnected_callback,
            max_attempts=1,
            use_services_cache=True,
            timeout=CONNECT_TIMEOUT,
        )
    except Exception as err:
        _LOGGER.debug("BLE connection to %s failed", address, exc_info=True)
        raise BSLConnectionError(f"Could not connect to {address}: {err}") from err

    _LOGGER.debug("Connected to BSL device %s", address)
    characteristic = find_data_characteristic(client)
    if characteristic is None:
        _LOGGER.debug("Characteristic %s not found on %s", CHARACTERISTIC_UUID_DATA, address)
        await async_disconnect(client)
        raise BSLNotSupported(f"Characteristic {CHARACTERISTIC_UUID_DATA} not found on {address}")

    return client, characteristic


async def async_subscribe(
    client: BleakClientWithServiceCache,
    characteristic: BleakGATTCharacteristic,
    callback: Callable[[BleakGATTCharacteristic, bytearray], None],
) -> None:
    """Subscribe to BSL data notifications."""
    _LOGGER.debug("Subscribing to notifications on %s", characteristic.uuid)
    try:
        await client.start_notify(characteristic, callback)
    except Exception as err:
        _LOGGER.debug("Failed to subscribe to %s", characteristic.uuid, exc_info=True)
        raise BSLNotifyError(f"Could not subscribe to {CHARACTERISTIC_UUID_DATA}: {err}") from err
    _LOGGER.debug("Subscribed to notifications on %s", characteristic.uuid)


async def async_validate_device(
    hass: HomeAssistant,
    address: str,
    name: str,
) -> None:
    """Validate that a device can be connected to and exposes the BSL service."""
    _LOGGER.debug("Validating BSL device %s (%s)", address, name)
    client, _ = await async_connect(hass, address, name, lambda _client: None)
    await async_disconnect(client)
    _LOGGER.debug("Validation succeeded for BSL device %s", address)
