# Copyright (c) 2026 Schunche
"""Purely cosmetic simulation: wind, clouds, wind streaks and particles."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import AIR

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sch5n.game.config import (
        CloudConfig,
        GameConfig,
        ParticleConfig,
        WindConfig,
        WindStreakConfig,
    )
    from sch5n.math.rect import Rect
    from sch5n.world.tilemap import TileMap

REFERENCE_VIEW_WIDTH = 1280
"""View width the streak rate is given for."""
WIND_STEER = 0.02
"""How quickly wind blown particles adapt to the current wind, per tick."""
SIZE_JITTER = 0.3
"""Randomness of cloud size around what their depth suggests."""
COVER_REACH = 48
"""Tiles above a point that are searched for a roof."""
SHELTER_STEP = 0.1
"""How much of a streak's opacity a tick of shelter takes away."""


@dataclass(slots=True)
class Particle:
    """A short lived decoration. `x`, `y` is its center."""

    kind: str
    x: float
    y: float
    vx: float
    vy: float
    age: int = 0


CHIP_GRAVITY = 0.28
"""Downward pull on a chip, pixels per tick squared."""
CHIP_LIFE = (22, 34)
"""Fewest and most ticks a chip knocked off by a blow lasts."""
CHIP_SPEED = (0.8, 2.2)
"""Slowest and fastest speed of a chip knocked towards the player."""
CHIP_LIFT = (1.0, 2.6)
"""Weakest and strongest upward toss of a chip."""
DEBRIS_LIFE = (50, 80)
"""Fewest and most ticks a piece of a broken block lasts."""
DEBRIS_SPREAD = 2.6
"""Sideways speed of debris from the edge of a broken block; less from
nearer the middle."""
DEBRIS_LIFT = (1.4, 3.6)
"""Weakest and strongest upward toss of debris."""
SMALL_CHIPS = 0.5
"""Share of the chips that are half as big."""
BOUNCE = 0.35
"""Share of its fall speed a chip keeps when it bounces off the ground."""
REST = 1.0
"""Fall speed below which a chip landing on the ground stays there."""
GROUND_FRICTION = 0.7
"""Share of its sideways speed a chip keeps each tick on the ground."""
WALL_BOUNCE = 0.4
"""Share of its sideways speed a chip keeps when it hits a wall."""
FADE_SHARE = 0.35
"""Last share of its life over which a chip fades out."""
NUMBER_LIFE = 38
"""Ticks a damage number floats up before it is gone."""
NUMBER_RISE = 0.7
"""Pixels per tick a damage number rises."""
MAX_CHIPS = 400
MAX_NUMBERS = 60
MAX_BURST_PARTICLES = 500
"""Most particles of bursts (splashes, dust, bubbles) alive at once."""
HELD_RATE = 4.0
"""How many times as often a flame in a hand gives off sparks and smoke as one
on a tile: it is only in view for as long as a swing lasts."""
HELD_JITTER = 2.0
"""Pixels around the tip of a carried flame that a particle appears in."""
MAX_NATURAL_PARTICLES = 400
"""Particles alive above which blocks stop shedding leaves and sparks. Lower
than `MAX_BURST_PARTICLES`, so a forest in view, or a screen zoomed far out,
never leaves a splash or a puff of dust without room."""


@dataclass(slots=True)
class Chip:
    """A crumb of a hit or broken block, tossed out and falling."""

    block: int
    variant: int
    x: float
    y: float
    vx: float
    vy: float
    life: int
    u: float
    """Where in the block's picture the crumb comes from, 0 to 1 across."""
    v: float
    age: int = 0
    size: float = 4.0
    """Width and height in world pixels."""
    wall: bool = False
    """Whether `block` is a background wall rather than a block."""
    host: int = 0
    """For a crumb of an ore, the rock it sat in; 0 for any other."""

    @property
    def fade(self) -> float:
        """Opacity: full for most of its life, then fading out."""
        left = (self.life - self.age) / (FADE_SHARE * self.life)
        return min(1.0, max(left, 0.0))


