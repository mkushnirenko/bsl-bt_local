"""Independent last-good readings for the two battery balancing fields."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from .const import STALE_AFTER

MAX_VALUE_LENGTH = 96


def parse_balance(value: Any) -> bool | None:
    """Preserve the non-zero rule and accept explicit switch and enum values."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if isinstance(value, str):
        if len(value) > MAX_VALUE_LENGTH:
            return None
        text = value.strip().lower()
        if text in {"true", "on", "yes", "balancing", "active"}:
            return True
        if text in {"false", "off", "no", "idle", "inactive"}:
            return False
        try:
            value = float(text)
        except ValueError:
            return None
    if isinstance(value, float) and math.isfinite(value):
        return value != 0
    return None


@dataclass(slots=True)
class BalanceReading:
    """Track the last usable value separately from the latest alarm sample."""

    active: bool | None = None
    raw: bool | int | float | str | None = None
    last_valid_at: datetime | None = None
    last_sample: str = "waiting"
    restored: bool = False

    def update(self, fields: dict[str, Any], key: str, now: datetime) -> dict[str, Any]:
        """Return a bounded diagnostic sample, including absent or invalid fields."""
        if key not in fields:
            self.last_sample = "missing"
            return {"status": self.last_sample}

        raw = fields[key]
        active = parse_balance(raw)
        if active is None:
            self.last_sample = "invalid"
            if isinstance(raw, (list, dict)) or (isinstance(raw, float) and not math.isfinite(raw)):
                raw = repr(raw)
            if isinstance(raw, str):
                raw = raw[:MAX_VALUE_LENGTH]
        else:
            self.last_sample = "valid"
            self.restored = False
            self.active = active
            self.raw = raw
            self.last_valid_at = now
        return {"status": self.last_sample, "raw": raw, "active": active}

    def snapshot(self) -> dict[str, Any]:
        """Only persist the value and the time it was actually received."""
        return {
            "raw_value": self.raw,
            "last_valid_at": self.last_valid_at.isoformat() if self.last_valid_at else None,
        }

    def restore(self, data: Any) -> None:
        """Do not give a restored reading a fresh timestamp."""
        if not isinstance(data, dict) or self.last_valid_at is not None:
            return
        active = parse_balance(data.get("raw_value"))
        if active is None:
            return
        try:
            received = datetime.fromisoformat(data["last_valid_at"])
        except (KeyError, TypeError, ValueError):
            return
        if received.tzinfo is None or received > datetime.now(UTC):
            return
        self.active = active
        self.raw = data["raw_value"]
        self.last_valid_at = received
        self.last_sample = "restored"
        self.restored = True

    def attributes(self, now: datetime | None = None) -> dict[str, Any]:
        """Report age at publication, including repeated identical readings."""
        age = (now or datetime.now(UTC)) - self.last_valid_at if self.last_valid_at else None
        stale = age is None or age >= STALE_AFTER or self.restored
        return {
            **self.snapshot(),
            "last_sample": self.last_sample,
            "age_seconds": max(0, int(age.total_seconds())) if age is not None else None,
            "stale": stale,
            "cached": self.active is not None and (stale or self.last_sample != "valid"),
        }
