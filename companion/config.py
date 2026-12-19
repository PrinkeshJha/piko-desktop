"""v1 application configuration and scope constants."""

APP_NAME = "Piko Desktop"

# Water reminder configuration (v1 scope)
WATER_INTERVAL_MINUTES = 45
WATER_INTERVAL_MS = WATER_INTERVAL_MINUTES * 60 * 1000

# Behavior when the user clicks "Not yet": skip until the next full interval
NOT_YET_ACTION = "skip"

# Daily drink count logging is enabled in v1
LOG_DAILY_DRINK_COUNT = True

# Overlay UI defaults (Phase 1)
OVERLAY_EDGE_MARGIN = 20
CHARACTER_SIZE = 120

# Animation and reminder scheduling defaults (Phase 2)
ENTRY_ANIMATION_MS = 700
EXIT_ANIMATION_MS = 500
STARTUP_REMINDER_DELAY_MS = 3 * 1000
TESTING_REMINDER_INTERVAL_MS = 10 * 1000
PRODUCTION_REMINDER_INTERVAL_MS = 30 * 60 * 1000
REACTION_DISPLAY_MS = 3 * 1000