def nearest(
    points: Iterable[tuple[float, float]], target: tuple[float, float]
) -> tuple[float, float] | None:
    """Find the point closest to `target`.

    Returns:
        tuple[float, float] | None: `None` when there are no points.

    """
    return min(points, key=lambda p: math.dist(p, target), default=None)


@dataclass(slots=True)
class Number:
    """A figure that floats up from where something was hurt."""

    text: str
    x: float
    y: float
    age: int = 0
    of_player: bool = False
    """Whether a player took it (shown red), not a creature."""

    @property
    def fade(self) -> float:
        """Opacity: full at first, then fading out."""
        return min(1.0, 2.0 * (1.0 - self.age / NUMBER_LIFE))


@dataclass(slots=True)
class Cloud:
    """A background cloud.

    `x` is in its parallax layer and wraps around the screen. `altitude` is
    the height above the horizon of the nearest layer; renderers lower it
    for distant clouds.
    """

    x: float
    altitude: float
    depth: float
    """Distance in (0, 1): smaller is further away."""
    parallax: float
    """How much the cloud moves with the camera, in (0, 1)."""
    speed: float
    """Pixels per tick at wind strength 1."""
    size: float
    """Which cloud image to use, 0 the smallest and 1 the largest."""


STORM_GUSTS = 1.0
"""How much wider gusts swing in a full storm (1 doubles them)."""
STORM_LEAN = 0.6
"""How much a full storm adds to the prevailing wind."""


@dataclass(slots=True)
class WindStreak:
    """A faint line in the air, blown along by the wind. World pixels."""

    x: float
    y: float
    vx: float
    length: float
    lifetime: int
    phase: float
    """Offset of its up and down wobble."""
    strength: float = 1.0
    """How plainly it shows, from how hard the wind blew and how deep below
    the surface it appeared. In (0, 1]."""
    shelter: float = 1.0
    """1 in open air under the sky; falls to 0 once it is blown under a roof,
    into a cave, a room or the water."""
    tile: tuple[int, int] | None = None
    """The tile it was last checked in."""
    covered: bool = False
    """Whether that tile is under a roof or in a cave."""
    age: int = 0

    @property
    def opacity(self) -> float:
        """Fades in, then out, over its life. In [0, 1]."""
        return math.sin(math.pi * min(self.age / self.lifetime, 1.0))

    @property
    def alpha(self) -> float:
        """What to draw it with: its life, strength and shelter. In [0, 1]."""
        return self.opacity * self.strength * self.shelter


class Wind:
    """Wind strength (negative blows left) that changes in gusts.

    Every session has a prevailing wind; gusts pull the wind towards a
    nearby strength for a while, then pick another.
    """

    def __init__(self, config: WindConfig, rng: np.random.Generator) -> None:
        """Roll the prevailing wind."""
        self.config = config
        self.rng = rng
        self.prevailing = float(rng.uniform(-1, 1))
        self.strength = self.prevailing
        self.target = self.prevailing
        self._next_gust = 0
        self.storminess = 0.0
        """0 in calm weather up to 1 in a storm: gusts grow stronger."""

    def _roll_gust(self) -> None:
        config = self.config
        gale = 1.0 + STORM_GUSTS * self.storminess
        lean = math.copysign(1.0, self.prevailing) * self.storminess
        self.target = float(
            np.clip(
                self.prevailing
                + lean * STORM_LEAN
                + self.rng.uniform(
                    -config.gust_strength * gale, config.gust_strength * gale
                ),
                -config.max * gale,
                config.max * gale,
            )
        )
        low, high = config.gust_interval
        self._next_gust = int(self.rng.integers(low, high + 1))

    def tick(self) -> None:
        """Turn towards the current gust; start a new gust when due."""
        if self._next_gust <= 0:
            self._roll_gust()
        self._next_gust -= 1
        step = self.config.change_rate
        delta = self.target - self.strength
        self.strength += max(-step, min(step, delta))


