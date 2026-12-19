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
├── main.py              # Entry point (opens the Qt window)
├── companion/
│   ├── config.py        # v1 scope constants and defaults
│   ├── core/            # Reminder timer and core logic
│   ├── ui/              # Qt windows and widgets
│   └── storage/         # Local persistence for daily drink count
├── assets/              # Icons, images, sounds (future phases)
├── tests/               # Automated tests
├── requirements.txt     # Python dependencies
└── README.md
```
