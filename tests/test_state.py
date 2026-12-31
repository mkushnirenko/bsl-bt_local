"""Tests for BSL state aggregation and computed values."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.bsl_bt_local.parser import JSONStreamParser, ParsedPacket
from custom_components.bsl_bt_local.state import BSLState, bit_positions, code_attributes


def make_packet(identifier: str, timestamp: float, **values: object) -> ParsedPacket:
    return ParsedPacket(
        identifier=identifier,
        values={"identifier": identifier, "unix_time": timestamp, **values},
        timestamp=timestamp,
    )


def build_state() -> BSLState:
    state = BSLState()
    state.ingest(
        make_packet(
            "RackInformationRequest",
            1760000000,
            Current=-12.34,
            RackTotalVoltage=52.37,
            RackSOC=87,
            RackSOH=99,
            remain_capacity=87.0,
            capacity=100.0,
            boardTemp=31.5,
            envTemp=24.0,
            gw_sn="TESTSERIAL01",
        )
    )
    return state


def test_rack_values_and_power_sign() -> None:
    state = build_state()

    assert state.current_a == -12.34
    assert state.voltage_v == 52.37
    assert state.soc == 87
    assert state.soh == 99
    assert state.remaining_capacity_ah == 87.0
    assert state.full_capacity_ah == 100.0
    assert state.board_temperature_c == 31.5
    assert state.environment_temperature_c == 24.0
    assert state.power_w == pytest.approx(52.37 * -12.34)
    assert state.power_direction == "discharging"
    assert state.gateway_serial == "TESTSERIAL01"


def test_cell_values_and_extremes() -> None:
    state = BSLState()
    cells = {f"V{index}": 3310 for index in range(1, 17)}
    cells["V2"] = 3350
    cells["V3"] = 3290
    state.ingest(make_packet("CellVolUpdate", 1760000001, **cells))

    assert state.cell_voltage_mv(1) == 3310
    assert state.cell_voltage_v(2) == 3.35
    assert state.min_cell_voltage_mv == 3290
    assert state.max_cell_voltage_mv == 3350
    assert state.min_cell_voltage_v == 3.29
    assert state.max_cell_voltage_v == 3.35
    assert state.cell_voltage_delta_mv == 60
    assert state.min_cell_index == 3
    assert state.max_cell_index == 2
    assert state.cell_voltage_v(17) is None


def test_temperature_and_mos_status() -> None:
    state = BSLState()
    state.ingest(make_packet("TempUpdate", 1760000002, T1=22, T2=23.5, T3=24, T4=25))
    state.ingest(make_packet("mosStatus", 1760000003, chargeSw=1, dischargeSw=0))

    assert state.temperature_c(1) == 22.0
    assert state.temperature_c(2) == 23.5
    assert state.temperature_c(4) == 25.0
    assert state.temperature_c(5) is None
    assert state.charge_mos is True
    assert state.discharge_mos is False


def test_alarm_fault_bits_and_scalars() -> None:
    state = BSLState()
    state.ingest(
        make_packet(
            "RackAlarmRequest",
            1760000004,
            protection=0,
            fault=3584,
            balance=1,
            EquilibriumState="static",
        )
    )

    assert state.fault == 3584
    assert state.fault_bits == [9, 10, 11]
    assert state.protection == 0
    assert state.balance == 1
    assert state.equilibrium_state == "static"
    assert bit_positions(0) == []
    assert bit_positions(-1) == []


def test_bms_code_representations() -> None:
    assert code_attributes(2048) == {
        "raw_value": 2048,
        "hex_value": "0x0800",
        "binary_value": "0000100000000000",
        "set_bits": [11],
    }
    assert code_attributes("32768") == {
        "raw_value": "32768",
        "hex_value": "0x8000",
        "binary_value": "1000000000000000",
        "set_bits": [15],
    }
    assert code_attributes(0)["hex_value"] == "0x0000"
    assert code_attributes(65537)["set_bits"] == [0, 16]
    for raw in (None, "invalid", -1, True, 2.5):
        assert code_attributes(raw) == {"raw_value": raw, "set_bits": []}


def test_logger_clock_is_independent_of_receipt_time() -> None:
    parser = JSONStreamParser(clock=lambda: 123.0)
    state = BSLState()
    received = datetime(2026, 6, 1, tzinfo=UTC)
    packets = parser.feed(
        b'{"identifier":"TempUpdate","unix_time":1760000000000,"time":1}'
        b'{"identifier":"TempUpdate","unix_time":"bad","time":1760000001}'
        b'{"identifier":"TempUpdate","time":"nan"}'
        b'{"identifier":"TempUpdate"}'
    )
    assert len(packets) == 4
    for offset, packet in enumerate(packets):
        now = received + timedelta(seconds=offset)
        state.ingest(packet, received_at=now)
        assert state.first_packet_at == received
        assert state.last_packet_at == now
        assert state.last_received_by_identifier["TempUpdate"] == now
        if offset < 2:
            assert state.logger_packet_at == datetime.fromtimestamp(1760000000 + offset, tz=UTC)
        else:
            assert state.logger_packet_at is None


def test_last_good_values_are_retained_across_packet_types() -> None:
    state = build_state()
    state.ingest(make_packet("CellVolUpdate", 1760000005, V1=3300, V2=3301))

    assert state.current_a == -12.34
    assert state.soc == 87
    assert state.cell_voltage_mv(1) == 3300
    assert state.last_identifier == "CellVolUpdate"


def test_unknown_identifier_is_counted_without_failing() -> None:
    state = BSLState()
    result = state.ingest(make_packet("FactoryDebug", 1760000006, Foo=1))

    assert result.accepted is True
    assert result.identifier == "FactoryDebug"
    assert state.unknown_packet_count == 1
    assert state.unknown_identifiers["FactoryDebug"] == 1
    assert state.packet_count == 1
    assert state.last_identifier == "FactoryDebug"


def test_duplicate_rack_keys_are_case_insensitive() -> None:
    state = BSLState()
    state.ingest(
        make_packet(
            "RackInformationRequest",
            1760000007,
            current=-5,
            racktotalvoltage=51.2,
            racksoc=50,
        )
    )

    assert state.current_a == -5
    assert state.voltage_v == 51.2
    assert state.soc == 50


def test_balancing_and_alarm_flags() -> None:
    state = BSLState()
    assert state.balancing is None
    assert state.alarm_flag("FanFault") is None

    state.ingest(
        make_packet(
            "RackAlarmRequest",
            1760000010,
            balance=0,
            EquilibriumState=0,
            FanFault=0,
            RelayState=1,
        )
    )
    assert state.balancing is False
    assert state.alarm_flag("FanFault") is False
    assert state.alarm_flag("RelayState") is True
    assert state.alarm_flag("Missing") is None

    state.ingest(make_packet("RackAlarmRequest", 1760000011, balance=5))
    assert state.balancing is True


def test_info_packets_are_extracted_and_counted_as_known() -> None:
    state = BSLState()
    state.ingest(make_packet("get_pack_sn", 1760000020, pack_sn="PACK123"))
    state.ingest(make_packet("get_version", 1760000021, version="V1.2", gw_sn="GW"))
    state.ingest(make_packet("get_inverter_protocol", 1760000022, protocol="Growatt"))

    assert state.pack_serial == "PACK123"
    assert state.firmware_version == "V1.2"
    assert not hasattr(state, "inverter_protocol")
    assert state.unknown_packet_count == 0
    assert set(state.raw_payloads) == {"get_pack_sn", "get_version", "get_inverter_protocol"}


def test_info_packet_single_unknown_key_fallback_and_empty() -> None:
    state = BSLState()
    state.ingest(make_packet("get_version", 1760000030, whatever="V9"))
    assert state.firmware_version == "V9"

    state.ingest(make_packet("get_pack_sn", 1760000031, a="x", b="y"))
    assert state.pack_serial is None
    assert state.raw_payloads["get_pack_sn"]["a"] == "x"
