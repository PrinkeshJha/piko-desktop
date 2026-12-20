"""FSM-driven controller coordinating Piko's lifecycle, timers, and UI."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QTimer

from companion.config import (
    IGNORED_DISMISS_DELAY_MS,
    REACTION_DISPLAY_MS,
    TESTING_RESPONSE_TIMEOUT_MS,
)
from companion.core.animation_engine import AnimationEngine
from companion.core.events import (
    InteractionOutcome,
    InteractionRecord,
    format_duration,
)
from companion.core.scheduler import ReminderScheduler
from companion.core.state_machine import (
    CompanionEvent,
    CompanionState,
    CompanionStateMachine,
)
from companion.core.character_animation import STATE_ANIMATION_MAP
from companion.services.dialogue_manager import DialogueManager
from companion.ui.overlay_window import YES_RESPONSE_MESSAGE, OverlayWindow
from companion.ui.system_tray import SystemTrayManager

logger = logging.getLogger(__name__)

_REACTION_STATES = (
    CompanionState.HAPPY,
    CompanionState.SAD,
    CompanionState.IGNORED,
)


class PikoController(QObject):
    """Coordinates Piko Desktop via :class:`CompanionStateMachine`.

    The state machine owns all transition rules; this controller executes the
    side effects for each transition and guards delayed callbacks against stale
    interactions using a monotonically increasing interaction token.
    """

    def __init__(
        self,
        overlay: OverlayWindow,
        scheduler: ReminderScheduler,
        animation_engine: AnimationEngine,
        tray: SystemTrayManager | None = None,
        state_machine: CompanionStateMachine | None = None,
        reaction_duration_ms: int = REACTION_DISPLAY_MS,
        response_timeout_ms: int = TESTING_RESPONSE_TIMEOUT_MS,
        ignored_delay_ms: int = IGNORED_DISMISS_DELAY_MS,
        dialogue_manager: DialogueManager | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._overlay = overlay
        self._scheduler = scheduler
        self._animation = animation_engine
        self._tray = tray
        self._fsm = state_machine or CompanionStateMachine(parent=self)
        self._reaction_duration_ms = max(0, reaction_duration_ms)
        self._response_timeout_ms = max(0, response_timeout_ms)
        self._ignored_delay_ms = max(0, ignored_delay_ms)
        self._dialogue_manager = dialogue_manager

        self._interaction_id = 0
        self._animation_token: int | None = None
        self._timeout_token: int | None = None
        self._reaction_token: int | None = None
        self._pending_outcome: InteractionOutcome | None = None
        self._last_record: InteractionRecord | None = None

        self._response_timeout_timer = QTimer(self)
        self._response_timeout_timer.setSingleShot(True)
        self._response_timeout_timer.timeout.connect(self._on_response_timeout)

        self._reaction_timer = QTimer(self)
        self._reaction_timer.setSingleShot(True)
        self._reaction_timer.timeout.connect(self._on_reaction_finished)

        self._connect_signals()

    @property
    def state_machine(self) -> CompanionStateMachine:
        """Authoritative companion finite state machine."""
        return self._fsm

    @property
    def state(self) -> CompanionState:
        """Current companion lifecycle state."""
        return self._fsm.state

    @property
    def last_record(self) -> InteractionRecord | None:
        """Most recently recorded interaction outcome, if any."""
        return self._last_record

    @property
    def is_active_cycle(self) -> bool:
        """Whether a reminder interaction cycle is currently active."""
        return self._fsm.state != CompanionState.HIDDEN

    @property
    def is_waiting_for_response(self) -> bool:
        """Whether the overlay is settled in ``ASKING`` and awaiting input."""
        return self._fsm.state == CompanionState.ASKING

    @property
    def response_timeout_active(self) -> bool:
        """Whether the ASKING response-timeout timer is currently active."""
        return self._response_timeout_timer.isActive()

    @property
    def reaction_timer_active(self) -> bool:
        """Whether the reaction or ignored-dismiss delay timer is active."""
        return self._reaction_timer.isActive()

    def start(self) -> None:
        """Initialize the overlay hidden and schedule the startup reminder."""
        self._stop_interaction_timers()
        self._overlay.set_buttons_enabled(False)
        self._overlay.hide()
        logger.info("Overlay initialized hidden (state=%s)", self._fsm.state.name)
        self._scheduler.start()

    def show_piko(self) -> None:
        """Manually trigger Piko and cancel any pending reminder timer."""
        if self._fsm.is_shut_down:
            return
        self._scheduler.stop()
        if self._fsm.state != CompanionState.HIDDEN:
            self._overlay.raise_()
            logger.info(
                "Overlay already active in state=%s; raised without restarting",
                self._fsm.state.name,
            )
            return
        logger.info("Manual 'Show Piko' triggered")
        self._fsm.dispatch(CompanionEvent.MANUAL_SHOW)

    def hide_piko(self) -> None:
        """Safely cancel any active state, hide overlay, and reschedule."""
        if self._fsm.is_shut_down:
            return
        logger.info("Manual 'Hide Piko' triggered")
        if not self._fsm.dispatch(CompanionEvent.MANUAL_HIDE):
            return

    def trigger_reminder(self) -> None:
        """Trigger a reminder immediately (dev tray action / tests)."""
        if self._fsm.is_shut_down:
            return
        self._scheduler.trigger_now()

    def shutdown(self) -> None:
        """Stop all timers, cancel animations, hide overlay, and clean up tray."""
        if self._fsm.is_shut_down:
            return
        self._fsm.dispatch(CompanionEvent.SHUTDOWN)

    def _connect_signals(self) -> None:
        self._fsm.state_changed.connect(self._on_state_changed)

        self._scheduler.reminder_due.connect(
            lambda: self._fsm.dispatch(CompanionEvent.REMINDER_DUE)
        )

        self._animation.slide_in_finished.connect(self._on_slide_in_finished)
        self._animation.slide_out_finished.connect(self._on_slide_out_finished)

        self._overlay.yes_clicked.connect(
            lambda: self._fsm.dispatch(CompanionEvent.YES_CLICKED)
        )
        self._overlay.not_yet_clicked.connect(
            lambda: self._fsm.dispatch(CompanionEvent.NO_CLICKED)
        )

        if self._tray is not None:
            self._tray.show_requested.connect(self.show_piko)
            self._tray.hide_requested.connect(self.hide_piko)
            self._tray.trigger_reminder_requested.connect(self.trigger_reminder)

    def _on_state_changed(
        self,
        previous_state: CompanionState,
        new_state: CompanionState,
        event: CompanionEvent,
    ) -> None:
        if new_state == CompanionState.HIDDEN:
            self._enter_hidden(previous_state, event)
        elif new_state == CompanionState.ENTERING:
            self._enter_entering()
        elif new_state == CompanionState.ASKING:
            self._enter_asking()
        elif new_state == CompanionState.HAPPY:
            self._enter_happy()
        elif new_state == CompanionState.SAD:
            self._enter_sad()
        elif new_state == CompanionState.IGNORED:
            self._enter_ignored()
        elif new_state == CompanionState.EXITING:
            self._enter_exiting()

    def _enter_hidden(
        self,
        previous_state: CompanionState,
        event: CompanionEvent,
    ) -> None:
        # Invalidate any queued callbacks from the interaction we are leaving.
        self._interaction_id += 1
        self._animation_token = None
        self._timeout_token = None
        self._reaction_token = None

        self._stop_interaction_timers()
        self._animation.cancel()
        self._overlay.set_buttons_enabled(False)
        self._overlay.character.stop_animation()
        self._overlay.hide()
        logger.info("Overlay hidden")

        if event == CompanionEvent.SHUTDOWN:
            self._scheduler.stop()
            self._pending_outcome = None
            if self._tray is not None:
                self._tray.cleanup()
            logger.info("Application shutdown complete")
            return

        if event == CompanionEvent.MANUAL_HIDE:
            outcome = InteractionOutcome.CANCELLED
            self._record_outcome(outcome)
        else:
            outcome = self._pending_outcome or InteractionOutcome.CANCELLED

        self._pending_outcome = None
        if previous_state != CompanionState.HIDDEN or event == CompanionEvent.EXIT_FINISHED:
            self._scheduler.schedule_for_outcome(outcome)

    def _enter_entering(self) -> None:
        self._interaction_id += 1
        token = self._interaction_id

        self._scheduler.stop()
        self._stop_interaction_timers()
        self._pending_outcome = None

        self._overlay.reset_prompt()
        self._overlay.set_buttons_enabled(False)

        visible_pos, offscreen_pos = self._overlay.move_offscreen()
        self._overlay.show_without_focus()
        self._overlay.character.play_animation("entry_walk")
        if self._dialogue_manager is not None:
            reminder = self._dialogue_manager.get_dialogue("reminder")
            self._overlay.bubble.set_message(reminder)
            self._overlay.adjustSize()
            self._overlay.position_bottom_right()

        self._animation_token = token
        started = self._animation.slide_in(offscreen_pos, visible_pos)
        if not started:
            logger.warning("Failed to start entry animation; returning to HIDDEN")
            self._animation_token = None
            QTimer.singleShot(0, lambda: self._cancel_stale_entry(token))

    def _enter_asking(self) -> None:
        self._overlay.character.play_animation("asking")
        self._overlay.set_buttons_enabled(True)
        self._timeout_token = self._interaction_id
        self._response_timeout_timer.start(self._response_timeout_ms)
        logger.info(
            "Waiting for response (timeout=%.2f s)",
            self._response_timeout_ms / 1000.0,
        )

    def _enter_happy(self) -> None:
        self._stop_response_timeout()
        self._record_outcome(InteractionOutcome.YES)
        self._overlay.character.play_animation("happy")
        positive = (
            self._dialogue_manager.get_dialogue("positive")
            if self._dialogue_manager is not None
            else YES_RESPONSE_MESSAGE
        )
        self._overlay.show_reaction(
            "happy",
            positive,
            disable_buttons=True,
            keep_bottom_right_anchored=True,
        )
        self._start_reaction_timer(self._reaction_duration_ms)

    def _enter_sad(self) -> None:
        self._stop_response_timeout()
        self._record_outcome(InteractionOutcome.NO)
        self._overlay.character.play_animation("concerned")
        snooze_text = format_duration(self._scheduler.snooze_interval_ms)
        message = f"No worries! I'll remind you again in {snooze_text}."
        self._overlay.show_reaction(
            "concerned",
            message,
            disable_buttons=True,
            keep_bottom_right_anchored=True,
        )
        self._start_reaction_timer(self._reaction_duration_ms)

    def _enter_ignored(self) -> None:
        self._stop_response_timeout()
        self._record_outcome(InteractionOutcome.IGNORED)
        self._overlay.character.play_animation("ignored")
        self._overlay.set_buttons_enabled(False)
        logger.info("Reminder ignored; dismissing quietly")
        self._start_reaction_timer(self._ignored_delay_ms)

    def _enter_exiting(self) -> None:
        self._stop_interaction_timers()
        token = self._interaction_id
        self._overlay.character.play_animation(
            STATE_ANIMATION_MAP.get("EXITING", "exit_walk")
        )

        if not self._overlay.isVisible():
            logger.warning("Overlay unexpectedly hidden before exit; completing exit")
            QTimer.singleShot(0, lambda: self._complete_stale_exit(token))
            return

        _, offscreen_pos = self._overlay.calculate_positions()
        self._animation_token = token
        started = self._animation.slide_out(self._overlay.pos(), offscreen_pos)
        if not started:
            logger.warning("Failed to start exit animation; completing exit")
            self._animation_token = None
            QTimer.singleShot(0, lambda: self._complete_stale_exit(token))

    def _record_outcome(self, outcome: InteractionOutcome) -> None:
        self._pending_outcome = outcome
        self._last_record = InteractionRecord(
            interaction_id=self._interaction_id,
            outcome=outcome,
        )
        logger.info(
            "Interaction #%d outcome recorded: %s",
            self._interaction_id,
            outcome.name,
        )

    def _stop_response_timeout(self) -> None:
        self._timeout_token = None
        if self._response_timeout_timer.isActive():
            self._response_timeout_timer.stop()

    def _start_reaction_timer(self, delay_ms: int) -> None:
        self._reaction_token = self._interaction_id
        self._reaction_timer.start(max(0, delay_ms))

    def _stop_interaction_timers(self) -> None:
        self._stop_response_timeout()
        self._reaction_token = None
        if self._reaction_timer.isActive():
            self._reaction_timer.stop()

    def _on_slide_in_finished(self) -> None:
        if (
            self._fsm.state != CompanionState.ENTERING
            or self._animation_token != self._interaction_id
        ):
            logger.debug("Ignored stale slide-in completion")
            return
        self._animation_token = None
        self._fsm.dispatch(CompanionEvent.ENTRY_FINISHED)

    def _on_slide_out_finished(self) -> None:
        if (
            self._fsm.state != CompanionState.EXITING
            or self._animation_token != self._interaction_id
        ):
            logger.debug("Ignored stale slide-out completion")
            return
        self._animation_token = None
        self._fsm.dispatch(CompanionEvent.EXIT_FINISHED)

    def _on_response_timeout(self) -> None:
        if (
            self._fsm.state != CompanionState.ASKING
            or self._timeout_token != self._interaction_id
        ):
            logger.debug("Ignored stale response-timeout callback")
            return
        self._timeout_token = None
        self._fsm.dispatch(CompanionEvent.RESPONSE_TIMEOUT)

    def _on_reaction_finished(self) -> None:
        if (
            self._fsm.state not in _REACTION_STATES
            or self._reaction_token != self._interaction_id
        ):
            logger.debug("Ignored stale reaction-finished callback")
            return
        self._reaction_token = None
        self._fsm.dispatch(CompanionEvent.REACTION_FINISHED)

    def _cancel_stale_entry(self, token: int) -> None:
        if self._fsm.state == CompanionState.ENTERING and token == self._interaction_id:
            self._fsm.dispatch(CompanionEvent.MANUAL_HIDE)

    def _complete_stale_exit(self, token: int) -> None:
        if self._fsm.state == CompanionState.EXITING and token == self._interaction_id:
            self._fsm.dispatch(CompanionEvent.EXIT_FINISHED)
