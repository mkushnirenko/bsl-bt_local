"""Balance decoding, receipt timestamps and retained data."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.bsl_bt_local.const import (
    BALANCE_HISTORY_SIZE,
    IDENTIFIER_ALARM,
    MAX_UNKNOWN_IDENTIFIERS,
    STALE_AFTER,
)
from custom_components.bsl_bt_local.parser import JSONStreamParser, ParsedPacket
from custom_components.bsl_bt_local.state import BSLState

START = datetime(2024, 1, 1, tzinfo=UTC)


def alarm(**fields: object) -> ParsedPacket:
    return ParsedPacket(IDENTIFIER_ALARM, fields, 100)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (True, True),
        (False, False),
        (" TRUE ", True),
        ("false", False),
        ("on", True),
        ("OFF", False),
        ("yes", True),
        ("no", False),
        ("balancing", True),
        ("idle", False),
        ("active", True),
        ("inactive", False),
        ("0.0", False),
        ("2", True),
        (5, True),
        (0, False),
        (None, None),
        ("", None),
        ("static", None),
        ("nan", None),
        (float("inf"), None),
        ([], None),
        ({"value": 1}, None),
    ],
)
def test_balance_formats(raw: object, expected: bool | None) -> None:
    state = BSLState()
    state.ingest(alarm(Balance=raw, EQUILIBRIUMSTATE=raw))
    assert state.balancing is expected
    assert state.alarm_flag("EquilibriumState") is expected
    json.dumps(list(state.balance_history), allow_nan=False)


def test_bad_or_missing_samples_do_not_refresh_cached_values() -> None:
    state = BSLState()
    state.ingest(alarm(EquilibriumState=True), received_at=START)
    assert state.balancing is None
    state.ingest(alarm(balance=0), received_at=START)
    now = START + timedelta(minutes=1)
    state.ingest(alarm(balance=None, EquilibriumState="bad"), received_at=now)
    assert state.balancing is False
    assert state.alarm_flag("EquilibriumState") is True
    assert state.balance_reading.attributes(now) == {
        "raw_value": 0,
        "last_valid_at": START.isoformat(),
        "last_sample": "invalid",
        "age_seconds": 60,
        "cached": True,
        "stale": False,
    }
    assert state.balance_history[-1]["balance"]["raw"] is None
    assert state.balance_history[-1]["EquilibriumState"]["raw"] == "bad"
    later = START + STALE_AFTER
    state.ingest(alarm(EquilibriumState=False), received_at=later)
    assert state.balance_history[-1]["balance"] == {"status": "missing"}
    assert state.balance_reading.attributes(later)["stale"]
    assert state.balance_reading.last_valid_at == START
    assert state.packet_receipt_times()[IDENTIFIER_ALARM] == later.isoformat()
    assert not state.equilibrium_reading.attributes(later)["cached"]
    state.ingest(alarm(BALANCE="0"), received_at=later)
    assert state.balancing is False
    assert state.balance_reading.last_valid_at == later
    assert not state.balance_reading.attributes(later)["cached"]
    state.ingest(alarm(balance="on"), received_at=later)
    assert state.balancing is True


def test_restore_preserves_original_age_and_no_fake_packets() -> None:
    state = BSLState()
    state.ingest(alarm(balance="on", EquilibriumState=False, other="private"), received_at=START)
    state.ingest(alarm(balance=None))
    saved = json.dumps(state.balance_snapshot())
    assert "private" not in saved
    restored = BSLState()
    restored.restore_balance(json.loads(saved))
    assert restored.balancing is True
    assert restored.alarm_flag("EquilibriumState") is False
    assert restored.balance_reading.last_valid_at == START
    assert restored.balance_reading.attributes(START)["cached"]
    assert restored.balance_reading.last_sample == "restored"
    assert not restored.balance_history
    assert not restored.packet_receipt_times()
    assert restored.packet_count == 0
    restored.ingest(alarm(balance=None), received_at=START)
    assert restored.balance_reading.attributes(START)["stale"]
    restored.ingest(alarm(balance=0))
    assert restored.balancing is False
    assert not restored.balance_reading.attributes()["cached"]


def test_invalid_storage_is_ignored() -> None:
    state = BSLState()
    for record in (None, {}, {"raw_value": 1}, {"raw_value": 1, "last_valid_at": "2024-01-01"}):
        state.restore_balance({"balance": record})
        assert state.balancing is None


def test_history_uses_receive_time_and_bounds() -> None:
    state = BSLState()
    parser = JSONStreamParser()
    for i in range(BALANCE_HISTORY_SIZE + 1):
        data = {"identifier": IDENTIFIER_ALARM, "time": i, "tags": {"balance": i}}
        (packet,) = parser.feed(json.dumps(data).encode())
        state.ingest(packet, received_at=START + timedelta(minutes=i))
    assert len(state.balance_history) == BALANCE_HISTORY_SIZE
    assert state.balance_history[0]["balance"]["raw"] == 1
    assert state.balance_history[0]["received_at"] == (START + timedelta(minutes=1)).isoformat()
    for i in range(MAX_UNKNOWN_IDENTIFIERS + 10):
        state.ingest(ParsedPacket(str(i), {}, 10))
    assert len(state.packet_receipt_times()) == MAX_UNKNOWN_IDENTIFIERS + 1
    assert IDENTIFIER_ALARM in state.packet_receipt_times()
