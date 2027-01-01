"""State model and JSON packet handling for BSL battery loggers."""

from __future__ import annotations

import re
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from .balance import BalanceReading
from .const import (
    BALANCE_HISTORY_SIZE,
    GATEWAY_SERIAL_KEYS,
    IDENTIFIER_ALARM,
    IDENTIFIER_CELL_VOLTAGE,
    IDENTIFIER_INVERTER_PROTOCOL,
    IDENTIFIER_LOCATION,
    IDENTIFIER_MOS_STATUS,
    IDENTIFIER_PACK_SN,
    IDENTIFIER_RACK_INFORMATION,
    IDENTIFIER_TEMPERATURE,
    IDENTIFIER_VERSION,
    KNOWN_IDENTIFIERS,
    MAX_RAW_PAYLOAD_CHARS,
    MAX_UNKNOWN_IDENTIFIERS,
    RACK_KEYS,
)
from .parser import ParsedPacket

CELL_KEY_RE = re.compile(r"^V(\d+)$", re.IGNORECASE)
TEMPERATURE_KEY_RE = re.compile(r"^T(\d+)$", re.IGNORECASE)
IGNORED_PACKET_KEYS = frozenset({"identifier", "unix_time"})
ENVELOPE_KEYS = frozenset(
    {"identifier", "unix_time", "time", "data_type", "gw_sn", "mi", "model", "tags"}
    | {key.lower() for key in GATEWAY_SERIAL_KEYS}
)

# Preferred payload keys for the device-information request packets. The exact
# reply format has not been confirmed on hardware, so these are best effort.
INFO_PAYLOAD_KEYS: dict[str, tuple[str, ...]] = {
    IDENTIFIER_PACK_SN: ("pack_sn", "packsn", "pack_serial", "sn", "value", "data", "result"),
    IDENTIFIER_VERSION: (
        "version",
        "sw_version",
        "fw_version",
        "firmware",
        "ver",
        "value",
        "data",
        "result",
    ),
}

# Packets whose raw payload is kept for diagnostics. The inverter protocol reply is
# stored but not exposed as an entity.
RAW_PAYLOAD_IDENTIFIERS = frozenset(INFO_PAYLOAD_KEYS) | {IDENTIFIER_INVERTER_PROTOCOL}


@dataclass(slots=True)
class IngestResult:
    """Result of ingesting one packet."""

    accepted: bool
    changed: bool = True
    identifier: str = ""


def _lookup(values: dict[str, Any], key: str) -> Any:
    if key in values:
        return values[key]
    lowered = key.lower()
    for candidate, value in values.items():
        if candidate.lower() == lowered:
            return value
    return None


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            return None
    return None


def _as_int(value: Any) -> int | None:
    number = _as_float(value)
    if number is None or not number.is_integer():
        return None
    return int(number)


def _as_switch(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if value == 1:
            return True
        if value == 0:
            return False
        return None
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"1", "true", "on", "yes"}:
            return True
        if text in {"0", "false", "off", "no"}:
            return False
    return None


def _scalar(value: Any) -> str | int | float | None:
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float, str)):
        return value
    return None


