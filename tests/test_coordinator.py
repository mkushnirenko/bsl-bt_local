"""Exercise the real connection loop with simulated BLE and HA services."""

import asyncio
import json
import sys
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

PACKAGE = "custom_components.bsl_bt_local"


class FakeCoordinator:
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, hass, logger, **kwargs):
        self.hass = hass
        self.async_set_updated_data = MagicMock()
        self.async_update_listeners = MagicMock()
        self.async_shutdown_mock = AsyncMock()

    async def async_shutdown(self):
        await self.async_shutdown_mock()


@pytest.fixture
def modules():
    """Keep the test suite runnable with pytest alone."""
    store = MagicMock(async_load=AsyncMock(return_value=None), async_save=AsyncMock())
    ble = MagicMock()
    ble.BSLBluetoothError = RuntimeError
    ble.BSLConnectionError = ble.BSLDeviceNotFound = ble.BSLNotSupported = RuntimeError
    ble.async_disconnect = AsyncMock()
    ble.async_connect = AsyncMock(
        side_effect=lambda *args: (object(), SimpleNamespace(properties=[]))
    )
    ble.async_subscribe = AsyncMock()
    mocks = {
        "bleak.backends.characteristic": MagicMock(),
        "bleak_retry_connector": MagicMock(),
        "homeassistant.config_entries": MagicMock(),
        "homeassistant.core": SimpleNamespace(HomeAssistant=object, callback=lambda f: f),
        "homeassistant.exceptions": SimpleNamespace(HomeAssistantError=Exception),
        "homeassistant.helpers": MagicMock(),
        "homeassistant.helpers.storage": SimpleNamespace(Store=lambda *args: store),
        "homeassistant.helpers.update_coordinator": SimpleNamespace(
            DataUpdateCoordinator=FakeCoordinator
        ),
        f"{PACKAGE}.bluetooth": ble,
    }
    with patch.dict(sys.modules, mocks):
        coordinator = import_module(f"{PACKAGE}.coordinator")
        diagnostics = import_module(f"{PACKAGE}.diagnostics")
        yield coordinator, diagnostics, store, ble


def test_watchdog_reconnect_and_restore(modules, monkeypatch):
    coordinator, diagnostics, store, ble = modules
    monkeypatch.setattr(coordinator, "MIN_RECONNECT_DELAY", 0)
    subscribed = asyncio.Queue()
    ble.async_subscribe.side_effect = lambda client, char, cb: subscribed.put_nowait(cb)
    entry = SimpleNamespace(entry_id="test", title="test", data={}, options={}, unique_id="test")
    hass = SimpleNamespace(
        async_create_background_task=lambda coro, name: asyncio.create_task(coro, name=name)
    )
    char = SimpleNamespace(uuid="test")

    async def start():
        instance = coordinator.BSLDataUpdateCoordinator(hass, entry, "test", "test")
        entry.runtime_data = instance
        await instance.async_start()
        callback = await asyncio.wait_for(subscribed.get(), 2)
        return instance, callback

    async def run():
        instance, notify = await start()
        timer = instance._watchdog
        timer.reschedule(asyncio.get_running_loop().time() + 10)
        initial = timer.when()
        notify(char, b'{"identifier":"RackAlarmRequest",')
        assert timer.when() == initial
        notify(char, b'"time":123,"tags":{"balance":false,"EquilibriumState":1}}')
        assert timer.when() > initial
        assert instance.state.balancing is False
        store.async_delay_save.assert_called_once()
        timer.reschedule(initial)
        notify(char, b'{"identifier":"TempUpdate","T1":12}')
        assert timer.when() > initial
        timer.reschedule(initial)
        notify(
            char,
            b'{"identifier":"RackAlarmRequest","time":123,'
            b'"tags":{"balance":false,"EquilibriumState":1}}',
        )
        assert timer.when() == initial
        timer.reschedule(asyncio.get_running_loop().time())
        new_notify = await asyncio.wait_for(subscribed.get(), 2)
        assert instance.connected
        assert instance.watchdog_reconnects == 1
        ble.async_disconnect.assert_awaited_once()
        notify(char, b'{"identifier":"RackAlarmRequest","balance":1}')
        assert instance.state.balancing is False
        new_notify(char, b'{"identifier":"RackAlarmRequest","balance":null}')
        report = await diagnostics.async_get_config_entry_diagnostics(hass, entry)
        json.dumps(report, allow_nan=False)
        assert report["bluetooth"]["last_timeout_at"]
        assert report["balance"]["balance"]["cached"]
        assert report["balance"]["history"][-1]["balance"]["status"] == "invalid"
        assert "TempUpdate" in report["packets"]["last_received_by_identifier"]
        await instance.async_shutdown()
        assert instance._watchdog is None
        assert not instance.connected
        assert ble.async_disconnect.await_count == 2
        store.async_load.return_value = store.async_save.await_args.args[0]
        restored, new_notify = await start()
        assert restored.state.balancing is False
        assert restored.state.balance_reading.last_sample == "restored"
        new_notify(char, b'{"identifier":"RackAlarmRequest","balance":true}')
        assert restored.state.balancing is True
        await restored.async_shutdown()

    asyncio.run(run())


