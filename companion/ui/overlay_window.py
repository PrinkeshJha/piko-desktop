"""Frameless, transparent, always-on-top desktop overlay window."""

from __future__ import annotations

import logging
from typing import Final

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import QVBoxLayout, QWidget

from companion.config import APP_NAME, CHARACTER_SIZE, OVERLAY_EDGE_MARGIN
from companion.ui.character import CharacterWidget
from companion.ui.speech_bubble import DEFAULT_PROMPT_MESSAGE, SpeechBubble
from companion.services.asset_manager import AssetManager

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
      ``LSUIElement`` (out of scope for Phase 2).
    - Windows: ``Qt.WindowType.Tool`` hides the window's taskbar button.
    - Linux/Wayland: Compositors may restrict programmatic window placement,
      always-on-top stacking, and focus-prevention hints.
    """

    yes_clicked = Signal()
    not_yet_clicked = Signal()
    quit_requested = Signal()

    def __init__(
        self,
        edge_margin: int = OVERLAY_EDGE_MARGIN,
        character_size: int = CHARACTER_SIZE,
        auto_react: bool = True,
        asset_manager: AssetManager | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._edge_margin = edge_margin
        self._auto_react = auto_react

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
        self.character = CharacterWidget(
            size=character_size,
            asset_manager=asset_manager,
            parent=self,
        )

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

    def set_buttons_enabled(self, enabled: bool) -> None:
        """Enable or disable the speech bubble's response buttons."""
        self.bubble.set_buttons_enabled(enabled)

    def reset_prompt(self) -> None:
        """Reset character, message, and response buttons to the prompt state."""
        self.character.set_expression("idle")
        self.bubble.set_message(DEFAULT_PROMPT_MESSAGE)
        self.bubble.set_buttons_visible(True)
        self.bubble.set_buttons_enabled(True)
        self.adjustSize()

    def show_prompt(self) -> None:
        """Reset to the default prompt and anchor at the bottom-right corner."""
        self.reset_prompt()
        self.position_bottom_right()

    def show_reaction(
        self,
        expression: str,
        message: str,
        *,
        disable_buttons: bool = True,
        keep_bottom_right_anchored: bool = True,
    ) -> None:
        """Display an emotional reaction and response message."""
        self.character.set_expression(expression)
        self.bubble.set_message(message)
        if disable_buttons:
            self.bubble.set_buttons_enabled(False)
        self.adjustSize()
        if keep_bottom_right_anchored:
            self.position_bottom_right()

    def show_without_focus(self) -> None:
        """Show and raise the overlay at its current position without activating."""
        self.show()
        self.raise_()

    def show_overlay(self) -> None:
        """Position at bottom-right and show without intentionally stealing focus."""
        self.position_bottom_right()
        self.show_without_focus()
        logger.info("Overlay shown at (%d, %d)", self.x(), self.y())

    def calculate_positions(
        self,
        screen: QScreen | None = None,
    ) -> tuple[QPoint, QPoint]:
        """Compute ``(visible_pos, offscreen_pos)`` for ``screen``.

        Uses ``QScreen.availableGeometry()`` so taskbar/Dock insets and
        non-zero or negative monitor coordinates are handled accurately.
        """
        target_screen = screen or QGuiApplication.primaryScreen()
        if target_screen is None:
            logger.warning("No primary screen found; using current overlay position")
            current = self.pos()
            return current, current

        available = target_screen.availableGeometry()
        self.adjustSize()

        # QRect.right()/bottom() are inclusive, so +1 gives exact pixel edges.
        visible_x = available.right() - self.width() - self._edge_margin + 1
        visible_y = available.bottom() - self.height() - self._edge_margin + 1
        offscreen_x = available.right() + 1

        return QPoint(visible_x, visible_y), QPoint(offscreen_x, visible_y)

    def visible_position(self, screen: QScreen | None = None) -> QPoint:
        """Return the anchored bottom-right visible position."""
        visible_pos, _ = self.calculate_positions(screen)
        return visible_pos

    def offscreen_position(self, screen: QScreen | None = None) -> QPoint:
        """Return the hidden position just past the screen's right edge."""
        _, offscreen_pos = self.calculate_positions(screen)
        return offscreen_pos

    def move_offscreen(self, screen: QScreen | None = None) -> tuple[QPoint, QPoint]:
        """Move the overlay off-screen and return ``(visible_pos, offscreen_pos)``."""
        visible_pos, offscreen_pos = self.calculate_positions(screen)
        self.move(offscreen_pos)
        return visible_pos, offscreen_pos

    def position_bottom_right(self, screen: QScreen | None = None) -> None:
        """Anchor the overlay in the bottom-right of ``availableGeometry()``."""
        visible_pos, _ = self.calculate_positions(screen)
        self.move(visible_pos)

    def _on_yes_clicked(self) -> None:
        if self._auto_react:
            logger.info("User clicked 'Yes, I have!'")
            self.show_reaction("happy", YES_RESPONSE_MESSAGE, disable_buttons=False)
        self.yes_clicked.emit()

    def _on_not_yet_clicked(self) -> None:
        if self._auto_react:
            logger.info("User clicked 'Not yet'")
            self.show_reaction(
                "concerned", NOT_YET_RESPONSE_MESSAGE, disable_buttons=False
            )
        self.not_yet_clicked.emit()
