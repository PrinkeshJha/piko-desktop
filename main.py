"""Application entry point for Piko Desktop (Phase 2)."""

from __future__ import annotations

import argparse
import logging
import os
import sys

from PySide6.QtWidgets import QApplication

from companion.config import (
    APP_NAME,
    PRODUCTION_REMINDER_INTERVAL_MS,
    STARTUP_REMINDER_DELAY_MS,
    TESTING_REMINDER_INTERVAL_MS,
)
from companion.core import AnimationEngine, PikoController, ReminderScheduler
from companion.ui import OverlayWindow, SystemTrayManager

logger = logging.getLogger(__name__)


def configure_logging() -> None:
    """Configure concise application logging."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument(
        "--production",
        action="store_true",
        help="Use the 30-minute production reminder interval instead of 10 s.",
    )
    return parser.parse_args(argv)


def resolve_interval_ms(production: bool) -> int:
    """Return the reminder interval based on CLI flag or PIKO_MODE env var."""
    env_mode = os.environ.get("PIKO_MODE", "").strip().lower()
    if production or env_mode == "production":
        return PRODUCTION_REMINDER_INTERVAL_MS
    return TESTING_REMINDER_INTERVAL_MS


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    args = parse_args(argv)
    interval_ms = resolve_interval_ms(args.production)
    mode_label = (
        "production" if interval_ms == PRODUCTION_REMINDER_INTERVAL_MS else "testing"
    )

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    overlay = OverlayWindow(auto_react=False)
    tray = SystemTrayManager(
        include_debug_actions=(mode_label == "testing"),
        parent=app,
    )
    scheduler = ReminderScheduler(
        initial_delay_ms=STARTUP_REMINDER_DELAY_MS,
        interval_ms=interval_ms,
        parent=app,
    )
    animation_engine = AnimationEngine(target=overlay, parent=app)
    controller = PikoController(
        overlay=overlay,
        scheduler=scheduler,
        animation_engine=animation_engine,
        tray=tray,
        parent=app,
    )

    if tray.is_available:
        tray.quit_requested.connect(app.quit)
        tray.show()
    else:
        logger.warning(
            "System tray unavailable; enabling fallback close button on bubble."
        )
        overlay.enable_fallback_quit(True)
        overlay.quit_requested.connect(app.quit)

    app.aboutToQuit.connect(controller.shutdown)

    logger.info(
        "%s starting in %s mode (initial=%.1f s, interval=%.1f s)",
        APP_NAME,
        mode_label,
        STARTUP_REMINDER_DELAY_MS / 1000.0,
        interval_ms / 1000.0,
    )
    controller.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
