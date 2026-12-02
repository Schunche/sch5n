# Copyright (c) 2026 Schunche
"""Things that die are shown going: a flash, a fall, and a puff.

All of it is for the eye. The game is done with a creature, or has sent a
player back to spawn, the tick it dies (see `game.death`); the client plays
a short animation where it was, in the pixels it was drawn in:

- creatures that walk flash, tip over backwards (or, when longer than
  tall, roll onto their backs) and puff into motes of their own colours as
  they hit the ground, then fade;
- slimes flash, squash flat and burst into drops of goo;
- flying creatures flash, tumble out of the air onto the ground and fade,
  losing a few feathers on the way;
- swimmers turn belly up and float off, fading;
- players flash red, fall over backwards and fade;
- bosses do the same, slower, with a longer flash and a bigger burst.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.batch import Transform
from sch5n.game.config import ShakeLevel
from sch5n.game.death import PLAYER
from sch5n.game.mobs import KINDS

if TYPE_CHECKING:
    from collections.abc import Collection, Iterator, Mapping

    import moderngl

    from sch5n.client.render.atlas import Region
    from sch5n.client.render.batch import RGBA, SpriteBatch
    from sch5n.game.death import Death
    from sch5n.math.rect import Rect
    from sch5n.world.tilemap import TileMap

type RGB = tuple[int, int, int]

PALETTE_SIZE = 4
"""Colours taken from a creature's picture for its motes."""
DARK = 40
"""Brightness (0 to 255) below which a colour is an outline, not a mote."""
SEEN = 128
"""Opacity (0 to 255) from which a pixel of a picture is seen."""
GREY: RGB = (200, 200, 200)
"""Colour of motes of a creature whose picture has none to give."""
DUST: RGB = (226, 222, 212)
"""Colour of the puff of dust a body raises."""
FLASH: RGBA = (3.0, 3.0, 3.0, 1.0)
"""Tint that washes a picture out to near white for a frame or two."""
RED: RGBA = (1.0, 0.4, 0.4, 1.0)
"""Tint of the other frames of the flash, as on a hit."""
SOFT_FLASH: RGBA = (1.8, 1.8, 1.8, 1.0)
"""Tint of the white frames when the player asked for gentler flashes."""
FLASH_STEP = 2
"""Ticks each colour of the flash lasts."""
FLASH_STEPS = {
    ShakeLevel.OFF: 0,
    ShakeLevel.LOW: FLASH_STEP * 2,
    ShakeLevel.NORMAL: FLASH_STEP,
    ShakeLevel.HIGH: FLASH_STEP,
}
"""Ticks each colour of the flash lasts at each level of the "Shake and
flashes" setting: 0 holds the red, so nothing flickers at all."""
BOSS_SLOWER = 4 / 3
"""How much longer the fall of a boss lasts."""
BOSS_MOTES = 3
"""How many times as many motes a boss bursts into."""
MOTE_SIZE = (2, 4)
"""Smallest and largest mote, world pixels."""
BOSS_MOTE_SIZE = (3, 6)
DUST_SIZE = (5, 8)
"""Smallest and largest puff of dust."""
MOTE_LIFE = (14, 24)
"""Fewest and most ticks a mote lasts."""
MOTE_GRAVITY = 0.16
"""Downward pull on a mote, pixels per tick squared."""
MOTE_SPREAD = 1.8
"""Fastest sideways speed of a mote."""
MOTE_LIFT = (1.0, 3.0)
"""Weakest and strongest upward toss of a mote."""
GOO_LIFT = (1.6, 3.8)
"""Slime bursts higher."""
DROP_GRAVITY = 0.3
"""Downward pull on a flying creature that died, pixels per tick squared."""
MAX_DROP = 6.0
"""Fastest it falls, pixels per tick."""
RISE = 0.4
"""Pixels per tick a dead swimmer floats up."""
SQUASH = (0.55, 0.65)
"""How much wider and how much lower a slime gets as it squashes."""
SPREAD = (0.25, 0.2)
"""How much wider and lower still it gets as it runs out."""
FLATTEST = 0.12
"""Least height of a squashed slime, as a share of its own."""
HOP = 0.4
"""Height of the hop of a creature rolling onto its back, as a share of its
own."""
CULL_MARGIN = 256
"""Pixels beyond the view at which a fall is let go."""


