"""Bluetooth coordinator for BSL battery loggers."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak_retry_connector import BleakClientWithServiceCache
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store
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
    STALE_AFTER,
)
from .parser import JSONStreamParser
from .polling import TelemetryPoller
from .state import BSLState

_LOGGER = logging.getLogger(__name__)


def balance_store(hass: HomeAssistant, entry: ConfigEntry) -> Store:
    """Keep the last good readings isolated per logger."""
    return Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.balance")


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
        self.poller = TelemetryPoller(entry.options)
        self._client: BleakClientWithServiceCache | None = None
        self._connected = False
        self._connect_task: asyncio.Task[None] | None = None
        self._disconnect_event = asyncio.Event()
        self._watchdog: asyncio.Timeout | None = None
        self.watchdog_reconnects = 0
        self.last_timeout_at: datetime | None = None
        self._balance_store = balance_store(hass, entry)
        self._shutdown = False
        self._backoff = MIN_RECONNECT_DELAY
        self._last_error: str | None = None
        self._registered_serial: str | None = None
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
        try:
            self.state.restore_balance(await self._balance_store.async_load())
        except HomeAssistantError:
            _LOGGER.warning("Unable to load cached balance readings", exc_info=True)
        self._shutdown = False
        self._connect_task = self.hass.async_create_background_task(
            self._async_connection_loop(),
            f"{DOMAIN} {self.address} connection",
        )

    async def async_shutdown(self) -> None:
        """Stop the connection loop and disconnect."""
        if self._shutdown:
            return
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
        if self.state.balance_history:
            try:
                await self._balance_store.async_save(self.state.balance_snapshot())
            except HomeAssistantError:
                _LOGGER.warning("Unable to save cached balance readings", exc_info=True)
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
        self.parser.reset_buffer()
        self.poller.reset_connection()
        self.state.received_device_info.clear()

        @callback
        def handle_notification(sender: BleakGATTCharacteristic, data: bytearray) -> None:
            # A queued callback from the previous subscription must not feed the new one.
            if self._client is client and not self._disconnect_event.is_set():
                self._handle_notification(sender, data)

        try:
            await async_subscribe(client, characteristic, handle_notification)
        except Exception:
            await self._async_cleanup_client()
            raise

        self._connected = True
        self._last_error = None
        self._backoff = MIN_RECONNECT_DELAY
        _LOGGER.debug("Connected and subscribed to %s; waiting for notifications", self.address)
        self.async_set_updated_data(self.state)

        async def write_request(payload: bytes) -> None:
            if self._shutdown or self._disconnect_event.is_set() or self._client is not client:
                raise BSLConnectionError("Bluetooth disconnected")
            await client.write_gatt_char(characteristic, payload, response=True)

        polling = None
        if "write" in characteristic.properties:
            polling = self.hass.async_create_background_task(
                self.poller.run(write_request, received_info=self.state.received_device_info),
                f"{DOMAIN} {self.address} polling",
            )

        try:
            async with asyncio.timeout(STALE_AFTER.total_seconds()) as watchdog:
                self._watchdog = watchdog
                await self._disconnect_event.wait()
        except TimeoutError as err:
            self.watchdog_reconnects += 1
            self.last_timeout_at = datetime.now(UTC)
            raise BSLConnectionError(f"No accepted packets for {STALE_AFTER}") from err
        finally:
            self._watchdog = None
            if polling is not None:
                polling.cancel()
                await asyncio.gather(polling, return_exceptions=True)
            self.poller.reset_connection()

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
        if self._shutdown or self._client is None:
            return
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

        # The same FF01 subscription carries replies and unsolicited broadcasts.
        # Only accepted packets may refresh the watchdog or any HA state.
        packets = [packet for packet in packets if self.poller.observe(packet)]
        if not packets:
            return

        if self._watchdog is not None and not self._watchdog.expired():
            deadline = asyncio.get_running_loop().time() + STALE_AFTER.total_seconds()
            self._watchdog.reschedule(deadline)

        received_at = datetime.now(UTC)
        state = self.state
        readings = (state.balance_reading, state.equilibrium_reading)
        previous = tuple(reading.active for reading in readings)
        accepted = False
        for packet in packets:
            # Keep the first device details per connection.
            if packet.identifier in state.received_device_info:
                continue
            state.ingest(packet, received_at=received_at)
            accepted = True
        if not accepted:
            return
        if any(reading.last_valid_at == received_at for reading in readings):
            # Save transitions promptly and batch unchanged timestamps to limit disk writes.
            changed = previous != tuple(reading.active for reading in readings)
            self._balance_store.async_delay_save(state.balance_snapshot, 5 if changed else 900)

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
        serial = self.state.pack_serial
        sw_version = self.state.firmware_version
        changes: dict[str, str] = {}
        if serial and serial != self._registered_serial:
            changes["serial_number"] = serial
        if sw_version and sw_version != self._registered_sw_version:
            changes["sw_version"] = sw_version
        if not changes:
            return

        registry = dr.async_get(self.hass)
        device = registry.async_get_device(identifiers={(DOMAIN, self.address)})
        if device is None:
            return

        registry.async_update_device(device.id, **changes)
        if "serial_number" in changes:
            self._registered_serial = serial
        if "sw_version" in changes:
            self._registered_sw_version = sw_version
