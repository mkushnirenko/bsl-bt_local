"""Diagnostics support for BSL-BT Local."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import STALE_AFTER
from .coordinator import BSLDataUpdateCoordinator


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a BSL config entry."""
    coordinator: BSLDataUpdateCoordinator = entry.runtime_data
    state = coordinator.state

    return {
        "entry": {
            "title": entry.title,
            "unique_id": entry.unique_id,
            "data": dict(entry.data),
        },
        "bluetooth": {
            "address": coordinator.address,
            "connected": coordinator.connected,
            "last_error": coordinator.last_error,
            "watchdog_timeout_seconds": int(STALE_AFTER.total_seconds()),
            "watchdog_reconnects": coordinator.watchdog_reconnects,
            "last_timeout_at": (
                coordinator.last_timeout_at.isoformat() if coordinator.last_timeout_at else None
            ),
        },
        "polling": {
            "mode": coordinator.poller.mode,
            "interval_seconds": coordinator.poller.interval,
            "status": coordinator.poller.status if coordinator.connected else "disconnected",
            "stats": asdict(coordinator.poller.stats),
        },
        "parser": {
            "buffer_size": coordinator.parser.buffer_size,
            "stats": asdict(coordinator.parser.stats),
        },
        "packets": {
            "first_packet_at": (
                state.first_packet_at.isoformat() if state.first_packet_at else None
            ),
            "last_packet_at": (state.last_packet_at.isoformat() if state.last_packet_at else None),
            "logger_packet_at": (
                state.logger_packet_at.isoformat() if state.logger_packet_at else None
            ),
            "last_identifier": state.last_identifier,
            "packet_count": state.packet_count,
            "unknown_packet_count": state.unknown_packet_count,
            "known_identifiers": dict(state.packet_identifiers),
            "last_received_by_identifier": state.packet_receipt_times(),
            "unknown_identifiers": dict(state.unknown_identifiers),
        },
        "balance": {
            "balance": state.balance_reading.attributes(),
            "EquilibriumState": state.equilibrium_reading.attributes(),
            "history": list(state.balance_history),
        },
        "state": {
            "gateway_serial": state.gateway_serial,
            "rack": dict(state.rack),
            "cells_mv": dict(sorted(state.cells_mv.items())),
            "temperatures_c": dict(sorted(state.temperatures_c.items())),
            "mos": dict(state.mos),
            "alarm": dict(state.alarm),
            "location_keys": sorted(state.location),
            "pack_serial": state.pack_serial,
            "firmware_version": state.firmware_version,
            "raw_payloads": dict(state.raw_payloads),
        },
    }
