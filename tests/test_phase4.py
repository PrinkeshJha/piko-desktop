"""Phase 4 character asset, animation, dialogue, and rendering tests."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from companion.core.character_animation import (
    CharacterAnimationPlayer,
    STATE_ANIMATION_MAP,
)
from companion.services.asset_manager import AssetManager
from companion.services.dialogue_manager import DialogueManager
from companion.ui.character import AnimeCharacterWidget
from companion.ui.speech_bubble import SpeechBubble


class Phase4AssetAndAnimationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_manifest_validation_and_fallback_assets(self) -> None:
        assets = AssetManager("piko_anime")
        manifest = assets.load_manifest()
        self.assertIsNotNone(manifest)
        assert manifest is not None
        self.assertEqual(manifest.character_id, "piko_anime")
        self.assertGreaterEqual(manifest.default_display_size, 180)
        self.assertLessEqual(manifest.default_display_size, 220)
        for name in ("entry_walk", "idle", "asking", "happy", "concerned", "ignored", "goodbye", "exit_walk"):
            self.assertIn(name, manifest.animations)
            self.assertIn(manifest.animations[name].asset_type, ("procedural", "sprite_sheet", "individual_png", "png_sequence"))

        bad = dict(manifest.__dict__)
        bad["character_id"] = "piko_anime"
        with self.assertRaises(ValueError):
            assets.validate_manifest({"character_id": "wrong"})

    def test_missing_asset_and_corrupted_asset_fallback(self) -> None:
        assets = AssetManager("piko_anime")
        self.assertIsNone(assets.resolve_asset("missing/character.png"))
        self.assertIsNone(assets.load_image("missing/character.png"))
        self.assertEqual(assets.extract_sprite_frames("missing/sheet.png", 64, 64, 4), [])

    def test_sprite_sheet_frame_extraction_and_cache(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = os.path.join(directory, "piko_test")
            os.makedirs(root)
            sheet = QImage(128, 32, QImage.Format.Format_ARGB32)
            sheet.fill(QColor(255, 255, 255, 0))
            painter = sheet.createPainter() if hasattr(sheet, "createPainter") else None
            if painter is not None:
                painter.end()
            sheet.save(os.path.join(root, "sheet.png"), "PNG")

            assets = AssetManager("piko_test")
            assets.characters_root = os.path.dirname(root)
            assets.pack_root = Path(root)
            frames = assets.extract_sprite_frames("sheet.png", 32, 32, 4)
            self.assertEqual(len(frames), 4)
            self.assertEqual(frames[0].width(), 32)
            self.assertEqual(assets.extract_sprite_frames("sheet.png", 32, 32, 4), frames)

    def test_animation_player_emits_loaded_sprite_frames(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            pack_root = Path(directory) / "pack"
            pack_root.mkdir()
            sheet = QImage(64, 32, QImage.Format.Format_ARGB32)
            for x in range(sheet.width()):
                color = QColor("#D02020") if x < 16 else QColor("#2040D0")
                if x >= 32:
                    color = QColor("#20A040")
                for y in range(sheet.height()):
                    sheet.setPixelColor(x, y, color)
            sheet.save(str(pack_root / "sheet.png"), "PNG")
            manifest = {
                "character_id": "test_pack",
                "display_name": "Test",
                "version": "1",
                "description": "Test pack",
                "default_display_size": 200,
                "animations": {
                    "idle": {
                        "asset_type": "sprite_sheet",
                        "relative_path": "sheet.png",
                        "frame_width": 32,
                        "frame_height": 32,
                        "frame_count": 2,
                        "frame_rate": 30,
                        "loop": True,
                        "mirror": True,
                    }
                },
                "artwork_attribution": "Test",
                "license": "Test",
            }
            (pack_root / "manifest.json").write_text(
                json.dumps(manifest), encoding="utf-8"
            )

            assets = AssetManager("test_pack")
            assets.pack_root = pack_root
            player = CharacterAnimationPlayer(assets)
            emitted = []
            player.frame_changed.connect(emitted.append)
            self.assertTrue(player.play("idle"))
            self.assertEqual(len(emitted), 1)
            self.assertEqual((emitted[0].width(), emitted[0].height()), (32, 32))
            self.assertEqual(emitted[0].pixelColor(0, 0), QColor("#2040D0"))
            player.set_mirrored(False)
            self.assertEqual(emitted[-1].pixelColor(0, 0), QColor("#D02020"))
            player.stop()

    def test_dialogue_selection_and_no_immediate_repetition(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "dialogues.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"reminder": ["A", "B"]}, handle)
            manager = DialogueManager(path)
            first = manager.get_dialogue("reminder")
            second = manager.get_dialogue("reminder")
            self.assertIn(first, ("A", "B"))
            self.assertIn(second, ("A", "B"))
            self.assertNotEqual(first, second)

        missing = DialogueManager(os.path.join(directory, "missing.json"))
        self.assertEqual(missing.get_dialogue("reminder"), "Hey! Have you had some water yet?")

    def test_state_animation_mapping(self) -> None:
        self.assertEqual(STATE_ANIMATION_MAP["HIDDEN"], "idle")
        self.assertEqual(STATE_ANIMATION_MAP["ENTERING"], "entry_walk")
        self.assertEqual(STATE_ANIMATION_MAP["ASKING"], "asking")
        self.assertEqual(STATE_ANIMATION_MAP["HAPPY"], "happy")
        self.assertEqual(STATE_ANIMATION_MAP["SAD"], "concerned")
        self.assertEqual(STATE_ANIMATION_MAP["IGNORED"], "ignored")
        self.assertEqual(STATE_ANIMATION_MAP["EXITING"], "exit_walk")

    def test_animation_cancel_pause_resume_and_fallback(self) -> None:
        player = CharacterAnimationPlayer(default_fps=30)
        self.assertTrue(player.play("idle"))
        self.assertTrue(player.is_playing)
        player.pause()
        self.assertTrue(player.is_paused)
        self.assertFalse(player.is_playing)
        player.resume()
        self.assertTrue(player.is_playing)
        player.cancel()
        self.assertFalse(player.is_playing)
        self.assertEqual(player.frame_index, 0)

    def test_character_widget_fallback_and_hide_cleanup(self) -> None:
        character = AnimeCharacterWidget(size=200)
        character.show()
        self.assertEqual(character.expression, "idle")
        self.assertTrue(character.play_animation("happy"))
        self.assertTrue(character.is_animating)
        character.hide()
        self.assertFalse(character.is_animating)

    def test_speech_bubble_typewriter_is_skippable(self) -> None:
        bubble = SpeechBubble()
        bubble.start_typewriter("Hello Piko", interval_ms=1)
        bubble.skip_typewriter()
        self.assertEqual(bubble.message, "Hello Piko")


if __name__ == "__main__":
    unittest.main()
