# Copyright (c) 2026 Schunche
"""Purely cosmetic simulation: wind, clouds, wind streaks and particles."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import AIR

if TYPE_CHECKING:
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
CHIP_LIFE = (16, 30)
"""Fewest and most ticks a chip lasts."""
CHIP_SPEED = (0.6, 2.4)
"""Slowest and fastest sideways speed of a chip."""
CHIP_LIFT = (1.0, 3.2)
"""Weakest and strongest upward toss of a chip."""
CHIP_SHARE = 0.25
"""Width and height of a chip, as a share of the tile's picture."""
NUMBER_LIFE = 38
"""Ticks a damage number floats up before it is gone."""
NUMBER_RISE = 0.7
"""Pixels per tick a damage number rises."""
MAX_CHIPS = 400
MAX_NUMBERS = 60
MAX_BURST_PARTICLES = 500
"""Most particles of bursts (splashes, dust, bubbles) alive at once."""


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

    @property
    def fade(self) -> float:
        """Opacity: full for most of its life, then fading out."""
        return min(1.0, 2.0 * (1.0 - self.age / self.life))


@dataclass(slots=True)
class Number:
    """A figure that floats up from where something was hurt."""

    text: str
    x: float
    y: float
    age: int = 0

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

    def crumble(
        self,
        tile: tuple[int, int],
        block: int,
        variant: int,
        tile_size: int,
        count: int,
    ) -> None:
        """Toss `count` crumbs out of a tile that was hit or broken."""
        rng = self.rng
        for _ in range(count):
            if len(self.chips) >= MAX_CHIPS:
                return
            self.chips.append(
                Chip(
                    block=block,
                    variant=variant,
                    x=(tile[0] + 0.2 + 0.6 * float(rng.random())) * tile_size,
                    y=(tile[1] + 0.2 + 0.6 * float(rng.random())) * tile_size,
                    vx=float(rng.uniform(-1, 1))
                    * float(rng.uniform(*CHIP_SPEED)),
                    vy=-float(rng.uniform(*CHIP_LIFT)),
                    life=int(rng.integers(CHIP_LIFE[0], CHIP_LIFE[1] + 1)),
                    u=float(rng.random()) * (1 - CHIP_SHARE),
                    v=float(rng.random()) * (1 - CHIP_SHARE),
                )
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

    def float_number(self, text: str, pos: tuple[float, float]) -> None:
        """Let a figure rise from a world position."""
        if len(self.numbers) < MAX_NUMBERS:
            self.numbers.append(Number(text, pos[0], pos[1]))

    def _tick_chips(self) -> None:
        alive: list[Chip] = []
        for chip in self.chips:
            chip.age += 1
            if chip.age >= chip.life:
                continue
            chip.vy += CHIP_GRAVITY
            chip.x += chip.vx
            chip.y += chip.vy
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
            parallax = depth**config.parallax
            clouds.append(
                Cloud(
                    x=float(rng.random() * 99999),
                    altitude=float(rng.uniform(low, high)),
                    depth=depth,
                    parallax=parallax,
                    speed=config.speed
                    * parallax
                    * float(rng.uniform(0.7, 1.3)),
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
            if block is None or block.spec.particle is None:
                continue
            kind = block.spec.particle
            config = self.particle_config.get(kind)
            if config is None:
                continue
            mask = region[ys, xs] == block_id
            if config.sheds:
                mask &= free_below
            rolls = self.rng.random(int(mask.sum())) < config.spawn_chance
            for tx, ty in zip(
                xs[mask][rolls].tolist(), ys[mask][rolls].tolist(), strict=True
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
        drift_x, drift_y = config.drift
        left, top, width, height = config.origin
        push = self.wind.strength if config.follows_wind else self.rng.random()
        self.particles.append(
            Particle(
                kind=kind,
                x=(tile[0] + left + self.rng.random() * width) * tile_size,
                y=(tile[1] + top + self.rng.random() * height) * tile_size,
                vx=push * drift_x,
                vy=float(self.rng.random()) * drift_y,
            )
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
        self._tick_chips()
        if view is not None:
            self._spawn_particles(tilemap, view, tile_size)
            self._spawn_streaks(tilemap, view, tile_size, surface)
