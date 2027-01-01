"""Platforms supported by BSL-BT Local."""

from __future__ import annotations

from homeassistant.const import Platform

PLATFORMS: tuple[Platform, ...] = (
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
)
