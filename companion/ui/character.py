"""Placeholder character widget for Piko Desktop.

Structured so Phase 4 can replace the emoji renderer with GIF or sprite
frame rendering behind the same public expression API.
"""

from __future__ import annotations

import logging
from typing import Final

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from companion.config import CHARACTER_SIZE

logger = logging.getLogger(__name__)

EXPRESSIONS: Final[dict[str, str]] = {
    "idle": "🤖",
    "happy": "😄",
    "concerned": "😟",
}

DEFAULT_EXPRESSION: Final[str] = "idle"


class CharacterWidget(QWidget):
    """Reusable transparent character display widget.

    Uses an emoji placeholder in Phase 1. In Phase 4, `_render_expression`
    can be updated (or swapped to a QMovie / sprite canvas) without changing
    callers that use `set_expression`.
    """

    def __init__(
        self,
        size: int = CHARACTER_SIZE,
        initial_expression: str = DEFAULT_EXPRESSION,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._size = max(100, min(140, size))
        self._expression = DEFAULT_EXPRESSION

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)
        self.setFixedSize(self._size, self._size)

        self._label = QLabel(self)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._label.setStyleSheet("background: transparent; border: none;")

        font = QFont()
        font.setPixelSize(int(self._size * 0.68))
        self._label.setFont(font)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._label)

        self.set_expression(initial_expression)

    @property
    def expression(self) -> str:
        """Current expression identifier."""
        return self._expression

    @property
    def displayed_text(self) -> str:
        """Currently rendered placeholder character text."""
        return self._label.text()

    def sizeHint(self) -> QSize:
        return QSize(self._size, self._size)

    def set_expression(self, expression: str) -> None:
        """Update the character expression.

        Unknown expression names log a warning and fall back to ``idle``.
        """
        if expression not in EXPRESSIONS:
            logger.warning(
                "Unknown expression %r; falling back to %r",
                expression,
                DEFAULT_EXPRESSION,
            )
            expression = DEFAULT_EXPRESSION

        self._expression = expression
        self._render_expression(expression)

    def _render_expression(self, expression: str) -> None:
        """Render the placeholder emoji for the given expression.

        Phase 4 extension point: replace this method body to load a GIF
        (via QMovie) or sprite frames for `expression`.
        """
        self._label.setText(EXPRESSIONS[expression])
        self._label.setAccessibleName(f"Piko character ({expression})")
