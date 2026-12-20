"""Randomized, lightweight character dialogue selection."""

from __future__ import annotations

import json
import logging
import random
from pathlib import Path
from collections.abc import Sequence

from PySide6.QtCore import QObject

from companion.services.asset_manager import PROJECT_ROOT

logger = logging.getLogger(__name__)


class DialogueManager(QObject):
    """Choose varied dialogue from a local JSON file."""

    def __init__(
        self,
        dialogue_path: str | Path | None = None,
        rng: random.Random | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.path = (
            Path(dialogue_path)
            if dialogue_path is not None
            else PROJECT_ROOT / "assets" / "characters" / "piko_anime" / "dialogues.json"
        )
        self._rng = rng or random.Random()
        self._dialogues: dict[str, list[str]] = {}
        self._history: dict[str, str | None] = {}
        self.reload()

    def reload(self) -> bool:
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Dialogue file unavailable (%s); using fallbacks", exc)
            self._dialogues = {}
            return False
        if not isinstance(data, dict):
            logger.warning("Dialogue file must contain a JSON object")
            return False
        cleaned: dict[str, list[str]] = {}
        for category, values in data.items():
            if isinstance(values, list):
                cleaned[str(category)] = [
                    str(value) for value in values if isinstance(value, str)
                ]
        self._dialogues = cleaned
        return True

    def get_dialogue(self, category: str) -> str:
        return self._select(category, self._dialogues.get(category, []))

    def get_reminder_dialogue(self, reminder: object, category: str) -> str:
        """Prefer reminder-specific text, falling back to shared personality lines."""
        values = getattr(reminder, f"{category}_dialogue", ())
        if values:
            reminder_id = getattr(reminder, "reminder_id", "unknown")
            return self._select(
                f"{reminder_id}:{category}",
                list(values),
            )
        if category == "question":
            message = getattr(reminder, "message", None)
            if isinstance(message, str) and message:
                return message
        return self.get_dialogue(category)

    def _select(self, key: str, values: Sequence[str]) -> str:
        if not values:
            return self._fallback(key.rsplit(":", 1)[-1])
        available = values if len(values) == 1 else [
            value for value in values if value != self._history.get(key)
        ] or list(values)
        selected = self._rng.choice(available)
        self._history[key] = selected
        return selected

    next = get_dialogue

    def _fallback(self, category: str) -> str:
        return {
            "reminder": "Hey! Have you had some water yet?",
            "positive": "Yay! I'm proud of you!",
            "negative": "No worries! Take a little water break when you can.",
            "ignored": "Okay, I'll check on you later.",
            "goodbye": "See you soon!",
        }.get(category, "Hey!")
