"""Typed interaction outcome and transition metadata definitions."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class InteractionOutcome(Enum):
    """Outcome recorded for a single Piko interaction cycle."""

    YES = "yes"
    NO = "no"
    IGNORED = "ignored"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class InteractionRecord:
    """Lightweight record describing a completed interaction outcome."""

    interaction_id: int
    outcome: InteractionOutcome


def format_duration(duration_ms: int) -> str:
    """Format a millisecond duration into human-readable minutes or seconds."""
    total_seconds = max(0, round(duration_ms / 1000))
    if total_seconds >= 60 and total_seconds % 60 == 0:
        minutes = total_seconds // 60
        unit = "minute" if minutes == 1 else "minutes"
        return f"{minutes} {unit}"
    unit = "second" if total_seconds == 1 else "seconds"
    return f"{total_seconds} {unit}"
