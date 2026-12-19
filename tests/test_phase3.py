"""Automated tests for Phase 3 FSM, snooze scheduling, and timeouts."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

import main
from companion.config import (
    APP_NAME,
    PRODUCTION_REMINDER_INTERVAL_MS,
    PRODUCTION_RESPONSE_TIMEOUT_MS,
    PRODUCTION_SNOOZE_INTERVAL_MS,
    TESTING_REMINDER_INTERVAL_MS,
    TESTING_RESPONSE_TIMEOUT_MS,
    TESTING_SNOOZE_INTERVAL_MS,
)
from companion.core import (
    AnimationEngine,
    CompanionEvent,
    CompanionState,
    CompanionStateMachine,
    InteractionOutcome,
    PikoController,
    ReminderScheduler,
    format_duration,
)
from companion.ui import OverlayWindow, SystemTrayManager
from companion.ui.character import EXPRESSIONS
from companion.ui.overlay_window import YES_RESPONSE_MESSAGE


def _wait_until(predicate, timeout_ms: int = 1000) -> bool:
    if predicate():
        return True
    loop = QEventLoop()
    done = False

    def check() -> None:
        nonlocal done
        if predicate():
            done = True
            loop.quit()

    poll = QTimer()
    poll.setInterval(5)
    poll.timeout.connect(check)
    poll.start()

    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(loop.quit)
    timeout.start(timeout_ms)

    loop.exec()
    poll.stop()
    timeout.stop()
    return done or predicate()


class Phase3StateMachineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_valid_transitions_and_signals(self) -> None:
        fsm = CompanionStateMachine()
        recorded: list[tuple[CompanionState, CompanionState, CompanionEvent]] = []
        fsm.state_changed.connect(lambda p, n, e: recorded.append((p, n, e)))

        self.assertEqual(fsm.state, CompanionState.HIDDEN)
        self.assertTrue(fsm.can_transition(CompanionEvent.REMINDER_DUE))
        self.assertFalse(fsm.can_transition(CompanionEvent.YES_CLICKED))

        self.assertTrue(fsm.dispatch(CompanionEvent.REMINDER_DUE))
        self.assertTrue(fsm.dispatch(CompanionEvent.ENTRY_FINISHED))
        self.assertTrue(fsm.dispatch(CompanionEvent.YES_CLICKED))
        self.assertTrue(fsm.dispatch(CompanionEvent.REACTION_FINISHED))
        self.assertTrue(fsm.dispatch(CompanionEvent.EXIT_FINISHED))

        self.assertEqual(
            recorded,
            [
                (CompanionState.HIDDEN, CompanionState.ENTERING, CompanionEvent.REMINDER_DUE),
                (CompanionState.ENTERING, CompanionState.ASKING, CompanionEvent.ENTRY_FINISHED),
                (CompanionState.ASKING, CompanionState.HAPPY, CompanionEvent.YES_CLICKED),
                (CompanionState.HAPPY, CompanionState.EXITING, CompanionEvent.REACTION_FINISHED),
                (CompanionState.EXITING, CompanionState.HIDDEN, CompanionEvent.EXIT_FINISHED),
            ],
        )

    def test_invalid_transitions_rejected_and_logged(self) -> None:
        fsm = CompanionStateMachine()
        with self.assertLogs("companion.core.state_machine", level="WARNING"):
            self.assertFalse(fsm.dispatch(CompanionEvent.YES_CLICKED))
            self.assertFalse(fsm.dispatch(CompanionEvent.NO_CLICKED))
            self.assertFalse(fsm.dispatch(CompanionEvent.RESPONSE_TIMEOUT))
            self.assertFalse(fsm.dispatch(CompanionEvent.MANUAL_HIDE))
        self.assertEqual(fsm.state, CompanionState.HIDDEN)

    def test_manual_hide_allowed_from_every_active_state(self) -> None:
        paths = [
            [],
            [CompanionEvent.ENTRY_FINISHED],
            [CompanionEvent.ENTRY_FINISHED, CompanionEvent.YES_CLICKED],
            [CompanionEvent.ENTRY_FINISHED, CompanionEvent.NO_CLICKED],
            [CompanionEvent.ENTRY_FINISHED, CompanionEvent.RESPONSE_TIMEOUT],
            [
                CompanionEvent.ENTRY_FINISHED,
                CompanionEvent.YES_CLICKED,
                CompanionEvent.REACTION_FINISHED,
            ],
        ]
        for path in paths:
            fsm = CompanionStateMachine()
            self.assertTrue(fsm.dispatch(CompanionEvent.REMINDER_DUE))
            for event in path:
                self.assertTrue(fsm.dispatch(event))
            self.assertNotEqual(fsm.state, CompanionState.HIDDEN)
            self.assertTrue(fsm.dispatch(CompanionEvent.MANUAL_HIDE))
            self.assertEqual(fsm.state, CompanionState.HIDDEN)

    def test_shutdown_latches_and_blocks_future_events(self) -> None:
        fsm = CompanionStateMachine()
        self.assertTrue(fsm.dispatch(CompanionEvent.REMINDER_DUE))
        self.assertTrue(fsm.dispatch(CompanionEvent.SHUTDOWN))
        self.assertEqual(fsm.state, CompanionState.HIDDEN)
        self.assertTrue(fsm.is_shut_down)
        self.assertFalse(fsm.can_transition(CompanionEvent.REMINDER_DUE))
        with self.assertLogs("companion.core.state_machine", level="WARNING"):
            self.assertFalse(fsm.dispatch(CompanionEvent.REMINDER_DUE))
            self.assertFalse(fsm.dispatch(CompanionEvent.MANUAL_SHOW))
            self.assertFalse(fsm.dispatch(CompanionEvent.SHUTDOWN))


class Phase3ControllerAndSnoozeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setApplicationName(APP_NAME)
        cls.app.setQuitOnLastWindowClosed(False)

    def _build(
        self,
        *,
        initial_delay_ms: int = 20,
        interval_ms: int = 120,
        snooze_ms: int = 50,
        entry_ms: int = 20,
        exit_ms: int = 20,
        reaction_ms: int = 25,
        timeout_ms: int = 120,
        ignored_delay_ms: int = 0,
    ):
        overlay = OverlayWindow(auto_react=False)
        fsm = CompanionStateMachine()
        scheduler = ReminderScheduler(
            initial_delay_ms=initial_delay_ms,
            interval_ms=interval_ms,
            snooze_interval_ms=snooze_ms,
        )
        engine = AnimationEngine(
            target=overlay,
            entry_duration_ms=entry_ms,
            exit_duration_ms=exit_ms,
        )
        with patch(
            "companion.ui.system_tray.QSystemTrayIcon.isSystemTrayAvailable",
            return_value=True,
        ):
            tray = SystemTrayManager(include_debug_actions=True)

        controller = PikoController(
            overlay=overlay,
            scheduler=scheduler,
            animation_engine=engine,
            tray=tray,
            state_machine=fsm,
            reaction_duration_ms=reaction_ms,
            response_timeout_ms=timeout_ms,
            ignored_delay_ms=ignored_delay_ms,
        )
        return overlay, fsm, scheduler, engine, tray, controller

    def test_format_duration(self) -> None:
        self.assertEqual(format_duration(5 * 60 * 1000), "5 minutes")
        self.assertEqual(format_duration(60 * 1000), "1 minute")
        self.assertEqual(format_duration(5 * 1000), "5 seconds")
        self.assertEqual(format_duration(1 * 1000), "1 second")

    def test_repeated_snooze_then_yes_resets_to_normal_interval(self) -> None:
        overlay, fsm, scheduler, engine, tray, controller = self._build(
            initial_delay_ms=20,
            interval_ms=300,
            snooze_ms=60,
            entry_ms=20,
            exit_ms=20,
            reaction_ms=20,
            timeout_ms=500,
        )
        try:
            controller.start()
            # Cycle 1: NO -> snooze (60ms)
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.ASKING))
            self.assertTrue(controller.response_timeout_active)
            overlay.bubble.not_yet_button.click()
            self.assertEqual(fsm.state, CompanionState.SAD)
            self.assertFalse(controller.response_timeout_active)
            self.assertEqual(overlay.character.displayed_text, EXPRESSIONS["concerned"])
            self.assertEqual(
                overlay.bubble.message,
                "No worries! I'll remind you again in 0 seconds."
                if round(scheduler.snooze_interval_ms / 1000) == 0
                else f"No worries! I'll remind you again in {format_duration(60)}.",
            )
            self.assertEqual(controller.last_record.outcome, InteractionOutcome.NO)
            self.assertFalse(scheduler.is_active)

            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.HIDDEN))
            self.assertEqual(scheduler.last_scheduled_ms, 60)
            self.assertTrue(scheduler.is_active)

            # Cycle 2: repeated NO -> snooze again (60ms)
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.ASKING))
            overlay.bubble.not_yet_button.click()
            self.assertEqual(fsm.state, CompanionState.SAD)
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.HIDDEN))
            self.assertEqual(scheduler.last_scheduled_ms, 60)

            # Cycle 3: YES -> resets to normal interval (300ms)
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.ASKING))
            overlay.bubble.yes_button.click()
            self.assertEqual(fsm.state, CompanionState.HAPPY)
            self.assertEqual(overlay.bubble.message, YES_RESPONSE_MESSAGE)
            self.assertEqual(controller.last_record.outcome, InteractionOutcome.YES)
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.HIDDEN))
            self.assertEqual(scheduler.last_scheduled_ms, 300)
        finally:
            controller.shutdown()

    def test_production_snooze_message_says_5_minutes(self) -> None:
        overlay, fsm, scheduler, engine, tray, controller = self._build(
            initial_delay_ms=10,
            interval_ms=PRODUCTION_REMINDER_INTERVAL_MS,
            snooze_ms=PRODUCTION_SNOOZE_INTERVAL_MS,
            entry_ms=15,
            exit_ms=15,
            reaction_ms=15,
            timeout_ms=500,
        )
        try:
            controller.start()
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.ASKING))
            overlay.bubble.not_yet_button.click()
            self.assertEqual(
                overlay.bubble.message,
                "No worries! I'll remind you again in 5 minutes.",
            )
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.HIDDEN))
            self.assertEqual(scheduler.last_scheduled_ms, PRODUCTION_SNOOZE_INTERVAL_MS)
        finally:
            controller.shutdown()

    def test_auto_dismiss_timeout_records_ignored_and_blocks_late_click(self) -> None:
        overlay, fsm, scheduler, engine, tray, controller = self._build(
            initial_delay_ms=10,
            interval_ms=300,
            snooze_ms=50,
            entry_ms=15,
            exit_ms=40,
            reaction_ms=30,
            timeout_ms=40,
            ignored_delay_ms=20,
        )
        states: list[CompanionState] = []
        fsm.state_changed.connect(lambda _p, n, _e: states.append(n))

        try:
            controller.start()
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.IGNORED))
            self.assertEqual(controller.last_record.outcome, InteractionOutcome.IGNORED)
            self.assertFalse(overlay.bubble.yes_button.isEnabled())
            self.assertFalse(overlay.bubble.not_yet_button.isEnabled())

            # Late click on disabled buttons is a no-op, and direct signals are
            # rejected by the FSM with a warning log.
            overlay.bubble.yes_button.click()
            overlay.bubble.not_yet_button.click()
            with self.assertLogs("companion.core.state_machine", level="WARNING"):
                overlay.yes_clicked.emit()
                overlay.not_yet_clicked.emit()
            self.assertEqual(controller.last_record.outcome, InteractionOutcome.IGNORED)

            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.HIDDEN))
            self.assertIn(CompanionState.IGNORED, states)
            self.assertNotIn(CompanionState.SAD, states)
            self.assertEqual(scheduler.last_scheduled_ms, 300)
        finally:
            controller.shutdown()

    def test_manual_hide_cancels_and_reschedules_normal_interval(self) -> None:
        overlay, fsm, scheduler, engine, tray, controller = self._build(
            initial_delay_ms=500,
            interval_ms=400,
            snooze_ms=50,
            entry_ms=20,
            exit_ms=20,
            reaction_ms=100,
            timeout_ms=500,
        )
        try:
            controller.start()
            tray.show_action.trigger()
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.ASKING))
            self.assertTrue(controller.response_timeout_active)

            # Manual hide cancels timeout and schedules normal interval
            tray.hide_action.trigger()
            self.assertEqual(fsm.state, CompanionState.HIDDEN)
            self.assertFalse(controller.response_timeout_active)
            self.assertFalse(controller.reaction_timer_active)
            self.assertFalse(overlay.isVisible())
            self.assertEqual(controller.last_record.outcome, InteractionOutcome.CANCELLED)
            self.assertEqual(scheduler.last_scheduled_ms, 400)
        finally:
            controller.shutdown()

    def test_stale_callbacks_ignored_after_manual_hide(self) -> None:
        overlay, fsm, scheduler, engine, tray, controller = self._build(
            initial_delay_ms=500,
            interval_ms=400,
            snooze_ms=50,
            entry_ms=20,
            exit_ms=20,
            reaction_ms=100,
            timeout_ms=500,
        )
        try:
            controller.start()
            tray.show_action.trigger()
            self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.ASKING))
            tray.hide_action.trigger()

            # Simulate stale delayed callbacks arriving while HIDDEN
            controller._on_response_timeout()
            controller._on_reaction_finished()
            controller._on_slide_in_finished()
            controller._on_slide_out_finished()
            self.assertEqual(fsm.state, CompanionState.HIDDEN)
        finally:
            controller.shutdown()

    def test_ten_consecutive_interaction_cycles(self) -> None:
        overlay, fsm, scheduler, engine, tray, controller = self._build(
            initial_delay_ms=10,
            interval_ms=30,
            snooze_ms=20,
            entry_ms=10,
            exit_ms=10,
            reaction_ms=10,
            timeout_ms=25,
            ignored_delay_ms=5,
        )
        pattern = [
            "yes",
            "no",
            "no",
            "ignored",
            "hide",
            "yes",
            "ignored",
            "no",
            "yes",
            "hide",
            "yes",
            "no",
        ]
        try:
            controller.start()
            for step in pattern:
                self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.ASKING))
                if step == "yes":
                    overlay.bubble.yes_button.click()
                    self.assertEqual(fsm.state, CompanionState.HAPPY)
                    self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.HIDDEN))
                    self.assertEqual(controller.last_record.outcome, InteractionOutcome.YES)
                    self.assertEqual(scheduler.last_scheduled_ms, 30)
                elif step == "no":
                    overlay.bubble.not_yet_button.click()
                    self.assertEqual(fsm.state, CompanionState.SAD)
                    self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.HIDDEN))
                    self.assertEqual(controller.last_record.outcome, InteractionOutcome.NO)
                    self.assertEqual(scheduler.last_scheduled_ms, 20)
                elif step == "ignored":
                    self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.IGNORED))
                    self.assertTrue(_wait_until(lambda: fsm.state == CompanionState.HIDDEN))
                    self.assertEqual(controller.last_record.outcome, InteractionOutcome.IGNORED)
                    self.assertEqual(scheduler.last_scheduled_ms, 30)
                else:
                    tray.hide_action.trigger()
                    self.assertEqual(fsm.state, CompanionState.HIDDEN)
                    self.assertEqual(controller.last_record.outcome, InteractionOutcome.CANCELLED)
                    self.assertEqual(scheduler.last_scheduled_ms, 30)
                self.assertFalse(overlay.isVisible())
                self.assertTrue(scheduler.is_active)
        finally:
            controller.shutdown()
            self.assertFalse(scheduler.is_active)
            self.assertFalse(engine.is_animating)

    def test_resolve_schedule_config_modes(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            cfg = main.resolve_schedule_config(production=False)
            self.assertEqual(cfg.mode, "testing")
            self.assertEqual(cfg.interval_ms, TESTING_REMINDER_INTERVAL_MS)
            self.assertEqual(cfg.snooze_interval_ms, TESTING_SNOOZE_INTERVAL_MS)
            self.assertEqual(cfg.response_timeout_ms, TESTING_RESPONSE_TIMEOUT_MS)

            prod = main.resolve_schedule_config(production=True)
            self.assertEqual(prod.mode, "production")
            self.assertEqual(prod.interval_ms, PRODUCTION_REMINDER_INTERVAL_MS)
            self.assertEqual(prod.snooze_interval_ms, PRODUCTION_SNOOZE_INTERVAL_MS)
            self.assertEqual(prod.response_timeout_ms, PRODUCTION_RESPONSE_TIMEOUT_MS)

        with patch.dict(os.environ, {"PIKO_MODE": "production"}, clear=False):
            env_prod = main.resolve_schedule_config(production=False)
            self.assertEqual(env_prod.mode, "production")
            self.assertEqual(env_prod.snooze_interval_ms, PRODUCTION_SNOOZE_INTERVAL_MS)


if __name__ == "__main__":
    unittest.main()
