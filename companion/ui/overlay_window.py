"""Frameless, transparent, always-on-top desktop overlay window."""

from __future__ import annotations

import logging
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication, QScreen, QShowEvent
from PySide6.QtWidgets import QVBoxLayout, QWidget

from companion.config import APP_NAME, CHARACTER_SIZE, OVERLAY_EDGE_MARGIN
from companion.ui.character import CharacterWidget
from companion.ui.speech_bubble import DEFAULT_PROMPT_MESSAGE, SpeechBubble

logger = logging.getLogger(__name__)

YES_RESPONSE_MESSAGE: Final[str] = "Great job! Keep it up!"
NOT_YET_RESPONSE_MESSAGE: Final[str] = "Go grab some water!"


class OverlayWindow(QWidget):
    """Bottom-right desktop companion overlay hosting Piko and the bubble.

    Platform notes:
    - macOS: ``Qt.WindowType.Tool`` with ``WA_MacAlwaysShowToolWindow`` keeps
      the overlay floating above ordinary windows even when another app is
      focused. When launched from Python (unbundled), macOS still shows a
      Python icon in the Dock; hiding the Dock icon requires bundling with
      ``LSUIElement`` (out of scope for Phase 1).
    - Windows: ``Qt.WindowType.Tool`` hides the window's taskbar button.
    - Linux/Wayland: Compositors may restrict programmatic window placement,
      always-on-top stacking, and focus-prevention hints.
    """

    quit_requested = Signal()

    def __init__(
        self,
        edge_margin: int = OVERLAY_EDGE_MARGIN,
        character_size: int = CHARACTER_SIZE,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._edge_margin = edge_margin

        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        self.setAutoFillBackground(False)

        self.bubble = SpeechBubble(message=DEFAULT_PROMPT_MESSAGE, parent=self)
        self.character = CharacterWidget(size=character_size, parent=self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.bubble, alignment=Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.character, alignment=Qt.AlignmentFlag.AlignRight)

        self.bubble.yes_clicked.connect(self._on_yes_clicked)
        self.bubble.not_yet_clicked.connect(self._on_not_yet_clicked)
        self.bubble.quit_requested.connect(self.quit_requested.emit)

        self.adjustSize()
        self.position_bottom_right()

    def enable_fallback_quit(self, enabled: bool) -> None:
        """Toggle the bubble's fallback quit button when no tray is available."""
        self.bubble.set_fallback_quit_visible(enabled)
        self.adjustSize()

    def show_overlay(self) -> None:
        """Show and raise the overlay without intentionally stealing focus."""
        self.position_bottom_right()
        self.show()
        self.raise_()
        logger.info("Overlay shown at (%d, %d)", self.x(), self.y())

    def show_prompt(self) -> None:
        """Reset to the default placeholder prompt and idle expression."""
        self.character.set_expression("idle")
        self.bubble.set_message(DEFAULT_PROMPT_MESSAGE)
        self.adjustSize()
        self.position_bottom_right()

    def position_bottom_right(self, screen: QScreen | None = None) -> None:
        """Anchor the overlay in the bottom-right of ``availableGeometry()``."""
        target_screen = screen or QGuiApplication.primaryScreen()
        if target_screen is None:
            logger.warning("No primary screen found; skipping overlay positioning")
            return

        available = target_screen.availableGeometry()
        self.adjustSize()

        # QRect.right()/bottom() are inclusive, so add 1 for pixel-accurate edges.
        x = available.right() - self.width() - self._edge_margin + 1
        y = available.bottom() - self.height() - self._edge_margin + 1
        self.move(x, y)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        self.position_bottom_right()

    def _on_yes_clicked(self) -> None:
        """Temporary Phase 1 handler for the Yes button."""
        logger.info("User clicked 'Yes, I have!'")
        self.character.set_expression("happy")
        self.bubble.set_message(YES_RESPONSE_MESSAGE)
        self.adjustSize()
        self.position_bottom_right()

    def _on_not_yet_clicked(self) -> None:
        """Temporary Phase 1 handler for the Not yet button."""
        logger.info("User clicked 'Not yet'")
        self.character.set_expression("concerned")
        self.bubble.set_message(NOT_YET_RESPONSE_MESSAGE)
        self.adjustSize()
        self.position_bottom_right()