def test_live_polling_follows_connection_and_options(modules, monkeypatch):
    coordinator, diagnostics, _, ble = modules
    monkeypatch.setattr(coordinator, "MIN_RECONNECT_DELAY", 0)
    integration = import_module(PACKAGE)
    subscribed = asyncio.Queue()
    writes = asyncio.Queue()
    char = SimpleNamespace(uuid="test", properties=["notify", "write"])
    clients = [MagicMock(), MagicMock()]
    for client in clients:
        client.write_gatt_char = AsyncMock(
            side_effect=lambda c, payload, response: writes.put_nowait((c, payload, response))
        )
    ble.async_connect.side_effect = [(client, char) for client in clients]
    ble.async_subscribe.side_effect = lambda client, c, cb: subscribed.put_nowait(cb)
    entry = SimpleNamespace(entry_id="test", title="test", data={}, options={}, unique_id="test")
    hass = SimpleNamespace(
        async_create_background_task=lambda coro, name: asyncio.create_task(coro, name=name)
    )

    async def run():
        instance = coordinator.BSLDataUpdateCoordinator(hass, entry, "test", "test")
        entry.runtime_data = instance
        await instance.async_start()
        notify = await asyncio.wait_for(subscribed.get(), 1)
        notify(char, b'{"identifier":"TempUpdate","gw_sn":"FIRST","T1":21}')
        await asyncio.sleep(0)
        assert writes.empty()
        # Only the first usable device details are kept for this connection.
        notify(char, b'{"identifier":"get_version","tags":{}}')
        notify(char, b'{"identifier":"get_version","tags":{"version":"1.73"}}')
        notify(char, b'{"identifier":"get_pack_sn","tags":{"pack_sn":"PACK123"}}')
        notify(char, b'{"identifier":"get_inverter_protocol","tags":{"protocol":"test"}}')
        packet_count = instance.state.packet_count
        notify(char, b'{"identifier":"get_version","tags":{"version":"other"}}')
        notify(char, b'{"identifier":"get_pack_sn","tags":{"pack_sn":"other"}}')
        notify(char, b'{"identifier":"get_inverter_protocol","tags":{"protocol":"other"}}')
        await asyncio.sleep(0)
        assert instance.state.packet_count == packet_count
        assert instance.state.firmware_version == "1.73"
        assert instance.state.pack_serial == "PACK123"
        assert instance.state.raw_payloads["get_inverter_protocol"]["protocol"] == "test"
        assert instance.poller.stats.replies == 0
        assert writes.empty()
        entry.options = {"update_mode": "active", "poll_interval": 10}
        await integration._async_update_options(hass, entry)
        characteristic, payload, response = await asyncio.wait_for(writes.get(), 1)
        assert characteristic is char and response is True
        assert json.loads(payload[1:-1])["sn"] == "FIRST_bms"
        notify(char, b'{"status":1,"data_type":"service","mi":111}')
        timer = instance._watchdog
        timer.reschedule(asyncio.get_running_loop().time() + 10)
        deadline = timer.when()
        last_received = instance.state.last_packet_at
        updates = instance.async_set_updated_data.call_count
        notify(
            char,
            b'{"identifier":"RackInformationRequest","gw_sn":"FIRST","mi":83291,'
            b'"tags":{"RackTotalVoltage":33.05,"mi":111}}'
            b'{"identifier":"RackAlarmRequest","gw_sn":"FIRST","mi":3,"balance":1}'
            b'{"identifier":"CellVolUpdate","gw_sn":"FIRST","mi":1,"V1":65470}'
            b'{"identifier":"TempUpdate","T1":99}',
        )
        assert instance.state.packet_count == packet_count
        assert instance.state.last_packet_at == last_received
        assert instance.state.voltage_v is None
        assert instance.state.temperatures_c == {1: 21}
        assert instance.state.cells_mv == {}
        assert not instance.state.balance_history
        assert timer.when() == deadline
        assert instance.async_set_updated_data.call_count == updates
        notify(
            char,
            b'{"identifier":"RackInformationRequest","mi":111,"gw_sn":"FIRST",'
            b'"tags":{"RackTotalVoltage":52.86,"Current":2}}'
            b'{"identifier":"RackInformationRequest","mi":111,"gw_sn":"FIRST",'
            b'"tags":{"RackTotalVoltage":327.68}}',
        )
        assert instance.state.voltage_v == 52.86
        assert instance.state.packet_count == packet_count + 1
        assert timer.when() > deadline
        _, alarm, _ = await asyncio.wait_for(writes.get(), 3)
        assert json.loads(alarm[1:-1])["identifier"] == "RackAlarmRequest"
        entry.options = {"update_mode": "passive"}
        await integration._async_update_options(hass, entry)
        notify(
            char,
            b'{"identifier":"RackAlarmRequest","mi":3,"gw_sn":"FIRST","tags":{"balance":1}}',
        )
        await asyncio.sleep(0)
        assert instance.state.balancing
        notify(char, b'{"identifier":"TempUpdate","T1":22}')
        assert instance.state.temperatures_c == {1: 22}
        assert writes.empty()
        report = await diagnostics.async_get_config_entry_diagnostics(hass, entry)
        assert report["polling"]["stats"]["replies"] == 2
        assert report["polling"]["stats"]["unmatched_packets"] == 5
        assert report["polling"]["mode"] == "passive"
        assert report["parser"]["stats"]["acknowledgements"] == 1
        entry.options = {"update_mode": "active", "poll_interval": 3}
        await integration._async_update_options(hass, entry)
        await asyncio.wait_for(writes.get(), 1)
        instance._handle_disconnect(clients[0])
        new_notify = await asyncio.wait_for(subscribed.get(), 1)
        assert not instance.state.received_device_info
        assert instance.state.firmware_version == "1.73"
        new_notify(char, b'{"identifier":"get_version","tags":{"version":"1.74"}}')
        assert instance.state.firmware_version == "1.73"
        assert not instance.state.received_device_info
        notify(char, b'{"identifier":"TempUpdate","gw_sn":"FIRST","T1":23}')
        await asyncio.sleep(0)
        assert writes.empty()
        new_notify(char, b'{"identifier":"TempUpdate","gw_sn":"SECOND","T1":24}')
        _, payload, _ = await asyncio.wait_for(writes.get(), 1)
        assert json.loads(payload[1:-1])["sn"] == "SECOND_bms"
        assert instance.state.temperatures_c == {1: 22}
        # Filter by source only. A suspect value in a genuine reply remains visible.
        new_notify(
            char,
            b'{"identifier":"RackInformationRequest","mi":111,"gw_sn":"SECOND",'
            b'"tags":{"RackTotalVoltage":33.05}}',
        )
        assert instance.state.voltage_v == 33.05
        await instance.async_shutdown()
        assert not instance.connected
        assert not writes.qsize()
        assert all(task is asyncio.current_task() for task in asyncio.all_tasks())

    asyncio.run(run())
