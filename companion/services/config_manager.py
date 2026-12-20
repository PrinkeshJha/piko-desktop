"""Load and validate reminder definitions from a JSON configuration file."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from companion.core.reminder import Reminder
from companion.services.asset_manager import PROJECT_ROOT

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "reminders.json"

_SAFE_DEFAULTS: tuple[dict[str, Any], ...] = (
    {
        "id": "water",
        "display_name": "Water reminder",
        "message": "Have you had some water yet?",
        "enabled": True,
        "interval_seconds": 1800,
        "snooze_seconds": 300,
        "response_timeout_seconds": 30,
        "question_dialogue": [
            "Heyyy! Have you had some water yet?",
            "Hydration check! Did you drink water?",
        ],
        "priority": 100,
        "positive_dialogue": ["Yay! I'm proud of you!"],
        "negative_dialogue": ["No worries! I'll remind you again in {snooze}."],
        "animation_overrides": {},
    },
    {
        "id": "stretch",
        "display_name": "Stretch reminder",
        "message": "Time for a little stretch?",
        "enabled": True,
        "interval_seconds": 3600,
        "snooze_seconds": 600,
        "response_timeout_seconds": 30,
        "question_dialogue": ["Time for a little stretch?", "Ready to stretch a bit?"],
        "priority": 70,
        "positive_dialogue": ["Nice stretch! Your body thanks you."],
        "negative_dialogue": ["That's okay! I'll check again in {snooze}."],
        "animation_overrides": {"asking": "idle"},
    },
    {
        "id": "dsa_practice",
        "display_name": "DSA practice reminder",
        "message": "Ready for a little DSA practice?",
        "enabled": True,
        "interval_seconds": 86400,
        "snooze_seconds": 1800,
        "response_timeout_seconds": 60,
        "question_dialogue": [
            "Ready for a little DSA practice?",
            "Want to spend a little time on DSA today?",
        ],
        "priority": 50,
        "positive_dialogue": ["Great session! Keep learning at your pace."],
        "negative_dialogue": ["No problem! I'll give you another chance in {snooze}."],
        "animation_overrides": {"asking": "idle"},
    },
    {
        "id": "eye_break",
        "display_name": "Eye break",
        "message": "Look away and rest your eyes for a moment.",
        "enabled": False,
        "interval_seconds": 1200,
        "snooze_seconds": 300,
        "response_timeout_seconds": 30,
        "question_dialogue": ["Rest your eyes for a moment?", "Time for an eye break?"],
        "priority": 60,
        "positive_dialogue": ["Lovely, your eyes deserve a break!"],
        "negative_dialogue": ["No rush. I'll ask again in {snooze}."],
        "animation_overrides": {"asking": "idle"},
    },
    {
        "id": "posture",
        "display_name": "Posture reminder",
        "message": "Quick posture check: are you sitting comfortably?",
        "enabled": False,
        "interval_seconds": 3600,
        "snooze_seconds": 600,
        "response_timeout_seconds": 30,
        "question_dialogue": ["Quick posture check?", "Are you sitting comfortably?"],
        "priority": 40,
        "positive_dialogue": ["Looking comfy! Keep taking care of yourself."],
        "negative_dialogue": ["That's okay. I'll check again in {snooze}."],
        "animation_overrides": {"asking": "idle"},
    },
    {
        "id": "work_break",
        "display_name": "Work break",
        "message": "You've been working hard. Take a short break?",
        "enabled": False,
        "interval_seconds": 7200,
        "snooze_seconds": 900,
        "response_timeout_seconds": 30,
        "question_dialogue": ["Take a short work break?", "Ready for a quick reset?"],
        "priority": 30,
        "positive_dialogue": ["Good choice! Enjoy your break."],
        "negative_dialogue": ["Okay! I'll check back in {snooze}."],
        "animation_overrides": {"asking": "idle"},
    },
)


def default_reminders() -> tuple[Reminder, ...]:
    return tuple(_reminder_from_data(item) for item in _SAFE_DEFAULTS)


def _reminder_from_data(data: dict[str, Any]) -> Reminder:
    return Reminder(
        reminder_id=data["id"],
        display_name=data["display_name"],
        message=data["message"],
        enabled=data["enabled"],
        interval_seconds=data["interval_seconds"],
        snooze_seconds=data["snooze_seconds"],
        response_timeout_seconds=data["response_timeout_seconds"],
        question_dialogue=tuple(data.get("question_dialogue", ())),
        priority=data.get("priority", 0),
        positive_dialogue=tuple(data.get("positive_dialogue", ())),
        negative_dialogue=tuple(data.get("negative_dialogue", ())),
        animation_overrides=dict(data.get("animation_overrides", {})),
    )


class ConfigManager:
    """Provide safe defaults without rewriting malformed user configuration."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
        self._reminders = default_reminders()
        self._queue_cooldown_seconds = 30
        self._using_defaults = False

    @property
    def queue_cooldown_seconds(self) -> int:
        return self._queue_cooldown_seconds

    @property
    def using_defaults(self) -> bool:
        return self._using_defaults

    def load(self) -> tuple[Reminder, ...]:
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
            reminders, cooldown = self._validate_document(data)
        except FileNotFoundError:
            logger.warning("Reminder config missing at %s; using safe defaults", self.path)
            self._use_defaults()
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            logger.error(
                "Reminder config at %s is invalid (%s); using safe defaults without overwriting it",
                self.path,
                exc,
            )
            self._use_defaults()
        else:
            self._reminders = tuple(reminders)
            self._queue_cooldown_seconds = cooldown
            self._using_defaults = False
            logger.info("Loaded %d reminders from %s", len(reminders), self.path)
        return self._reminders

    def get_reminders(self) -> tuple[Reminder, ...]:
        return self._reminders

    def get_reminder(self, reminder_id: str) -> Reminder | None:
        return next(
            (item for item in self._reminders if item.reminder_id == reminder_id),
            None,
        )

    def _validate_document(self, data: Any) -> tuple[list[Reminder], int]:
        if not isinstance(data, dict):
            raise ValueError("configuration root must be an object")
        raw_reminders = data.get("reminders")
        if not isinstance(raw_reminders, list) or not raw_reminders:
            raise ValueError("reminders must be a non-empty array")
        cooldown = data.get("queue_cooldown_seconds", 30)
        if isinstance(cooldown, bool) or not isinstance(cooldown, int) or cooldown < 0:
            raise ValueError("queue_cooldown_seconds must be a non-negative integer")
        reminders: list[Reminder] = []
        seen: set[str] = set()
        required = (
            "id",
            "display_name",
            "message",
            "enabled",
            "interval_seconds",
            "snooze_seconds",
            "response_timeout_seconds",
        )
        for index, item in enumerate(raw_reminders):
            if not isinstance(item, dict):
                raise ValueError(f"reminder at index {index} must be an object")
            missing = [key for key in required if key not in item]
            if missing:
                raise ValueError(
                    f"reminder at index {index} missing fields: {', '.join(missing)}"
                )
            reminder = _reminder_from_data(item)
            if reminder.reminder_id in seen:
                raise ValueError(f"duplicate reminder id: {reminder.reminder_id}")
            seen.add(reminder.reminder_id)
            reminders.append(reminder)
        return reminders, cooldown

    def _use_defaults(self) -> None:
        self._reminders = default_reminders()
        self._queue_cooldown_seconds = 30
        self._using_defaults = True
