"""Reminder scheduling, animation, state machine, and coordination."""

from companion.core.animation_engine import AnimationEngine
from companion.core.app_controller import PikoController
from companion.core.events import InteractionOutcome, InteractionRecord, format_duration
from companion.core.scheduler import ReminderScheduler
from companion.core.state_machine import (
    CompanionEvent,
    CompanionState,
    CompanionStateMachine,
)

__all__ = [
    "AnimationEngine",
    "CompanionEvent",
    "CompanionState",
    "CompanionStateMachine",
    "InteractionOutcome",
    "InteractionRecord",
    "PikoController",
    "ReminderScheduler",
    "format_duration",
]
