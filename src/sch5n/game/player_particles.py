# Copyright (c) 2026 Schunche
"""Particles around players: splashes, dust and bubbles.

Everything is worked out from what a client knows of every player (where it
is, how fast, whether it swims), so remote players get them too.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.game.player import HEAD_OFFSET, Action

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sch5n.game.ambient import Ambience
    from sch5n.game.player import Player
    from sch5n.world.tilemap import TileMap

LAND_SPEED = 6.0
"""Fall speed (pixels per tick) from which a landing kicks up dust."""
SPRINT_STEP = 2.8
"""Pixels per tick on foot above which a runner kicks up dust: walking
covers 2.4, sprinting 3.2."""
TELEPORT = 96.0
"""Pixels a player moves in one tick at most, else it was put elsewhere."""
SURFACE_REACH = 4
"""Tiles above or below a swimmer to look for the water surface."""
SPLASH_IN = (4, 6)
"""Droplets of a splash on entering the water: the least, plus the most
added by a fast dive."""
SPLASH_OUT = 3
"""Droplets of a splash on leaving the water."""
DROP_LIFT = (1.2, 3.2)
"""Weakest and strongest upward toss of a splash droplet."""
STROKE_CHANCE = 0.3
"""Chance per tick that a swimmer at the surface flings a droplet."""
STROKE_SPEED = 0.3
"""Sideways speed from which a swimmer makes splashes."""
BUBBLE_CHANCE = 0.04
"""Chance per tick that a swimmer under water lets a bubble out."""
BUBBLE_RISE = 0.55
"""Upward speed of a bubble, pixels per tick."""
RUN_DUST_CHANCE = 0.3
"""Chance per tick that a sprinting player kicks up a puff."""
LAND_DUST = (4, 5)
"""Puffs of a landing: the least, plus the most added by a hard fall."""
LAND_SPREAD = 1.4
"""Fastest sideways speed of landing dust."""


@dataclass(slots=True)
class _Seen:
    """What a player was like on the previous tick."""

    swimming: bool
    x: float
    y: float
    fall: float
    """Downward speed, pixels per tick."""


class PlayerParticles:
    """Makes the splashes, dust and bubbles of the players in view."""

    def __init__(self, ambience: Ambience, tile_size: int) -> None:
        """Emit into `ambience`, in a world of tiles `tile_size` pixels."""
        self.ambience = ambience
        self.tile_size = tile_size
        self._seen: dict[int, _Seen] = {}

    def tick(self, players: Mapping[int, Player], tilemap: TileMap) -> None:
        """Look at every player once; emit what happened since last time."""
        for gone in self._seen.keys() - players.keys():
            del self._seen[gone]
        for player_id, player in players.items():
            body = player.body
            now = _Seen(player.action is Action.SWIM, body.x, body.y, body.vy)
            before = self._seen.get(player_id)
            self._seen[player_id] = now
            if (
                before is None
                or math.hypot(now.x - before.x, now.y - before.y) > TELEPORT
                or player.sleeping
            ):
                continue
            if now.swimming != before.swimming:
                self._splash(tilemap, player, before, entering=now.swimming)
            elif now.swimming:
                self._swim(tilemap, player)
            else:
                self._on_foot(tilemap, player, before)

    def _surface(self, tilemap: TileMap, x: float, y: float) -> float | None:
        """World y of the top of the water near a point.

        Returns:
            float | None: The water surface above or below the point, or
            `None` if there is no water close by.

        """
        size = self.tile_size
        column = math.floor(x / size)
        row = math.floor(y / size)
        liquid = tilemap.blocks.liquid
        for offset in range(SURFACE_REACH + 1):
            if liquid[tilemap.get(column, row + offset)]:
                row += offset
                break
            if liquid[tilemap.get(column, row - offset)]:
                row -= offset
                break
        else:
            return None
        for _ in range(2 * SURFACE_REACH):
            if not liquid[tilemap.get(column, row - 1)]:
                break
            row -= 1
        return float(row * size)

    def _splash(
        self,
        tilemap: TileMap,
        player: Player,
        before: _Seen,
        *,
        entering: bool,
    ) -> None:
        """Fling droplets off the surface the player went through."""
        body = player.body
        surface = self._surface(tilemap, body.center[0], body.center[1])
        if surface is None:
            return
        if entering:
            speed = max(before.fall, body.vy, 0.0)
            count = SPLASH_IN[0] + min(SPLASH_IN[1], int(speed))
            lift = (DROP_LIFT[0], DROP_LIFT[1] + min(speed, 6.0) * 0.4)
        else:
            count, lift = SPLASH_OUT, DROP_LIFT
        self.ambience.burst(
            "splash",
            (body.center[0], surface),
            count,
            spread=1.3,
            lift=lift,
        )

    def _swim(self, tilemap: TileMap, player: Player) -> None:
        """Droplets off a swimmer at the surface, bubbles from one under it."""
        body = player.body
        rng = self.ambience.rng
        size = self.tile_size
        column = math.floor(body.center[0] / size)
        head = body.y + HEAD_OFFSET
        if tilemap.blocks.liquid[tilemap.get(column, math.floor(head / size))]:
            if rng.random() < BUBBLE_CHANCE:
                side = -1 if player.facing_left else 1
                self.ambience.emit(
                    "bubble",
                    (body.center[0] + side * 6, head),
                    (0.0, -BUBBLE_RISE),
                )
        elif abs(body.vx) > STROKE_SPEED and rng.random() < STROKE_CHANCE:
            surface = self._surface(tilemap, body.center[0], head)
            if surface is not None:
                self.ambience.burst(
                    "splash",
                    (body.center[0], surface),
                    1,
                    spread=1.0,
                    lift=(1.0, 2.0),
                )

    def _on_foot(
        self, tilemap: TileMap, player: Player, before: _Seen
    ) -> None:
        """Dust where a player lands hard, and behind a sprinter."""
        body = player.body
        if not player.grounded(tilemap):
            return
        feet = (body.center[0], body.y + body.h)
        if before.fall >= LAND_SPEED and body.vy < before.fall / 2:
            count = LAND_DUST[0] + min(
                LAND_DUST[1], int(before.fall - LAND_SPEED)
            )
            self.ambience.burst(
                "dust", feet, count, spread=LAND_SPREAD, lift=(0.1, 0.5)
            )
            return
        step = body.x - before.x
        if (
            player.action is Action.RUN
            and abs(step) >= SPRINT_STEP
            and self.ambience.rng.random() < RUN_DUST_CHANCE
        ):
            behind = -math.copysign(1.0, step)
            self.ambience.emit(
                "dust",
                (feet[0] + behind * 6, feet[1] - 2),
                (
                    behind * float(self.ambience.rng.uniform(0.1, 0.5)),
                    -float(self.ambience.rng.uniform(0.1, 0.4)),
                ),
            )