class Style(StrEnum):
    """How something dies."""

    TOPPLE = "topple"
    """Tip over backwards, puff on hitting the ground, fade."""
    SPLAT = "splat"
    """Squash flat and burst."""
    DROP = "drop"
    """Tumble out of the air onto the ground and fade."""
    FLOAT = "float"
    """Turn belly up and float off, fading."""


@dataclass(frozen=True, slots=True)
class Timing:
    """How long the parts of a death take, in ticks."""

    life: int
    """All of it."""
    flash: int
    """The flash at the start."""
    turn: int
    """Tipping over, squashing or turning belly up."""
    fade: int
    """Fading out, at the end."""
    motes: int
    """Motes it bursts into."""

    def bigger(self) -> Timing:
        """Make the same timing bigger for a boss.

        Slower, with a longer flash and more motes.

        Returns:
            Timing: The boss's timing.

        """
        return Timing(
            round(self.life * BOSS_SLOWER),
            self.flash * 2,
            round(self.turn * BOSS_SLOWER),
            round(self.fade * BOSS_SLOWER),
            self.motes * BOSS_MOTES,
        )


TIMINGS = {
    Style.TOPPLE: Timing(36, 6, 14, 14, 10),
    Style.SPLAT: Timing(30, 6, 8, 12, 12),
    Style.DROP: Timing(36, 6, 10, 14, 6),
    Style.FLOAT: Timing(36, 6, 10, 18, 5),
}
"""Timing of each style, at 60 ticks a second: 0.5 to 0.6 seconds."""
PLAYER_TIMING = Timing(42, 8, 16, 16, 12)
"""Timing of a player's death: 0.7 seconds."""


def style_of(kind: str) -> Style:
    """Choose how a kind of creature dies.

    Returns:
        Style: Slimes splat, fliers drop, swimmers float, the rest topple.

    """
    mob = KINDS.get(kind)
    if kind == PLAYER or mob is None:
        return Style.TOPPLE
    if "slime" in kind:
        return Style.SPLAT
    if mob.flying:
        return Style.DROP
    if mob.swims:
        return Style.FLOAT
    return Style.TOPPLE


def timing_of(kind: str) -> Timing:
    """Choose how long a death takes.

    Returns:
        Timing: Longer for a player, longer still for a boss.

    """
    if kind == PLAYER:
        return PLAYER_TIMING
    timing = TIMINGS[style_of(kind)]
    mob = KINDS.get(kind)
    return timing.bigger() if mob is not None and mob.boss else timing


def palettes(
    pixels: np.ndarray,
    sprites: Mapping[str, Region],
    player: Region | None = None,
) -> dict[str, tuple[RGB, ...]]:
    """Find the main colours of every creature, and of the player.

    Returns:
        dict[str, tuple[RGB, ...]]: Colours by kind, `PLAYER` for players.

    """
    found = {name: palette(pixels, region) for name, region in sprites.items()}
    if player is not None:
        found[PLAYER] = palette(pixels, player)
    return found


def palette(pixels: np.ndarray, region: Region) -> tuple[RGB, ...]:
    """Find the main colours of a picture in the atlas, for its motes.

    Outlines and other near black pixels are left out, unless there is
    nothing else.

    Returns:
        tuple[RGB, ...]: Up to `PALETTE_SIZE` colours, the most used first.

    """
    atlas_h, atlas_w = pixels.shape[:2]
    x0, y0 = round(region.u0 * atlas_w), round(region.v0 * atlas_h)
    patch = pixels[y0 : y0 + region.height, x0 : x0 + region.width]
    flat = patch.reshape(-1, 4)
    seen = flat[flat[:, 3] >= SEEN, :3].astype(np.int64)
    if len(seen) == 0:
        return (GREY,)
    bright = seen @ np.array([299, 587, 114]) // 1000
    if np.any(bright >= DARK):
        seen = seen[bright >= DARK]
    colors, counts = np.unique(seen, axis=0, return_counts=True)
    order = np.argsort(-counts, kind="stable")[:PALETTE_SIZE]
    return tuple(
        (int(colors[i][0]), int(colors[i][1]), int(colors[i][2]))
        for i in order
    )


