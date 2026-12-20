# Piko Anime Companion — character pack 1.1.0

An original, AI-generated chibi anime character with silver-lavender hair, a yellow star hair clip, cat-ear headphones, a lavender hoodie and purple sneakers.

## Install (macOS)

1. Quit Piko using its tray menu.
2. Extract the ZIP. It contains one folder named `piko_anime`.
3. In your project, back up `assets/characters/piko_anime/manifest.json`.
4. Copy the contents of this pack into your existing `assets/characters/piko_anime/` folder, replacing `manifest.json` and merging the `sprites/` folder. Keep your existing `dialogues.json` and any procedural fallback files.
5. From the project root, run `venv/bin/python main.py`.

If the archive is in Downloads and the project lives in Documents, you can perform the merge from Terminal:

```bash
cd ~/Documents/desktop-companion
cp assets/characters/piko_anime/manifest.json assets/characters/piko_anime/manifest.procedural.backup.json
mkdir -p assets/characters/piko_anime/sprites
unzip ~/Downloads/Piko_Anime_Character_Pack.zip -d ~/Downloads/piko-art-pack
ditto ~/Downloads/piko-art-pack/piko_anime assets/characters/piko_anime
venv/bin/python main.py
```

This archive intentionally does not include dialogues.json: the existing dialogue file is preserved. No changes to the supplied FSM, scheduler, or animation player are needed for the sprite metadata format. If the app continues to show the procedural character, verify the actual widget's `frame_changed` connection, the project-relative asset path and application restart.

## Animation inventory

All sprites are RGBA PNG files arranged in a SINGLE horizontal strip of 512-by-512 frames. Each character has a fixed lower-center anchor, with extra lift in the jumping pose. The logical display size in the manifest remains 200.

| ID | Filename | Frames | Behaviour |
|---|---|---:|---|
| entry_walk | sprites/entry.png | 8 | Left-facing walk loop |
| idle | sprites/idle.png | 8 | Breathing / blink loop |
| blink | sprites/blink.png | 4 | One-shot blink |
| asking | sprites/asking.png | 8 | Curious water-glass poses and blink |
| happy | sprites/happy.png | 12 | Joyful jump and landing |
| concerned | sprites/sad.png | 8 | Gentle concern and reassurance |
| ignored | sprites/ignored.png | 4 | Neutral / sleepy dismissal |
| goodbye | sprites/goodbye.png | 8 | Hand wave |
| exit_walk | sprites/exit.png | 8 | Right-facing walk |
| **Total** | | **68** | |

The package contains 48 source poses. The other 20 frame slots reuse poses intentionally for timing, looping and waving. This is sprite animation, not a continuous skeletal animation. Source art was resized and aligned to 512px canvases; it was not natively drawn at that per-frame resolution. Subtle visual differences between generated poses may remain.

The manifest uses the exact field names and identifiers in the provided AssetManager and CharacterAnimationPlayer. Both walk directions are pre-rendered, and `mirror` is false for all animations to sidestep the player's double-mirroring behaviour. The existing controller maps EXITING to exit_walk, so the standalone goodbye animation is available for future use but will not automatically play unless the controller already requests it. Likewise, blink is an optional standalone animation; the asking/idle strips already include blinking.

`preview.png` is a contact sheet of representative poses. `previews/` holds looping GIFs for easy visual review; production playback uses the transparent PNGs, not the GIFs.

## Verify on your desktop

- Launch the application normally and trigger a reminder.
- Check walking, glass-of-water asking and blinking.
- Click Yes: check the happy jump and return to a stable pose.
- Click Not yet: check the concerned animation and snooze.
- Let a reminder expire: check the quiet dismissal.
- Confirm the exit turns toward the right edge.
- Confirm no character updates when the window is hidden.
- Run the existing suite with `QT_QPA_PLATFORM=offscreen venv/bin/python -m unittest discover -s tests -v`.

The supplied loader's manifest validation and the PNG file properties were checked, but the complete PySide6 application and macOS desktop behaviour were not run in the packaging environment. Native playback needs a manual verification.
