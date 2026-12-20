"""Phase 5 configuration, independent scheduling, and queue tests."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from companion.config import APP_NAME
from companion.core import (
    AnimationEngine,
    CompanionState,
    CompanionStateMachine,
    InteractionOutcome,
    PikoController,
    Reminder,
    ReminderEngine,
    ReminderQueue,
)
from companion.services.config_manager import ConfigManager, default_reminders
from companion.ui import OverlayWindow, SystemTrayManager


def _reminder(
    reminder_id: str,
    interval: int,
    *,
    priority: int = 0,
    snooze: int = 3,
    timeout: int = 5,
    enabled: bool = True,
) -> Reminder:
    return Reminder(
        reminder_id=reminder_id,
        display_name=reminder_id.title(),
        message=f"{reminder_id} question?",
        enabled=enabled,
        interval_seconds=interval,
        snooze_seconds=snooze,
        response_timeout_seconds=timeout,
        priority=priority,
        positive_dialogue=(f"{reminder_id} good!",),
        negative_dialogue=(f"Try in {{snooze}} ({reminder_id})",),
        animation_overrides={"asking": "idle", "happy": "goodbye"},
    )


def _wait_until(predicate, timeout_ms: int = 1000) -> bool:
    if predicate():
        return True
    loop = QEventLoop()
    poll = QTimer()
    poll.setInterval(5)
    poll.timeout.connect(lambda: loop.quit() if predicate() else None)
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(loop.quit)
    poll.start()
    timeout.start(timeout_ms)
    loop.exec()
    poll.stop()
    timeout.stop()
    return predicate()


class Phase5ConfigTests(unittest.TestCase):
    def test_default_json_has_required_reminders_and_values(self) -> None:
        manager = ConfigManager()
        reminders = manager.load()
        by_id = {reminder.reminder_id: reminder for reminder in reminders}
        self.assertEqual(by_id["water"].interval_seconds, 30 * 60)
        self.assertEqual(by_id["stretch"].interval_seconds, 60 * 60)
        self.assertEqual(by_id["dsa_practice"].interval_seconds, 24 * 60 * 60)
        self.assertTrue(by_id["water"].enabled)
        self.assertFalse(by_id["eye_break"].enabled)
        self.assertEqual(manager.queue_cooldown_seconds, 30)

    def test_missing_and_malformed_configs_use_defaults_without_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reminders.json"
            missing = ConfigManager(path)
            self.assertEqual(len(missing.load()), len(default_reminders()))
            self.assertTrue(missing.using_defaults)
            self.assertFalse(path.exists())

            path.write_text('{"reminders":[', encoding="utf-8")
            malformed = ConfigManager(path)
            self.assertEqual(len(malformed.load()), len(default_reminders()))
            self.assertTrue(malformed.using_defaults)
            self.assertEqual(path.read_text(encoding="utf-8"), '{"reminders":[')

    def test_duplicate_ids_and_invalid_durations_fall_back(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reminders.json"
            base = {
                "id": "water",
                "display_name": "Water",
                "message": "Drink?",
                "enabled": True,
                "interval_seconds": 30,
                "snooze_seconds": 5,
                "response_timeout_seconds": 5,
            }
            path.write_text(
                json.dumps({"reminders": [base, base]}), encoding="utf-8"
            )
            duplicate = ConfigManager(path)
            duplicate.load()
            self.assertTrue(duplicate.using_defaults)

            base["interval_seconds"] = 0
            path.write_text(json.dumps({"reminders": [base]}), encoding="utf-8")
            invalid = ConfigManager(path)
            invalid.load()
            self.assertTrue(invalid.using_defaults)

    def test_reminder_model_rejects_invalid_values(self) -> None:
        with self.assertRaises(ValueError):
            _reminder("bad-id", 30)
        with self.assertRaises(ValueError):
            _reminder("water", 0)


class Phase5EngineAndQueueTests(unittest.TestCase):
    def test_independent_deadlines_and_outcome_rescheduling(self) -> None:
        now = [100.0]
        water = _reminder("water", 10, priority=10, snooze=3)
        stretch = _reminder("stretch", 10, priority=1, snooze=7)
        engine = ReminderEngine([water, stretch], clock=lambda: now[0])
        due: list[tuple[str, float, bool]] = []
        engine.reminder_due.connect(
            lambda reminder, deadline, manual: due.append(
                (reminder.reminder_id, deadline, manual)
            )
        )
        engine.start()
        self.assertEqual(dict((r.reminder_id, d) for r, d in engine.upcoming()), {
            "water": 110.0,
            "stretch": 110.0,
        })

        now[0] = 110.0
        self.assertEqual(engine.process_due(), 2)
        self.assertEqual([item[0] for item in due], ["water", "stretch"])
        self.assertEqual({deadline for _id, deadline, _manual in due}, {110.0})

        engine.complete("water", InteractionOutcome.NO)
        engine.complete("stretch", InteractionOutcome.YES)
        deadlines = {r.reminder_id: d for r, d in engine.upcoming()}
        self.assertEqual(deadlines, {"water": 113.0, "stretch": 120.0})
        engine.shutdown()
        self.assertFalse(engine.is_active)

    def test_overdue_deadlines_coalesce_after_sleep(self) -> None:
        now = [0.0]
        reminders = [_reminder("water", 10), _reminder("stretch", 20)]
        engine = ReminderEngine(reminders, clock=lambda: now[0])
        due_ids: list[str] = []
        engine.reminder_due.connect(lambda reminder, _deadline, _manual: due_ids.append(reminder.reminder_id))
        engine.start()
        now[0] = 1000.0
        self.assertEqual(engine.process_due(), 2)
        self.assertCountEqual(due_ids, ["water", "stretch"])
        deadlines = {reminder.reminder_id: deadline for reminder, deadline in engine.upcoming()}
        self.assertEqual(deadlines, {"water": 1010.0, "stretch": 1020.0})
        self.assertEqual(engine.process_due(), 0)
        engine.shutdown()

    def test_enable_disable_manual_trigger_and_shutdown(self) -> None:
        now = [10.0]
        water = _reminder("water", 20)
        stretch = _reminder("stretch", 40, enabled=False)
        engine = ReminderEngine([water, stretch], clock=lambda: now[0])
        due: list[tuple[str, bool]] = []
        engine.reminder_due.connect(
            lambda reminder, _deadline, manual: due.append((reminder.reminder_id, manual))
        )
        engine.start()
        self.assertTrue(engine.set_enabled("stretch", True))
        self.assertTrue(engine.set_enabled("water", False))
        self.assertNotIn("water", {r.reminder_id for r, _deadline in engine.upcoming()})
        self.assertTrue(engine.trigger_manual("stretch"))
        self.assertEqual(due, [("stretch", True)])
        engine.shutdown()
        self.assertFalse(engine.is_active)
        self.assertEqual(engine.upcoming(), ())

    def test_priority_queue_dedupes_orders_and_waits_for_cooldown(self) -> None:
        now = [0.0]
        queue = ReminderQueue(cooldown_seconds=5, clock=lambda: now[0])
        started: list[str] = []
        queue.reminder_ready.connect(lambda reminder: started.append(reminder.reminder_id))

        low = _reminder("low", 10, priority=1)
        high = _reminder("high", 10, priority=15)
        equal = _reminder("equal", 10, priority=10)
        self.assertTrue(queue.enqueue(low, 0))
        self.assertFalse(queue.enqueue(low, 0))
        self.assertTrue(queue.enqueue(equal, 0))
        self.assertTrue(queue.enqueue(high, 0))
        self.assertEqual(started, ["low"])
        self.assertEqual([entry.reminder.reminder_id for entry in queue.pending], ["high", "equal"])
        self.assertTrue(queue.complete("low"))
        self.assertEqual(started, ["low"])

        now[0] = 5.0
        queue.process()
        self.assertEqual(started, ["low", "high"])
        queue.remove_disabled("equal")
        self.assertEqual(queue.pending, ())
        queue.shutdown()

    def test_development_tray_actions_target_configured_reminders(self) -> None:
        with patch(
            "companion.ui.system_tray.QSystemTrayIcon.isSystemTrayAvailable",
            return_value=True,
        ):
            tray = SystemTrayManager(
                include_debug_actions=True,
                reminder_actions={
                    "water": "Water reminder",
                    "stretch": "Stretch reminder",
                    "eye_break": "Eye break",
                    "posture": "Posture reminder",
                    "work_break": "Work break",
                },
            )
        triggered: list[str] = []
        tray.trigger_specific_reminder_requested.connect(triggered.append)
        tray.reminder_actions["eye_break"].trigger()
        tray.reminder_actions["water"].trigger()
        self.assertEqual(triggered, ["eye_break", "water"])
        tray.cleanup()


class Phase5ControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setApplicationName(APP_NAME)
        cls.app.setQuitOnLastWindowClosed(False)

    def test_manual_trigger_uses_context_and_independent_response_scheduling(self) -> None:
        water = _reminder("water", 60, priority=10, snooze=20, timeout=5)
        stretch = _reminder("stretch", 120, priority=5, snooze=7, timeout=2)
        engine = ReminderEngine([water, stretch])
        queue = ReminderQueue(cooldown_seconds=0)
        overlay = OverlayWindow(auto_react=False)
        animation = AnimationEngine(overlay, entry_duration_ms=10, exit_duration_ms=10)
        fsm = CompanionStateMachine()
        controller = PikoController(
            overlay=overlay,
            scheduler=None,
            animation_engine=animation,
            state_machine=fsm,
            reaction_duration_ms=10,
            reminder_engine=engine,
            reminder_queue=queue,
        )
        controller.start()
        try:
            self.assertTrue(engine.trigger_manual("stretch"))
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.ASKING))
            self.assertEqual(controller.active_reminder.reminder_id, "stretch")
            self.assertEqual(overlay.bubble.message, "stretch question?")
            self.assertEqual(overlay.character.animation_player.current_animation, "idle")
            self.assertEqual(controller._response_timeout_timer.interval(), 2000)

            overlay.bubble.not_yet_button.click()
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.HIDDEN))
            deadlines = {r.reminder_id: deadline for r, deadline in engine.upcoming()}
            now = time.monotonic()
            self.assertGreaterEqual(deadlines["stretch"] - now, 6)
            self.assertGreaterEqual(deadlines["water"] - now, 59)
            self.assertEqual(overlay.bubble.message, "Try in 7 seconds (stretch)")

            self.assertTrue(engine.trigger_manual("water"))
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.ASKING))
            overlay.bubble.yes_button.click()
            self.assertEqual(
                overlay.character.animation_player.current_animation,
                "goodbye",
            )
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.HIDDEN))
            deadlines = {r.reminder_id: deadline for r, deadline in engine.upcoming()}
            now = time.monotonic()
            self.assertGreaterEqual(deadlines["water"] - now, 59)
            self.assertGreaterEqual(deadlines["stretch"] - now, 6)
        finally:
            controller.shutdown()
        self.assertFalse(engine.is_active)
        self.assertIsNone(queue.active_reminder_id)
        self.assertEqual(
            controller.last_reminder_outcome("stretch"),
            InteractionOutcome.NO,
        )
        self.assertEqual(
            controller.last_reminder_outcome("water"),
            InteractionOutcome.YES,
        )

    def test_timeout_and_manual_hide_complete_only_the_active_reminder(self) -> None:
        water = _reminder("water", 60, priority=10, snooze=20, timeout=1)
        stretch = _reminder("stretch", 120, priority=5, snooze=7, timeout=5)
        engine = ReminderEngine([water, stretch])
        queue = ReminderQueue(cooldown_seconds=0)
        overlay = OverlayWindow(auto_react=False)
        animation = AnimationEngine(overlay, entry_duration_ms=10, exit_duration_ms=10)
        fsm = CompanionStateMachine()
        controller = PikoController(
            overlay=overlay,
            scheduler=None,
            animation_engine=animation,
            state_machine=fsm,
            reaction_duration_ms=10,
            ignored_delay_ms=0,
            reminder_engine=engine,
            reminder_queue=queue,
        )
        controller.start()
        try:
            engine.trigger_manual("water")
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.HIDDEN, 1500))
            self.assertEqual(
                controller.last_reminder_outcome("water"),
                InteractionOutcome.IGNORED,
            )
            after_timeout = {
                reminder.reminder_id: deadline
                for reminder, deadline in engine.upcoming()
            }
            self.assertGreaterEqual(after_timeout["water"] - time.monotonic(), 59)
            self.assertGreaterEqual(after_timeout["stretch"] - time.monotonic(), 118)

            engine.trigger_manual("stretch")
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.ASKING))
            controller.hide_piko()
            self.assertEqual(fsm.state, CompanionState.HIDDEN)
            self.assertEqual(
                controller.last_reminder_outcome("stretch"),
                InteractionOutcome.CANCELLED,
            )
            after_hide = {
                reminder.reminder_id: deadline
                for reminder, deadline in engine.upcoming()
            }
            self.assertGreaterEqual(after_hide["stretch"] - time.monotonic(), 118)
            self.assertGreaterEqual(after_hide["water"] - time.monotonic(), 59)
        finally:
            controller.shutdown()


if __name__ == "__main__":
    unittest.main()
