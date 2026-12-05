"""Bluetooth coordinator for BSL battery loggers."""

from __future__ import annotations

import asyncio
import logging

from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak_retry_connector import BleakClientWithServiceCache
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .bluetooth import (
    BSLBluetoothError,
    BSLConnectionError,
    BSLDeviceNotFound,
    BSLNotSupported,
    async_connect,
    async_disconnect,
    async_subscribe,
)
from .const import (
    DOMAIN,
    MAX_RECONNECT_DELAY,
    MIN_RECONNECT_DELAY,
)
from .parser import JSONStreamParser
from .state import BSLState

_LOGGER = logging.getLogger(__name__)


class BSLDataUpdateCoordinator(DataUpdateCoordinator[BSLState]):
    """Keep one Bluetooth connection per BSL logger and push updates."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        address: str,
        name: str,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{address}",
            update_interval=None,
        )
        self.entry = entry
        self.address = address
        self.device_name = name
        self.state = BSLState()
        self.data = self.state
        self.parser = JSONStreamParser()
        self._client: BleakClientWithServiceCache | None = None
        self._connected = False
        self._connect_task: asyncio.Task[None] | None = None
        self._disconnect_event = asyncio.Event()
        self._shutdown = False
        self._backoff = MIN_RECONNECT_DELAY
        self._last_error: str | None = None
        self._serial_registered = False
        self._registered_sw_version: str | None = None

    @property
    def connected(self) -> bool:
        """Return whether the logger is currently connected."""
        return self._connected

    @property
    def last_error(self) -> str | None:
        """Return the last connection error, if any."""
        return self._last_error

    async def async_start(self) -> None:
        """Start the background connection loop."""
        if self._connect_task is not None:
            return
        self._shutdown = False
        self._connect_task = self.hass.async_create_task(
            self._async_connection_loop(),
            f"{DOMAIN} {self.address} connection",
        )

    async def async_shutdown(self) -> None:
        """Stop the connection loop and disconnect."""
        self._shutdown = True
        task = self._connect_task
        self._connect_task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        await self._async_cleanup_client()
        self._set_disconnected()
        await super().async_shutdown()

    async def _async_connection_loop(self) -> None:
        while not self._shutdown:
            try:
                await self._async_connect_and_listen()
            except asyncio.CancelledError:
                raise
            except BSLDeviceNotFound as err:
                self._set_error(str(err))
            except BSLNotSupported as err:
                self._set_error(str(err))
            except BSLConnectionError as err:
                self._set_error(str(err))
            except BSLBluetoothError as err:
                self._set_error(str(err))
            except Exception as err:
                _LOGGER.exception("Unexpected BSL Bluetooth error for %s", self.address)
                self._set_error(str(err))
            finally:
                await self._async_cleanup_client()
                self._set_disconnected()

            if self._shutdown:
                break

            delay = self._backoff
            self._backoff = min(self._backoff * 2, MAX_RECONNECT_DELAY)
            _LOGGER.debug(
                "Reconnecting to %s in %s seconds",
                self.address,
                delay,
            )
            try:
                await asyncio.sleep(delay)
            except asyncio.CancelledError:
                raise

    async def _async_connect_and_listen(self) -> None:
        self._disconnect_event.clear()
        client, characteristic = await async_connect(
            self.hass,
            self.address,
            self.device_name,
            self._handle_disconnect,
        )
        self._client = client

        try:
            await async_subscribe(client, characteristic, self._handle_notification)
        except Exception:
            await self._async_cleanup_client()
            raise

        self._connected = True
        self._last_error = None
        self._backoff = MIN_RECONNECT_DELAY
        self.parser.reset_buffer()
        _LOGGER.debug("Connected and subscribed to %s; waiting for notifications", self.address)
        self.async_set_updated_data(self.state)

        await self._disconnect_event.wait()

        if not self._shutdown:
            raise BSLConnectionError("Bluetooth connection lost")

    async def _async_cleanup_client(self) -> None:
        client = self._client
        self._client = None
        if client is not None:
            await async_disconnect(client)

    def _set_error(self, error: str) -> None:
        self._last_error = error
        _LOGGER.warning("BSL Bluetooth error for %s: %s", self.address, error)

    def _set_disconnected(self) -> None:
        self._connected = False
        if self._shutdown:
            return
        self.async_set_updated_data(self.state)

    @callback
    def _handle_disconnect(self, client: BleakClientWithServiceCache) -> None:
        if self._client is not client:
            return
        self._connected = False
        self.parser.reset_buffer()
        self._disconnect_event.set()
        self._set_disconnected()

    @callback
    def _handle_notification(
        self,
        characteristic: BleakGATTCharacteristic,
        data: bytearray,
    ) -> None:
        _LOGGER.debug(
            "Notification from %s on %s: %d bytes: %r",
            self.address,
            characteristic.uuid,
            len(data),
            bytes(data[:200]),
        )

        packets = self.parser.feed(data)
        if not packets:
            _LOGGER.debug(
                "No complete JSON packet from %s yet (buffer=%d bytes)",
                self.address,
                self.parser.buffer_size,
            )
            return

        for packet in packets:
            self.state.ingest(packet)

        _LOGGER.debug(
            "Parsed %d packet(s) from %s: %s",
            len(packets),
            self.address,
            [packet.identifier for packet in packets],
        )
        self._maybe_register_device_info()
        self.async_set_updated_data(self.state)

    @callback
    def _maybe_register_device_info(self) -> None:
        serial = self.state.gateway_serial
        sw_version = self.state.firmware_version
        update_serial = bool(serial) and not self._serial_registered
        update_version = sw_version is not None and sw_version != self._registered_sw_version
        if not update_serial and not update_version:
            return

        registry = dr.async_get(self.hass)
        device = registry.async_get_device(identifiers={(DOMAIN, self.address)})
        if device is None:
            return

        changes: dict[str, str] = {}
        if update_serial and serial:
            changes["serial_number"] = serial
        if update_version and sw_version:
            changes["sw_version"] = sw_version
        registry.async_update_device(device.id, **changes)
        if update_serial:
            self._serial_registered = True
        if update_version:
            self._registered_sw_version = sw_version
