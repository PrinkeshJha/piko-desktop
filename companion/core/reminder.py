"""Validated reminder definition shared by config, engine, queue, and controller."""

from __future__ import annotations

from dataclasses import dataclass, field
import re


_REMINDER_ID = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass
class Reminder:
    reminder_id: str
    display_name: str
    message: str
    enabled: bool
    interval_seconds: int
    snooze_seconds: int
    response_timeout_seconds: int
    question_dialogue: tuple[str, ...] = ()
    priority: int = 0
    positive_dialogue: tuple[str, ...] = ()
    negative_dialogue: tuple[str, ...] = ()
    animation_overrides: dict[str, str] = field(default_factory=dict)
    next_scheduled_at: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.reminder_id, str) or not _REMINDER_ID.fullmatch(self.reminder_id):
            raise ValueError(f"invalid reminder id: {self.reminder_id!r}")
        if not isinstance(self.display_name, str) or not self.display_name.strip():
            raise ValueError("display_name must be a non-empty string")
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError("message must be a non-empty string")
        if not isinstance(self.enabled, bool):
            raise ValueError("enabled must be a boolean")
        for field_name in (
            "interval_seconds",
            "snooze_seconds",
            "response_timeout_seconds",
        ):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{field_name} must be a positive integer")
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise ValueError("priority must be an integer")
        for field_name in (
            "question_dialogue",
            "positive_dialogue",
            "negative_dialogue",
        ):
            values = getattr(self, field_name)
            if not isinstance(values, (tuple, list)) or any(
                not isinstance(text, str) or not text.strip() for text in values
            ):
                raise ValueError(f"{field_name} must contain non-empty strings")
            setattr(self, field_name, tuple(values))
        if not isinstance(self.animation_overrides, dict) or any(
            not isinstance(key, str)
            or not isinstance(value, str)
            or not value.strip()
            for key, value in self.animation_overrides.items()
        ):
            raise ValueError("animation_overrides must map state names to animation IDs")