@dataclass(slots=True)
class Mote:
    """A speck a dying body bursts into, or a puff of dust. World pixels."""

    x: float
    y: float
    vx: float
    vy: float
    size: int
    color: RGB
    life: int
    gravity: float = MOTE_GRAVITY
    age: int = 0

    @property
    def fade(self) -> float:
        """Opacity: full for half its life, then fading out."""
        return max(0.0, min(1.0, 2.0 * (1.0 - self.age / self.life)))

    def tick(self) -> bool:
        """Move one tick.

        Returns:
            bool: True while it lasts.

        """
        self.age += 1
        self.vy += self.gravity
        self.x += self.vx
        self.y += self.vy
        return self.age < self.life


@dataclass(frozen=True, slots=True)
class Pose:
    """Where and how the dying picture is drawn on one tick."""

    rect: tuple[float, float, float, float]
    tint: RGBA
    transform: Transform


def _ease_in(share: float) -> float:
    """Slow at first, like something starting to fall.

    Returns:
        float: 0 to 1.

    """
    return share * share


def _ease_out(share: float) -> float:
    """Fast at first, then settling.

    Returns:
        float: 0 to 1.

    """
    return 1 - (1 - share) * (1 - share)


def _share(part: float, whole: float) -> float:
    """`part / whole` kept between 0 and 1.

    Returns:
        float: The share.

    """
    return 1.0 if whole <= 0 else max(0.0, min(1.0, part / whole))


