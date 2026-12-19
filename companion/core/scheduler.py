"""Lightweight single-shot reminder scheduler with outcome-based snooze."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QTimer, Signal

from companion.config import (
    STARTUP_REMINDER_DELAY_MS,
    TESTING_REMINDER_INTERVAL_MS,
    TESTING_SNOOZE_INTERVAL_MS,
)
from companion.core.events import InteractionOutcome

logger = logging.getLogger(__name__)


class ReminderScheduler(QObject):
    """Schedules single-shot reminders independently of any UI widgets.

    Maintains at most one pending ``QTimer`` so normal and snooze reminders
    can never run simultaneously.
    """

    reminder_due = Signal()

    def __init__(
        self,
        initial_delay_ms: int = STARTUP_REMINDER_DELAY_MS,
        interval_ms: int = TESTING_REMINDER_INTERVAL_MS,
        snooze_interval_ms: int = TESTING_SNOOZE_INTERVAL_MS,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._initial_delay_ms = max(0, initial_delay_ms)
        self._interval_ms = max(0, interval_ms)
        self._snooze_interval_ms = max(0, snooze_interval_ms)
        self._last_scheduled_ms: int | None = None

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)

    @property
    def initial_delay_ms(self) -> int:
        """Delay in milliseconds before the first reminder after startup."""
        return self._initial_delay_ms

    @property
    def interval_ms(self) -> int:
        """Normal recurring interval in milliseconds."""
        return self._interval_ms

    @property
    def snooze_interval_ms(self) -> int:
        """Snooze delay in milliseconds used after a NO outcome."""
        return self._snooze_interval_ms

    @property
    def last_scheduled_ms(self) -> int | None:
        """Duration in milliseconds used the last time a timer was scheduled."""
        return self._last_scheduled_ms

    @property
    def is_active(self) -> bool:
        """Whether a reminder timer is currently pending."""
        return self._timer.isActive()

    def delay_for_outcome(self, outcome: InteractionOutcome) -> int:
        """Return the next reminder delay for ``outcome``."""
        if outcome == InteractionOutcome.NO:
            return self._snooze_interval_ms
        return self._interval_ms

    def start(self, delay_ms: int | None = None) -> None:
        """Start (or replace) the pending single-shot reminder timer.

        Defaults to ``initial_delay_ms`` when ``delay_ms`` is omitted.
        """
        duration = self._initial_delay_ms if delay_ms is None else max(0, delay_ms)
        self._timer.stop()
        self._last_scheduled_ms = duration
        self._timer.start(duration)
        logger.info("Reminder scheduled in %.2f s", duration / 1000.0)

    def schedule_for_outcome(self, outcome: InteractionOutcome) -> int:
        """Stop any pending timer and schedule the next delay for ``outcome``."""
        duration = self.delay_for_outcome(outcome)
        logger.info(
            "Scheduling next reminder for outcome=%s (%.2f s)",
            outcome.name,
            duration / 1000.0,
        )
        self.start(delay_ms=duration)
        return duration

    def restart(self) -> None:
        """Stop any pending timer and schedule the next regular interval."""
        self.start(delay_ms=self._interval_ms)

    def stop(self) -> None:
        """Cancel any pending reminder timer."""
        if self._timer.isActive():
            self._timer.stop()
            logger.info("Pending reminder timer stopped")

    def trigger_now(self) -> None:
        """Cancel any pending timer and emit ``reminder_due`` immediately."""
        self._timer.stop()
        logger.info("Reminder triggered manually")
        self.reminder_due.emit()

    def _on_timeout(self) -> None:
        logger.info("Reminder triggered by timer")
        self.reminder_due.emit()