def _move_chip(chip: Chip, tilemap: TileMap, tile_size: int) -> None:
    """Move a chip by its speed, bouncing off the blocks it runs into.

    A chip inside a block, like one just knocked off it, flies freely until
    it is out.
    """
    half = chip.size / 2
    column = math.floor(chip.x / tile_size)
    if tilemap.is_solid(column, math.floor(chip.y / tile_size)):
        chip.x += chip.vx
        chip.y += chip.vy
        return
    x = chip.x + chip.vx
    side = math.floor((x + math.copysign(half, chip.vx)) / tile_size)
    if side != column and tilemap.is_solid(
        side, math.floor(chip.y / tile_size)
    ):
        chip.vx *= -WALL_BOUNCE
    else:
        chip.x = x
    column = math.floor(chip.x / tile_size)
    y = chip.y + chip.vy
    if chip.vy > 0:
        below = math.floor((y + half) / tile_size)
        if tilemap.is_solid(column, below):
            chip.y = below * tile_size - half
            chip.vy = 0.0 if chip.vy < REST else -chip.vy * BOUNCE
            chip.vx *= GROUND_FRICTION
            return
    elif chip.vy < 0:
        above = math.floor((y - half) / tile_size)
        if tilemap.is_solid(column, above):
            chip.vy = 0.0
            return
    chip.y = y


