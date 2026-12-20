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
│   │   ├── character_animation.py # Character frame, fallback, loop and one-shot player
│   │   └── app_controller.py      # FSM-driven lifecycle coordinator
│   ├── services/
│   │   ├── asset_manager.py       # Manifest validation, PNG/sprite loading and frame cache
│   │   └── dialogue_manager.py    # Local randomized dialogue selection
│   ├── ui/
│   │   ├── character.py           # Original layered QPainter chibi plus PNG/GIF rendering
│   │   ├── speech_bubble.py       # Lavender pastel bubble, buttons and typewriter text
│   │   ├── overlay_window.py      # Frameless, translucent, always-on-top overlay
│   │   └── system_tray.py         # QSystemTrayIcon and menu (Show/Hide/Trigger/Quit)
│   └── storage/                   # Local persistence (future phases)
├── assets/                        # Icons, images, sounds (future phases)
│   └── characters/piko_anime/
│       ├── manifest.json          # Character pack metadata and animation definitions
│       └── dialogues.json         # Reminder, response and goodbye dialogue variations
├── tests/
│   ├── test_phase1.py             # Phase 1 widget and tray tests
│   ├── test_phase2.py             # Phase 2 animation, scheduler, and cycle tests
│   ├── test_phase3.py             # Phase 3 FSM, snooze, timeout, and safety tests
│   └── test_phase4.py             # Phase 4 character asset, dialogue and animation tests
├── requirements.txt               # Python dependencies
└── README.md
```

## Testing

```bash
source venv/bin/activate
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v
```

## Phase 4 Character Pack

Piko currently uses an original layered `QPainter` chibi fallback, so it renders
without production artwork. The character and dialogue behavior is independent
of the reminder FSM.

### Character manifest

`assets/characters/piko_anime/manifest.json` describes Piko's display size,
animation identifiers, frame metadata, artwork attribution and license.
Procedural animations require no image paths. A character pack with PNG sprite
artwork can use `sprite_sheet`, `individual_png`, or `png_sequence` asset types.
`fallback_animation` is optional and missing/corrupted paths automatically use
the fallback renderer.

### Importing production sprites

Place transparent 512x512-compatible artwork under
`assets/characters/piko_anime/`, then update the manifest entry for the matching
animation:

1. Use `sprite_sheet` with a horizontal sheet and set `frame_width`,
   `frame_height`, `frame_count`, `frame_rate`, and `relative_path`.
2. Use `individual_png` or `png_sequence` with a pattern such as
   `sprites/idle_{frame}.png`. The asset manager accepts both `{frame}` and
   1-based fallback numbering.
3. Set `mirror: true` only for artwork that needs horizontal mirroring.
4. Use properly licensed or original artwork and update attribution/license
   fields. Do not commit unlicensed character artwork.

### Dialogue

`assets/characters/piko_anime/dialogues.json` contains non-AI local text
variations for reminders, positive responses, negative responses, ignored
responses and goodbyes. `DialogueManager` avoids repeating the previous
variation when alternatives are available and falls back safely if JSON is
missing or malformed.

### Manual visual checklist

- Confirm hair, face, hoodie, shoes and proportions remain consistent.
- Confirm transparent PNG edges and high-DPI scaling.
- Verify entry/exit walking looks synchronized with the desktop overlay.
- Verify idle breathing, blinking and asking head movement.
- Verify happy particles, concerned expression and quiet ignored dismissal.
- Verify the speech bubble tail points toward Piko and text fits at 280 px.
- Test skipping typewriter text while response buttons remain usable.
- Confirm hide/shutdown stops character timers and removes particles.
- Exercise repeated cycles and verify no flickering or layout shift.
