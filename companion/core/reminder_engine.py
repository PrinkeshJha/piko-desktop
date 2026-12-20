"""Deadline-based independent reminder scheduling and serialized queueing."""

from __future__ import annotations

from dataclasses import dataclass
import heapq
import logging
import math
import time
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from companion.core.events import InteractionOutcome
from companion.core.reminder import Reminder

logger = logging.getLogger(__name__)

Clock = Callable[[], float]
_MAX_QT_TIMER_MS = 2_147_483_647


class ReminderEngine(QObject):
    """Schedules enabled reminders using one timer and monotonic deadlines.

    An overdue reminder is emitted once, then its next ordinary deadline is
    anchored at the current monotonic time. This coalesces missed occurrences
    after sleep instead of replaying every missed interval.
    """

    reminder_due = Signal(object, float, bool)
    reminder_disabled = Signal(str)
    reminder_cancelled = Signal(str)

    def __init__(
        self,
        reminders: tuple[Reminder, ...] | list[Reminder] = (),
        clock: Clock = time.monotonic,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._clock = clock
        self._reminders: dict[str, Reminder] = {}
        self._deadlines: dict[str, float] = {}
        self._running = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.process_due)
        self.register_reminders(reminders)

    @property
    def is_active(self) -> bool:
        return self._timer.isActive()

    @property
    def is_running(self) -> bool:
        return self._running

    def register_reminders(self, reminders: tuple[Reminder, ...] | list[Reminder]) -> None:
        items = tuple(reminders)
        ids = [reminder.reminder_id for reminder in items]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate reminder id in registration batch")
        existing = set(self._reminders)
        duplicate = next(
            (reminder_id for reminder_id in ids if reminder_id in existing),
            None,
        )
        if duplicate is not None:
            raise ValueError(f"duplicate reminder id: {duplicate}")
        for reminder in items:
            self._reminders[reminder.reminder_id] = reminder
            logger.info(
                "Reminder registered id=%s enabled=%s priority=%d",
                reminder.reminder_id,
                reminder.enabled,
                reminder.priority,
            )

    def reminders(self) -> tuple[Reminder, ...]:
        return tuple(self._reminders.values())

    def get_reminder(self, reminder_id: str) -> Reminder | None:
        return self._reminders.get(reminder_id)

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        now = self._clock()
        for reminder in self._reminders.values():
            if reminder.enabled and reminder.reminder_id not in self._deadlines:
                self._set_deadline(reminder, now + reminder.interval_seconds)
        logger.info("Reminder engine started (%d enabled)", len(self._deadlines))
        self._arm_timer()

    def set_enabled(self, reminder_id: str, enabled: bool) -> bool:
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be a boolean")
        reminder = self._reminders.get(reminder_id)
        if reminder is None:
            logger.warning("Cannot change unknown reminder id=%s", reminder_id)
            return False
        if reminder.enabled == enabled:
            return True
        reminder.enabled = enabled
        if enabled:
            if self._running:
                self._set_deadline(reminder, self._clock() + reminder.interval_seconds)
            logger.info("Reminder enabled id=%s", reminder_id)
        else:
            self._deadlines.pop(reminder_id, None)
            reminder.next_scheduled_at = None
            self.reminder_disabled.emit(reminder_id)
            logger.info("Reminder disabled id=%s", reminder_id)
        self._arm_timer()
        return True

    def trigger_manual(self, reminder_id: str) -> bool:
        reminder = self._reminders.get(reminder_id)
        if reminder is None:
            logger.warning("Cannot manually trigger unknown reminder id=%s", reminder_id)
            return False
        logger.info("Manual reminder trigger id=%s", reminder_id)
        self.reminder_due.emit(reminder, self._clock(), True)
        return True

    def complete(self, reminder_id: str, outcome: InteractionOutcome) -> float | None:
        reminder = self._reminders.get(reminder_id)
        if reminder is None:
            logger.warning("Cannot complete unknown reminder id=%s", reminder_id)
            return None
        if not reminder.enabled:
            self._deadlines.pop(reminder_id, None)
            reminder.next_scheduled_at = None
            self._arm_timer()
            return None
        delay = (
            reminder.snooze_seconds
            if outcome == InteractionOutcome.NO
            else reminder.interval_seconds
        )
        self._set_deadline(reminder, self._clock() + delay)
        label = "snooze" if outcome == InteractionOutcome.NO else "normal"
        logger.info(
            "Reminder completed id=%s outcome=%s; %s scheduled in %ds",
            reminder_id,
            outcome.name,
            label,
            delay,
        )
        self._arm_timer()
        return delay

    def cancel(self, reminder_id: str) -> bool:
        reminder = self._reminders.get(reminder_id)
        if reminder is None:
            return False
        self._deadlines.pop(reminder_id, None)
        reminder.next_scheduled_at = None
        self.reminder_cancelled.emit(reminder_id)
        self._arm_timer()
        logger.info("Reminder deadline cancelled id=%s", reminder_id)
        return True

    def upcoming(self) -> tuple[tuple[Reminder, float], ...]:
        return tuple(
            (self._reminders[reminder_id], deadline)
            for reminder_id, deadline in sorted(
                self._deadlines.items(),
                key=lambda pair: (pair[1], pair[0]),
            )
        )

    def process_due(self) -> int:
        if not self._running:
            return 0
        now = self._clock()
        due = sorted(
            (
                (self._deadlines[reminder_id], reminder_id)
                for reminder_id in self._deadlines
                if self._deadlines[reminder_id] <= now
            ),
            key=lambda item: (-self._reminders[item[1]].priority, item[0], item[1]),
        )
        for deadline, reminder_id in due:
            reminder = self._reminders[reminder_id]
            if not reminder.enabled:
                self._deadlines.pop(reminder_id, None)
                reminder.next_scheduled_at = None
                self.reminder_disabled.emit(reminder_id)
                continue
            missed = now - deadline
            if missed >= reminder.interval_seconds:
                logger.info(
                    "Overdue reminder coalesced id=%s missed=%.1fs",
                    reminder_id,
                    missed,
                )
            logger.info("Reminder due id=%s deadline=%.3f", reminder_id, deadline)
            self._set_deadline(reminder, now + reminder.interval_seconds)
            self.reminder_due.emit(reminder, deadline, False)
        self._arm_timer()
        return len(due)

    def shutdown(self) -> None:
        self._running = False
        self._timer.stop()
        self._deadlines.clear()
        for reminder in self._reminders.values():
            reminder.next_scheduled_at = None
        logger.info("Reminder engine shutdown")

    def _set_deadline(self, reminder: Reminder, deadline: float) -> None:
        self._deadlines[reminder.reminder_id] = deadline
        reminder.next_scheduled_at = deadline
        logger.info(
            "Reminder scheduled id=%s in %.1fs (deadline=%.3f)",
            reminder.reminder_id,
            max(0.0, deadline - self._clock()),
            deadline,
        )

    def _arm_timer(self) -> None:
        self._timer.stop()
        if not self._running or not self._deadlines:
            return
        deadline = min(self._deadlines.values())
        delay_ms = min(
            _MAX_QT_TIMER_MS,
            max(1, math.ceil((deadline - self._clock()) * 1000)),
        )
        self._timer.start(delay_ms)


