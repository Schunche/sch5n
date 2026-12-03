# Copyright (c) 2026 Schunche
"""A small health bar over a creature that was just hit.

Bosses have the boss bar; every other creature shows how much it has left
for a few seconds after it is struck, so a player can tell a nearly dead
zombie from a fresh one. The host sends each creature's health; the most
seen of it stands for the full health, which also holds for the difficulty's
share of it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client.boss_bar import family_of
from sch5n.client.name_tags import TRACK, health_color
from sch5n.client.render.batch import rgba

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from sch5n.client.render.batch import SpriteBatch
    from sch5n.game.mobs import Mob

SHOW_SECONDS = 3
"""Seconds the bar stays after the last hit."""
BAR_HEIGHT = 4
"""World pixels."""
BAR_WIDTH = 16
"""Narrowest a bar is, in world pixels; wider creatures get a wider one."""
GAP = 4
"""World pixels between the top of the creature and the bar."""
TRACK_ALPHA = 0.55
FADE_TICKS = 10
"""Ticks the bar fades over at the end."""
PET_MARK = (110, 190, 255)
"""Colour of the dot over a tamed creature (the minimap's pet colour)."""
PET_RING = (20, 40, 70)
PET_MARK_SIZE = 5
"""World pixels across of the dot over a tamed creature."""


def _grown(zoom: float) -> float:
    """Tell how much to scale a bar or dot so it stays readable zoomed out.

    Returns:
        float: 1 from the 100% zoom up, else the inverse of the zoom.

    """
    return 1.0 / min(1.0, zoom)


class MobBars:
    """Remembers which creatures were hit lately and how much they had."""

    def __init__(self) -> None:
        """Start with no creature seen."""
        self._full: dict[int, int] = {}
        """Most health seen of each creature."""
        self._left: dict[int, int] = {}
        """Ticks each bar still shows."""

    def tick(self, mobs: Mapping[int, Mob], tick_rate: int) -> None:
        """Age the bars, and start one for each creature just hit."""
        self._full = {
            mob_id: max(self._full.get(mob_id, 0), mob.health)
            for mob_id, mob in mobs.items()
        }
        self._left = {
            mob_id: left - 1
            for mob_id, left in self._left.items()
            if mob_id in mobs and left > 1
        }
        for mob_id, mob in mobs.items():
            if mob.hurt and self._shows(mob):
                self._left[mob_id] = SHOW_SECONDS * tick_rate

    @staticmethod
    def _shows(mob: Mob) -> bool:
        """Whether a creature gets a bar: not a boss, and still alive.

        Returns:
            bool: True for a creature with health left that is no boss.

        """
        kind = mob.kind
        return (
            mob.health > 0
            and not kind.boss
            and family_of(kind.name) == kind.name
        )

    def bars(self, mobs: Mapping[int, Mob]) -> list[tuple[Mob, float, float]]:
        """List the bars to draw.

        Returns:
            list[tuple[Mob, float, float]]: Each creature, the share of its
            health left and how strongly its bar shows, 0 to 1.

        """
        found = []
        for mob_id, left in self._left.items():
            mob = mobs[mob_id]
            full = max(1, self._full.get(mob_id, 0))
            found.append((
                mob,
                max(0.0, min(1.0, mob.health / full)),
                min(1.0, left / FADE_TICKS),
            ))
        return found


def draw_mob_bars(
    batch: SpriteBatch,
    bars: list[tuple[Mob, float, float]],
    zoom: float = 1.0,
) -> None:
    """Queue the health bars, each above its creature.

    Zoomed out (`zoom` below 1) they grow, to stay as big on the screen.
    """
    grow = _grown(zoom)
    height = BAR_HEIGHT * grow
    for mob, share, alpha in bars:
        body = mob.body
        width = max(BAR_WIDTH * grow, body.w)
        x = body.x + (body.w - width) / 2
        y = body.y - GAP * grow - height
        batch.shape(
            (x, y, width, height),
            rgba(TRACK, TRACK_ALPHA * alpha),
            radius=height / 2,
            pixel=0,
        )
        batch.shape(
            (x, y, max(height, width * share), height),
            rgba(health_color(share), alpha),
            radius=height / 2,
            pixel=0,
        )


def draw_pet_marks(
    batch: SpriteBatch,
    mobs: Mapping[int, Mob],
    hidden: Iterable[Mob] = (),
    zoom: float = 1.0,
) -> None:
    """Queue a small blue dot over each tamed creature.

    It tells a pet from a wild one of its kind. A creature with a health
    bar shows no dot.
    """
    skip = {id(mob) for mob in hidden}
    grow = _grown(zoom)
    for mob in mobs.values():
        if not mob.tamed or mob.baby or id(mob) in skip:
            continue
        body = mob.body
        size = PET_MARK_SIZE * grow
        x = body.x + (body.w - size) / 2
        y = body.y - GAP * grow - size
        batch.shape(
            (x - 1, y - 1, size + 2, size + 2),
            rgba(PET_RING, TRACK_ALPHA + 0.2),
            radius=(size + 2) / 2,
            pixel=0,
        )
        batch.shape(
            (x, y, size, size), rgba(PET_MARK), radius=size / 2, pixel=0
        )
