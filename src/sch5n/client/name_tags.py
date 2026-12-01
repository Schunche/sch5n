# Copyright (c) 2026 Schunche
"""Name tags over the other players of a game.

Tags are drawn on the screen, not in the world, so they keep one readable
size at every zoom. A tag fades with the distance, goes while solid blocks
stand between its player and the one looking, shows a small health bar
once its player is hurt, and says "typing" while the chat is open there.
A long name is cut short with an ellipsis, and tags of players standing
together are stacked instead of lying on each other.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.client.hud_layout import scaled
from sch5n.client.player_colors import player_color
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.game.sight import eye_of, rect_in_sight
from sch5n.game.vitals import MAX_HEALTH
from sch5n.i18n import tr

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from sch5n.client.camera import Camera
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.render.text import TextRenderer
    from sch5n.game.player import Player
    from sch5n.world.tilemap import TileMap

NEAR_TILES = 12.0
"""Players closer than this many tiles have a tag at full strength."""
FAR_TILES = 40.0
"""From this many tiles away a tag is as faint as it gets."""
FAINTEST = 0.3
"""Opacity of the tag of a far away player."""
FADE_STEP = 0.2
"""Share of the way a tag's opacity moves to its goal each frame, so tags
fade in and out when a block comes between."""
NAME_SIZE = 14
TYPING_SIZE = 12
"""Font sizes at the 100% GUI scale, like the rest of the interface."""
GAP = 5
"""Pixels between a head and the tag over it."""
NAME_MAX_WIDTH = 150
"""Widest a name is drawn at the 100% GUI scale; longer ones end in `...`."""
STACK_SPACING = 2
"""Pixels kept between two tags that were pushed apart."""
PAD_X = 5
PAD_Y = 2
BAR_HEIGHT = 5
BAR_MIN_WIDTH = 34
BAR_GAP = 2
STACK_GAP = 2
"""Pixels between the typing bubble and the name tag under it."""
INK = (40, 48, 70)
BUBBLE = (236, 240, 250)
BUBBLE_ALPHA = 0.88
WORD_GAP = 5
"""Pixels between the word "typing" and its dots."""
PANEL = (8, 10, 20)
PANEL_ALPHA = 0.55
TRACK = (0, 0, 0)
GOOD = (96, 214, 120)
WARN = (244, 204, 84)
BAD = (232, 84, 84)
GOOD_ABOVE = 0.6
WARN_ABOVE = 0.3
"""Health shares above which the bar is green, and yellow; red below."""
DOTS = 3
DOT_RADIUS = 2.0
DOT_GAP = 7.0
DOT_PERIOD = 10
"""Ticks each dot of the typing indicator stays lit."""
GONE = 0.01
"""A tag weaker than this is not drawn."""
CULL = 120
"""Pixels beyond the screen up to which tags are still drawn."""


def distance_alpha(tiles: float) -> float:
    """Tell how strong a tag is at a distance.

    Returns:
        float: 1 up to `NEAR_TILES`, falling in a line to `FAINTEST` at
        `FAR_TILES`.

    """
    if tiles <= NEAR_TILES:
        return 1.0
    reach = min(1.0, (tiles - NEAR_TILES) / (FAR_TILES - NEAR_TILES))
    return 1.0 - reach * (1.0 - FAINTEST)


def health_color(share: float) -> tuple[int, int, int]:
    """Pick the colour of a health bar.

    Returns:
        tuple[int, int, int]: Green when well, yellow when hurt, red when
        in danger.

    """
    if share > GOOD_ABOVE:
        return GOOD
    return WARN if share > WARN_ABOVE else BAD


@dataclass(frozen=True, slots=True)
class TagView:
    """What the tags are seen against."""

    camera: Camera
    screen: tuple[float, float]
    """Size of the screen in pixels."""
    tilemap: TileMap
    """The world, which hides tags behind blocks."""
    tile_size: int


@dataclass(frozen=True, slots=True)
class Tag:
    """One name tag to draw."""

    name: str
    color: tuple[int, int, int]
    alpha: float
    """How strong it shows, 0 to 1."""
    head: tuple[float, float]
    """Screen position of the middle of the top of the player's head."""
    health: float | None
    """Share of full health when below it, `None` for a player in full
    health."""
    typing: bool