@dataclass(slots=True)
class Fall:
    """One death being shown."""

    death: Death
    region: Region | None
    """Picture of it as it died; `None` shows only the burst."""
    size: tuple[int, int]
    """Size it is drawn at, world pixels."""
    colors: tuple[RGB, ...] = (GREY,)
    """Colours of its motes."""
    style: Style = field(init=False)
    timing: Timing = field(init=False)
    age: int = 0
    shift: float = 0.0
    """Pixels it has dropped, or floated up when negative."""
    speed: float = 0.0
    """Pixels per tick it drops."""
    landed: bool = False
    """Whether a dropping creature reached the ground."""
    motes: list[Mote] = field(default_factory=list)
    rng: np.random.Generator = field(init=False)

    def __post_init__(self) -> None:
        """Pick the style, and seed the motes by where it died."""
        self.style = style_of(self.death.kind)
        self.timing = timing_of(self.death.kind)
        self.rng = np.random.default_rng(
            (round(self.death.x) * 7919 + round(self.death.y)) & 0xFFFFFFFF
        )
        if self.region is None:
            self._burst()

    @property
    def boss(self) -> bool:
        """Whether a boss died."""
        mob = KINDS.get(self.death.kind)
        return mob is not None and mob.boss

    @property
    def done(self) -> bool:
        """Whether nothing of it is left to draw."""
        return self.age >= self.timing.life and not self.motes

    @property
    def showing(self) -> bool:
        """Whether its picture is still drawn."""
        return self.region is not None and self.age < self.timing.life

    @property
    def burst_tick(self) -> int:
        """Tick it bursts into motes on.

        When it hits the ground or splats; right away for a creature that
        loses feathers or lets out bubbles.
        """
        match self.style:
            case Style.TOPPLE | Style.SPLAT:
                return self.timing.turn
            case Style.DROP | Style.FLOAT:
                return 1

    def tick(
        self, tilemap: TileMap | None = None, tile_size: int = 32
    ) -> None:
        """Move one tick on: turn, fall, burst and fade."""
        self.age += 1
        if self.style is Style.DROP and not self.landed:
            self._drop(tilemap, tile_size)
        elif self.style is Style.FLOAT:
            self.shift -= RISE
        if self.age == self.burst_tick and self.region is not None:
            self._burst()
        self.motes = [mote for mote in self.motes if mote.tick()]

    def _drop(self, tilemap: TileMap | None, tile_size: int) -> None:
        """Let a flier fall, until it lies on the ground."""
        self.speed = min(MAX_DROP, self.speed + DROP_GRAVITY)
        self.shift += self.speed
        if tilemap is None:
            return
        death = self.death
        bottom = death.y + death.h + self.shift
        row = math.floor(bottom / tile_size)
        columns = range(
            math.floor(death.x / tile_size),
            math.floor((death.x + death.w - 1) / tile_size) + 1,
        )
        if any(tilemap.is_solid(column, row) for column in columns):
            self.shift -= bottom - row * tile_size
            self.landed = True
            self._dust(row * tile_size)

    def _motes(
        self,
        count: int,
        area: tuple[float, float, float, float],
        lift: tuple[float, float] = MOTE_LIFT,
        gravity: float = MOTE_GRAVITY,
    ) -> None:
        """Let motes of its colours fly out of part of its body."""
        rng = self.rng
        low, high = BOSS_MOTE_SIZE if self.boss else MOTE_SIZE
        x, y, w, h = area
        for _ in range(count):
            self.motes.append(
                Mote(
                    x + w * float(rng.random()),
                    y + h * float(rng.random()),
                    float(rng.uniform(-MOTE_SPREAD, MOTE_SPREAD)),
                    -float(rng.uniform(*lift)),
                    int(rng.integers(low, high + 1)),
                    self.colors[int(rng.integers(len(self.colors)))],
                    int(rng.integers(MOTE_LIFE[0], MOTE_LIFE[1] + 1)),
                    gravity,
                )
            )

    def _dust(self, ground: float) -> None:
        """Raise a puff of dust where the body meets the ground."""
        rng = self.rng
        death = self.death
        count = 3 * (BOSS_MOTES if self.boss else 1)
        for _ in range(count):
            self.motes.append(
                Mote(
                    death.x + death.w * float(rng.random()),
                    ground - float(rng.uniform(1, 4)),
                    float(rng.uniform(-0.9, 0.9)),
                    -float(rng.uniform(0.15, 0.5)),
                    int(rng.integers(DUST_SIZE[0], DUST_SIZE[1] + 1)),
                    DUST,
                    int(rng.integers(MOTE_LIFE[0], MOTE_LIFE[1] + 1)),
                    0.0,
                )
            )

    def _burst(self) -> None:
        """Burst into motes the way its style does."""
        death = self.death
        count = self.timing.motes
        match self.style:
            case Style.TOPPLE:
                # It lies on its side or back now; a tall one a body's
                # height to the back.
                back = 1 if death.facing_left else -1
                width = max(death.w, death.h)
                left = (
                    death.x
                    if death.w >= death.h
                    else death.center[0] + (back - 1) * width / 2
                )
                low = min(death.w, death.h)
                bottom = death.y + death.h
                self._motes(count, (left, bottom - low, width, low))
                self._dust(bottom)
            case Style.SPLAT:
                self._motes(
                    count,
                    (death.x, death.y + death.h / 2, death.w, death.h / 2),
                    GOO_LIFT,
                )
            case Style.DROP:
                self._motes(
                    count,
                    (death.x, death.y + self.shift, death.w, death.h),
                    (0.2, 1.0),
                    0.05,
                )
            case Style.FLOAT:
                self._motes(
                    count,
                    (death.x, death.y, death.w, death.h / 2),
                    (0.4, 1.0),
                    -0.02,
                )

    def tint(self, level: ShakeLevel = ShakeLevel.NORMAL) -> RGBA:
        """Colour the picture is multiplied by: the flash, then fading.

        Args:
            level: The player's "Shake and flashes" setting: low turns the
                flash slower and less white, off holds one red instead of
                flickering.

        Returns:
            RGBA: The tint.

        """
        timing = self.timing
        alpha = _share(timing.life - self.age, timing.fade)
        if self.age < timing.flash:
            step = FLASH_STEPS[level]
            red = step == 0 or (self.age // step) % 2 == 1
            if self.death.kind == PLAYER and step:
                red = not red
            white = SOFT_FLASH if level is ShakeLevel.LOW else FLASH
            r, g, b, _ = RED if red else white
            return (r, g, b, alpha)
        return (1.0, 1.0, 1.0, alpha)

    def pose(self, level: ShakeLevel = ShakeLevel.NORMAL) -> Pose:
        """Work out where the picture is drawn now.

        Args:
            level: The "Shake and flashes" setting, for the flash.

        Returns:
            Pose: Its rectangle, tint and turn.

        """
        death = self.death
        w, h = self.size
        x = death.x + (death.w - w) / 2
        y = death.y + death.h - h
        turned = _share(self.age, self.timing.turn)
        match self.style:
            case Style.TOPPLE if w > h:
                # Wide on its legs: it rolls over backwards onto its back,
                # with a little hop.
                back = 1 if death.facing_left else -1
                hop = math.sin(math.pi * turned) * h * HOP
                transform = Transform(
                    flip_x=death.facing_left,
                    rotation=back * math.pi * _ease_out(turned),
                )
                return Pose((x, y - hop, w, h), self.tint(level), transform)
            case Style.TOPPLE:
                # Tall: it tips over backwards, away from where it looked.
                back = 1 if death.facing_left else -1
                transform = Transform(
                    flip_x=death.facing_left,
                    rotation=back * math.pi / 2 * _ease_in(turned),
                    pivot=(1.0, 1.0) if back > 0 else (0.0, 1.0),
                )
                return Pose((x, y, w, h), self.tint(level), transform)
            case Style.SPLAT:
                return Pose(
                    self._squashed((x, y, w, h), _ease_out(turned)),
                    self.tint(level),
                    Transform(flip_x=death.facing_left),
                )
            case Style.DROP | Style.FLOAT:
                transform = Transform(
                    flip_x=death.facing_left,
                    rotation=math.pi * _ease_out(turned),
                )
                return Pose(
                    (x, y + self.shift, w, h), self.tint(level), transform
                )

    def _squashed(
        self, rect: tuple[float, float, float, float], squash: float
    ) -> tuple[float, float, float, float]:
        """Squash a slime's picture flat, on the ground.

        Returns:
            tuple[float, float, float, float]: Wider and lower, the same
            middle and bottom.

        """
        timing = self.timing
        spread = _share(self.age - timing.turn, timing.life - timing.turn)
        x, y, w, h = rect
        wide = 1 + SQUASH[0] * squash + SPREAD[0] * spread
        high = max(FLATTEST, 1 - SQUASH[1] * squash - SPREAD[1] * spread)
        sw, sh = round(w * wide), max(1, round(h * high))
        return (x + (w - sw) / 2, y + h - sh, sw, sh)


class Deaths:
    """The deaths being shown in a world. Call `tick` once per game tick."""

    def __init__(self) -> None:
        """Start with none."""
        self.falls: list[Fall] = []

    def __iter__(self) -> Iterator[Fall]:
        """Go through the deaths being shown.

        Returns:
            Iterator[Fall]: Oldest first.

        """
        return iter(self.falls)

    def __len__(self) -> int:
        """Count the deaths being shown.

        Returns:
            int: How many.

        """
        return len(self.falls)

    def start(self, fall: Fall) -> None:
        """Show a death."""
        self.falls.append(fall)

    def clear(self) -> None:
        """Stop showing every death, as on leaving the world."""
        self.falls.clear()

    def tick(
        self,
        tilemap: TileMap | None = None,
        tile_size: int = 32,
        *,
        view: Rect | None = None,
        players: Collection[int] | None = None,
    ) -> None:
        """Move every death on, and let go of those that are over.

        Also let go of those far outside `view`, and of players who are
        no longer in `players`, so no ghost is left behind.
        """
        kept = []
        for fall in self.falls:
            fall.tick(tilemap, tile_size)
            if fall.done:
                continue
            death = fall.death
            if (
                players is not None
                and death.player is not None
                and death.player not in players
            ):
                continue
            if view is not None and not view.inflated(
                CULL_MARGIN
            ).contains_point(*death.center):
                continue
            kept.append(fall)
        self.falls = kept

    def held(self, player_id: int | None) -> tuple[float, float] | None:
        """Where a player died, while its body is still shown falling.

        The camera may stay there a moment before it goes after the player
        at spawn.

        Returns:
            tuple[float, float] | None: The middle of its body, if shown.

        """
        if player_id is None:
            return None
        for fall in self.falls:
            if fall.death.player == player_id and fall.showing:
                return fall.death.center
        return None

    def draw(
        self,
        batch: SpriteBatch,
        atlas: moderngl.Texture,
        *,
        players: bool = True,
        level: ShakeLevel = ShakeLevel.NORMAL,
    ) -> None:
        """Queue every death being shown: pictures, then motes.

        `level` is the "Shake and flashes" setting, for the flash.
        """
        for fall in self.falls:
            if not players and fall.death.kind == PLAYER:
                continue
            if fall.showing and fall.region is not None:
                pose = fall.pose(level)
                x, y, w, h = pose.rect
                batch.sprite(
                    atlas,
                    (round(x), round(y), w, h),
                    fall.region,
                    pose.tint,
                    pose.transform,
                )
        for fall in self.falls:
            if not players and fall.death.kind == PLAYER:
                continue
            for mote in fall.motes:
                r, g, b = mote.color
                batch.shape(
                    (round(mote.x), round(mote.y), mote.size, mote.size),
                    (r / 255, g / 255, b / 255, mote.fade),
                    pixel=0,
                )
