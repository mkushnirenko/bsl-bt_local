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
    ble.async_connect = AsyncMock(side_effect=lambda *args: (object(), object()))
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
    entry = SimpleNamespace(entry_id="test", title="test", data={}, unique_id="test")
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