@dataclass(frozen=True)
class QueuedReminder:
    reminder: Reminder
    deadline: float
    manual: bool


class ReminderQueue(QObject):
    """Priority queue that serializes reminders and applies an interaction cooldown."""

    reminder_ready = Signal(object)

    def __init__(
        self,
        cooldown_seconds: int = 30,
        clock: Clock = time.monotonic,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        if (
            isinstance(cooldown_seconds, bool)
            or not isinstance(cooldown_seconds, int)
            or cooldown_seconds < 0
        ):
            raise ValueError("cooldown_seconds must be non-negative")
        self.cooldown_seconds = cooldown_seconds
        self._clock = clock
        self._heap: list[tuple[int, float, int, str, Reminder, bool]] = []
        self._pending_ids: set[str] = set()
        self._active_id: str | None = None
        self._active_entry: tuple[int, float, int, str, Reminder, bool] | None = None
        self._sequence = 0
        self._last_completed_at: float | None = None
        self._paused = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.process)

    @property
    def active_reminder_id(self) -> str | None:
        return self._active_id

    @property
    def pending(self) -> tuple[QueuedReminder, ...]:
        ordered = sorted(self._heap)
        return tuple(
            QueuedReminder(reminder, deadline, manual)
            for _priority, deadline, _sequence, _reminder_id, reminder, manual in ordered
        )

    def enqueue(self, reminder: Reminder, deadline: float, manual: bool = False) -> bool:
        reminder_id = reminder.reminder_id
        if not reminder.enabled and not manual:
            return False
        if reminder_id == self._active_id or reminder_id in self._pending_ids:
            logger.info("Duplicate reminder queue entry ignored id=%s", reminder_id)
            return False
        self._sequence += 1
        heapq.heappush(
            self._heap,
            (
                -reminder.priority,
                deadline,
                self._sequence,
                reminder_id,
                reminder,
                manual,
            ),
        )
        self._pending_ids.add(reminder_id)
        logger.info(
            "Reminder queued id=%s priority=%d deadline=%.3f manual=%s",
            reminder_id,
            reminder.priority,
            deadline,
            manual,
        )
        self.process()
        return True

    def remove_pending(self, reminder_id: str) -> None:
        if reminder_id not in self._pending_ids:
            return
        self._heap = [
            item for item in self._heap if item[3] != reminder_id
        ]
        heapq.heapify(self._heap)
        self._pending_ids.discard(reminder_id)
        logger.info("Pending reminder removed from queue id=%s", reminder_id)
        self.process()

    remove_disabled = remove_pending

    def defer_active(self) -> None:
        if self._active_entry is None:
            return
        entry = self._active_entry
        self._active_entry = None
        self._active_id = None
        self._pending_ids.add(entry[3])
        heapq.heappush(self._heap, entry)
        logger.info("Reminder returned to queue id=%s", entry[3])

    def complete(self, reminder_id: str) -> bool:
        if self._active_id != reminder_id:
            logger.warning(
                "Queue completion mismatch id=%s active=%s",
                reminder_id,
                self._active_id,
            )
            return False
        self._active_id = None
        self._active_entry = None
        self._last_completed_at = self._clock()
        logger.info("Reminder queue released id=%s", reminder_id)
        self.process()
        return True

    def process(self) -> None:
        if self._paused or self._active_id is not None or not self._heap:
            return
        if self._last_completed_at is not None:
            remaining = (
                self._last_completed_at + self.cooldown_seconds - self._clock()
            )
            if remaining > 0:
                self._timer.start(
                    min(_MAX_QT_TIMER_MS, max(1, math.ceil(remaining * 1000)))
                )
                return
        self._timer.stop()
        while self._heap:
            _priority, _deadline, _sequence, reminder_id, reminder, manual = (
                heapq.heappop(self._heap)
            )
            self._pending_ids.discard(reminder_id)
            if not reminder.enabled and not manual:
                continue
            self._active_id = reminder_id
            self._active_entry = (
                _priority,
                _deadline,
                _sequence,
                reminder_id,
                reminder,
                manual,
            )
            logger.info("Processing reminder queue id=%s", reminder_id)
            self.reminder_ready.emit(reminder)
            return

    def pause(self) -> None:
        self._paused = True
        self._timer.stop()

    def resume(self) -> None:
        self._paused = False
        self.process()

    def shutdown(self) -> None:
        self._timer.stop()
        self._heap.clear()
        self._pending_ids.clear()
        self._active_id = None
        self._active_entry = None
        self._paused = True

