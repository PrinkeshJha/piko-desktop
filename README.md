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

```bash
python main.py
```

## Project Structure

```text
desktop-companion/
├── main.py                        # Entry point (QApplication, signals, tray, overlay)
├── companion/
│   ├── config.py                  # App constants and Phase 1 layout defaults
│   ├── core/                      # Reminder timer and core logic (future phases)
│   ├── ui/
│   │   ├── character.py           # Reusable CharacterWidget (emoji placeholder)
│   │   ├── speech_bubble.py       # Rounded SpeechBubble with buttons and signals
│   │   ├── overlay_window.py      # Frameless, translucent, always-on-top overlay
│   │   └── system_tray.py         # QSystemTrayIcon and menu (Show / Hide / Quit)
│   └── storage/                   # Local persistence (future phases)
├── assets/                        # Icons, images, sounds (future phases)
├── tests/
│   └── test_phase1.py             # Lightweight Phase 1 widget and lifecycle tests
├── requirements.txt               # Python dependencies
└── README.md
```

## Testing

```bash
source venv/bin/activate
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v
```
