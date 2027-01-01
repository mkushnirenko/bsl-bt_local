"""Serial WL1001 telemetry requests over the existing notification connection."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable, Container, Mapping
from dataclasses import dataclass
from typing import Any

from .const import (
    CONF_POLL_INTERVAL,
    CONF_UPDATE_MODE,
    DEFAULT_POLL_INTERVAL,
    IDENTIFIER_ALARM,
    IDENTIFIER_CELL_VOLTAGE,
    IDENTIFIER_INVERTER_PROTOCOL,
    IDENTIFIER_MOS_STATUS,
    IDENTIFIER_PACK_SN,
    IDENTIFIER_RACK_INFORMATION,
    IDENTIFIER_TEMPERATURE,
    IDENTIFIER_VERSION,
    MODE_ACTIVE,
    MODE_PASSIVE,
    POLL_INTERVALS,
)
from .parser import ParsedPacket

_LOGGER = logging.getLogger(__name__)

# Only telemetry requests observed in the WL1001 app. MI is echoed in the reply.
TELEMETRY = {
    IDENTIFIER_RACK_INFORMATION: 111,
    IDENTIFIER_ALARM: 3,
    IDENTIFIER_CELL_VOLTAGE: 1,
    IDENTIFIER_TEMPERATURE: 2,
    IDENTIFIER_MOS_STATUS: 10,
}
DEVICE_INFO = {IDENTIFIER_VERSION: 7, IDENTIFIER_PACK_SN: 11, IDENTIFIER_INVERTER_PROTOCOL: 9}
REQUEST_IDS = {**TELEMETRY, **DEVICE_INFO}
REQUEST_TIMEOUT = 5
FAILURE_LIMIT = 3
RETRY_DELAY = 60
GATEWAY_PATTERN = re.compile(r"[A-Za-z0-9]{1,32}")
WriteRequest = Callable[[bytes], Awaitable[None]]


def build_request(identifier: str, gateway: str, timestamp_ms: int) -> bytes:
    """Encode one allowlisted request in the app's compact, framed JSON format."""
    if not GATEWAY_PATTERN.fullmatch(gateway):
        raise ValueError("Invalid WL1001 gateway serial")
    request = {
        "identifier": identifier,
        "mi": REQUEST_IDS[identifier],
        "sn": f"{gateway}_bms",
        "timestamp": timestamp_ms / 1000,
    }
    return b"\x60" + json.dumps(request, separators=(",", ":")).encode() + b"\x27"


@dataclass(slots=True)
class PollStats:
    requests: int = 0
    replies: int = 0
    unmatched_packets: int = 0
    timeouts: int = 0
    write_errors: int = 0
    consecutive_failures: int = 0
    last_reply_ms: int | None = None
    last_error: str | None = None


