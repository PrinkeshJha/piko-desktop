"""Reusable speech bubble widget with prompt text and action buttons."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

DEFAULT_PROMPT_MESSAGE: Final[str] = "Hey! Have you had your water?"
YES_BUTTON_TEXT: Final[str] = "Yes, I have!"
NOT_YET_BUTTON_TEXT: Final[str] = "Not yet"

_CORNER_RADIUS: Final[float] = 18.0
_TAIL_HEIGHT: Final[float] = 10.0
_TAIL_HALF_WIDTH: Final[float] = 9.0
_TAIL_RIGHT_OFFSET: Final[float] = 56.0
_BORDER_WIDTH: Final[float] = 1.0


class SpeechBubble(QWidget):
    """Rounded speech bubble UI emitting signals on button clicks.

    Contains no reminder scheduling or business logic.
    """

    yes_clicked = Signal()
    not_yet_clicked = Signal()
    quit_requested = Signal()
    text_finished = Signal()

    def __init__(
        self,
        message: str = DEFAULT_PROMPT_MESSAGE,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)
        self.setMinimumWidth(250)
        self.setMaximumWidth(280)
        self.setMinimumHeight(118)

        self._build_ui(message)
        self._typewriter_timer = QTimer(self)
        self._typewriter_timer.setInterval(28)
        self._typewriter_timer.timeout.connect(self._typewriter_next)
        self._typewriter_text = ""
        self._typewriter_index = 0

    def _build_ui(self, message: str) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(16, 12, 14, int(14 + _TAIL_HEIGHT))
        outer_layout.setSpacing(12)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)

        self._message_label = QLabel(message, self)
        self._message_label.setWordWrap(True)
        self._message_label.setStyleSheet(
            """
            QLabel {
                color: #352B49;
                font-size: 14px;
                font-weight: 500;
                background: transparent;
                border: none;
            }
            """
        )
        top_row.addWidget(self._message_label, stretch=1)

        # Hidden unless the system tray is unavailable.
        self._fallback_quit_button = QPushButton("×", self)
        self._fallback_quit_button.setToolTip("Quit Piko Desktop")
        self._fallback_quit_button.setAccessibleName("Quit Piko Desktop")
        self._fallback_quit_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._fallback_quit_button.setFixedSize(22, 22)
        self._fallback_quit_button.setVisible(False)
        self._fallback_quit_button.setStyleSheet(
            """
            QPushButton {
                background-color: transparent;
                color: #6B7280;
                border: none;
                border-radius: 11px;
                font-size: 15px;
                font-weight: 600;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #F3F4F6;
                color: #111827;
            }
            """
        )
        self._fallback_quit_button.clicked.connect(self.quit_requested.emit)
        top_row.addWidget(
            self._fallback_quit_button,
            alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight,
        )

        outer_layout.addLayout(top_row)

        button_row = QHBoxLayout()
        button_row.setContentsMargins(0, 0, 0, 0)
        button_row.setSpacing(8)

        self.yes_button = QPushButton(YES_BUTTON_TEXT, self)
        self.yes_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.yes_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.yes_button.setStyleSheet(
            """
            QPushButton {
                background-color: #7C61A5;
                color: #FFFFFF;
                border: none;
                border-radius: 10px;
                padding: 7px 14px;
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #68508F;
            }
            QPushButton:pressed {
                background-color: #554176;
            }
            """
        )
        self.yes_button.clicked.connect(self.yes_clicked.emit)

        self.not_yet_button = QPushButton(NOT_YET_BUTTON_TEXT, self)
        self.not_yet_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.not_yet_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.not_yet_button.setStyleSheet(
            """
            QPushButton {
                background-color: #F4EFFA;
                color: #57466D;
                border: 1px solid #D8CAE8;
                border-radius: 10px;
                padding: 7px 14px;
                font-size: 13px;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #ECE4F7;
            }
            QPushButton:pressed {
                background-color: #DDD1EB;
            }
            """
        )
        self.not_yet_button.clicked.connect(self.not_yet_clicked.emit)

        button_row.addWidget(self.yes_button)
        button_row.addWidget(self.not_yet_button)
        button_row.addStretch(1)

        outer_layout.addLayout(button_row)

    @property
    def message(self) -> str:
        """Current displayed speech bubble text."""
        return self._message_label.text()

    def set_message(self, text: str) -> None:
        """Update the speech bubble message text."""
        self.stop_typewriter()
        self._message_label.setText(text)
        self.adjustSize()

    def start_typewriter(self, text: str, interval_ms: int = 28) -> None:
        """Reveal text with a non-blocking timer; buttons remain accessible."""
        self.stop_typewriter()
        self._typewriter_text = text
        self._typewriter_index = 0
        self._message_label.setText("")
        self._typewriter_timer.setInterval(max(1, interval_ms))
        self._typewriter_timer.start()

    def set_message_typewriter(self, text: str, interval_ms: int = 28) -> None:
        self.start_typewriter(text, interval_ms)

    def skip_typewriter(self) -> None:
        if self._typewriter_timer.isActive():
            self.stop_typewriter()
            self._message_label.setText(self._typewriter_text)
            self.text_finished.emit()

    def stop_typewriter(self) -> None:
        if self._typewriter_timer.isActive():
            self._typewriter_timer.stop()

    def _typewriter_next(self) -> None:
        self._typewriter_index += 1
        self._message_label.setText(self._typewriter_text[: self._typewriter_index])
        if self._typewriter_index >= len(self._typewriter_text):
            self.stop_typewriter()
            self.text_finished.emit()

    def set_buttons_enabled(self, enabled: bool) -> None:
        """Enable or disable both response buttons."""
        self.yes_button.setEnabled(enabled)
        self.not_yet_button.setEnabled(enabled)

    def set_buttons_visible(self, visible: bool) -> None:
        """Show or hide both response buttons."""
        self.yes_button.setVisible(visible)
        self.not_yet_button.setVisible(visible)
        self.adjustSize()

    def set_fallback_quit_visible(self, visible: bool) -> None:
        """Show or hide the fallback quit button when no system tray exists."""
        self._fallback_quit_button.setVisible(visible)

    @property
    def fallback_quit_visible(self) -> bool:
        """Whether the fallback quit button is enabled (not explicitly hidden)."""
        return not self._fallback_quit_button.isHidden()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        inset = _BORDER_WIDTH / 2.0
        body_rect = QRectF(
            inset,
            inset,
            self.width() - _BORDER_WIDTH,
            self.height() - _TAIL_HEIGHT - _BORDER_WIDTH,
        )

        tail_center_x = max(
            body_rect.left() + _CORNER_RADIUS + _TAIL_HALF_WIDTH,
            body_rect.right() - _TAIL_RIGHT_OFFSET,
        )
        tail_left = QPointF(tail_center_x - _TAIL_HALF_WIDTH, body_rect.bottom())
        tail_tip = QPointF(tail_center_x, body_rect.bottom() + _TAIL_HEIGHT - inset)
        tail_right = QPointF(tail_center_x + _TAIL_HALF_WIDTH, body_rect.bottom())

        bubble_path = QPainterPath()
        bubble_path.addRoundedRect(body_rect, _CORNER_RADIUS, _CORNER_RADIUS)

        tail_path = QPainterPath()
        tail_path.moveTo(tail_left)
        tail_path.lineTo(tail_tip)
        tail_path.lineTo(tail_right)
        tail_path.closeSubpath()

        combined = bubble_path.united(tail_path).simplified()

        painter.setBrush(QColor("#FFFDFE"))
        painter.setPen(QPen(QColor(131, 102, 169, 52), _BORDER_WIDTH))
        painter.drawPath(combined)
        painter.end()