class Ambience:
    """Wind, clouds, wind streaks and particles emitted by blocks."""

    def __init__(self, config: GameConfig, rng: np.random.Generator) -> None:
        """Roll the wind and scatter clouds."""
        self.particle_config: dict[str, ParticleConfig] = config.particles
        self.streak_config: WindStreakConfig = config.wind_streaks
        self.rng = rng
        self.wind = Wind(config.wind, rng)
        self.particles: list[Particle] = []
        self.streaks: list[WindStreak] = []
        self.chips: list[Chip] = []
        """Crumbs of blocks being hit and broken."""
        self.numbers: list[Number] = []
        """Damage figures floating up."""
        self.clouds = self._scatter_clouds(config.clouds)

    def crumble(  # ruff: ignore[too-many-arguments]
        self,
        tile: tuple[int, int],
        block: int,
        variant: int,
        tile_size: int,
        count: int,
        *,
        hitter: tuple[float, float] | None = None,
        wall: bool = False,
        host: int = 0,
    ) -> None:
        """Toss `count` pieces out of a tile that was hit or broken.

        With `wall`, `block` is the id of a background wall that came down.
        An ore's pieces show the `host` rock with its vein over it.

        With a `hitter`, the tile took a blow from there: chips fly off the
        side facing it. Without one it broke, and bursts apart. A piece
        shows the part of the block's picture it came from. The oldest
        chips make way when there are too many.
        """
        count = min(count, MAX_CHIPS)
        del self.chips[: max(0, len(self.chips) + count - MAX_CHIPS)]
        face = None
        if hitter is not None:
            dx = hitter[0] - (tile[0] + 0.5) * tile_size
            dy = hitter[1] - (tile[1] + 0.5) * tile_size
            length = math.hypot(dx, dy) or 1.0
            face = (dx / length, dy / length)
        for _ in range(count):
            chip = self._piece(tile_size, face)
            chip.block, chip.variant, chip.wall = block, variant, wall
            chip.host = host
            chip.x += tile[0] * tile_size
            chip.y += tile[1] * tile_size
            self.chips.append(chip)

    def _piece(self, tile_size: int, face: tuple[float, float] | None) -> Chip:
        """Cut a piece out of a tile at the origin, and toss it.

        It flies off the side facing `face`, or out from the middle when
        there is none.

        Returns:
            Chip: Of block 0, still to be given its block and place.

        """
        rng = self.rng
        size = tile_size / 16 * (1 if rng.random() < SMALL_CHIPS else 2)
        share = size / tile_size
        u = float(rng.random()) * (1 - share)
        v = float(rng.random()) * (1 - share)
        if face is None:
            across, down = u + share / 2 - 0.5, v + share / 2 - 0.5
            spread = DEBRIS_SPREAD * float(rng.uniform(0.6, 1.4))
            vx = across * 2 * spread + float(rng.uniform(-0.3, 0.3))
            vy = down - float(rng.uniform(*DEBRIS_LIFT))
            life = int(rng.integers(DEBRIS_LIFE[0], DEBRIS_LIFE[1] + 1))
        else:
            # Off the side facing the hitter, spread along it.
            edge = 0.5 - share / 2
            if abs(face[0]) >= abs(face[1]):
                u = edge + math.copysign(edge, face[0])
            else:
                v = edge + math.copysign(edge, face[1])
            speed = float(rng.uniform(*CHIP_SPEED))
            vx = face[0] * speed + float(rng.uniform(-0.6, 0.6))
            vy = face[1] * speed - float(rng.uniform(*CHIP_LIFT))
            life = int(rng.integers(CHIP_LIFE[0], CHIP_LIFE[1] + 1))
        return Chip(
            block=0,
            variant=0,
            x=(u + share / 2) * tile_size,
            y=(v + share / 2) * tile_size,
            vx=vx,
            vy=vy,
            life=life,
            u=u,
            v=v,
            size=size,
        )

    def emit(
        self,
        kind: str,
        pos: tuple[float, float],
        velocity: tuple[float, float] = (0.0, 0.0),
    ) -> None:
        """Let one particle of `kind` appear at a world position.

        Used for bursts: splashes, dust, bubbles. Nothing happens for a kind
        without a configuration, or when too many particles are alive.
        """
        if kind in self.particle_config and (
            len(self.particles) < MAX_BURST_PARTICLES
        ):
            self.particles.append(
                Particle(kind, pos[0], pos[1], velocity[0], velocity[1])
            )

    def burst(
        self,
        kind: str,
        pos: tuple[float, float],
        count: int,
        *,
        spread: float,
        lift: tuple[float, float] = (0.0, 0.0),
    ) -> None:
        """Let `count` particles fly out of a world position.

        Each gets a sideways speed in `[-spread, spread]` and an upward
        speed within `lift` (pixels per tick).
        """
        rng = self.rng
        for _ in range(count):
            self.emit(
                kind,
                (pos[0] + float(rng.uniform(-3, 3)), pos[1]),
                (
                    float(rng.uniform(-spread, spread)),
                    -float(rng.uniform(*lift)),
                ),
            )

    def float_number(
        self, text: str, pos: tuple[float, float], *, of_player: bool = False
    ) -> None:
        """Let a figure rise from a world position."""
        if len(self.numbers) < MAX_NUMBERS:
            self.numbers.append(
                Number(text, pos[0], pos[1], of_player=of_player)
            )

    def _tick_chips(self, tilemap: TileMap, tile_size: int) -> None:
        alive: list[Chip] = []
        for chip in self.chips:
            chip.age += 1
            if chip.age >= chip.life:
                continue
            chip.vy += CHIP_GRAVITY
            _move_chip(chip, tilemap, tile_size)
            alive.append(chip)
        self.chips = alive
        numbers: list[Number] = []
        for number in self.numbers:
            number.age += 1
            if number.age >= NUMBER_LIFE:
                continue
            number.y -= NUMBER_RISE
            numbers.append(number)
        self.numbers = numbers

    def _scatter_clouds(self, config: CloudConfig) -> list[Cloud]:
        rng = self.rng
        low, high = config.altitude
        clouds = []
        for _ in range(config.count):
            depth = float(rng.uniform(0.2, 0.9))
            nearness = (depth - 0.2) / 0.7
            drift = depth**config.parallax
            far, near = config.follow
            parallax = far + (near - far) * nearness
            clouds.append(
                Cloud(
                    x=float(rng.random() * 99999),
                    altitude=float(rng.uniform(low, high)),
                    depth=depth,
                    parallax=parallax,
                    speed=config.speed * drift * float(rng.uniform(0.7, 1.3)),
                    size=float(
                        np.clip(
                            nearness + rng.uniform(-SIZE_JITTER, SIZE_JITTER),
                            0,
                            1,
                        )
                    ),
                )
            )
        # Far clouds first, so near ones are drawn over them.
        return sorted(clouds, key=lambda c: c.depth)

    def _spawn_particles(
        self, tilemap: TileMap, view: Rect, tile_size: int
    ) -> None:
        x0 = math.floor(view.left / tile_size)
        y0 = math.floor(view.top / tile_size)
        x1 = math.ceil(view.right / tile_size)
        y1 = math.ceil(view.bottom / tile_size)
        region = tilemap.region(x0, y0, x1, y1 + 1)
        ys, xs = np.nonzero(tilemap.blocks.particle[region[:-1]])
        if xs.size == 0:
            return
        free_below = region[1:][ys, xs] == AIR

        for block_id in np.unique(region[ys, xs]).tolist():
            block = tilemap.blocks.get(block_id)
            if block is None:
                continue
            mask = region[ys, xs] == block_id
            for kind in (block.spec.particle, block.spec.smoke):
                config = (
                    None if kind is None else self.particle_config.get(kind)
                )
                if kind is None or config is None:
                    continue
                chosen = mask & free_below if config.sheds else mask
                rolls = (
                    self.rng.random(int(chosen.sum())) < config.spawn_chance
                )
                for tx, ty in zip(
                    xs[chosen][rolls].tolist(),
                    ys[chosen][rolls].tolist(),
                    strict=True,
                ):
                    self._grow(kind, config, (x0 + tx, y0 + ty), tile_size)

    def _grow(
        self,
        kind: str,
        config: ParticleConfig,
        tile: tuple[int, int],
        tile_size: int,
    ) -> None:
        """Let a particle of `kind` appear in a tile, where it is emitted."""
        if len(self.particles) >= MAX_NATURAL_PARTICLES:
            return
        left, top, width, height = config.origin
        self._launch(
            kind,
            config,
            (
                (tile[0] + left + self.rng.random() * width) * tile_size,
                (tile[1] + top + self.rng.random() * height) * tile_size,
            ),
        )

    def _launch(
        self, kind: str, config: ParticleConfig, pos: tuple[float, float]
    ) -> None:
        """Add a particle of `kind` at a world position."""
        drift_x, drift_y = config.drift
        push = self.wind.strength if config.follows_wind else self.rng.random()
        self.particles.append(
            Particle(
                kind=kind,
                x=float(pos[0]),
                y=float(pos[1]),
                vx=push * drift_x,
                vy=float(self.rng.random()) * drift_y,
            )
        )

    def flame(self, kinds: Iterable[str], pos: tuple[float, float]) -> None:
        """Let a flame carried in a hand give off its sparks and smoke.

        Each of `kinds` is rolled at `HELD_RATE` times the rate of a placed
        flame, and appears within `HELD_JITTER` pixels of `pos`. Like the
        natural particles it stops at `MAX_NATURAL_PARTICLES`.
        """
        if len(self.particles) >= MAX_NATURAL_PARTICLES:
            return
        for kind in kinds:
            config = self.particle_config.get(kind)
            if config is None or (
                self.rng.random() >= config.spawn_chance * HELD_RATE
            ):
                continue
            jitter = self.rng.uniform(-HELD_JITTER, HELD_JITTER, 2)
            self._launch(
                kind,
                config,
                (pos[0] + float(jitter[0]), pos[1] + float(jitter[1])),
            )

    def windiness(self) -> float:
        """How much the wind shows: 0 up to `min_wind`, 1 at `full_wind`.

        Returns:
            float: In [0, 1].

        """
        config = self.streak_config
        span = max(config.full_wind - config.min_wind, 1e-6)
        return float(
            np.clip((abs(self.wind.strength) - config.min_wind) / span, 0, 1)
        )

    @staticmethod
    def sheltered(tilemap: TileMap, tx: int, ty: int) -> bool:
        """Whether the sky does not reach a tile as open air.

        A tile is sheltered when it is solid, liquid or has a background
        wall, or when anything solid, liquid or walled lies above it: caves,
        rooms with a roof and the water.

        Returns:
            bool: True where wind streaks do not show.

        """
        blocks = tilemap.blocks
        here = tilemap.get(tx, ty)
        if blocks.solid[here] or blocks.liquid[here]:
            return True
        if tilemap.get_wall(tx, ty):
            return True
        above = tilemap.region(tx, ty - COVER_REACH, tx + 1, ty)
        if blocks.solid[above].any() or blocks.liquid[above].any():
            return True
        walls = tilemap.wall_region(tx, ty - COVER_REACH, tx + 1, ty)
        return bool(walls.any())

    def _depth_strength(
        self, y: float, surface: float, tile_size: int
    ) -> float:
        """Tell how plain a streak at world `y` still shows.

        Returns:
            float: 1 above the surface line, 0 `fade_depth` tiles below it.

        """
        depth = (y - surface) / tile_size
        return float(
            np.clip(1.0 - depth / self.streak_config.fade_depth, 0, 1)
        )

    def _spawn_streaks(
        self, tilemap: TileMap, view: Rect, tile_size: int, surface: float
    ) -> None:
        config = self.streak_config
        wind = self.wind.strength
        windiness = self.windiness()
        if windiness <= 0:
            return
        expected = config.rate * windiness * view.w / REFERENCE_VIEW_WIDTH
        count = int(self.rng.poisson(expected))
        for _ in range(count):
            x = view.x + float(self.rng.random()) * view.w
            y = view.y + float(self.rng.random()) * view.h
            tile = (math.floor(x / tile_size), math.floor(y / tile_size))
            depth = self._depth_strength(y, surface, tile_size)
            if depth <= 0 or self.sheltered(tilemap, *tile):
                continue
            self.streaks.append(
                WindStreak(
                    x=x,
                    y=y,
                    vx=wind * config.speed * float(self.rng.uniform(0.8, 1.2)),
                    length=float(self.rng.uniform(*config.length)),
                    lifetime=config.lifetime,
                    phase=float(self.rng.uniform(0, math.tau)),
                    strength=depth * (0.4 + 0.6 * windiness),
                    tile=tile,
                )
            )

    def _tick_particles(self, tilemap: TileMap, tile_size: int) -> None:
        alive: list[Particle] = []
        for particle in self.particles:
            config = self.particle_config.get(particle.kind)
            if config is None or particle.age >= config.lifetime:
                continue
            if config.follows_wind:
                target = self.wind.strength * config.drift[0]
                particle.vx += (target - particle.vx) * WIND_STEER
            particle.age += 1
            particle.vy += config.gravity
            particle.x += particle.vx + config.sway_amplitude * math.sin(
                particle.age * config.sway_frequency
            )
            particle.y += particle.vy
            if (
                config.liquid_only
                and not tilemap.blocks.liquid[
                    tilemap.get(
                        math.floor(particle.x / tile_size),
                        math.floor(particle.y / tile_size),
                    )
                ]
            ):
                continue
            if config.sheds and tilemap.is_solid(
                math.floor(particle.x / tile_size),
                math.floor(particle.y / tile_size),
            ):
                continue
            alive.append(particle)
        self.particles = alive

    def _tick_streaks(self, tilemap: TileMap, tile_size: int) -> None:
        alive: list[WindStreak] = []
        for streak in self.streaks:
            streak.age += 1
            if streak.age >= streak.lifetime:
                continue
            streak.x += streak.vx
            tile = (
                math.floor(streak.x / tile_size),
                math.floor(streak.y / tile_size),
            )
            if tile != streak.tile:
                streak.tile = tile
                streak.covered = self.sheltered(tilemap, *tile)
            if streak.covered:
                streak.shelter -= SHELTER_STEP
            else:
                streak.shelter = min(1.0, streak.shelter + SHELTER_STEP)
            if streak.shelter > 0:
                alive.append(streak)
        self.streaks = alive

    def tick(
        self,
        tilemap: TileMap,
        view: Rect | None,
        tile_size: int,
        wind: float | None = None,
        surface: float = math.inf,
    ) -> None:
        """Advance the wind and everything it moves.

        New particles and streaks only appear inside `view`. Clients pass
        the server's `wind` so everyone sees the same weather. `surface` is
        the world y of the ground: wind streaks fade out below it.
        """
        if wind is None:
            self.wind.tick()
        else:
            self.wind.strength = wind
        for cloud in self.clouds:
            cloud.x += cloud.speed * self.wind.strength
        self._tick_particles(tilemap, tile_size)
        self._tick_streaks(tilemap, tile_size)
        self._tick_chips(tilemap, tile_size)
        if view is not None:
            self._spawn_particles(tilemap, view, tile_size)
            self._spawn_streaks(tilemap, view, tile_size, surface)
