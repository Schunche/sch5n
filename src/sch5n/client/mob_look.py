# Copyright (c) 2026 Schunche
"""What an individual creature looks like: its colouring and its timing.

Every creature of a kind shares one set of clips, so a herd would blink,
nod and flap in step. Each one gets a phase of its own instead, and, for
the kinds with variants (`animations.json`), a colouring that suits the
ground it first appears on. Both come from its id, so they stay the same
for as long as it lives and agree on every machine that shows it.

A look also holds what changes while it lives: how far its legs have carried
it (so the walk cycle follows its real speed) and whether it is reaching for
a player (so it can be drawn with its arms up before the touch).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from sch5n.game.config import Variant
    from sch5n.game.mobs import Mob
    from sch5n.world.tilemap import TileMap

WALK_SPEED = 0.1
"""Pixels per tick above which a creature is walking."""
STYLES = 4
"""How many idle manners there are to be picked from: the plain clip, and up
to three more (`idle_1`...) that a kind may have."""
STRIDE_RATE = (0.4, 2.0)
"""Fastest and slowest the walk cycle runs, as a share of its usual pace."""
REACH_DISTANCE = 30.0
"""Pixels between a hostile creature and a player at which it starts to
reach, besides its own width."""
PHASE_SPAN = 4096
"""Ticks the phases of a kind are spread over."""
SEARCH_ROWS = 48
"""Tiles below a creature that are searched for the ground."""
STYLE_SALT = 0x2545F491
"""Added to an id before its idle manner is drawn, so the manner and the
colouring are not tied together."""
REMEMBERED = 2048
"""Creatures remembered before the memory starts over."""


class Look(NamedTuple):
    """How one creature is drawn."""

    base: str
    """Its kind."""
    kind: str
    """Name its clips go by: its kind, or the name of a variant."""
    phase: int
    """Ticks added to its age before a frame is chosen."""
    style: int = 0
    """Which of the idle (and flight) manners of its kind it has: 0 is the
    plain clip, n the clip `idle_n` where its kind has one."""
    gait: int | None = None
    """Ticks of walking so far, counted by how fast it really moved, or
    `None` before it has been followed."""
    reach: bool = False
    """Whether it faces a player in touching distance."""


def scramble(number: int) -> int:
    """Spread an id over 32 bits, so that neighbouring ids differ.

    Returns:
        int: The bits.

    """
    bits = (number * 0x9E3779B1 + 0x7F4A7C15) & 0xFFFFFFFF
    bits ^= bits >> 15
    bits = (bits * 0x85EBCA77) & 0xFFFFFFFF
    return bits ^ (bits >> 13)


def pick(variants: tuple[Variant, ...], ground: str | None, bits: int) -> str:
    """Choose a colouring for a creature on some ground.

    Returns:
        str: Name of the variant, by weight among those at home there; the
        first (the plain kind) when none is, or the ground is unknown.

    """
    fitting = [
        variant
        for variant in variants
        if not variant.grounds or ground in variant.grounds
    ]
    if not fitting:
        fitting = [variants[0]]
    point = bits % sum(variant.weight for variant in fitting)
    for variant in fitting:
        point -= variant.weight
        if point < 0:
            return variant.name
    return fitting[-1].name


class MobLooks:
    """Gives each creature its look the first time it is seen."""

    def __init__(
        self, variants: Mapping[str, tuple[Variant, ...]], tile_size: int
    ) -> None:
        """Start with no creature seen."""
        self.variants = variants
        self.tile_size = tile_size
        self._seen: dict[int, Look] = {}
        self._stride: dict[int, float] = {}
        """Ticks of walking each creature has done, fractions included."""

    def of(
        self,
        mob_id: int,
        mob: Mob,
        tilemap: TileMap | None = None,
    ) -> Look:
        """Tell how a creature is drawn.

        Args:
            mob_id: The creature's id.
            mob: The creature.
            tilemap: The world, to see what ground it is on.

        Returns:
            Look: The same one every time for a given id and kind.

        """
        look = self._seen.get(mob_id)
        if look is not None and look.base == mob.kind.name:
            return look
        # Forget the oldest, so no creature in view changes its colours.
        while len(self._seen) >= REMEMBERED:
            del self._seen[next(iter(self._seen))]
        bits = scramble(mob_id)
        name = mob.kind.name
        variants = self.variants.get(name)
        if variants is not None:
            name = pick(
                variants, _ground(tilemap, mob, self.tile_size), bits >> 12
            )
        look = self._seen[mob_id] = Look(
            mob.kind.name,
            name,
            bits % PHASE_SPAN,
            style=(scramble(mob_id + STYLE_SALT) >> 8) % STYLES,
        )
        return look

    def tick(
        self,
        mobs: Mapping[int, Mob],
        tilemap: TileMap | None,
        players: Iterable[tuple[float, float]],
    ) -> None:
        """Follow the creatures one tick: their stride and their reach.

        Args:
            mobs: The creatures in view.
            tilemap: The world, for the looks of creatures not seen before.
            players: Where the players are (their centres).

        """
        centres = tuple(players)
        for mob_id in self._stride.keys() - mobs.keys():
            del self._stride[mob_id]
        for mob_id, mob in mobs.items():
            look = self.of(mob_id, mob, tilemap)
            gait = look.gait
            speed = abs(mob.body.vx)
            if speed > WALK_SPEED:
                low, high = STRIDE_RATE
                rate = min(high, max(low, speed / max(mob.kind.speed, 0.1)))
                stride = self._stride.get(mob_id, 0.0) + rate
                self._stride[mob_id] = stride
                gait = int(stride)
            reach = _reaches(mob, centres)
            if gait != look.gait or reach != look.reach:
                self._seen[mob_id] = look._replace(gait=gait, reach=reach)


def _reaches(mob: Mob, players: tuple[tuple[float, float], ...]) -> bool:
    """Tell whether a hostile walker is about to touch a player.

    Returns:
        bool: True when a player stands in front of it, close and at about
        its height.

    """
    kind = mob.kind
    if kind.damage <= 0 or kind.flying or kind.boss or mob.baby:
        return False
    mx, my = mob.body.center
    reach = kind.size[0] / 2 + REACH_DISTANCE
    for px, py in players:
        ahead = mx - px if mob.facing_left else px - mx
        if 0 < ahead < reach and abs(py - my) < kind.size[1] * 0.7:
            return True
    return False


def _ground(tilemap: TileMap | None, mob: Mob, size: int) -> str | None:
    """Name the block a creature stands over, or hangs over.

    Returns:
        str | None: The block, `None` if there is no ground in reach.

    """
    if tilemap is None:
        return None
    column = int(mob.body.center[0] // size)
    row = int(mob.body.center[1] // size)
    top = tilemap.surface_y(column, row, row + SEARCH_ROWS)
    if top is None:
        return None
    block = tilemap.blocks.get(tilemap.get(column, top))
    return None if block is None else block.name
