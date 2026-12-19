# Piko Desktop

A lightweight PySide6 desktop companion focused on hydration reminders.

## v1 Scope Decisions

- **Feature scope:** Water reminder only, with a basic daily drink count logged.
- **Reminder interval:** Fixed at **45 minutes**.
- **"Not yet" action:** **Skip** the current reminder and wait until the next full 45-minute interval (no short snooze).

## Setup

Requires Python 3.10+ (configured with Python 3.12 via Homebrew).

```bash
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

> **macOS note:** Keep the virtual environment named `venv` (not `.venv`). Dot-prefixed folders can inherit macOS's `hidden` (`UF_HIDDEN`) flag recursively, which prevents Qt 6 from discovering `PySide6/Qt/plugins/platforms/libqcocoa.dylib`.

## Run

Testing mode (default — `3 s` startup delay, `10 s` normal interval, `5 s` snooze, `8 s` response timeout):

```bash
source venv/bin/activate
python main.py
```

Production mode (`3 s` startup delay, `30 min` normal interval, `5 min` snooze, `30 s` response timeout):

```bash
python main.py --production
# or:
PIKO_MODE=production python main.py
```

## Project Structure

```text
desktop-companion/
├── main.py                        # Minimal entry point (CLI mode, wiring, loop)
├── companion/
│   ├── config.py                  # App constants, animation, snooze & timeout defaults
│   ├── core/
│   │   ├── events.py              # InteractionOutcome, InteractionRecord, duration helper
│   │   ├── state_machine.py       # CompanionState, CompanionEvent, CompanionStateMachine
│   │   ├── animation_engine.py    # QPropertyAnimation slide-in / slide-out engine
│   │   ├── scheduler.py           # Single-shot outcome-based reminder & snooze scheduler
│   │   └── app_controller.py      # FSM-driven lifecycle coordinator
│   ├── ui/
│   │   ├── character.py           # Reusable CharacterWidget (emoji placeholder)
│   │   ├── speech_bubble.py       # Rounded SpeechBubble with buttons and signals
│   │   ├── overlay_window.py      # Frameless, translucent, always-on-top overlay
│   │   └── system_tray.py         # QSystemTrayIcon and menu (Show/Hide/Trigger/Quit)
│   └── storage/                   # Local persistence (future phases)
├── assets/                        # Icons, images, sounds (future phases)
├── tests/
│   ├── test_phase1.py             # Phase 1 widget and tray tests
│   ├── test_phase2.py             # Phase 2 animation, scheduler, and cycle tests
│   └── test_phase3.py             # Phase 3 FSM, snooze, timeout, and safety tests
├── requirements.txt               # Python dependencies
└── README.md
```

## Testing

```bash
source venv/bin/activate
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v
```
