"""Tests for the BSL JSON stream parser."""

from __future__ import annotations

import json

from custom_components.bsl_bt_local.parser import JSONStreamParser


def _encode(payload: dict) -> bytes:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()


RACK_PACKET = {
    "identifier": "RackInformationRequest",
    "unix_time": 1760000000,
    "Current": -12.34,
    "RackTotalVoltage": 52.37,
    "RackSOC": 87,
    "RackSOH": 99,
    "remain_capacity": 87.0,
    "capacity": 100.0,
    "boardTemp": 31.5,
    "envTemp": 24.0,
    "gw_sn": "TESTSERIAL01",
}

CELL_PACKET = {
    "identifier": "CellVolUpdate",
    "unix_time": 1760000001,
    **{f"V{index}": 3300 for index in range(1, 17)},
}


def test_fragmented_packet() -> None:
    parser = JSONStreamParser()
    data = _encode(RACK_PACKET)
    packets = []
    for byte in data:
        packets.extend(parser.feed(bytes([byte])))

    assert len(packets) == 1
    assert packets[0].identifier == "RackInformationRequest"
    assert packets[0].values["RackSOC"] == 87
    assert parser.buffer_size == 0


def test_binary_prefix_and_suffix() -> None:
    parser = JSONStreamParser()
    data = b"\x02\x01\xaa" + _encode(RACK_PACKET) + b"\x03\x00"
    packets = parser.feed(data)

    assert len(packets) == 1
    assert packets[0].identifier == "RackInformationRequest"
    assert parser.buffer_size == 0


def test_multiple_concatenated_objects() -> None:
    parser = JSONStreamParser()
    data = _encode(RACK_PACKET) + _encode(CELL_PACKET)
    packets = parser.feed(data)

    assert [packet.identifier for packet in packets] == [
        "RackInformationRequest",
        "CellVolUpdate",
    ]


def test_braces_inside_strings() -> None:
    parser = JSONStreamParser()
    payload = {
        "identifier": "LocationReport",
        "unix_time": 1760000000,
        "label": 'a } { b "quoted" c',
    }
    packets = parser.feed(_encode(payload))

    assert len(packets) == 1
    assert packets[0].values["label"] == 'a } { b "quoted" c'


def test_duplicate_packet_is_ignored() -> None:
    parser = JSONStreamParser()
    data = _encode(RACK_PACKET)

    assert len(parser.feed(data)) == 1
    assert parser.feed(data) == []
    assert parser.stats.duplicates_ignored == 1


def test_string_timestamp_is_parsed() -> None:
    parser = JSONStreamParser()
    payload = dict(RACK_PACKET, unix_time="1760000000")
    packets = parser.feed(_encode(payload))

    assert len(packets) == 1
    assert packets[0].timestamp == 1760000000.0


def test_tags_are_flattened_and_epoch_time_is_used() -> None:
    parser = JSONStreamParser()
    payload = {
        "sn": "TESTSERIAL01_bms",
        "identifier": "RackInformationRequest",
        "mi": 0,
        "time": 1796247284,
        "tags": {"Current": 18.39, "RackSOC": 66},
        "gw_sn": "TESTSERIAL01",
        "data_type": "service",
    }
    packets = parser.feed(b"`" + _encode(payload) + b"'")

    assert len(packets) == 1
    assert packets[0].values["Current"] == 18.39
    assert packets[0].values["RackSOC"] == 66
    assert packets[0].values["gw_sn"] == "TESTSERIAL01"
    assert packets[0].timestamp == 1796247284.0


def test_same_identifier_with_new_timestamp_is_accepted() -> None:
    parser = JSONStreamParser()
    first = dict(RACK_PACKET)
    second = dict(RACK_PACKET, unix_time=1760000002, RackSOC=86)

    assert len(parser.feed(_encode(first))) == 1
    assert len(parser.feed(_encode(second))) == 1


def test_incomplete_packet_is_buffered() -> None:
    parser = JSONStreamParser()
    data = _encode(RACK_PACKET)
    split = len(data) // 2

    assert parser.feed(data[:split]) == []
    assert parser.buffer_size == split
    packets = parser.feed(data[split:])

    assert len(packets) == 1
    assert parser.buffer_size == 0


def test_split_utf8_string() -> None:
    parser = JSONStreamParser()
    payload = {
        "identifier": "LocationReport",
        "unix_time": 1760000000,
        "label": "Київ",
    }
    data = _encode(payload)
    split = data.index("Київ".encode()[:2]) + 1

    assert parser.feed(data[:split]) == []
    packets = parser.feed(data[split:])

    assert len(packets) == 1
    assert packets[0].values["label"] == "Київ"


def test_noise_and_incomplete_data_are_discarded() -> None:
    parser = JSONStreamParser()
    data = b"\x00\x01garbage" + _encode(RACK_PACKET)
    packets = parser.feed(data)

    assert len(packets) == 1
    assert parser.buffer_size == 0


def test_oversized_notification_is_handled() -> None:
    parser = JSONStreamParser(max_buffer_size=32)
    parser.feed(b"x" * 64)

    assert parser.stats.oversized_drops >= 1
    assert parser.buffer_size <= 32
