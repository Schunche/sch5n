# Copyright (c) 2026 Schunche
"""Life in the water, for the eye: splashes, rings and rising bubbles.

A swimmer that leaps out of the water or falls back in throws up a splash,
swimmers now and then let out a bubble, and bubbles rise from the weed and
the beds of the water in view. Clients make these from what they see; the
game does not keep them.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from sch5n.game.water_life import DEEPEST, WEED_BEDS, weed_height

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sch5n.game.ambient import Ambience
    from sch5n.game.mobs import Mob
    from sch5n.math.rect import Rect
    from sch5n.world.tilemap import TileMap

SPLASH = 4
"""Droplets a swimmer throws up going through the surface."""
SPLASH_LIFT = (1.0, 2.6)
"""Weakest and strongest upward toss of those droplets."""
BREATH_CHANCE = 1 / 300
"""Chance each tick that a swimmer lets out a bubble."""
BED_CHANCE = 0.12
"""Chance each tick that a bubble rises from a bed or weed in view."""
BUBBLE_RISE = 0.45
"""Upward speed of a bubble, pixels per tick."""
TELEPORT = 64.0
"""Pixels a swimmer may move in a tick before it counts as a new one."""


class WaterParticles:
    """Makes the splashes and bubbles of the life in the water in view."""

    def __init__(self, ambience: Ambience, tile_size: int) -> None:
        """Emit into `ambience`, in a world of tiles `tile_size` pixels."""
        self.ambience = ambience
        self.tile_size = tile_size
        self._wet: dict[int, tuple[bool, float, float]] = {}
        """Whether each swimmer was in water last tick, and where."""

    def tick(
        self, mobs: Mapping[int, Mob], tilemap: TileMap, view: Rect | None
    ) -> None:
        """Look at the swimmers and the water in view once."""
        for gone in self._wet.keys() - mobs.keys():
            del self._wet[gone]
        for mob_id, mob in mobs.items():
            if mob.kind.swims:
                self._swimmer(mob_id, mob, tilemap)
        if view is not None and self.ambience.rng.random() < BED_CHANCE:
            self._from_the_bed(tilemap, view)

    def _swimmer(self, mob_id: int, mob: Mob, tilemap: TileMap) -> None:
        """Splash where a swimmer went through the surface; bubbles."""
        cx, cy = mob.body.center
        size = self.tile_size
        wet = tilemap.blocks.liquid[
            tilemap.get(math.floor(cx / size), math.floor(cy / size))
        ]
        wet = bool(wet)
        before = self._wet.get(mob_id)
        self._wet[mob_id] = (wet, cx, cy)
        if before is None or math.hypot(cx - before[1], cy - before[2]) > (
            TELEPORT
        ):
            return
        if wet != before[0]:
            surface = self._surface(tilemap, cx, cy)
            if surface is not None:
                self.ambience.burst(
                    "splash",
                    (cx, surface),
                    SPLASH,
                    spread=1.0,
                    lift=SPLASH_LIFT,
                )
        elif wet and self.ambience.rng.random() < BREATH_CHANCE:
            ahead = -1.0 if mob.facing_left else 1.0
            self.ambience.emit(
                "bubble",
                (cx + ahead * mob.body.w / 2, mob.body.y),
                (0.0, -BUBBLE_RISE),
            )

    def _surface(self, tilemap: TileMap, x: float, y: float) -> float | None:
        """World y of the top of the water under or around a point.

        Returns:
            float | None: The surface, or `None` with no water close by.

        """
        size = self.tile_size
        column = math.floor(x / size)
        liquid = tilemap.blocks.liquid
        row = math.floor(y / size)
        for _ in range(3):
            if liquid[tilemap.get(column, row)]:
                break
            row += 1
        else:
            return None
        while liquid[tilemap.get(column, row - 1)]:
            row -= 1
        return float(row * size)

    def _from_the_bed(self, tilemap: TileMap, view: Rect) -> None:
        """Let a bubble go from a bed or weed of a random column in view."""
        size = self.tile_size
        rng = self.ambience.rng
        column = math.floor(float(rng.uniform(view.x, view.right)) / size)
        top = math.floor(view.y / size)
        bottom = math.ceil(view.bottom / size)
        blocks = tilemap.blocks
        water = blocks.id_of("water")
        beds = {blocks.id_of(name) for name in WEED_BEDS}
        for row in range(top + 1, bottom + 1):
            if tilemap.get(column, row) in beds and (
                tilemap.get(column, row - 1) == water
            ):
                depth = 0
                while depth < DEEPEST and (
                    tilemap.get(column, row - depth - 1) == water
                ):
                    depth += 1
                height, _ = weed_height(column, depth)
                rise = float(rng.uniform(0, height)) if height else 0.0
                self.ambience.emit(
                    "bubble",
                    (
                        (column + float(rng.uniform(0.2, 0.8))) * size,
                        (row - rise) * size - 2,
                    ),
                    (0.0, -BUBBLE_RISE),
                )
                return
