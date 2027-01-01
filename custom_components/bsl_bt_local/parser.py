"""Reassembling JSON parser for BSL BLE notifications."""

from __future__ import annotations

import json
import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .const import MAX_JSON_BUFFER, MAX_SEEN_PACKETS


@dataclass(slots=True)
class ParsedPacket:
    """A single decoded JSON packet."""

    identifier: str
    values: dict[str, Any]
    timestamp: float | None


@dataclass(slots=True)
class ParserStats:
    """Parser counters for diagnostics."""

    notifications: int = 0
    packets_received: int = 0
    duplicates_ignored: int = 0
    acknowledgements: int = 0
    parse_errors: int = 0
    oversized_drops: int = 0


class JSONStreamParser:
    """Handle fragmented and concatenated JSON objects from BLE notifications."""

    def __init__(
        self,
        max_buffer_size: int = MAX_JSON_BUFFER,
        max_seen_packets: int = MAX_SEEN_PACKETS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._max_buffer_size = max_buffer_size
        self._max_seen_packets = max_seen_packets
        self._clock = clock
        self._buffer = bytearray()
        self._seen_order: deque[tuple[str, float, str]] = deque()
        self._seen: set[tuple[str, float, str]] = set()
        self.stats = ParserStats()

    @property
    def buffer_size(self) -> int:
        """Return the number of buffered bytes."""
        return len(self._buffer)

    def reset(self) -> None:
        """Reset the buffer and duplicate tracking."""
        self._buffer.clear()
        self._seen.clear()
        self._seen_order.clear()

    def reset_buffer(self) -> None:
        """Drop incomplete data while keeping duplicate tracking."""
        self._buffer.clear()

    def feed(self, data: bytes | bytearray | memoryview) -> list[ParsedPacket]:
        """Feed notification data and return complete decoded packets."""
        if not data:
            return []

        chunk = bytes(data)
        self.stats.notifications += 1

        if len(chunk) > self._max_buffer_size:
            self.stats.oversized_drops += 1
            chunk = chunk[-self._max_buffer_size :]
            self._buffer.clear()

        self._buffer.extend(chunk)

        if len(self._buffer) > self._max_buffer_size:
            self.stats.oversized_drops += 1
            self._buffer = self._buffer[-self._max_buffer_size :]

        packets: list[ParsedPacket] = []
        consumed = 0
        length = len(self._buffer)

        while consumed < length:
            start = self._buffer.find(b"{", consumed)
            while start != -1 and not self._looks_like_object_start(start):
                start = self._buffer.find(b"{", start + 1)

            if start == -1:
                consumed = length
                break

            end = self._find_object_end(start)
            if end is None:
                consumed = start
                break

            raw = bytes(self._buffer[start : end + 1])
            consumed = end + 1

            try:
                decoded = json.loads(raw)
            except (UnicodeDecodeError, json.JSONDecodeError):
                self.stats.parse_errors += 1
                continue

            if not isinstance(decoded, dict):
                self.stats.parse_errors += 1
                continue

            packet = self._build_packet(decoded)
            if packet is not None:
                packets.append(packet)

        if consumed:
            del self._buffer[:consumed]

        return packets

    def _looks_like_object_start(self, index: int) -> bool:
        position = index + 1
        length = len(self._buffer)
        while position < length and self._buffer[position] in b" \t\r\n":
            position += 1
        if position >= length:
            return True
        return self._buffer[position] == ord('"')

    def _find_object_end(self, start: int) -> int | None:
        depth = 0
        in_string = False
        escaped = False

        for position in range(start, len(self._buffer)):
            byte = self._buffer[position]
            if in_string:
                if escaped:
                    escaped = False
                elif byte == ord("\\"):
                    escaped = True
                elif byte == ord('"'):
                    in_string = False
                continue

            if byte == ord('"'):
                in_string = True
            elif byte == ord("{"):
                depth += 1
            elif byte == ord("}"):
                depth -= 1
                if depth == 0:
                    return position

        return None

    @staticmethod
    def _parse_timestamp(raw_timestamp: Any) -> float | None:
        if isinstance(raw_timestamp, bool):
            return None
        try:
            timestamp = float(raw_timestamp)
        except (TypeError, ValueError, OverflowError):
            return None
        return timestamp if math.isfinite(timestamp) else None

    def _build_packet(self, decoded: dict[str, Any]) -> ParsedPacket | None:
        identifier = decoded.get("identifier")
        if (
            identifier is None
            and decoded.get("data_type") == "service"
            and "mi" in decoded
            and "status" in decoded
        ):
            # The logger confirms the request before sending the actual readings.
            self.stats.acknowledgements += 1
            return None
        if not isinstance(identifier, str) or not identifier:
            self.stats.parse_errors += 1
            return None

        timestamp = self._parse_timestamp(decoded.get("unix_time"))
        if timestamp is None:
            timestamp = self._parse_timestamp(decoded.get("time"))

        tags = decoded.get("tags")
        values = decoded
        if isinstance(tags, dict):
            # Only the envelope identifies a reply. Readings must not supply routing fields.
            values = {**decoded, **{k: v for k, v in tags.items() if k not in ("mi", "gw_sn")}}

        canonical = json.dumps(
            decoded,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        # Keep the fallback clock for deduplication only, never as the logger time.
        key = (identifier, timestamp if timestamp is not None else self._clock(), canonical)

        if key in self._seen:
            self.stats.duplicates_ignored += 1
            return None

        self._seen.add(key)
        self._seen_order.append(key)
        while len(self._seen_order) > self._max_seen_packets:
            oldest = self._seen_order.popleft()
            self._seen.discard(oldest)

        self.stats.packets_received += 1
        return ParsedPacket(
            identifier=identifier,
            values=values,
            timestamp=timestamp,
        )
