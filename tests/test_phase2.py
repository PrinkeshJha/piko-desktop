"""Lightweight automated tests for Phase 2 animations and scheduling."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QPoint, QRect, QTimer
from PySide6.QtWidgets import QApplication

import main
from companion.config import (
    APP_NAME,
    PRODUCTION_REMINDER_INTERVAL_MS,
    TESTING_REMINDER_INTERVAL_MS,
)
from companion.core import AnimationEngine, PikoController, ReminderScheduler
from companion.ui import OverlayWindow, SystemTrayManager
from companion.ui.character import EXPRESSIONS
from companion.ui.overlay_window import (
    NOT_YET_RESPONSE_MESSAGE,
    YES_RESPONSE_MESSAGE,
)
from companion.ui.speech_bubble import DEFAULT_PROMPT_MESSAGE


class _FakeScreen:
    def __init__(self, rect: QRect) -> None:
        self._rect = rect

    def availableGeometry(self) -> QRect:  # noqa: N802
        return self._rect


def _wait_until(predicate, timeout_ms: int = 1000) -> bool:
    """Spin the Qt event loop briefly until ``predicate()`` becomes true."""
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


class Phase2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setApplicationName(APP_NAME)
        cls.app.setQuitOnLastWindowClosed(False)

    def _build_stack(
        self,
        *,
        initial_delay_ms: int = 25,
        interval_ms: int = 60,
        entry_ms: int = 30,
        exit_ms: int = 25,
        reaction_ms: int = 30,
        with_tray: bool = True,
    ):
        overlay = OverlayWindow(auto_react=False)
        scheduler = ReminderScheduler(
            initial_delay_ms=initial_delay_ms,
            interval_ms=interval_ms,
        )
        engine = AnimationEngine(
            target=overlay,
            entry_duration_ms=entry_ms,
            exit_duration_ms=exit_ms,
        )
        tray = None
        if with_tray:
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
            reaction_duration_ms=reaction_ms,
        )
        return overlay, scheduler, engine, tray, controller

    def test_negative_and_nonzero_screen_coordinates(self) -> None:
        overlay = OverlayWindow(edge_margin=20)
        rect = QRect(-1920, -200, 1920, 1040)
        visible_pos, offscreen_pos = overlay.calculate_positions(_FakeScreen(rect))

        expected_visible_x = rect.right() - overlay.width() - 20 + 1
        expected_visible_y = rect.bottom() - overlay.height() - 20 + 1
        expected_offscreen_x = rect.right() + 1

        self.assertEqual(visible_pos, QPoint(expected_visible_x, expected_visible_y))
        self.assertEqual(offscreen_pos, QPoint(expected_offscreen_x, expected_visible_y))
        self.assertGreater(offscreen_pos.x(), rect.right())

    def test_animation_engine_no_overlap_cancel_and_no_signal_accumulation(self) -> None:
        overlay = OverlayWindow(auto_react=False)
        engine = AnimationEngine(overlay, entry_duration_ms=30, exit_duration_ms=25)

        in_count = 0
        out_count = 0
        cancelled_count = 0

        def on_in() -> None:
            nonlocal in_count
            in_count += 1

        def on_out() -> None:
            nonlocal out_count
            out_count += 1

        def on_cancel() -> None:
            nonlocal cancelled_count
            cancelled_count += 1

        engine.slide_in_finished.connect(on_in)
        engine.slide_out_finished.connect(on_out)
        engine.animation_cancelled.connect(on_cancel)

        start = QPoint(1500, 600)
        end = QPoint(1200, 600)

        # Cycle 1 + overlap rejection
        self.assertTrue(engine.slide_in(start, end))
        self.assertFalse(engine.slide_out(end, start))
        self.assertTrue(_wait_until(lambda: not engine.is_animating))
        self.assertEqual(in_count, 1)

        self.assertTrue(engine.slide_out(end, start))
        self.assertTrue(_wait_until(lambda: not engine.is_animating))
        self.assertEqual(out_count, 1)

        # Cycle 2 verifies no duplicate signal connections
        self.assertTrue(engine.slide_in(start, end))
        self.assertTrue(_wait_until(lambda: not engine.is_animating))
        self.assertEqual(in_count, 2)

        # Cancellation must not emit finished
        self.assertTrue(engine.slide_in(start, end))
        self.assertTrue(engine.cancel())
        self.assertFalse(engine.is_animating)
        self.assertEqual(cancelled_count, 1)
        self.assertEqual(in_count, 2)

    def test_starts_hidden_and_first_reminder_slides_in(self) -> None:
        overlay, scheduler, engine, tray, controller = self._build_stack(
            initial_delay_ms=25,
            entry_ms=30,
        )
        try:
            controller.start()
            self.assertFalse(overlay.isVisible())
            self.assertTrue(scheduler.is_active)

            self.assertTrue(_wait_until(lambda: overlay.isVisible()))
            self.assertTrue(_wait_until(lambda: controller.is_waiting_for_response))
            self.assertFalse(scheduler.is_active)
            self.assertTrue(overlay.bubble.yes_button.isEnabled())
            self.assertTrue(overlay.bubble.not_yet_button.isEnabled())
            self.assertEqual(overlay.bubble.message, DEFAULT_PROMPT_MESSAGE)
            self.assertEqual(overlay.character.displayed_text, EXPRESSIONS["idle"])
        finally:
            controller.shutdown()

    def test_yes_and_not_yet_multiple_cycles_and_reschedule_after_exit(self) -> None:
        overlay, scheduler, engine, tray, controller = self._build_stack(
            initial_delay_ms=20,
            interval_ms=80,
            entry_ms=25,
            exit_ms=25,
            reaction_ms=30,
        )
        exit_finished_events = 0
        scheduler_active_at_exit_start = None

        def record_exit_start() -> None:
            nonlocal scheduler_active_at_exit_start
            scheduler_active_at_exit_start = scheduler.is_active

        def record_exit() -> None:
            nonlocal exit_finished_events
            exit_finished_events += 1

        engine.slide_out_started.connect(record_exit_start)
        engine.slide_out_finished.connect(record_exit)

        try:
            controller.start()
            # Cycle 1: Yes response
            self.assertTrue(_wait_until(lambda: controller.is_waiting_for_response))
            self.assertFalse(scheduler.is_active)

            overlay.bubble.yes_button.click()
            self.assertEqual(overlay.character.displayed_text, EXPRESSIONS["happy"])
            self.assertEqual(overlay.bubble.message, YES_RESPONSE_MESSAGE)
            self.assertFalse(overlay.bubble.yes_button.isEnabled())
            self.assertFalse(overlay.bubble.not_yet_button.isEnabled())
            self.assertFalse(scheduler.is_active)

            # Rapid duplicate click must be ignored
            overlay.bubble.not_yet_button.click()
            overlay.bubble.yes_button.click()
            self.assertEqual(overlay.bubble.message, YES_RESPONSE_MESSAGE)

            self.assertTrue(_wait_until(lambda: not overlay.isVisible()))
            self.assertEqual(exit_finished_events, 1)
            self.assertFalse(scheduler_active_at_exit_start)
            self.assertTrue(scheduler.is_active)

            # Cycle 2: Not yet response (triggered after interval fires)
            self.assertTrue(_wait_until(lambda: controller.is_waiting_for_response))
            self.assertEqual(overlay.character.displayed_text, EXPRESSIONS["idle"])
            self.assertEqual(overlay.bubble.message, DEFAULT_PROMPT_MESSAGE)
            self.assertTrue(overlay.bubble.yes_button.isEnabled())

            overlay.bubble.not_yet_button.click()
            self.assertEqual(overlay.character.displayed_text, EXPRESSIONS["concerned"])
            self.assertEqual(
                overlay.bubble.message,
                "No worries! I'll remind you again in 5 seconds.",
            )
            self.assertFalse(overlay.bubble.yes_button.isEnabled())
            self.assertFalse(overlay.bubble.not_yet_button.isEnabled())

            self.assertTrue(_wait_until(lambda: not overlay.isVisible()))
            self.assertEqual(exit_finished_events, 2)
            self.assertTrue(scheduler.is_active)
        finally:
            controller.shutdown()

    def test_manual_show_hide_and_trigger_actions(self) -> None:
        overlay, scheduler, engine, tray, controller = self._build_stack(
            initial_delay_ms=500,
            interval_ms=500,
            entry_ms=25,
            exit_ms=25,
            reaction_ms=40,
        )
        try:
            controller.start()
            self.assertTrue(scheduler.is_active)
            self.assertFalse(overlay.isVisible())

            # Show Piko cancels pending timer and slides in
            tray.show_action.trigger()
            self.assertFalse(scheduler.is_active)
            self.assertTrue(_wait_until(lambda: controller.is_waiting_for_response))
            self.assertTrue(overlay.isVisible())

            # Trigger Reminder while visible does not create a conflicting animation
            slide_in_started = 0

            def count_start() -> None:
                nonlocal slide_in_started
                slide_in_started += 1

            engine.slide_in_started.connect(count_start)
            tray.trigger_action.trigger()
            self.assertEqual(slide_in_started, 0)

            # Hide Piko hides overlay and restarts normal timer
            tray.hide_action.trigger()
            self.assertFalse(overlay.isVisible())
            self.assertFalse(engine.is_animating)
            self.assertTrue(scheduler.is_active)

            # Trigger Reminder when hidden starts a fresh cycle
            tray.trigger_action.trigger()
            self.assertEqual(slide_in_started, 1)
            self.assertTrue(_wait_until(lambda: controller.is_waiting_for_response))
        finally:
            controller.shutdown()

    def test_shutdown_stops_all_timers_and_animations(self) -> None:
        overlay, scheduler, engine, tray, controller = self._build_stack(
            initial_delay_ms=500,
            interval_ms=500,
            entry_ms=200,
        )
        controller.start()
        controller.trigger_reminder()
        self.assertTrue(engine.is_animating)
        self.assertTrue(overlay.isVisible())

        controller.shutdown()
        self.assertFalse(scheduler.is_active)
        self.assertFalse(engine.is_animating)
        self.assertFalse(overlay.isVisible())

    def test_resolve_interval_modes(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                main.resolve_interval_ms(production=False),
                TESTING_REMINDER_INTERVAL_MS,
            )
            self.assertEqual(
                main.resolve_interval_ms(production=True),
                PRODUCTION_REMINDER_INTERVAL_MS,
            )
        with patch.dict(os.environ, {"PIKO_MODE": "production"}, clear=False):
            self.assertEqual(
                main.resolve_interval_ms(production=False),
                PRODUCTION_REMINDER_INTERVAL_MS,
            )


if __name__ == "__main__":
    unittest.main()
