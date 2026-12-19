"""Lightweight unit and widget tests for Phase 1 UI components."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect, QTimer, Qt
from PySide6.QtWidgets import QApplication

from companion.config import APP_NAME, OVERLAY_EDGE_MARGIN
from companion.ui.character import EXPRESSIONS, CharacterWidget
from companion.ui.overlay_window import (
    NOT_YET_RESPONSE_MESSAGE,
    YES_RESPONSE_MESSAGE,
    OverlayWindow,
)
from companion.ui.speech_bubble import (
    DEFAULT_PROMPT_MESSAGE,
    NOT_YET_BUTTON_TEXT,
    YES_BUTTON_TEXT,
    SpeechBubble,
)
from companion.ui.system_tray import SystemTrayManager


class _FakeScreen:
    def __init__(self, rect: QRect) -> None:
        self._rect = rect

    def availableGeometry(self) -> QRect:  # noqa: N802
        return self._rect


class Phase1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setApplicationName(APP_NAME)
        cls.app.setQuitOnLastWindowClosed(False)

    def test_character_widget_expressions_and_size(self) -> None:
        widget = CharacterWidget(size=120)
        self.assertGreaterEqual(widget.width(), 100)
        self.assertLessEqual(widget.width(), 140)
        self.assertEqual(widget.width(), widget.height())
        self.assertTrue(widget.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        self.assertEqual(widget.expression, "idle")
        self.assertEqual(widget.displayed_text, EXPRESSIONS["idle"])

        widget.set_expression("happy")
        self.assertEqual(widget.expression, "happy")
        self.assertEqual(widget.displayed_text, EXPRESSIONS["happy"])

        widget.set_expression("concerned")
        self.assertEqual(widget.expression, "concerned")
        self.assertEqual(widget.displayed_text, EXPRESSIONS["concerned"])

        with self.assertLogs("companion.ui.character", level="WARNING"):
            widget.set_expression("nonexistent")
        self.assertEqual(widget.expression, "idle")
        self.assertEqual(widget.displayed_text, EXPRESSIONS["idle"])

    def test_speech_bubble_text_and_signals(self) -> None:
        bubble = SpeechBubble()
        self.assertEqual(bubble.message, DEFAULT_PROMPT_MESSAGE)
        self.assertEqual(bubble.yes_button.text(), YES_BUTTON_TEXT)
        self.assertEqual(bubble.not_yet_button.text(), NOT_YET_BUTTON_TEXT)
        self.assertFalse(bubble.fallback_quit_visible)

        events: list[str] = []
        bubble.yes_clicked.connect(lambda: events.append("yes"))
        bubble.not_yet_clicked.connect(lambda: events.append("not_yet"))
        bubble.quit_requested.connect(lambda: events.append("quit"))

        bubble.yes_button.click()
        bubble.not_yet_button.click()
        self.assertEqual(events, ["yes", "not_yet"])

        bubble.set_fallback_quit_visible(True)
        self.assertTrue(bubble.fallback_quit_visible)
        bubble._fallback_quit_button.click()
        self.assertEqual(events, ["yes", "not_yet", "quit"])

    def test_overlay_flags_and_attributes(self) -> None:
        overlay = OverlayWindow()
        flags = overlay.windowFlags()
        self.assertTrue(bool(flags & Qt.WindowType.FramelessWindowHint))
        self.assertTrue(bool(flags & Qt.WindowType.WindowStaysOnTopHint))
        self.assertTrue(bool(flags & Qt.WindowType.Tool))
        self.assertTrue(bool(flags & Qt.WindowType.WindowDoesNotAcceptFocus))
        self.assertTrue(
            overlay.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        )
        self.assertTrue(
            overlay.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        )

    def test_overlay_positions_bottom_right_with_margin(self) -> None:
        overlay = OverlayWindow(edge_margin=OVERLAY_EDGE_MARGIN)
        fake_available = QRect(0, 25, 1440, 825)
        overlay.position_bottom_right(_FakeScreen(fake_available))

        expected_x = fake_available.right() - overlay.width() - OVERLAY_EDGE_MARGIN + 1
        expected_y = fake_available.bottom() - overlay.height() - OVERLAY_EDGE_MARGIN + 1
        self.assertEqual(overlay.x(), expected_x)
        self.assertEqual(overlay.y(), expected_y)

    def test_overlay_button_responses(self) -> None:
        overlay = OverlayWindow()
        self.assertEqual(overlay.character.displayed_text, EXPRESSIONS["idle"])
        self.assertEqual(overlay.bubble.message, DEFAULT_PROMPT_MESSAGE)

        overlay.bubble.yes_button.click()
        self.assertEqual(overlay.character.expression, "happy")
        self.assertEqual(overlay.character.displayed_text, EXPRESSIONS["happy"])
        self.assertEqual(overlay.bubble.message, YES_RESPONSE_MESSAGE)

        overlay.bubble.not_yet_button.click()
        self.assertEqual(overlay.character.expression, "concerned")
        self.assertEqual(overlay.character.displayed_text, EXPRESSIONS["concerned"])
        self.assertEqual(overlay.bubble.message, NOT_YET_RESPONSE_MESSAGE)

    def test_overlay_show_hide_and_tray_signals(self) -> None:
        overlay = OverlayWindow()
        with patch(
            "companion.ui.system_tray.QSystemTrayIcon.isSystemTrayAvailable",
            return_value=True,
        ):
            tray = SystemTrayManager()
            self.assertTrue(tray.is_available)
            self.assertEqual(tray.show_action.text(), "Show Piko")
            self.assertEqual(tray.hide_action.text(), "Hide Piko")
            self.assertEqual(tray.quit_action.text(), "Quit")

            tray.show_requested.connect(overlay.show_overlay)
            tray.hide_requested.connect(overlay.hide)

            overlay.show_overlay()
            self.assertTrue(overlay.isVisible())

            quit_called = False
            hid_while_running = False

            def hide_and_verify() -> None:
                nonlocal hid_while_running
                tray.hide_action.trigger()
                hid_while_running = not overlay.isVisible()
                QTimer.singleShot(40, restore_and_quit)

            def restore_and_quit() -> None:
                self.assertFalse(quit_called)
                tray.show_action.trigger()
                self.assertTrue(overlay.isVisible())
                tray.quit_action.trigger()

            def on_quit() -> None:
                nonlocal quit_called
                quit_called = True
                self.app.quit()

            tray.quit_requested.connect(on_quit)
            QTimer.singleShot(20, hide_and_verify)
            exit_code = self.app.exec()

            self.assertTrue(hid_while_running)
            self.assertTrue(quit_called)
            self.assertEqual(exit_code, 0)
            tray.cleanup()
            overlay.close()

    def test_system_tray_unavailable_fallback(self) -> None:
        with patch(
            "companion.ui.system_tray.QSystemTrayIcon.isSystemTrayAvailable",
            return_value=False,
        ):
            with self.assertLogs("companion.ui.system_tray", level="WARNING"):
                tray = SystemTrayManager()
            self.assertFalse(tray.is_available)
            tray.show()
            tray.cleanup()

        overlay = OverlayWindow()
        overlay.enable_fallback_quit(True)
        self.assertTrue(overlay.bubble.fallback_quit_visible)


if __name__ == "__main__":
    unittest.main()
