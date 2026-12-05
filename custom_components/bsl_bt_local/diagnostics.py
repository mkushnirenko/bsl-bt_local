"""Diagnostics support for BSL-BT Local."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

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
            "last_identifier": state.last_identifier,
            "packet_count": state.packet_count,
            "unknown_packet_count": state.unknown_packet_count,
            "known_identifiers": dict(state.packet_identifiers),
            "unknown_identifiers": dict(state.unknown_identifiers),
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
            "inverter_protocol": state.inverter_protocol,
            "raw_payloads": dict(state.raw_payloads),
        },
    }
