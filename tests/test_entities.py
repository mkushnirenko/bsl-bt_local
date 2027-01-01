"""Check entity defaults and live receipt times with Home Assistant installed."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from custom_components.bsl_bt_local.parser import ParsedPacket
from custom_components.bsl_bt_local.state import BSLState


def test_last_packet_is_optional_and_bluetooth_keeps_the_receipt_time():
    pytest.importorskip("homeassistant")
    from custom_components.bsl_bt_local.binary_sensor import (
        BINARY_SENSOR_DESCRIPTIONS,
        BSLBinarySensor,
    )
    from custom_components.bsl_bt_local.sensor import SENSOR_DESCRIPTIONS, BSLSensor

    state = BSLState()
    coordinator = SimpleNamespace(state=state, address="test", connected=True)
    sensors = {d.key: BSLSensor(coordinator, d) for d in SENSOR_DESCRIPTIONS}
    connection = next(
        BSLBinarySensor(coordinator, d)
        for d in BINARY_SENSOR_DESCRIPTIONS
        if d.key == "ble_connection"
    )
    timestamp = sensors["last_packet"]
    assert timestamp.unique_id == "test_last_packet"
    assert not timestamp.entity_registry_enabled_default
    assert sensors["min_cell_index"].entity_registry_enabled_default
    assert sensors["max_cell_index"].entity_registry_enabled_default
    assert connection.entity_registry_enabled_default
    assert connection.extra_state_attributes == {"last_packet_at": None}

    now = datetime(2027, 1, 1, tzinfo=UTC)
    for received in (now, now + timedelta(seconds=5)):
        state.ingest(ParsedPacket("TempUpdate", {"T1": 28}, 123), received_at=received)
        assert timestamp.native_value == received
        assert connection.extra_state_attributes == {"last_packet_at": received.isoformat()}
        assert connection.is_on

    coordinator.connected = False
    assert connection.available
    assert not connection.is_on
    assert connection.extra_state_attributes["last_packet_at"] == state.last_packet_at.isoformat()
