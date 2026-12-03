# Copyright (c) 2026 Schunche
"""Achievement toasts and icons: what the player sees when one unlocks."""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

from sch5n.client.render.batch import WHITE, rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.ui import PANEL_PAD
from sch5n.i18n import tr

if TYPE_CHECKING:
    from sch5n.client.assets import ClientAssets
    from sch5n.client.render.batch import RGBA, SpriteBatch
    from sch5n.client.render.text import TextRenderer
    from sch5n.client.style import Style
    from sch5n.game.achievements import AchievementDef
    from sch5n.game.content import ItemRegistry

TOAST_SECONDS = 5.0
"""How long a toast stays on screen."""
BACKLOG_SECONDS = 3.0
"""How long each toast stays while others wait behind it, so five at once
do not keep the corner busy for half a minute."""
FADE_SECONDS = 0.4
"""How long a toast takes to fade in, and again to fade out."""
TOAST_WIDTH = 320
TOAST_ICON = 48
"""Size in pixels of the icon in a toast and in the list."""
TOAST_HEADING_SIZE = 12
TOAST_TITLE_SIZE = 18
HIDDEN_TITLE = "???"
"""Stands for the title of a secret achievement that is still locked."""
HIDDEN_HINT = "Keep playing to find out"
"""Stands for the description of a secret achievement that is still locked."""
LOCKED_TINT: RGBA = (0.3, 0.3, 0.3, 1.0)
"""Multiplied into the icon of an achievement that is not unlocked yet."""


class ToastQueue:
    """Achievements waiting to be shown, one toast at a time."""

    def __init__(self, tick_rate: int) -> None:
        """Make an empty queue for a game running at `tick_rate`."""
        self._rate = tick_rate
        self._waiting: deque[str] = deque()
        self._age = 0
        """Ticks the toast on show has been there."""
        self._shortened: float | None = None
        """Seconds the toast on show stays, once others came to wait behind
        it after it had been up a while; `None` before that."""

    def push(self, achievement_id: str) -> bool:
        """Queue a toast for an achievement.

        One already waiting or on show is not queued again.

        Returns:
            bool: Whether it shows right away, rather than after others.

        """
        if achievement_id in self._waiting:
            return False
        alone = len(self._waiting) == 1
        self._waiting.append(achievement_id)
        if alone:
            # The one on show hurries, but fades out instead of vanishing
            # when it had been up for longer than the backlog's time.
            on_show = self._age / self._rate + FADE_SECONDS
            self._shortened = min(TOAST_SECONDS, max(BACKLOG_SECONDS, on_show))
        return len(self._waiting) == 1

    def tick(self) -> bool:
        """Let time pass; the next toast comes when the last one is done.

        Returns:
            bool: Whether a waiting toast comes on now.

        """
        if not self._waiting:
            return False
        self._age += 1
        if self._age >= self._seconds() * self._rate:
            self._waiting.popleft()
            self._age = 0
            self._shortened = None
            return bool(self._waiting)
        return False

    def _seconds(self) -> float:
        """Tell how long the toast on show stays: less with others waiting.

        Returns:
            float: Seconds.

        """
        if len(self._waiting) > 1:
            return self._shortened or BACKLOG_SECONDS
        return TOAST_SECONDS

    @property
    def current(self) -> tuple[str, float] | None:
        """The toast on show: the achievement and its opacity, 0 to 1."""
        if not self._waiting:
            return None
        seconds = self._age / self._rate
        opacity = min(
            1.0,
            seconds / FADE_SECONDS,
            (self._seconds() - seconds) / FADE_SECONDS,
        )
        return self._waiting[0], max(0.0, opacity)


def draw_icon(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    batch: SpriteBatch,
    assets: ClientAssets,
    items: ItemRegistry,
    achievement: AchievementDef,
    center: tuple[float, float],
    tint: RGBA = WHITE,
) -> None:
    """Draw the picture of an achievement, `TOAST_ICON` pixels big."""
    region = assets.slot_icon(items[achievement.icon], TOAST_ICON)
    w, h = region.width, region.height
    batch.sprite(
        assets.atlas,
        (round(center[0] - w / 2), round(center[1] - h / 2), w, h),
        region,
        tint,
    )


def toast_height() -> int:
    """Tell how tall a toast is.

    Returns:
        int: Pixels.

    """
    return TOAST_ICON + 2 * PANEL_PAD


def draw_toast(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    batch: SpriteBatch,
    text: TextRenderer,
    style: Style,
    assets: ClientAssets,
    items: ItemRegistry,
    achievement: AchievementDef,
    corner: tuple[float, float],
    opacity: float,
    width: float = TOAST_WIDTH,
) -> None:
    """Draw the toast with its top right at `corner`, `opacity` seen through.

    It is `width` wide, or narrower where the window is.
    """
    pad = style.outer_padding
    height = toast_height()
    left = max(float(pad), corner[0] - width)
    top = corner[1]
    box = (left, top, corner[0] - left, height)
    batch.shape(
        box,
        rgba(style.color("button_inner"), 0.9 * opacity),
        radius=style.button.border_radius,
    )
    batch.shape(
        box,
        rgba(style.color("accent"), opacity),
        radius=style.button.border_radius,
        border=style.button.border_width,
    )
    icon = (left + PANEL_PAD + TOAST_ICON / 2, top + height / 2)
    draw_icon(
        batch, assets, items, achievement, icon, (1.0, 1.0, 1.0, opacity)
    )
    text_x = left + 2 * PANEL_PAD + TOAST_ICON
    middle = top + height / 2
    room = corner[0] - PANEL_PAD - text_x
    heading = tr("Achievement unlocked")
    if text.measure(heading, TOAST_HEADING_SIZE)[0] > room:
        # A narrow window: the short form instead of a cut-off line.
        heading = text.fit(tr("Unlocked"), TOAST_HEADING_SIZE, room)
    text.draw(
        batch,
        heading,
        (text_x, middle - TOAST_HEADING_SIZE),
        TextStyle(
            TOAST_HEADING_SIZE,
            rgba(style.color("text_dim"), opacity),
            Anchor.MIDDLE_LEFT,
        ),
    )
    text.draw(
        batch,
        text.fit(
            tr(achievement.title),
            TOAST_TITLE_SIZE,
            corner[0] - PANEL_PAD - text_x,
        ),
        (text_x, middle + TOAST_HEADING_SIZE / 2),
        TextStyle(
            TOAST_TITLE_SIZE,
            rgba(style.color("accent"), opacity),
            Anchor.MIDDLE_LEFT,
        ),
    )
