"""Application entry point for Piko Desktop (Phase 1)."""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication

from companion.config import APP_NAME
from companion.ui import OverlayWindow, SystemTrayManager

logger = logging.getLogger(__name__)


def configure_logging() -> None:
    """Configure concise application logging."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def main() -> int:
    configure_logging()

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    overlay = OverlayWindow()
    tray = SystemTrayManager(parent=app)

    tray.show_requested.connect(overlay.show_overlay)
    tray.hide_requested.connect(overlay.hide)
    tray.quit_requested.connect(app.quit)
    app.aboutToQuit.connect(tray.cleanup)

    if tray.is_available:
        tray.show()
    else:
        logger.warning(
            "System tray unavailable; enabling fallback close button on bubble."
        )
        overlay.enable_fallback_quit(True)
        overlay.quit_requested.connect(app.quit)

    overlay.show_overlay()
    logger.info("%s started (Phase 1 overlay)", APP_NAME)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
