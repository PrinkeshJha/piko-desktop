"""Lightweight Phase 2 coordinator connecting scheduler, animation, and UI."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QScreen

from companion.config import REACTION_DISPLAY_MS
from companion.core.animation_engine import AnimationEngine
from companion.core.scheduler import ReminderScheduler
from companion.ui.overlay_window import (
    NOT_YET_RESPONSE_MESSAGE,
    YES_RESPONSE_MESSAGE,
    OverlayWindow,
)
from companion.ui.system_tray import SystemTrayManager

logger = logging.getLogger(__name__)


class PikoController(QObject):
    """Coordinates reminder cycles using Qt signals and temporary guards.

    A formal finite state machine will replace the boolean guard flags in
    Phase 3.
    """

    def __init__(
        self,
        overlay: OverlayWindow,
        scheduler: ReminderScheduler,
        animation_engine: AnimationEngine,
        tray: SystemTrayManager | None = None,
        reaction_duration_ms: int = REACTION_DISPLAY_MS,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._overlay = overlay
        self._scheduler = scheduler
        self._animation = animation_engine
        self._tray = tray
        self._reaction_duration_ms = max(0, reaction_duration_ms)

        self._reaction_timer = QTimer(self)
        self._reaction_timer.setSingleShot(True)
        self._reaction_timer.timeout.connect(self._on_reaction_finished)

        # Temporary Phase 2 guards (replaced by an FSM in Phase 3)
        self._is_active_cycle = False
        self._is_waiting_for_response = False
        self._response_handled = False
        self._is_shutting_down = False

        self._connect_signals()

    @property
    def is_active_cycle(self) -> bool:
        """Whether a reminder cycle is currently in progress."""
        return self._is_active_cycle

    @property
    def is_waiting_for_response(self) -> bool:
        """Whether the overlay is settled and accepting a user response."""
        return self._is_waiting_for_response

    def start(self) -> None:
        """Start hidden and schedule the first reminder."""
        self._is_shutting_down = False
        self._reset_guards()
        self._overlay.hide()
        logger.info("Overlay initialized hidden")
        self._scheduler.start()

    def show_piko(self) -> None:
        """Manually show Piko and cancel any pending reminder timer."""
        if self._is_shutting_down:
            return
        self._scheduler.stop()
        if self._is_active_cycle or self._animation.is_animating or self._overlay.isVisible():
            self._overlay.raise_()
            logger.info("Overlay already active; raised without restarting animation")
            return
        logger.info("Manual 'Show Piko' triggered")
        self._begin_reminder_cycle()

    def hide_piko(self) -> None:
        """Cancel active interaction/animation, hide overlay, and restart timer."""
        if self._is_shutting_down:
            return
        logger.info("Manual 'Hide Piko' triggered")
        self._reaction_timer.stop()
        self._animation.cancel()
        self._overlay.hide()
        logger.info("Overlay hidden")
        self._reset_guards()
        self._scheduler.restart()

    def trigger_reminder(self) -> None:
        """Trigger a reminder immediately (used by dev tray action / tests)."""
        if self._is_shutting_down:
            return
        self._scheduler.trigger_now()

    def shutdown(self) -> None:
        """Stop all timers, cancel animations, hide UI, and clean up tray."""
        if self._is_shutting_down:
            return
        self._is_shutting_down = True
        self._scheduler.stop()
        self._reaction_timer.stop()
        self._animation.cancel()
        self._overlay.hide()
        logger.info("Overlay hidden")
        self._reset_guards()
        if self._tray is not None:
            self._tray.cleanup()
        logger.info("Application shutdown complete")

    def _connect_signals(self) -> None:
        self._scheduler.reminder_due.connect(self._on_reminder_due)

        self._animation.slide_in_finished.connect(self._on_slide_in_finished)
        self._animation.slide_out_finished.connect(self._on_slide_out_finished)

        self._overlay.yes_clicked.connect(self._on_yes_clicked)
        self._overlay.not_yet_clicked.connect(self._on_not_yet_clicked)

        if self._tray is not None:
            self._tray.show_requested.connect(self.show_piko)
            self._tray.hide_requested.connect(self.hide_piko)
            self._tray.trigger_reminder_requested.connect(self.trigger_reminder)

    def _on_reminder_due(self) -> None:
        self._begin_reminder_cycle()

    def _begin_reminder_cycle(self, screen: QScreen | None = None) -> None:
        if self._is_shutting_down:
            return
        if self._is_active_cycle or self._animation.is_animating or self._overlay.isVisible():
            logger.info("Reminder ignored because overlay is already visible or active")
            return

        # Never fire additional reminders while waiting for a response.
        self._scheduler.stop()

        self._is_active_cycle = True
        self._is_waiting_for_response = False
        self._response_handled = False

        self._overlay.reset_prompt()
        self._overlay.set_buttons_enabled(False)

        visible_pos, offscreen_pos = self._overlay.move_offscreen(screen)
        self._overlay.show_without_focus()

        started = self._animation.slide_in(offscreen_pos, visible_pos)
        if not started:
            logger.warning("Failed to start entry animation; hiding overlay")
            self._overlay.hide()
            self._reset_guards()
            self._scheduler.restart()

    def _on_slide_in_finished(self) -> None:
        if self._is_shutting_down or not self._is_active_cycle:
            return
        self._overlay.set_buttons_enabled(True)
        self._is_waiting_for_response = True

    def _on_yes_clicked(self) -> None:
        self._handle_response(
            label="Yes, I have!",
            expression="happy",
            message=YES_RESPONSE_MESSAGE,
        )

    def _on_not_yet_clicked(self) -> None:
        self._handle_response(
            label="Not yet",
            expression="concerned",
            message=NOT_YET_RESPONSE_MESSAGE,
        )

    def _handle_response(self, label: str, expression: str, message: str) -> None:
        if (
            self._is_shutting_down
            or not self._is_waiting_for_response
            or self._response_handled
            or self._animation.is_animating
        ):
            logger.debug("Ignored duplicate or premature click: %s", label)
            return

        self._response_handled = True
        self._is_waiting_for_response = False
        logger.info("User response: %s", label)

        # Immediately disable both buttons and display reaction for reaction_duration_ms.
        self._overlay.show_reaction(
            expression,
            message,
            disable_buttons=True,
            keep_bottom_right_anchored=True,
        )
        self._reaction_timer.start(self._reaction_duration_ms)

    def _on_reaction_finished(self) -> None:
        if self._is_shutting_down or not self._is_active_cycle:
            return

        if not self._overlay.isVisible():
            logger.warning("Overlay unexpectedly hidden before exit; resetting cycle")
            self._reset_guards()
            self._scheduler.restart()
            return

        _, offscreen_pos = self._overlay.calculate_positions()
        started = self._animation.slide_out(self._overlay.pos(), offscreen_pos)
        if not started:
            logger.warning("Failed to start exit animation; hiding overlay")
            self._overlay.hide()
            logger.info("Overlay hidden")
            self._reset_guards()
            self._scheduler.restart()

    def _on_slide_out_finished(self) -> None:
        self._overlay.hide()
        logger.info("Overlay hidden")
        self._reset_guards()
        if not self._is_shutting_down:
            self._scheduler.restart()

    def _reset_guards(self) -> None:
        self._is_active_cycle = False
        self._is_waiting_for_response = False
        self._response_handled = False
