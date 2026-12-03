# Copyright (c) 2026 Schunche
"""Telling when building is refused, so the player can be told at once."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.content import AIR
from sch5n.game.mining import can_place, can_place_wall
from sch5n.i18n import tr
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from sch5n.game.content import BlockDef, ItemDef
    from sch5n.game.player import Player
    from sch5n.net.client import ClientWorld
    from sch5n.world.tilemap import TileMap


def _used_by_click(tilemap: TileMap, target: tuple[int, int]) -> bool:
    """Tell whether a right click on a tile uses what stands there.

    A chest, door, bed, rally banner or sign opens or works instead of
    taking a block, so the click is no refused build.

    Returns:
        bool: True for such a block.

    """
    block = tilemap.blocks.get(tilemap.get(*target))
    if block is None:
        return False
    spec = block.spec
    return (
        spec.container is not None
        or spec.bed
        or spec.rally
        or spec.door is not None
        or spec.sign
    )


def _wall_refusal(tilemap: TileMap, target: tuple[int, int]) -> str | None:
    """Tell why a background wall may not go behind a tile.

    Returns:
        str | None: A short sentence, or `None` when it may.

    """
    if can_place_wall(tilemap, *target):
        return None
    if tilemap.get_wall(*target) != 0 or tilemap.is_solid(*target):
        return tr("There is already a wall or a block there")
    return tr("A wall needs a block or another wall next to it")


def _block_refusal(
    world: ClientWorld, block: BlockDef, target: tuple[int, int]
) -> str | None:
    """Tell why a block may not be built on a tile.

    Returns:
        str | None: A short sentence, or `None` when it may.

    """
    tilemap = world.tilemap
    size = world.config.tile_size
    tile = Rect(target[0] * size, target[1] * size, size, size)
    here = tilemap.get(*target)
    taken = here != AIR and not tilemap.blocks.liquid[here]
    if any(other.body.rect.collides(tile) for other in world.players.values()):
        return tr("Something is in the way")
    if not can_place(tilemap, *target, block):
        if taken:
            # A plant, torch or ladder can be broken, not built over.
            return (
                tr("That spot is taken")
                if tilemap.is_solid(*target)
                else tr("Break what is there first")
            )
        if block.spec.plant_on:
            return tr("It needs the right ground to grow on")
        return tr("It needs a block or a wall next to it")
    if block.spec.solid and any(
        mob.body.rect.collides(tile) for mob in world.mobs.values()
    ):
        return tr("Something is in the way")
    return (
        tr("That spot is taken") if block.spec.liquid and here != AIR else None
    )


def _bed_refusal(
    world: ClientWorld, player: Player, target: tuple[int, int]
) -> str | None:
    """Tell why a two tile bed may not be laid at a tile.

    The rules of `Game._place_bed`: the foot goes at the target and the head
    beyond it where the player faces, and both tiles need to be free with
    solid ground below.

    Returns:
        str | None: A short sentence, or `None` when it may.

    """
    tilemap = world.tilemap
    size = world.config.tile_size
    x, y = target
    step = -1 if player.facing_left else 1
    first = min(x, x + step)
    tiles = Rect(first * size, y * size, 2 * size, size)
    if any(
        other.body.rect.collides(tiles) for other in world.players.values()
    ):
        return tr("Something is in the way")
    if all(
        tilemap.get(tx, y) == AIR and tilemap.is_solid(tx, y + 1)
        for tx in (first, first + 1)
    ):
        return None
    return tr("A bed needs two free tiles with solid ground below")


def placement_refusal(
    world: ClientWorld, player: Player, item: ItemDef, target: tuple[int, int]
) -> str | None:
    """Tell why the server will turn down building the held item here.

    The rules of `Game._place_held`, for a block or a background wall in
    reach. A target out of reach is not a refusal worth a sign.

    Returns:
        str | None: A short sentence if the tile is within reach but may
        not be built on: it is taken, something holds nothing up there, or
        a creature or player stands in the way of a solid block. `None`
        when the build works or is not judged here.

    """
    spec = item.spec
    if not player.can_reach(target, world.tilemap):
        return None
    if _used_by_click(world.tilemap, target):
        return None
    if spec.places_wall is not None:
        return _wall_refusal(world.tilemap, target)
    if spec.places is None:
        return None
    block = world.tilemap.blocks.by_name(spec.places)
    if block.spec.bed_partner is not None:
        return _bed_refusal(world, player, target)
    return _block_refusal(world, block, target)


def door_blocked(world: ClientWorld, target: tuple[int, int]) -> bool:
    """Tell whether an open door at a tile cannot shut for who stands in it.

    The rule of `Game.toggle_door`, which shuts nothing and says nothing: a
    player or creature in any tile of the stack of doors keeps it open.

    Returns:
        bool: True when the door at `target` is open and in use.

    """
    tilemap = world.tilemap
    x, y = target
    here = tilemap.blocks.get(tilemap.get(x, y))
    if here is None or here.spec.door is None or here.spec.solid:
        return False

    def is_door(row: int) -> bool:
        block = tilemap.blocks.get(tilemap.get(x, row))
        return block is not None and block.spec.door is not None

    top = y
    while is_door(top - 1):
        top -= 1
    bottom = y
    while is_door(bottom + 1):
        bottom += 1
    size = world.config.tile_size
    area = Rect(x * size, top * size, size, (bottom - top + 1) * size)
    bodies = (
        *(player.body for player in world.players.values()),
        *(mob.body for mob in world.mobs.values()),
    )
    return any(body.rect.collides(area) for body in bodies)
