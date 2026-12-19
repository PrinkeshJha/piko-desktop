"""Reusable window slide animation engine using QPropertyAnimation."""

from __future__ import annotations

import logging
from typing import Literal

from PySide6.QtCore import QEasingCurve, QObject, QPoint, QPropertyAnimation, Signal
from PySide6.QtWidgets import QWidget

from companion.config import ENTRY_ANIMATION_MS, EXIT_ANIMATION_MS

logger = logging.getLogger(__name__)

_AnimationKind = Literal["in", "out"]


class AnimationEngine(QObject):
    """Drives non-blocking slide-in and slide-out window animations.

    Reuses a single ``QPropertyAnimation`` instance connected once so repeated
    animation cycles never accumulate signal connections. Contains no reminder
    or UI business logic.
    """

    slide_in_started = Signal()
    slide_in_finished = Signal()
    slide_out_started = Signal()
    slide_out_finished = Signal()
    animation_cancelled = Signal()

    def __init__(
        self,
        target: QWidget,
        entry_duration_ms: int = ENTRY_ANIMATION_MS,
        exit_duration_ms: int = EXIT_ANIMATION_MS,
        easing_curve: QEasingCurve.Type = QEasingCurve.Type.InOutCubic,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent or target)
        self._target = target
        self._entry_duration_ms = entry_duration_ms
        self._exit_duration_ms = exit_duration_ms
        self._active_kind: _AnimationKind | None = None

        self._animation = QPropertyAnimation(target, b"pos", self)
        self._animation.setEasingCurve(easing_curve)
        self._animation.finished.connect(self._on_finished)

    @property
    def is_animating(self) -> bool:
        """Whether an animation is currently running."""
        return (
            self._active_kind is not None
            or self._animation.state() == QPropertyAnimation.State.Running
        )

    @property
    def active_kind(self) -> _AnimationKind | None:
        """Active animation direction (``'in'``, ``'out'``) or ``None``."""
        return self._active_kind

    def slide_in(self, start_pos: QPoint, end_pos: QPoint) -> bool:
        """Animate the target window from ``start_pos`` to ``end_pos``.

        Returns ``False`` without interrupting if an animation is already active.
        """
        return self._start("in", start_pos, end_pos, self._entry_duration_ms)

    def slide_out(self, start_pos: QPoint, end_pos: QPoint) -> bool:
        """Animate the target window from ``start_pos`` to ``end_pos``.

        Returns ``False`` without interrupting if an animation is already active.
        """
        return self._start("out", start_pos, end_pos, self._exit_duration_ms)

    def cancel(self) -> bool:
        """Safely stop any active animation without emitting completion."""
        if not self.is_animating:
            return False

        kind = self._active_kind
        self._active_kind = None
        self._animation.stop()
        logger.info("Cancelled slide-%s animation", kind or "unknown")
        self.animation_cancelled.emit()
        return True

    def _start(
        self,
        kind: _AnimationKind,
        start_pos: QPoint,
        end_pos: QPoint,
        duration_ms: int,
    ) -> bool:
        if self.is_animating:
            logger.warning(
                "Ignored slide-%s request because slide-%s is already running",
                kind,
                self._active_kind,
            )
            return False

        self._active_kind = kind
        self._target.move(start_pos)
        self._animation.setDuration(max(0, duration_ms))
        self._animation.setStartValue(start_pos)
        self._animation.setEndValue(end_pos)

        if kind == "in":
            logger.info(
                "Entry animation started: (%d, %d) -> (%d, %d) over %d ms",
                start_pos.x(),
                start_pos.y(),
                end_pos.x(),
                end_pos.y(),
                duration_ms,
            )
            self.slide_in_started.emit()
        else:
            logger.info(
                "Exit animation started: (%d, %d) -> (%d, %d) over %d ms",
                start_pos.x(),
                start_pos.y(),
                end_pos.x(),
                end_pos.y(),
                duration_ms,
            )
            self.slide_out_started.emit()

        self._animation.start()
        return True

    def _on_finished(self) -> None:
        kind = self._active_kind
        self._active_kind = None
        if kind == "in":
            logger.info(
                "Entry animation completed at (%d, %d)",
                self._target.x(),
                self._target.y(),
            )
            self.slide_in_finished.emit()
        elif kind == "out":
            logger.info(
                "Exit animation completed at (%d, %d)",
                self._target.x(),
                self._target.y(),
            )
            self.slide_out_finished.emit()