class TelemetryPoller:
    """Run at most one write and its matching notification at a time."""

    def __init__(self, options: Mapping[str, Any]) -> None:
        self.stats = PollStats()
        self.interval: int | None = None
        self._gateway: str | None = None
        self._pending: str | None = None
        self._reply = asyncio.Event()
        self._wake = asyncio.Event()
        self._reconfigured = asyncio.Event()
        self._writable = False
        self._paused = False
        self.configure(options)

    def configure(self, options: Mapping[str, Any]) -> None:
        """Apply saved options without reconnecting or discarding sensor state."""
        seconds = options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
        if type(seconds) is not int or seconds not in POLL_INTERVALS:
            seconds = DEFAULT_POLL_INTERVAL
        interval = seconds if options.get(CONF_UPDATE_MODE) == MODE_ACTIVE else None
        if self.interval != interval:
            self.interval = interval
            self._reconfigured.set()
            self._wake.set()

    @property
    def mode(self) -> str:
        return MODE_ACTIVE if self.interval is not None else MODE_PASSIVE

    @property
    def status(self) -> str:
        if self.interval is None:
            return "passive"
        if not self._writable:
            return "write_unavailable"
        if self._gateway is None:
            return "waiting_for_gateway"
        return "retry_delay" if self._paused else "polling"

    def reset_connection(self) -> None:
        """Never use a serial or pending reply from an earlier BLE session."""
        self._gateway = None
        self._writable = False
        self._paused = False
        self.stats.consecutive_failures = 0
        self._wake.clear()

    def request_refresh(self) -> None:
        """Bring forward one cycle. Multiple presses share the same wakeup."""
        if self.status == "polling":
            self._wake.set()

    def observe(self, packet: ParsedPacket) -> bool:
        """Learn the gateway and decide whether this packet may update HA."""
        values = packet.values
        gateway = values.get("gw_sn")
        # Use the first broadcast to address active requests before accepting readings.
        if (
            self._gateway is None
            and packet.identifier in REQUEST_IDS
            and isinstance(gateway, str)
            and GATEWAY_PATTERN.fullmatch(gateway)
        ):
            self._gateway = gateway
            self._wake.set()
        mi = values.get("mi")
        if (
            self._pending == packet.identifier
            and not self._reply.is_set()
            and gateway == self._gateway
            and type(mi) is int
            and mi == REQUEST_IDS[self._pending]
        ):
            # Consume at most one reply, even for concatenated notifications.
            self._reply.set()
            return True
        if self.interval is None:
            return True
        self.stats.unmatched_packets += 1
        return False

    async def _request(self, write: WriteRequest, identifier: str) -> None:
        assert self._gateway is not None
        payload = build_request(identifier, self._gateway, time.time_ns() // 1_000_000)
        loop = asyncio.get_running_loop()
        start = loop.time()
        self._pending = identifier
        self._reply.clear()
        stats = self.stats
        stats.requests += 1
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                await write(payload)
                await self._reply.wait()
        except TimeoutError:
            stats.timeouts += 1
            stats.last_error = f"{identifier}: timeout"
        except Exception as err:
            # Keep notifications working even when the adapter rejects a write.
            stats.write_errors += 1
            stats.last_error = f"{identifier}: {type(err).__name__}"
            _LOGGER.debug("WL1001 telemetry request failed", exc_info=True)
        else:
            stats.replies += 1
            stats.last_reply_ms = round((loop.time() - start) * 1000)
            stats.consecutive_failures = 0
            return
        finally:
            self._pending = None
        stats.consecutive_failures += 1

    async def _wait(self, seconds: float, *, between_requests: bool = False) -> None:
        # A manual refresh advances the next cycle, never the remaining requests.
        event = self._reconfigured if between_requests else self._wake
        try:
            async with asyncio.timeout(seconds):
                await event.wait()
        except TimeoutError:
            pass

    async def run(self, write: WriteRequest, *, received_info: Container[str] = ()) -> None:
        """Poll one connection. A slow cycle never creates a queue of missed cycles."""
        self._writable = True
        loop = asyncio.get_running_loop()
        pending_info = list(DEVICE_INFO)
        while True:
            self._wake.clear()
            if self.interval is None or self._gateway is None:
                await self._wake.wait()
                continue

            interval = self.interval
            self._reconfigured.clear()
            # Add at most one startup request without shortening the telemetry spacing.
            extra = next((key for key in pending_info if key not in received_info), None)
            commands = (*TELEMETRY, extra) if extra else tuple(TELEMETRY)
            spacing = interval / len(TELEMETRY)
            next_start = loop.time()
            for identifier in commands:
                delay = next_start - loop.time()
                if delay > 0:
                    await self._wait(delay, between_requests=True)
                    if self.interval != interval:
                        break

                if identifier == extra:
                    # Device details may already have arrived in passive mode.
                    if identifier in received_info or self.stats.consecutive_failures:
                        break
                    pending_info.remove(identifier)

                # Anchor to the actual start so slow replies never cause catch-up bursts.
                next_start = loop.time() + spacing
                await self._request(write, identifier)
                if self.interval != interval or self.stats.consecutive_failures >= FAILURE_LIMIT:
                    break

            if self.interval is None:
                self.stats.consecutive_failures = 0
            elif self.stats.consecutive_failures >= FAILURE_LIMIT:
                _LOGGER.warning("Pausing WL1001 requests for %s s", RETRY_DELAY)
                self._paused = True
                self._wake.clear()
                await self._wait(RETRY_DELAY)
                self._paused = False
                self.stats.consecutive_failures = 0
            elif not self._wake.is_set():
                await self._wait(max(0, next_start - loop.time()))
