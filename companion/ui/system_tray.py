"""System tray icon and context menu for Piko Desktop."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from companion.config import APP_NAME

logger = logging.getLogger(__name__)


def create_placeholder_icon(size: int = 64) -> QIcon:
    """Generate a simple crisp water-drop tray icon without external assets."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # Rounded blue badge
    margin = size * 0.08
    badge_size = size - margin * 2
    painter.setBrush(QColor("#2563EB"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(int(margin), int(margin), int(badge_size), int(badge_size))

    # White water droplet silhouette
    cx = size / 2.0
    top_y = size * 0.24
    bottom_y = size * 0.74
    mid_y = size * 0.56
    half_w = size * 0.19

    drop = QPainterPath()
    drop.moveTo(QPointF(cx, top_y))
    drop.cubicTo(
        QPointF(cx + half_w * 0.4, size * 0.36),
        QPointF(cx + half_w, mid_y - size * 0.05),
        QPointF(cx + half_w, mid_y),
    )
    drop.cubicTo(
        QPointF(cx + half_w, bottom_y),
        QPointF(cx - half_w, bottom_y),
        QPointF(cx - half_w, mid_y),
    )
    drop.cubicTo(
        QPointF(cx - half_w, mid_y - size * 0.05),
        QPointF(cx - half_w * 0.4, size * 0.36),
        QPointF(cx, top_y),
    )
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawPath(drop)
    painter.end()

    return QIcon(pixmap)


class SystemTrayManager(QObject):
    """Manages the QSystemTrayIcon and its menu actions.

    Emits signals so application lifecycle logic stays in ``main.py``.
    """

    show_requested = Signal()
    hide_requested = Signal()
    trigger_reminder_requested = Signal()
    trigger_specific_reminder_requested = Signal(str)
    quit_requested = Signal()

    def __init__(
        self,
        include_debug_actions: bool = True,
        reminder_actions: dict[str, str] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._available = QSystemTrayIcon.isSystemTrayAvailable()
        self._tray_icon: QSystemTrayIcon | None = None
        self._menu: QMenu | None = None
        self.show_action = None
        self.hide_action = None
        self.trigger_action = None
        self.quit_action = None
        self.reminder_actions: dict[str, object] = {}

        if not self._available:
            logger.warning(
                "System tray is unavailable on this desktop environment."
            )
            return

        icon = create_placeholder_icon()
        self._tray_icon = QSystemTrayIcon(icon, self)
        self._tray_icon.setToolTip(APP_NAME)

        self._menu = QMenu()
        self.show_action = self._menu.addAction("Show Piko")
        self.hide_action = self._menu.addAction("Hide Piko")
        if include_debug_actions:
            if reminder_actions is None:
                self.trigger_action = self._menu.addAction("Trigger Reminder")
                self.trigger_action.triggered.connect(
                    self.trigger_reminder_requested.emit
                )
            else:
                debug_menu = self._menu.addMenu("Trigger Reminder")
                for reminder_id, display_name in reminder_actions.items():
                    action = debug_menu.addAction(display_name)
                    action.triggered.connect(
                        lambda _checked=False, key=reminder_id: (
                            self.trigger_specific_reminder_requested.emit(key)
                        )
                    )
                    self.reminder_actions[reminder_id] = action
        self._menu.addSeparator()
        self.quit_action = self._menu.addAction("Quit")

        self.show_action.triggered.connect(self.show_requested.emit)
        self.hide_action.triggered.connect(self.hide_requested.emit)
        self.quit_action.triggered.connect(self.quit_requested.emit)

        self._tray_icon.setContextMenu(self._menu)
        self._tray_icon.activated.connect(self._on_activated)

    @property
    def is_available(self) -> bool:
        """Whether a system tray is supported in the current environment."""
        return self._available

    def show(self) -> None:
        """Display the tray icon if available."""
        if self._tray_icon is not None:
            self._tray_icon.show()
            logger.info("System tray icon displayed")

    def cleanup(self) -> None:
        """Hide the tray icon cleanly before application shutdown."""
        if self._tray_icon is not None:
            self._tray_icon.hide()
            logger.info("System tray icon hidden for shutdown")
        if self._menu is not None:
            self._menu.deleteLater()
            self._menu = None

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show_requested.emit()
