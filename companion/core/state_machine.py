"""Centralized finite state machine for Piko's interaction lifecycle."""

from __future__ import annotations

import logging
from enum import Enum
from typing import Final

from PySide6.QtCore import QObject, Signal

logger = logging.getLogger(__name__)


class CompanionState(Enum):
    """Authoritative lifecycle states for Piko Desktop."""

    HIDDEN = "hidden"
    ENTERING = "entering"
    ASKING = "asking"
    HAPPY = "happy"
    SAD = "sad"
    IGNORED = "ignored"
    EXITING = "exiting"


class CompanionEvent(Enum):
    """Events accepted by :class:`CompanionStateMachine`."""

    REMINDER_DUE = "reminder_due"
    ENTRY_FINISHED = "entry_finished"
    YES_CLICKED = "yes_clicked"
    NO_CLICKED = "no_clicked"
    RESPONSE_TIMEOUT = "response_timeout"
    REACTION_FINISHED = "reaction_finished"
    EXIT_FINISHED = "exit_finished"
    MANUAL_SHOW = "manual_show"
    MANUAL_HIDE = "manual_hide"
    SHUTDOWN = "shutdown"


_ACTIVE_STATES: Final[tuple[CompanionState, ...]] = (
    CompanionState.ENTERING,
    CompanionState.ASKING,
    CompanionState.HAPPY,
    CompanionState.SAD,
    CompanionState.IGNORED,
    CompanionState.EXITING,
)

# Centralized transition table mapping (current_state, event) -> next_state.
TRANSITION_TABLE: Final[dict[tuple[CompanionState, CompanionEvent], CompanionState]] = {
    # Normal lifecycle transitions
    (CompanionState.HIDDEN, CompanionEvent.REMINDER_DUE): CompanionState.ENTERING,
    (CompanionState.HIDDEN, CompanionEvent.MANUAL_SHOW): CompanionState.ENTERING,
    (CompanionState.ENTERING, CompanionEvent.ENTRY_FINISHED): CompanionState.ASKING,
    (CompanionState.ASKING, CompanionEvent.YES_CLICKED): CompanionState.HAPPY,
    (CompanionState.ASKING, CompanionEvent.NO_CLICKED): CompanionState.SAD,
    (CompanionState.ASKING, CompanionEvent.RESPONSE_TIMEOUT): CompanionState.IGNORED,
    (CompanionState.HAPPY, CompanionEvent.REACTION_FINISHED): CompanionState.EXITING,
    (CompanionState.SAD, CompanionEvent.REACTION_FINISHED): CompanionState.EXITING,
    (CompanionState.IGNORED, CompanionEvent.REACTION_FINISHED): CompanionState.EXITING,
    (CompanionState.EXITING, CompanionEvent.EXIT_FINISHED): CompanionState.HIDDEN,
    # Explicit cancellation via MANUAL_HIDE from any active state
    **{
        (state, CompanionEvent.MANUAL_HIDE): CompanionState.HIDDEN
        for state in _ACTIVE_STATES
    },
    # Explicit SHUTDOWN transition from any state into HIDDEN (latches shut down)
    **{
        (state, CompanionEvent.SHUTDOWN): CompanionState.HIDDEN
        for state in CompanionState
    },
}


class CompanionStateMachine(QObject):
    """UI-independent finite state machine governing Piko's lifecycle.

    Emits ``state_changed(previous_state, new_state, event)`` for every valid
    transition and rejects invalid transitions without altering state.
    """

    state_changed = Signal(object, object, object)

    def __init__(
        self,
        initial_state: CompanionState = CompanionState.HIDDEN,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._state = initial_state
        self._is_shut_down = False

    @property
    def state(self) -> CompanionState:
        """Read-only authoritative current state."""
        return self._state

    @property
    def is_shut_down(self) -> bool:
        """Whether ``SHUTDOWN`` has permanently latched the state machine."""
        return self._is_shut_down

    def can_transition(self, event: CompanionEvent) -> bool:
        """Return ``True`` if ``event`` is valid in the current state."""
        if self._is_shut_down:
            return False
        return (self._state, event) in TRANSITION_TABLE

    def dispatch(self, event: CompanionEvent) -> bool:
        """Validate and apply ``event``, emitting ``state_changed`` if valid."""
        if not self.can_transition(event):
            logger.warning(
                "Rejected invalid transition: state=%s, event=%s (shut_down=%s)",
                self._state.name,
                event.name,
                self._is_shut_down,
            )
            return False

        previous_state = self._state
        next_state = TRANSITION_TABLE[(previous_state, event)]
        self._state = next_state

        if event == CompanionEvent.SHUTDOWN:
            self._is_shut_down = True

        logger.info(
            "State transition: %s -> %s (event=%s)",
            previous_state.name,
            next_state.name,
            event.name,
        )
        self.state_changed.emit(previous_state, next_state, event)
        return True
