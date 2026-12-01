# Copyright (c) 2026 Schunche
"""Telling when building is refused, so the player can be told at once."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.content import AIR
from sch5n.game.mining import can_place, can_place_wall
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from sch5n.game.content import ItemDef
    from sch5n.game.player import Player
    from sch5n.net.client import ClientWorld


def placement_refused(
    world: ClientWorld, player: Player, item: ItemDef, target: tuple[int, int]
) -> bool:
    """Tell whether the server will turn down building the held item here.

    The rules of `Game._place_held`, for a block or a background wall in
    reach. Beds, which need room for two halves, are left alone, and a
    target out of reach is not a refusal worth a sign.

    Returns:
        bool: True if the tile is within reach but may not be built on:
        something holds nothing up there, or a creature or player stands in
        the way of a solid block.

    """
    spec = item.spec
    tilemap = world.tilemap
    if not player.can_reach(target, tilemap):
        return False
    if spec.places_wall is not None:
        return not can_place_wall(tilemap, *target)
    if spec.places is None:
        return False
    block = tilemap.blocks.by_name(spec.places)
    if block.spec.bed_partner is not None:
        return False
    size = world.config.tile_size
    tile = Rect(target[0] * size, target[1] * size, size, size)
    return (
        any(other.body.rect.collides(tile) for other in world.players.values())
        or not can_place(tilemap, *target, block)
        or (
            block.spec.solid
            and any(
                mob.body.rect.collides(tile) for mob in world.mobs.values()
            )
        )
        or (block.spec.liquid and tilemap.get(*target) != AIR)
    )
