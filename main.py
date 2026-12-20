"""Application entry point for Piko Desktop (Phase 3)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from dataclasses import dataclass

from PySide6.QtWidgets import QApplication

from companion.config import (
    APP_NAME,
    IGNORED_DISMISS_DELAY_MS,
    PRODUCTION_REMINDER_INTERVAL_MS,
    PRODUCTION_RESPONSE_TIMEOUT_MS,
    PRODUCTION_SNOOZE_INTERVAL_MS,
    STARTUP_REMINDER_DELAY_MS,
    TESTING_REMINDER_INTERVAL_MS,
    TESTING_RESPONSE_TIMEOUT_MS,
    TESTING_SNOOZE_INTERVAL_MS,
)
from companion.core import (
    AnimationEngine,
    CompanionStateMachine,
    PikoController,
    ReminderScheduler,
)
from companion.services import AssetManager, DialogueManager
from companion.ui import OverlayWindow, SystemTrayManager

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScheduleConfig:
    """Resolved timing parameters for testing or production mode."""

    mode: str
    interval_ms: int
    snooze_interval_ms: int
    response_timeout_ms: int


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
        help="Use production timings (30 min interval, 5 min snooze, 30 s timeout).",
    )
    return parser.parse_args(argv)


def resolve_schedule_config(production: bool) -> ScheduleConfig:
    """Return testing or production timing settings from CLI flag or env var."""
    env_mode = os.environ.get("PIKO_MODE", "").strip().lower()
    if production or env_mode == "production":
        return ScheduleConfig(
            mode="production",
            interval_ms=PRODUCTION_REMINDER_INTERVAL_MS,
            snooze_interval_ms=PRODUCTION_SNOOZE_INTERVAL_MS,
            response_timeout_ms=PRODUCTION_RESPONSE_TIMEOUT_MS,
        )
    return ScheduleConfig(
        mode="testing",
        interval_ms=TESTING_REMINDER_INTERVAL_MS,
        snooze_interval_ms=TESTING_SNOOZE_INTERVAL_MS,
        response_timeout_ms=TESTING_RESPONSE_TIMEOUT_MS,
    )


def resolve_interval_ms(production: bool) -> int:
    """Return the normal reminder interval for testing or production mode."""
    return resolve_schedule_config(production).interval_ms


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    args = parse_args(argv)
    schedule = resolve_schedule_config(args.production)

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    asset_manager = AssetManager()
    dialogue_manager = DialogueManager()
    overlay = OverlayWindow(auto_react=False, asset_manager=asset_manager)
    tray = SystemTrayManager(
        include_debug_actions=(schedule.mode == "testing"),
        parent=app,
    )
    state_machine = CompanionStateMachine(parent=app)
    scheduler = ReminderScheduler(
        initial_delay_ms=STARTUP_REMINDER_DELAY_MS,
        interval_ms=schedule.interval_ms,
        snooze_interval_ms=schedule.snooze_interval_ms,
        parent=app,
    )
    animation_engine = AnimationEngine(target=overlay, parent=app)
    controller = PikoController(
        overlay=overlay,
        scheduler=scheduler,
        animation_engine=animation_engine,
        tray=tray,
        state_machine=state_machine,
        response_timeout_ms=schedule.response_timeout_ms,
        ignored_delay_ms=IGNORED_DISMISS_DELAY_MS,
        dialogue_manager=dialogue_manager,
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
        "%s starting in %s mode (initial=%.1f s, interval=%.1f s, "
        "snooze=%.1f s, timeout=%.1f s)",
        APP_NAME,
        schedule.mode,
        STARTUP_REMINDER_DELAY_MS / 1000.0,
        schedule.interval_ms / 1000.0,
        schedule.snooze_interval_ms / 1000.0,
        schedule.response_timeout_ms / 1000.0,
    )
    controller.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