class NameTags:
    """Works out which tags show and how strongly."""

    def __init__(self) -> None:
        """Start with nobody seen."""
        self._strength: dict[int, float] = {}
        """How strongly each player's tag showed last time."""

    def plan(
        self,
        players: Mapping[int, Player],
        local_id: int,
        view: TagView,
        shown: Callable[[str], str] = str,
    ) -> list[Tag]:
        """Decide the tags of a frame.

        Args:
            players: Everyone in the game, by id.
            local_id: The player looking; they get no tag.
            view: The camera, the screen and the world.
            shown: The name shown for a player's name (a nickname).

        Returns:
            list[Tag]: Tags that show, farthest first so near ones end up
            on top.

        """
        screen = view.screen
        local = players.get(local_id)
        left, top = view.camera.top_left(screen)
        zoom = view.camera.zoom
        tags: list[Tag] = []
        seen: dict[int, float] = {}
        for player_id, player in players.items():
            if player_id == local_id or not player.name:
                continue
            goal = 1.0
            if local is not None:
                goal = self._goal(local, player, view)
            strength = self._ease(player_id, goal)
            seen[player_id] = strength
            body = player.body
            head = ((body.center[0] - left) * zoom, (body.y - top) * zoom)
            if (
                strength <= GONE
                or not -CULL <= head[0] <= screen[0] + CULL
                or not -CULL <= head[1] <= screen[1] + CULL
            ):
                continue
            health = player.vitals.health
            tags.append(
                Tag(
                    shown(player.name),
                    player_color(player.name),
                    strength,
                    head,
                    None
                    if health >= MAX_HEALTH
                    else max(0, health) / MAX_HEALTH,
                    typing=player.typing,
                )
            )
        self._strength = seen
        return tags

    @staticmethod
    def _goal(local: Player, other: Player, view: TagView) -> float:
        """Find how strong a tag should be.

        It is faint when far and gone when the other player cannot be seen.

        Returns:
            float: 0 to 1.

        """
        tile_size = view.tile_size
        if not rect_in_sight(
            view.tilemap, eye_of(local.body), other.body.rect, tile_size
        ):
            return 0.0
        distance = math.dist(local.body.center, other.body.center) / tile_size
        return distance_alpha(distance)

    def _ease(self, player_id: int, goal: float) -> float:
        """Move a tag's strength a step towards its goal.

        Returns:
            float: The new strength. A player not seen before starts at
            the goal.

        """
        now = self._strength.get(player_id)
        if now is None:
            return goal
        return now + (goal - now) * FADE_STEP


@dataclass(frozen=True, slots=True)
class Look:
    """How tags are drawn: how big the interface is, and the tick."""

    unit: float
    """GUI scale (see `scaled`)."""
    ticks: int
    """Counts up, to animate the dots."""

    def px(self, size: float) -> int:
        """Scale a size meant for the 100% GUI scale.

        Returns:
            int: Pixels, at least 1.

        """
        return scaled(size, self.unit)


def _bar(
    batch: SpriteBatch,
    rect: tuple[float, float, float, float],
    share: float,
    alpha: float,
) -> None:
    """Queue a health bar."""
    x, y, w, h = rect
    batch.shape((x, y, w, h), rgba(TRACK, 0.5 * alpha), radius=h / 2, pixel=0)
    batch.shape(
        (x, y, max(h, w * share), h),
        rgba(health_color(share), alpha),
        radius=h / 2,
        pixel=0,
    )


