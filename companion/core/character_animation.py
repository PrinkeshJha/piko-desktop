"""Reusable frame-based character animation player."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QObject, QTimer, Signal, Qt
from PySide6.QtGui import QImage

from companion.services.asset_manager import AssetManager

STATE_ANIMATION_MAP: Final[dict[str, str]] = {
    "HIDDEN": "idle",
    "ENTERING": "entry_walk",
    "ASKING": "asking",
    "HAPPY": "happy",
    "SAD": "concerned",
    "IGNORED": "ignored",
    "EXITING": "exit_walk",
}


class CharacterAnimationPlayer(QObject):
    """Play procedural or PNG frame animations with one timer."""

    animation_started = Signal(str)
    animation_finished = Signal(str)
    frame_changed = Signal(object)
    tick_changed = Signal(int)

    def __init__(
        self,
        asset_manager: AssetManager | None = None,
        default_fps: float = 12.0,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.assets = asset_manager or AssetManager()
        self._default_fps = max(1.0, default_fps)
        self._manifest = self.assets.load_manifest()
        self._animation = "idle"
        self._frames: list[QImage] = []
        self._frame_index = 0
        self._loop = True
        self._paused = False
        self._mirror = False
        self._frame_duration_ms = 1000 // 12
        self._duration_overrides: tuple[int, ...] = ()
        self._timer = QTimer(self)
        self._timer.setSingleShot(False)
        self._timer.timeout.connect(self._advance)

    @property
    def current_animation(self) -> str:
        return self._animation

    @property
    def is_playing(self) -> bool:
        return self._timer.isActive()

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def frame_index(self) -> int:
        return self._frame_index

    @property
    def frame_count(self) -> int:
        return max(1, len(self._frames) if self._frames else self._configured_frame_count)

    @property
    def _configured_frame_count(self) -> int:
        if self._manifest is not None:
            item = self._manifest.animations.get(self._animation)
            if item is not None:
                return item.frame_count
        return 24

    def play(self, identifier: str, restart: bool = True) -> bool:
        if not restart and self._animation == identifier and self.is_playing:
            return True
        self.stop()
        self._paused = False
        self._animation = identifier
        self._frame_index = 0

        item = (
            self._manifest.animations.get(identifier)
            if self._manifest is not None
            else None
        )
        if item is None:
            item = None
            self._loop = True
            self._duration_overrides = ()
            self._frame_duration_ms = int(1000 / self._default_fps)
            self._mirror = False
        else:
            self._loop = bool(item.loop)
            self._duration_overrides = item.frame_duration_overrides_ms
            self._frame_duration_ms = int(1000 / item.frame_rate)
            self._mirror = bool(item.mirror)
            self._frames = []
            if item.asset_type == "sprite_sheet" and item.relative_path:
                self._frames = self.assets.extract_sprite_frames(
                    item.relative_path,
                    item.frame_width,
                    item.frame_height,
                    item.frame_count,
                    False,
                )
            elif item.asset_type in ("individual_png", "png_sequence") and item.relative_path:
                self._frames = self.assets.load_individual_frames(
                    item.relative_path,
                    item.frame_count,
                    False,
                )

        self.animation_started.emit(identifier)
        self.tick_changed.emit(0)
        if self._frames:
            self._emit_current_frame()
        self._restart_timer()
        return True

    play_animation = play
    change_animation = play

    def stop(self) -> None:
        self._timer.stop()
        self._paused = False
        self._frames = []
        self._frame_index = 0

    cancel = stop

    def pause(self) -> None:
        if self._timer.isActive():
            self._timer.stop()
            self._paused = True

    def resume(self) -> None:
        if self._paused:
            self._paused = False
            self._restart_timer()

    def set_mirrored(self, mirrored: bool) -> None:
        self._mirror = bool(mirrored)
        if self._frames:
            self._emit_current_frame()

    def _restart_timer(self) -> None:
        duration = self._duration_for_frame()
        self._timer.start(max(1, duration))

    def _duration_for_frame(self) -> int:
        if self._duration_overrides and self._frame_index < len(self._duration_overrides):
            return max(1, self._duration_overrides[self._frame_index])
        return max(1, self._frame_duration_ms)

    def _advance(self) -> None:
        if self._paused:
            return
        count = len(self._frames) if self._frames else self._configured_frame_count
        next_index = self._frame_index + 1
        if next_index >= count:
            if self._loop:
                next_index = 0
            else:
                self._frame_index = max(0, count - 1)
                self._timer.stop()
                self.tick_changed.emit(self._frame_index)
                self.animation_finished.emit(self._animation)
                return

        self._frame_index = next_index
        if self._frames:
            self._emit_current_frame()
        self.tick_changed.emit(self._frame_index)
        self._timer.setInterval(self._duration_for_frame())

    def _emit_current_frame(self) -> None:
        frame = self._frames[self._frame_index]
        self.frame_changed.emit(
            frame.flipped(Qt.Orientation.Horizontal) if self._mirror else frame
        )

    def state_animation(self, state: object) -> str:
        name = getattr(state, "name", str(state)).upper()
        return STATE_ANIMATION_MAP.get(name, "idle")
