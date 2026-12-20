"""Animated original chibi anime character widget."""

from __future__ import annotations

import math
import logging
from typing import Final, TYPE_CHECKING

from PySide6.QtCore import Qt, QSize, QRectF
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QBrush,
)
from PySide6.QtWidgets import QWidget

from companion.config import CHARACTER_SIZE
from companion.services.asset_manager import AssetManager

if TYPE_CHECKING:
    from companion.core.character_animation import CharacterAnimationPlayer

logger = logging.getLogger(__name__)

EXPRESSIONS: Final[dict[str, str]] = {
    "idle": "Piko idle",
    "happy": "Piko happy",
    "concerned": "Piko concerned",
    "asking": "Piko asking",
    "ignored": "Piko ignored",
    "goodbye": "Piko goodbye",
}

DEFAULT_EXPRESSION: Final[str] = "idle"

_EXPRESSION_ANIMATION: Final[dict[str, str]] = {
    "idle": "idle",
    "happy": "happy",
    "concerned": "concerned",
    "asking": "asking",
    "ignored": "ignored",
    "goodbye": "goodbye",
    "entry_walk": "entry_walk",
    "exit_walk": "exit_walk",
}


class AnimeCharacterWidget(QWidget):
    """Reusable high-DPI chibi renderer backed by the character animation player."""

    def __init__(
        self,
        size: int = CHARACTER_SIZE,
        initial_expression: str = DEFAULT_EXPRESSION,
        asset_manager: AssetManager | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._size = max(100, min(512, size))
        self._expression = DEFAULT_EXPRESSION
        self._displayed_text = EXPRESSIONS[DEFAULT_EXPRESSION]
        self._frame_index = 0
        self._sprite = None
        self._movie = None

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)
        self.setFixedSize(self._size, self._size)
        self.setAccessibleName("Piko, an original lavender-haired anime companion")

        self._assets = asset_manager or AssetManager()
        from companion.core.character_animation import CharacterAnimationPlayer
        self._animation = CharacterAnimationPlayer(self._assets, parent=self)
        self._animation.frame_changed.connect(self._on_sprite_frame)
        self._animation.tick_changed.connect(self._on_tick)

        self.set_expression(initial_expression)

    @property
    def expression(self) -> str:
        return self._expression

    @property
    def displayed_text(self) -> str:
        return self._displayed_text

    @property
    def animation_player(self) -> CharacterAnimationPlayer:
        return self._animation

    @property
    def is_animating(self) -> bool:
        return self._animation.is_playing

    def sizeHint(self) -> QSize:
        return QSize(self._size, self._size)

    def set_expression(self, expression: str) -> None:
        if expression not in _EXPRESSION_ANIMATION:
            logger.warning("Unknown expression %r; falling back to %r", expression, DEFAULT_EXPRESSION)
            expression = DEFAULT_EXPRESSION
        self._expression = expression
        self._displayed_text = EXPRESSIONS.get(expression, EXPRESSIONS[DEFAULT_EXPRESSION])
        self.setAccessibleName(f"Piko character ({expression})")
        self.play_animation(_EXPRESSION_ANIMATION[expression])

    def play_animation(self, identifier: str) -> bool:
        if not self.isVisible():
            self._animation.stop()
            return False
        started = self._animation.play(identifier)
        self.update()
        return started

    play = play_animation
    change_animation = play_animation

    def stop(self) -> None:
        self._animation.stop()
        self._sprite = None
        self._frame_index = 0
        self.update()

    stop_animation = stop

    def pause(self) -> None:
        self._animation.pause()

    pause_animation = pause

    def resume(self) -> None:
        if self.isVisible():
            self._animation.resume()

    resume_animation = resume

    def set_mirrored(self, mirrored: bool) -> None:
        self._animation.set_mirrored(mirrored)
        self.update()

    def set_gif(self, relative_path: str) -> bool:
        """Optionally play a transparent GIF with Qt's QMovie."""
        try:
            from PySide6.QtGui import QMovie
        except ImportError:
            return False
        path = self._assets.resolve_asset(relative_path)
        if path is None:
            return False
        self.stop_animation()
        self._movie = QMovie(str(path))
        if not self._movie.isValid():
            self._movie = None
            return False
        self._movie.setCacheMode(QMovie.CacheMode.CacheAll)
        self._movie.frameChanged.connect(lambda _index: self.update())
        self._movie.start()
        return True

    def hideEvent(self, event) -> None:  # noqa: N802
        self.stop_animation()
        if self._movie is not None:
            self._movie.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)

    def _on_sprite_frame(self, frame) -> None:
        self._sprite = frame
        self.update()

    def _on_tick(self, index: int) -> None:
        self._frame_index = index
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        if self._movie is not None and self._movie.state() == self._movie.MovieState.Running:
            pixmap = self._movie.currentPixmap().scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            target = QRectF(
                (self.width() - pixmap.width()) / 2.0,
                (self.height() - pixmap.height()) / 2.0,
                pixmap.width(),
                pixmap.height(),
            )
            painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
            painter.end()
            return
        if self._sprite is not None:
            source_width = self._sprite.width()
            source_height = self._sprite.height()
            scale = min(self.width() / source_width, self.height() / source_height)
            target_width = source_width * scale
            target_height = source_height * scale
            target = QRectF(
                (self.width() - target_width) / 2.0,
                (self.height() - target_height) / 2.0,
                target_width,
                target_height,
            )
            source = self._sprite
            painter.drawImage(target, source)
            painter.end()
            return

        painter.translate(self.width() / 2.0, self.height())
        scale = min(self.width(), self.height()) / 512.0
        painter.scale(scale, scale)
        painter.translate(0, -512)
        self._paint_fallback(painter)
        painter.end()

    def _paint_fallback(self, painter: QPainter) -> None:
        phase = self._frame_index
        animation = self._animation.current_animation
        breathing = math.sin(phase * 0.42)
        walking = math.sin(phase * math.pi / 2.0)
        bounce = 0.0
        head_tilt = 0.0
        eye_open = 1.0
        mouth = "smile"
        blush = 0.0
        left_arm = -8.0
        right_arm = 8.0
        left_leg = 0.0
        right_leg = 0.0

        if animation == "idle":
            bounce = breathing * 3.0
            eye_open = 0.12 if phase % 24 in (10, 11) else 1.0
        elif animation == "entry_walk":
            bounce = abs(walking) * 7.0
            left_leg = walking * 18.0
            right_leg = -walking * 18.0
            left_arm = -walking * 24.0
            right_arm = walking * 24.0
        elif animation == "exit_walk":
            bounce = abs(walking) * 7.0
            left_leg = walking * 18.0
            right_leg = -walking * 18.0
        elif animation == "asking":
            head_tilt = math.radians(-7.0)
            eye_open = 0.12 if phase % 20 in (8, 9) else 1.0
            mouth = "small"
        elif animation == "happy":
            bounce = abs(math.sin(phase * math.pi / 4.0)) * 18.0
            eye_open = 0.10
            mouth = "big"
            blush = 0.65
            left_arm = -145.0
            right_arm = 145.0
        elif animation == "concerned":
            head_tilt = math.radians(-5.0)
            bounce = -4.0
            mouth = "pout"
        elif animation == "ignored":
            head_tilt = math.radians(4.0)
            eye_open = 0.25
            bounce = breathing * 1.5
            mouth = "small"
        elif animation == "goodbye":
            right_arm = -125.0 - 25.0 * math.sin(phase * math.pi / 3.0)
            mouth = "smile"

        painter.save()
        painter.translate(0, -bounce)

        # Legs and small shoes.
        painter.setPen(QPen(QColor("#5E4B78"), 5))
        painter.setBrush(QBrush(QColor("#CDBAEB")))
        painter.drawRoundedRect(QRectF(-78 + left_leg, 355, 58, 112), 25, 25)
        painter.drawRoundedRect(QRectF(20 + right_leg, 355, 58, 112), 25, 25)
        painter.setBrush(QBrush(QColor("#6D5A84")))
        painter.drawRoundedRect(QRectF(-92 + left_leg, 432, 82, 55), 22, 22)
        painter.drawRoundedRect(QRectF(10 + right_leg, 432, 82, 55), 22, 22)

        # Oversized lavender hoodie.
        painter.setPen(QPen(QColor("#A78ACB"), 7))
        painter.setBrush(QBrush(QColor("#BDA3E3")))
        hoodie = QPainterPath()
        hoodie.moveTo(-145, 220)
        hoodie.cubicTo(-130, 155, -75, 135, 0, 135)
        hoodie.cubicTo(75, 135, 130, 155, 145, 220)
        hoodie.lineTo(120, 385)
        hoodie.cubicTo(55, 410, -55, 410, -120, 385)
        hoodie.closeSubpath()
        painter.drawPath(hoodie)

        # Hoodie pockets and collar.
        painter.setPen(QPen(QColor("#9678B7"), 4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(-58, 298, 116, 72), 180 * 16, 180 * 16)
        painter.setBrush(QBrush(QColor("#DDD0F2")))
        painter.drawRoundedRect(QRectF(-48, 210, 96, 56), 28, 28)

        # Arms behind hands.
        painter.save()
        painter.translate(-132, 235)
        painter.rotate(left_arm)
        painter.setBrush(QBrush(QColor("#BDA3E3")))
        painter.drawRoundedRect(QRectF(-38, -15, 76, 155), 38, 38)
        painter.setBrush(QBrush(QColor("#FFDCEB")))
        painter.drawEllipse(QRectF(-36, 115, 72, 72))
        painter.restore()

        painter.save()
        painter.translate(132, 235)
        painter.rotate(right_arm)
        painter.setBrush(QBrush(QColor("#BDA3E3")))
        painter.drawRoundedRect(QRectF(-38, -15, 76, 155), 38, 38)
        painter.setBrush(QBrush(QColor("#FFDCEB")))
        painter.drawEllipse(QRectF(-36, 115, 72, 72))
        painter.restore()

        # Back hair.
        painter.save()
        painter.translate(math.sin(phase * 0.25) * 3.0, 0)
        painter.setPen(QPen(QColor("#7E669B"), 5))
        painter.setBrush(QBrush(QColor("#BBA9D8")))
        back_hair = QPainterPath()
        back_hair.moveTo(-145, 70)
        back_hair.cubicTo(-170, 175, -150, 260, -108, 290)
        back_hair.cubicTo(-58, 250, 58, 250, 108, 290)
        back_hair.cubicTo(150, 260, 170, 175, 145, 70)
        back_hair.closeSubpath()
        painter.drawPath(back_hair)
        painter.restore()

        # Head and face.
        painter.save()
        painter.rotate(math.degrees(head_tilt))
        painter.setPen(QPen(QColor("#805F92"), 5))
        painter.setBrush(QBrush(QColor("#FFE7F1")))
        painter.drawEllipse(QRectF(-118, 58, 236, 190))

        # Blush.
        if blush > 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 150, 190, int(150 * blush))))
            painter.drawEllipse(QRectF(-94, 168, 55, 18))
            painter.drawEllipse(QRectF(39, 168, 55, 18))

        # Eyes.
        painter.setBrush(QBrush(QColor("#6D4B9B")))
        painter.setPen(Qt.PenStyle.NoPen)
        eye_height = 58 * max(0.08, eye_open)
        painter.drawEllipse(QRectF(-84, 112 + (58 - eye_height) / 2, 68, eye_height))
        painter.drawEllipse(QRectF(16, 112 + (58 - eye_height) / 2, 68, eye_height))
        if eye_open > 0.35:
            painter.setBrush(QBrush(QColor("#FFFFFF")))
            painter.drawEllipse(QRectF(-62, 123, 18, 18))
            painter.drawEllipse(QRectF(38, 123, 18, 18))

        # Eyebrows.
        painter.setPen(QPen(QColor("#7E669B"), 6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(-88, 98, 65, 24), 20 * 16, 140 * 16)
        painter.drawArc(QRectF(23, 98, 65, 24), 20 * 16, 140 * 16)

        # Mouth expressions.
        painter.setPen(QPen(QColor("#A85D78"), 7))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if mouth == "big":
            painter.setBrush(QBrush(QColor("#D86B89")))
            painter.drawEllipse(QRectF(-28, 192, 56, 34))
        elif mouth == "pout":
            painter.drawArc(QRectF(-22, 190, 44, 24), 20 * 16, 140 * 16)
        elif mouth == "small":
            painter.drawEllipse(QRectF(-10, 198, 20, 12))
        else:
            painter.drawArc(QRectF(-35, 178, 70, 42), 25 * 16, 130 * 16)
        painter.restore()

        # Front lavender hair, bangs and ribbon.
        painter.setPen(QPen(QColor("#7E669B"), 5))
        painter.setBrush(QBrush(QColor("#CBB8E6")))
        hair = QPainterPath()
        hair.moveTo(-145, 72)
        hair.cubicTo(-125, 10, -55, 20, -28, 48)
        hair.cubicTo(-5, 18, 48, 10, 78, 42)
        hair.cubicTo(120, 32, 150, 70, 145, 120)
        hair.cubicTo(92, 118, 72, 90, 64, 70)
        hair.cubicTo(48, 108, 15, 128, -10, 112)
        hair.cubicTo(-30, 136, -78, 122, -82, 78)
        hair.cubicTo(-110, 112, -136, 112, -145, 72)
        hair.closeSubpath()
        painter.drawPath(hair)

        # Small lavender bow.
        painter.setPen(QPen(QColor("#8F73B0"), 4))
        painter.setBrush(QBrush(QColor("#D9C7F0")))
        painter.drawEllipse(QRectF(-15, 25, 30, 30))
        painter.drawEllipse(QRectF(-58, 22, 48, 36))
        painter.drawEllipse(QRectF(10, 22, 48, 36))

        # Positive particles.
        if animation == "happy":
            painter.setPen(Qt.PenStyle.NoPen)
            for i in range(5):
                angle = i * math.tau / 5.0
                px = math.cos(angle) * (155 + 12 * math.sin(phase * 0.3))
                py = -65 + math.sin(angle) * 120 - (phase % 12) * 2
                painter.setBrush(QBrush(QColor(255, 225, 130, 220)))
                painter.drawEllipse(QRectF(px - 7, py - 7, 14, 14))
                painter.setBrush(QBrush(QColor(255, 175, 205, 190)))
                painter.drawEllipse(QRectF(-px - 7, py - 7, 14, 14))

        painter.restore()


# Backward-compatible public name used by Phase 1 callers.
CharacterWidget = AnimeCharacterWidget