def _text_value(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        text = value.strip()
        return text or None
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        parts = [part for part in (_text_value(item) for item in value) if part]
        return ", ".join(parts) or None
    return None


def _extract_info_text(identifier: str, values: dict[str, Any]) -> str | None:
    """Extract a text value from a device-information packet."""
    lowered = {key.lower(): value for key, value in values.items()}
    for key in INFO_PAYLOAD_KEYS[identifier]:
        text = _text_value(lowered.get(key))
        if text is not None:
            return text
    remaining = [
        text
        for key, value in lowered.items()
        if key not in ENVELOPE_KEYS and (text := _text_value(value)) is not None
    ]
    return remaining[0] if len(remaining) == 1 else None


def bit_positions(value: int) -> list[int]:
    """Return set bit positions for a non-negative bitmask."""
    if value < 0:
        return []
    return [bit for bit in range(value.bit_length()) if value & (1 << bit)]


def code_attributes(raw: Any) -> dict[str, Any]:
    """Show unsigned BMS codes without assigning meanings to the bits."""
    code = _as_int(raw)
    if code is None or code < 0:
        return {"raw_value": raw, "set_bits": []}
    return {
        "raw_value": raw,
        "hex_value": f"0x{code:04X}",
        "binary_value": f"{code:016b}",
        "set_bits": bit_positions(code),
    }


def _to_datetime(timestamp: float | None) -> datetime | None:
    if timestamp is None:
        return None
    if timestamp > 100_000_000_000:
        timestamp /= 1000
    try:
        return datetime.fromtimestamp(timestamp, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


@dataclass(slots=True)
class BSLState:
    """Latest merged state collected from BSL JSON packets."""

    packet_count: int = 0
    unknown_packet_count: int = 0
    first_packet_at: datetime | None = None
    last_packet_at: datetime | None = None
    logger_packet_at: datetime | None = None
    last_identifier: str | None = None
    gateway_serial: str | None = None
    rack: dict[str, float] = field(default_factory=dict)
    cells_mv: dict[int, int] = field(default_factory=dict)
    temperatures_c: dict[int, float] = field(default_factory=dict)
    mos: dict[str, Any] = field(default_factory=dict)
    alarm: dict[str, Any] = field(default_factory=dict)
    balance_reading: BalanceReading = field(default_factory=BalanceReading)
    equilibrium_reading: BalanceReading = field(default_factory=BalanceReading)
    balance_history: deque[dict[str, Any]] = field(
        default_factory=lambda: deque(maxlen=BALANCE_HISTORY_SIZE)
    )
    last_received_by_identifier: dict[str, datetime] = field(default_factory=dict)
    location: dict[str, Any] = field(default_factory=dict)
    pack_serial: str | None = None
    firmware_version: str | None = None
    received_device_info: set[str] = field(default_factory=set)
    raw_payloads: dict[str, dict[str, Any]] = field(default_factory=dict)
    packet_identifiers: Counter[str] = field(default_factory=Counter)
    unknown_identifiers: Counter[str] = field(default_factory=Counter)

    def ingest(self, packet: ParsedPacket, *, received_at: datetime | None = None) -> IngestResult:
        """Merge one parsed packet into the state."""
        identifier = packet.identifier
        values = packet.values
        received_at = received_at or datetime.now(UTC)
        self.last_received_by_identifier[identifier] = received_at

        self.packet_count += 1
        self.last_packet_at = received_at
        self.logger_packet_at = _to_datetime(packet.timestamp)
        self.last_identifier = identifier
        if self.first_packet_at is None:
            self.first_packet_at = received_at

        serial = self._extract_serial(values)
        if serial is not None:
            self.gateway_serial = serial

        if identifier in RAW_PAYLOAD_IDENTIFIERS or identifier not in KNOWN_IDENTIFIERS:
            self._store_raw_payload(identifier, values)

        if identifier not in KNOWN_IDENTIFIERS:
            self.unknown_packet_count += 1
            self.unknown_identifiers[identifier] += 1
            self._trim_unknown_identifiers()
            return IngestResult(accepted=True, identifier=identifier)

        self.packet_identifiers[identifier] += 1

        if identifier == IDENTIFIER_RACK_INFORMATION:
            self._ingest_rack(values)
        elif identifier == IDENTIFIER_CELL_VOLTAGE:
            self._ingest_cell_voltages(values)
        elif identifier == IDENTIFIER_TEMPERATURE:
            self._ingest_temperatures(values)
        elif identifier == IDENTIFIER_MOS_STATUS:
            self._ingest_mos(values)
        elif identifier == IDENTIFIER_ALARM:
            self._ingest_alarm(values, received_at)
        elif identifier == IDENTIFIER_LOCATION:
            self._ingest_location(values)
        elif identifier in INFO_PAYLOAD_KEYS:
            self._ingest_info(identifier, values)
        elif identifier == IDENTIFIER_INVERTER_PROTOCOL and any(
            key.lower() not in ENVELOPE_KEYS and value is not None for key, value in values.items()
        ):
            self.received_device_info.add(identifier)

        return IngestResult(accepted=True, identifier=identifier)

    def _extract_serial(self, values: dict[str, Any]) -> str | None:
        for key in GATEWAY_SERIAL_KEYS:
            raw = _lookup(values, key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
            if isinstance(raw, int) and not isinstance(raw, bool):
                return str(raw)
        return None

    def _ingest_rack(self, values: dict[str, Any]) -> None:
        for key in RACK_KEYS:
            number = _as_float(_lookup(values, key))
            if number is not None:
                self.rack[key] = number

    def _ingest_cell_voltages(self, values: dict[str, Any]) -> None:
        for key, raw in values.items():
            match = CELL_KEY_RE.fullmatch(key)
            if match is None:
                continue
            index = int(match.group(1))
            millivolts = _as_int(raw)
            if index > 0 and millivolts is not None and 0 < millivolts <= 100_000:
                self.cells_mv[index] = millivolts

    def _ingest_temperatures(self, values: dict[str, Any]) -> None:
        for key, raw in values.items():
            match = TEMPERATURE_KEY_RE.fullmatch(key)
            if match is None:
                continue
            index = int(match.group(1))
            temperature = _as_float(raw)
            if index > 0 and temperature is not None and -100 <= temperature <= 200:
                self.temperatures_c[index] = temperature

    def _ingest_mos(self, values: dict[str, Any]) -> None:
        for key in ("chargeSw", "dischargeSw"):
            raw = _lookup(values, key)
            if raw is not None:
                self.mos[key] = raw

    def _ingest_alarm(self, values: dict[str, Any], received_at: datetime) -> None:
        fields = {key.lower(): value for key, value in values.items()}
        self.balance_history.append(
            {
                "received_at": received_at.isoformat(),
                "balance": self.balance_reading.update(fields, "balance", received_at),
                "EquilibriumState": self.equilibrium_reading.update(
                    fields, "equilibriumstate", received_at
                ),
            }
        )
        self.alarm.update(
            {key: value for key, value in values.items() if key not in IGNORED_PACKET_KEYS}
        )

    def balance_snapshot(self) -> dict[str, Any]:
        """Save only the two independent readings, without packet history."""
        return {
            "balance": self.balance_reading.snapshot(),
            "EquilibriumState": self.equilibrium_reading.snapshot(),
        }

    def restore_balance(self, data: Any) -> None:
        if isinstance(data, dict):
            self.balance_reading.restore(data.get("balance"))
            self.equilibrium_reading.restore(data.get("EquilibriumState"))

    def packet_receipt_times(self) -> dict[str, str]:
        """Local UTC receipt times, independent of the logger's clock."""
        return {key: when.isoformat() for key, when in self.last_received_by_identifier.items()}

    def _ingest_location(self, values: dict[str, Any]) -> None:
        self.location.update(
            {key: value for key, value in values.items() if key not in IGNORED_PACKET_KEYS}
        )

    def _store_raw_payload(self, identifier: str, values: dict[str, Any]) -> None:
        if len(repr(values)) > MAX_RAW_PAYLOAD_CHARS:
            self.raw_payloads[identifier] = {"truncated": True}
        else:
            self.raw_payloads[identifier] = dict(values)
        while len(self.raw_payloads) > MAX_UNKNOWN_IDENTIFIERS:
            del self.raw_payloads[next(iter(self.raw_payloads))]

    def _ingest_info(self, identifier: str, values: dict[str, Any]) -> None:
        text = _extract_info_text(identifier, values)
        if text is None:
            return
        self.received_device_info.add(identifier)
        if identifier == IDENTIFIER_PACK_SN:
            self.pack_serial = text
        else:
            self.firmware_version = text

    def _trim_unknown_identifiers(self) -> None:
        if len(self.unknown_identifiers) <= MAX_UNKNOWN_IDENTIFIERS:
            return
        for key, _ in self.unknown_identifiers.most_common()[MAX_UNKNOWN_IDENTIFIERS:]:
            del self.unknown_identifiers[key]
            self.last_received_by_identifier.pop(key, None)

    def _rack_value(self, key: str) -> float | None:
        return self.rack.get(key)

    @property
    def current_a(self) -> float | None:
        return self._rack_value("Current")

    @property
    def voltage_v(self) -> float | None:
        return self._rack_value("RackTotalVoltage")

    @property
    def soc(self) -> float | None:
        return self._rack_value("RackSOC")

    @property
    def soh(self) -> float | None:
        return self._rack_value("RackSOH")

    @property
    def remaining_capacity_ah(self) -> float | None:
        return self._rack_value("remain_capacity")

    @property
    def full_capacity_ah(self) -> float | None:
        return self._rack_value("capacity")

    @property
    def board_temperature_c(self) -> float | None:
        return self._rack_value("boardTemp")

    @property
    def environment_temperature_c(self) -> float | None:
        return self._rack_value("envTemp")

    @property
    def power_w(self) -> float | None:
        voltage = self.voltage_v
        current = self.current_a
        if voltage is None or current is None:
            return None
        return voltage * current

    @property
    def power_direction(self) -> str | None:
        power = self.power_w
        if power is None:
            return None
        if power > 0:
            return "charging"
        if power < 0:
            return "discharging"
        return "idle"

    def cell_voltage_mv(self, index: int) -> int | None:
        return self.cells_mv.get(index)

    def cell_voltage_v(self, index: int) -> float | None:
        millivolts = self.cells_mv.get(index)
        if millivolts is None:
            return None
        return millivolts / 1000

    @property
    def min_cell_voltage_mv(self) -> int | None:
        if not self.cells_mv:
            return None
        return min(self.cells_mv.values())

    @property
    def max_cell_voltage_mv(self) -> int | None:
        if not self.cells_mv:
            return None
        return max(self.cells_mv.values())

    @property
    def min_cell_voltage_v(self) -> float | None:
        millivolts = self.min_cell_voltage_mv
        return None if millivolts is None else millivolts / 1000

    @property
    def max_cell_voltage_v(self) -> float | None:
        millivolts = self.max_cell_voltage_mv
        return None if millivolts is None else millivolts / 1000

    @property
    def cell_voltage_delta_mv(self) -> int | None:
        minimum = self.min_cell_voltage_mv
        maximum = self.max_cell_voltage_mv
        if minimum is None or maximum is None:
            return None
        return maximum - minimum

    @property
    def min_cell_index(self) -> int | None:
        if not self.cells_mv:
            return None
        return min(self.cells_mv, key=lambda index: (self.cells_mv[index], index))

    @property
    def max_cell_index(self) -> int | None:
        if not self.cells_mv:
            return None
        return max(self.cells_mv, key=lambda index: (self.cells_mv[index], -index))

    def temperature_c(self, index: int) -> float | None:
        return self.temperatures_c.get(index)

    @property
    def charge_mos(self) -> bool | None:
        return _as_switch(self.mos.get("chargeSw"))

    @property
    def discharge_mos(self) -> bool | None:
        return _as_switch(self.mos.get("dischargeSw"))

    @property
    def fault(self) -> int | None:
        return _as_int(_lookup(self.alarm, "fault"))

    @property
    def fault_bits(self) -> list[int]:
        fault = self.fault
        return [] if fault is None else bit_positions(fault)

    @property
    def protection(self) -> str | int | float | None:
        return _scalar(self.protection_raw)

    @property
    def protection_raw(self) -> Any:
        return _lookup(self.alarm, "protection")

    @property
    def balance(self) -> str | int | float | None:
        return _scalar(self.balance_raw)

    @property
    def balance_raw(self) -> Any:
        return _lookup(self.alarm, "balance")

    @property
    def balancing(self) -> bool | None:
        """Return the last valid balance without substituting EquilibriumState."""
        return self.balance_reading.active

    def alarm_flag(self, key: str) -> bool | None:
        """Return an alarm flag as a bool (non-zero = set)."""
        if key.lower() == "equilibriumstate":
            return self.equilibrium_reading.active
        number = _as_float(_lookup(self.alarm, key))
        if number is None:
            return None
        return number != 0

    @property
    def equilibrium_state(self) -> str | int | float | None:
        return _scalar(self.equilibrium_raw)

    @property
    def equilibrium_raw(self) -> Any:
        return _lookup(self.alarm, "EquilibriumState")