def _dots(
    batch: SpriteBatch,
    left_middle: tuple[float, float],
    look: Look,
    alpha: float,
) -> None:
    """Queue the three dots of the typing bubble, one lit at a time."""
    radius = look.px(DOT_RADIUS)
    lit = (look.ticks // DOT_PERIOD) % DOTS
    for i in range(DOTS):
        rise = look.px(1) if i == lit else 0
        batch.shape(
            (
                left_middle[0] + i * look.px(DOT_GAP),
                left_middle[1] - radius - rise,
                2 * radius,
                2 * radius,
            ),
            rgba(INK, (1.0 if i == lit else 0.45) * alpha),
            radius=radius,
            pixel=0,
        )


def _typing_bubble(
    batch: SpriteBatch,
    text: TextRenderer,
    bottom: tuple[float, float],
    look: Look,
    alpha: float,
) -> None:
    """Queue the "typing" bubble, its bottom middle at `bottom`."""
    size = look.px(TYPING_SIZE)
    word_w = text.measure(tr("typing"), size)[0]
    pad = look.px(PAD_X)
    width, height = _bubble_size(text, look)
    left = bottom[0] - width / 2
    middle = bottom[1] - height / 2
    batch.shape(
        (left, bottom[1] - height, width, height),
        rgba(BUBBLE, BUBBLE_ALPHA * alpha),
        radius=height / 2,
    )
    style = TextStyle(
        size=size, color=rgba(INK, alpha), anchor=Anchor.MIDDLE_LEFT
    )
    text.draw(batch, tr("typing"), (left + pad, middle), style)
    _dots(
        batch,
        (left + pad + word_w + look.px(WORD_GAP), middle),
        look,
        alpha,
    )


@dataclass(frozen=True, slots=True)
class Layout:
    """Where one tag goes, before it is pushed out of the way of others."""

    name: str
    """The name as drawn, shortened to fit."""
    width: float
    height: float
    """Size of the name tag proper, bar included."""
    top: float
    """Top of the tag over the player's head."""
    reach_top: float
    """Top of the typing bubble over it, or `top` without one."""
    reach_width: float
    """Width of the widest of the tag and its bubble."""


def _bubble_size(text: TextRenderer, look: Look) -> tuple[float, float]:
    """Measure the typing bubble.

    Returns:
        tuple[float, float]: Its width and height in pixels.

    """
    word_w, word_h = text.measure(tr("typing"), look.px(TYPING_SIZE))
    dots_w = (DOTS - 1) * look.px(DOT_GAP) + 2 * look.px(DOT_RADIUS)
    width = word_w + look.px(WORD_GAP) + dots_w + 2 * look.px(PAD_X)
    return width, word_h + 2 * look.px(PAD_Y)


def layout_tag(text: TextRenderer, tag: Tag, look: Look) -> Layout:
    """Work out the size and place of a tag over its player's head.

    Returns:
        Layout: The shortened name and the boxes it takes.

    """
    name = text.fit(tag.name, look.px(NAME_SIZE), look.px(NAME_MAX_WIDTH))
    name_w, name_h = text.measure(name, look.px(NAME_SIZE))
    pad_x, pad_y = look.px(PAD_X), look.px(PAD_Y)
    hurt = tag.health is not None
    width = (max(name_w, look.px(BAR_MIN_WIDTH)) if hurt else name_w) + (
        2 * pad_x
    )
    height = name_h + 2 * pad_y
    if hurt:
        height += look.px(BAR_HEIGHT) + look.px(BAR_GAP)
    top = tag.head[1] - look.px(GAP) - height
    reach_top, reach_width = top, width
    if tag.typing:
        bubble_w, bubble_h = _bubble_size(text, look)
        reach_top = top - look.px(STACK_GAP) - bubble_h
        reach_width = max(width, bubble_w)
    return Layout(name, width, height, top, reach_top, reach_width)


def stack_lifts(
    boxes: Sequence[tuple[float, float, float, float]], gap: float
) -> list[float]:
    """Find how far to lift each box so none lies on another.

    The first boxes stay where they are; a later box that would overlap an
    earlier one is raised to just above it.

    Args:
        boxes: Left, top, width and height of each box, nearest first.
        gap: Pixels kept free between boxes pushed apart.

    Returns:
        list[float]: Pixels to lift each box up, 0 or more.

    """
    placed: list[tuple[float, float, float, float]] = []
    lifts: list[float] = []
    for left, top, width, height in boxes:
        lift = 0.0
        moved = True
        while moved:
            moved = False
            for other_left, other_top, other_w, other_h in placed:
                if (
                    left < other_left + other_w
                    and other_left < left + width
                    and top - lift < other_top + other_h
                    and other_top < top - lift + height
                ):
                    lift = top + height - other_top + gap
                    moved = True
        placed.append((left, top - lift, width, height))
        lifts.append(lift)
    return lifts


def draw_tags(
    batch: SpriteBatch,
    text: TextRenderer,
    tags: Sequence[Tag],
    look: Look,
) -> None:
    """Queue the tags of a frame.

    Nearer (stronger) tags keep their place and weaker ones are lifted over
    them where they would overlap; the weakest are drawn first so the
    strongest end up on top.

    Args:
        batch: To draw into, in screen space.
        text: The text renderer.
        tags: What to draw.
        look: The GUI scale and the tick.

    """
    ordered = sorted(tags, key=lambda t: -t.alpha)
    layouts = [layout_tag(text, tag, look) for tag in ordered]
    lifts = stack_lifts(
        [
            (
                tag.head[0] - lay.reach_width / 2,
                lay.reach_top,
                lay.reach_width,
                lay.top + lay.height - lay.reach_top,
            )
            for tag, lay in zip(ordered, layouts, strict=True)
        ],
        look.px(STACK_SPACING),
    )
    for tag, lay, lift in reversed(
        list(zip(ordered, layouts, lifts, strict=True))
    ):
        draw_tag(batch, text, tag, look, lay=lay, lift=lift)


def draw_tag(  # ruff: ignore[too-many-arguments]
    batch: SpriteBatch,
    text: TextRenderer,
    tag: Tag,
    look: Look,
    *,
    lay: Layout | None = None,
    lift: float = 0.0,
) -> None:
    """Queue one tag over its player's head.

    Args:
        batch: To draw into, in screen space.
        text: The text renderer.
        tag: What to draw.
        look: The GUI scale and the tick.
        lay: The tag's layout, if worked out already.
        lift: Pixels to draw the tag higher than over the head.

    """
    if lay is None:
        lay = layout_tag(text, tag, look)
    pad_x, pad_y = look.px(PAD_X), look.px(PAD_Y)
    width = lay.width
    x = tag.head[0]
    top = lay.top - lift
    bottom = top + lay.height
    batch.shape(
        (x - width / 2, top, width, lay.height),
        rgba(PANEL, PANEL_ALPHA * tag.alpha),
        radius=look.px(4),
    )
    text.draw_shadowed(
        batch,
        lay.name,
        (x, top + pad_y),
        TextStyle(
            size=look.px(NAME_SIZE),
            color=rgba(tag.color, tag.alpha),
            anchor=Anchor.TOP_CENTER,
        ),
    )
    if tag.health is not None:
        bar_h = look.px(BAR_HEIGHT)
        _bar(
            batch,
            (
                x - width / 2 + pad_x,
                bottom - pad_y - bar_h,
                width - 2 * pad_x,
                bar_h,
            ),
            tag.health,
            tag.alpha,
        )
    if tag.typing:
        _typing_bubble(
            batch,
            text,
            (x, top - look.px(STACK_GAP)),
            look,
            tag.alpha,
        )
