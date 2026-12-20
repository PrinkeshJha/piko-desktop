"""Character pack discovery, validation, caching, and frame loading."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import json
import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CHARACTER_PACK = "piko_anime"


@dataclass(frozen=True)
class AnimationAsset:
    identifier: str
    asset_type: str
    relative_path: str
    frame_width: int
    frame_height: int
    frame_count: int
    frame_rate: float
    loop: bool
    frame_duration_overrides_ms: tuple[int, ...]
    fallback_animation: str | None
    mirror: bool


@dataclass(frozen=True)
class CharacterManifest:
    character_id: str
    display_name: str
    version: str
    description: str
    default_display_size: int
    animations: dict[str, AnimationAsset]
    artwork_attribution: str
    license: str


class AssetManager:
    """Load character packs without depending on the process working directory."""

    def __init__(
        self,
        character_id: str = DEFAULT_CHARACTER_PACK,
        cache_limit: int = 256,
    ) -> None:
        self.character_id = character_id
        self.characters_root = PROJECT_ROOT / "assets" / "characters"
        self.pack_root = self.characters_root / character_id
        self._cache: OrderedDict[str, QImage] = OrderedDict()
        self._frame_cache: OrderedDict[str, list[QImage]] = OrderedDict()
        self.cache_limit = max(1, cache_limit)

    def resolve_asset(self, relative_path: str) -> Path | None:
        if not relative_path:
            return None
        path = (self.pack_root / relative_path).resolve()
        if not str(path).startswith(str(self.pack_root.resolve())):
            logger.warning("Rejected character asset outside pack: %s", relative_path)
            return None
        return path if path.is_file() else None

    def load_manifest(self) -> CharacterManifest | None:
        manifest_path = self.pack_root / "manifest.json"
        if not manifest_path.is_file():
            logger.warning("Character manifest missing: %s", manifest_path)
            return None
        try:
            with manifest_path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
            return self.validate_manifest(data)
        except (json.JSONDecodeError, OSError, TypeError, ValueError) as exc:
            logger.warning("Character manifest unusable: %s", exc)
            return None

    def validate_manifest(self, data: dict[str, Any]) -> CharacterManifest:
        if not isinstance(data, dict):
            raise ValueError("manifest must be a JSON object")
        required = (
            "character_id",
            "display_name",
            "version",
            "description",
            "default_display_size",
            "animations",
            "artwork_attribution",
            "license",
        )
        missing = [name for name in required if name not in data]
        if missing:
            raise ValueError(f"missing manifest fields: {', '.join(missing)}")
        if data["character_id"] != self.character_id:
            raise ValueError("character_id does not match the requested character pack")

        size = int(data["default_display_size"])
        if not 100 <= size <= 512:
            raise ValueError("default_display_size must be between 100 and 512")
        if not isinstance(data["animations"], dict) or not data["animations"]:
            raise ValueError("animations must be a non-empty object")

        animations: dict[str, AnimationAsset] = {}
        for identifier, raw in data["animations"].items():
            if not isinstance(raw, dict):
                raise ValueError(f"animation {identifier} must be an object")
            frame_width = int(raw.get("frame_width", 0))
            frame_height = int(raw.get("frame_height", 0))
            frame_count = int(raw.get("frame_count", 0))
            frame_rate = float(raw.get("frame_rate", 12))
            if frame_width < 0 or frame_height < 0:
                raise ValueError(f"invalid frame dimensions for {identifier}")
            if frame_count < 0:
                raise ValueError(f"invalid frame_count for {identifier}")
            if frame_rate <= 0:
                raise ValueError(f"invalid frame_rate for {identifier}")
            overrides = tuple(
                max(0, int(value))
                for value in raw.get("frame_duration_overrides_ms", [])
            )
            animations[str(identifier)] = AnimationAsset(
                identifier=str(identifier),
                asset_type=str(raw.get("asset_type", "individual_png")),
                relative_path=str(raw.get("relative_path", "")),
                frame_width=frame_width,
                frame_height=frame_height,
                frame_count=frame_count,
                frame_rate=frame_rate,
                loop=bool(raw.get("loop", False)),
                frame_duration_overrides_ms=overrides,
                fallback_animation=raw.get("fallback_animation"),
                mirror=bool(raw.get("mirror", False)),
            )
        return CharacterManifest(
            character_id=str(data["character_id"]),
            display_name=str(data["display_name"]),
            version=str(data["version"]),
            description=str(data["description"]),
            default_display_size=size,
            animations=animations,
            artwork_attribution=str(data["artwork_attribution"]),
            license=str(data["license"]),
            )

    def load_image(self, relative_path: str) -> QImage | None:
        cache_key = f"image:{relative_path}"
        if cache_key in self._cache:
            image = self._cache.pop(cache_key)
            self._cache[cache_key] = image
            return image
        path = self.resolve_asset(relative_path)
        if path is None:
            return None
        image = QImage(str(path))
        if image.isNull():
            logger.warning("Corrupted or unsupported character image: %s", path)
            return None
        self._cache_image(cache_key, image)
        return image

    def extract_sprite_frames(
        self,
        relative_path: str,
        frame_width: int,
        frame_height: int,
        frame_count: int,
        mirror: bool = False,
    ) -> list[QImage]:
        """Extract horizontal sprite-sheet frames in Qt's GUI thread."""
        cache_key = (
            f"sheet:{relative_path}:{frame_width}:{frame_height}:{frame_count}:{mirror}"
        )
        if cache_key in self._frame_cache:
            frames = self._frame_cache.pop(cache_key)
            self._frame_cache[cache_key] = frames
            return frames
        sheet = self.load_image(relative_path)
        if sheet is None:
            return []

        frames: list[QImage] = []
        for index in range(frame_count):
            x = index * frame_width
            if x + frame_width > sheet.width():
                break
            frame = sheet.copy(x, 0, frame_width, frame_height)
            if frame.isNull():
                continue
            if mirror:
                frame = frame.flipped(Qt.Orientation.Horizontal)
            frames.append(frame)
            self._cache_image(f"{cache_key}:{index}", frame)

        if not frames:
            logger.warning("No complete sprite frames found in %s", relative_path)
        self._frame_cache[cache_key] = frames
        while len(self._frame_cache) > self.cache_limit:
            self._frame_cache.popitem(last=False)
        return frames

    def load_individual_frames(
        self,
        relative_pattern: str,
        frame_count: int,
        mirror: bool = False,
    ) -> list[QImage]:
        frames: list[QImage] = []
        pattern = relative_pattern
        for index in range(frame_count):
            candidate = pattern.format(frame=index)
            image = self.load_image(candidate)
            if image is None:
                candidate = pattern.format(frame=index + 1)
                image = self.load_image(candidate)
            if image is None:
                continue
            if mirror:
                image = image.flipped(Qt.Orientation.Horizontal)
            frames.append(image)
        return frames

    def mirrored(self, image: QImage) -> QImage:
        return image.flipped(Qt.Orientation.Horizontal)

    def clear_cache(self) -> None:
        self._cache.clear()
        self._frame_cache.clear()

    def _cache_image(self, key: str, image: QImage) -> None:
        self._cache[key] = image
        self._cache.move_to_end(key) if hasattr(self._cache, "move_to_end") else None
        while len(self._cache) > self.cache_limit:
            self._cache.popitem(last=False)
