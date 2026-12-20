# Piko Desktop

A lightweight PySide6 desktop companion with configurable independent reminders.

## Reminder defaults

Reminder behavior is configured in [`config/reminders.json`](./config/reminders.json).
Water, stretch and daily DSA practice reminders are enabled by default; optional
eye-break, posture and work-break entries are present but disabled.

## Setup

Requires Python 3.10+ (configured with Python 3.12 via Homebrew).

```bash
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

> **macOS note:** Keep the virtual environment named `venv` (not `.venv`). Dot-prefixed folders can inherit macOS's `hidden` (`UF_HIDDEN`) flag recursively, which prevents Qt 6 from discovering `PySide6/Qt/plugins/platforms/libqcocoa.dylib`.

## Run

Default mode shows a development submenu for manually triggering configured
reminders. Automatic intervals, snooze and timeout values come from the JSON
configuration.

```bash
source venv/bin/activate
python main.py
```

Run without the development submenu:

```bash
python main.py --production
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
│   │   ├── scheduler.py           # Legacy single-reminder scheduler
│   │   ├── reminder.py            # Validated reminder model
│   │   ├── reminder_engine.py     # Monotonic deadline scheduler and priority queue
│   │   ├── character_animation.py # Character frame, fallback, loop and one-shot player
│   │   └── app_controller.py      # FSM-driven lifecycle coordinator
│   ├── services/
│   │   ├── asset_manager.py       # Manifest validation, PNG/sprite loading and frame cache
│   │   ├── dialogue_manager.py    # Local randomized dialogue selection
│   │   └── config_manager.py      # Reminder JSON validation and safe defaults
│   ├── ui/
│   │   ├── character.py           # Original layered QPainter chibi plus PNG/GIF rendering
│   │   ├── speech_bubble.py       # Lavender pastel bubble, buttons and typewriter text
│   │   ├── overlay_window.py      # Frameless, translucent, always-on-top overlay
│   │   └── system_tray.py         # QSystemTrayIcon and menu (Show/Hide/Trigger/Quit)
│   └── storage/                   # Local persistence (future phases)
├── assets/                        # Character artwork and application assets
│   └── characters/piko_anime/
│       ├── manifest.json          # Character pack metadata and animation definitions
│       └── dialogues.json         # Reminder, response and goodbye dialogue variations
├── tests/
│   ├── test_phase1.py             # Phase 1 widget and tray tests
│   ├── test_phase2.py             # Phase 2 animation, scheduler, and cycle tests
│   ├── test_phase3.py             # Phase 3 FSM, snooze, timeout, and safety tests
│   ├── test_phase4.py             # Phase 4 character asset, dialogue and animation tests
│   └── test_phase5.py             # Phase 5 configuration, queue, and engine tests
├── config/
│   └── reminders.json             # Independent reminder definitions and queue cooldown
├── requirements.txt               # Python dependencies
└── README.md
```

## Testing

```bash
source venv/bin/activate
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v
```

## Phase 4 Character Pack

Piko uses the original transparent PNG sprite sheets in the character pack,
with a layered `QPainter` chibi fallback when sprites are unavailable. Character
rendering and animation remain independent of reminder scheduling and the FSM.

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

## Phase 5 Reminder Engine

The app loads reminders from `config/reminders.json`, resolved relative to the
repository rather than the process working directory. Durations use seconds:

- `interval_seconds`: normal interval after a completed interaction.
- `snooze_seconds`: interval after “Not yet”.
- `response_timeout_seconds`: time awaiting a response.
- `priority`: higher values are served first when reminders are due together.
- `question_dialogue`, `positive_dialogue`, `negative_dialogue`: optional lists
  of per-reminder text; `{snooze}` in a negative line is replaced with the
  configured snooze duration.
- `animation_overrides`: optional state names (`entering`, `asking`, `happy`,
  `sad`, `ignored`, `exiting`) mapped to character animation IDs.

To add a reminder, append an object with a unique lowercase `id`, display name,
question/message, enabled status, positive integer interval/snooze/timeout
values, and optional priority, dialogue and animation overrides. No Python
changes are needed. Invalid or missing configuration is logged and replaced
in memory with safe defaults; the file is never silently overwritten.

The engine uses one Qt timer and monotonic deadlines. It schedules each enabled
reminder independently. If the computer sleeps through deadlines, each overdue
reminder is queued at most once and its next normal deadline is moved forward
from wake/resume time; missed occurrences are not replayed. A reminder response
only reschedules that reminder. Pending reminders are ordered by descending
priority, then original deadline, then enqueue order. The default 30-second
queue cooldown begins after the previous interaction finishes. Reminders are
not persisted across application restarts; enabled reminders begin a fresh full
interval at startup.

The development tray submenu can trigger configured reminders, including
disabled eye-break, posture and work-break examples. Manual triggers enter the
same deduplicated queue as automatic events.

Manual Phase 5 checks:

- Edit one JSON interval and confirm the next scheduled deadline changes.
- Disable a due/queued reminder and verify it is removed.
- Trigger multiple reminders while one interaction is active; confirm priority
  ordering and the queue cooldown.
- Check YES, NOT YET, timeout and Hide reschedule only the active reminder.
- Leave the computer asleep past several deadlines and confirm no burst of
  repeated reminders occurs on wake.
- Use tray actions for water, stretch, eye break, posture and work break.
