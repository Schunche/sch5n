# Copyright (c) 2026 Schunche
"""Breaking and placing blocks."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import TYPE_CHECKING

from sch5n.game.content import AIR, TreePart
from sch5n.game.plants import can_stand

if TYPE_CHECKING:
    from sch5n.game.content import BlockDef, BlockRegistry, ItemDef
    from sch5n.world.tilemap import TileMap


class HitResult(Enum):
    """Outcome of hitting a tile."""

    NOTHING = auto()
    """No tile, or no tool."""
    WRONG_TOOL = auto()
    DAMAGED = auto()
    BROKEN = auto()
    TRIMMED = auto()
    """Turned into its trimmed block, like a leafy log into a log."""


@dataclass(frozen=True, slots=True)
class Hit:
    """What happened when a tile was hit."""

    result: HitResult
    block: BlockDef | None = None
    """The block that was hit."""


def tool_power(tool: ItemDef | None, block: BlockDef) -> int:
    """How much durability one hit with `tool` removes from `block`.

    The block's own tool type hits with full power; its `slower_tools`
    with a part of it.

    Returns:
        int: 0 if the tool cannot break the block.

    """
    spec = block.spec
    if tool is None or spec.tool is None:
        return 0
    powers = tool.spec.tool_power
    if spec.tool in powers:
        power = powers[spec.tool]
        return power if power >= spec.min_power else 0
    slower = max(
        (powers.get(kind, 0) for kind in spec.slower_tools), default=0
    )
    return int(slower * spec.slower_tool_power)


def durability_fraction(tilemap: TileMap, x: int, y: int) -> float:
    """Remaining durability of a tile, 1.0 when undamaged.

    Returns:
        float: Value in [0, 1].

    """
    remaining = tilemap.damage.get((x, y))
    if remaining is None:
        return 1.0
    block = tilemap.blocks.get(tilemap.get(x, y))
    if block is None:
        return 1.0
    return max(remaining, 0) / block.durability


def hit_tile(tilemap: TileMap, x: int, y: int, tool: ItemDef | None) -> Hit:
    """Hit a tile with a tool, breaking it once its durability runs out.

    A broken block turns into its `transform_to` block, or air. A tool that
    trims the block wears its trim durability down instead, then turns it
    into its trimmed block.

    Returns:
        Hit: The outcome.

    """
    block = tilemap.blocks.get(tilemap.get(x, y))
    if block is None or tool is None or not tool.is_tool:
        return Hit(HitResult.NOTHING, block)

    trim = block.spec.trim
    if trim is not None and (power := tool.spec.tool_power.get(trim.tool, 0)):
        return _trim(tilemap, x, y, block, power)

    power = tool_power(tool, block)
    if power <= 0:
        return Hit(HitResult.WRONG_TOOL, block)

    return _wear(tilemap, x, y, block, power)


def hand_hit(tilemap: TileMap, x: int, y: int) -> Hit:
    """Hit a tile with an empty hand, which only breaks soft blocks.

    Returns:
        Hit: The outcome; `WRONG_TOOL` for blocks hands cannot break.

    """
    block = tilemap.blocks.get(tilemap.get(x, y))
    if block is None:
        return Hit(HitResult.WRONG_TOOL, block)
    trim = block.spec.trim
    if trim is not None and trim.hand_power > 0:
        return _trim(tilemap, x, y, block, trim.hand_power)
    if block.spec.hand_power <= 0:
        return Hit(HitResult.WRONG_TOOL, block)
    return _wear(tilemap, x, y, block, block.spec.hand_power)


def _trim(
    tilemap: TileMap, x: int, y: int, block: BlockDef, power: int
) -> Hit:
    trim = block.spec.trim
    assert trim is not None  # ruff: ignore[assert]
    # Damage is kept in the block's own durability, so the crack overlay
    # shows how far the trim is: the share left of the trim's durability.
    scale = block.durability / trim.durability
    stored = tilemap.damage.get((x, y), block.durability)
    remaining = stored / scale - power
    if remaining > 0:
        tilemap.damage[x, y] = max(1, round(remaining * scale))
        return Hit(HitResult.DAMAGED, block)
    variant = tilemap.get_variant(x, y)
    tilemap.set(x, y, tilemap.blocks.id_of(trim.into), variant)
    return Hit(HitResult.TRIMMED, block)


def _wear(
    tilemap: TileMap, x: int, y: int, block: BlockDef, power: int
) -> Hit:
    remaining = tilemap.damage.get((x, y), block.durability) - power
    if remaining > 0:
        tilemap.damage[x, y] = remaining
        return Hit(HitResult.DAMAGED, block)

    variant = tilemap.get_variant(x, y)
    if block.spec.transform_to is not None:
        tilemap.set(
            x, y, tilemap.blocks.id_of(block.spec.transform_to), variant
        )
    else:
        tilemap.set(x, y, AIR)
    return Hit(HitResult.BROKEN, block)


CROWN_REACH = 3
"""Leaves this many tiles beside a trunk fall with its tree."""


def fell_tree(
    tilemap: TileMap, x: int, y: int
) -> list[tuple[BlockDef, tuple[int, int]]]:
    """Bring down the tree above a trunk tile that was just broken.

    The rest of the trunk above, in the same column, and the leaves joined
    to it within `CROWN_REACH` tiles beside it are removed. Other trees'
    trunks stay, and so do their crowns beyond that reach.

    Returns:
        list[tuple[BlockDef, tuple[int, int]]]: The removed blocks and
        where they were.

    """
    blocks = tilemap.blocks
    removed: list[tuple[BlockDef, tuple[int, int]]] = []
    seen = {(x, y)}
    todo = [(x, y - 1)]
    while todo:
        tx, ty = todo.pop()
        if (tx, ty) in seen or ty >= y:
            continue
        seen.add((tx, ty))
        block = blocks.get(tilemap.get(tx, ty))
        if block is None or block.spec.tree is None:
            continue
        if block.spec.tree is TreePart.TRUNK and tx != x:
            continue
        if abs(tx - x) > CROWN_REACH:
            continue
        removed.append((block, (tx, ty)))
        tilemap.set(tx, ty, AIR)
        todo += [(tx, ty - 1), (tx - 1, ty), (tx + 1, ty)]
    return removed


def log_of(blocks: BlockRegistry, block: BlockDef) -> str | None:
    """Name the item a felled block gives: its drop, or its stripped form's.

    Returns:
        str | None: Item id, `None` for leaves.

    """
    if block.spec.drop is not None:
        return block.spec.drop
    if block.spec.transform_to is not None:
        return blocks.by_name(block.spec.transform_to).spec.drop
    return None


def can_place(
    tilemap: TileMap, x: int, y: int, block: BlockDef | None = None
) -> bool:
    """Whether a block may be placed at a tile.

    The tile must be empty, with a solid block or a log above, below, left
    or right of it, so nothing is built in thin air. A plant instead needs
    ground it grows on right below.

    Returns:
        bool: True if a block may go there.

    """
    here = tilemap.get(x, y)
    if here != AIR and not tilemap.blocks.liquid[here]:
        return False
    if block is not None and block.spec.liquid:
        return here == AIR  # water needs nothing to rest on
    if block is not None and block.spec.plant_on:
        return can_stand(tilemap, x, y, block)
    if block is not None and block.spec.clings:
        return cling_variant(tilemap, x, y) is not None
    return any(
        _supports(tilemap, x + dx, y + dy)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0))
    )


def can_place_wall(tilemap: TileMap, x: int, y: int) -> bool:
    """Whether a background wall may be put behind a tile.

    The tile needs no wall yet and no solid block in front, and must touch
    another wall or a block, so nothing is built in thin air.

    Returns:
        bool: True if a wall may go there.

    """
    if tilemap.get_wall(x, y) != 0 or tilemap.is_solid(x, y):
        return False
    blocks = tilemap.blocks
    return any(
        tilemap.get_wall(x + dx, y + dy) != 0
        or (
            (here := tilemap.get(x + dx, y + dy)) != AIR
            and not blocks.liquid[here]
        )
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0))
    )


HAMMER = "hammer"
"""Tool kind that breaks walls instead of blocks."""


def hammer_hit(tilemap: TileMap, x: int, y: int, tool: ItemDef | None) -> int:
    """Break the background wall behind a tile with a hammer.

    A wall behind a solid block cannot be reached, and only hammers work.
    One blow takes the wall away.

    Returns:
        int: Id of the wall that was broken, 0 if nothing was.

    """
    if tool is None or tool.spec.tool_power.get(HAMMER, 0) <= 0:
        return 0
    wall = tilemap.get_wall(x, y)
    if wall == 0 or tilemap.is_solid(x, y):
        return 0
    tilemap.set_wall(x, y, 0)
    return wall


MOUNT_FLOOR = 0
"""Texture variant of a mounted block standing or hanging upright."""
MOUNT_LEFT = 1
"""Texture variant of a mounted block held by a wall on its left."""
MOUNT_RIGHT = 2
"""Texture variant of a mounted block held by a wall on its right."""


def mount_variant(tilemap: TileMap, x: int, y: int) -> int:
    """Pick the texture variant of a mounted block, like a torch.

    Returns:
        int: The variant, by what it rests on.

    """
    if _supports(tilemap, x, y + 1) or _supports(tilemap, x, y - 1):
        return MOUNT_FLOOR
    if _supports(tilemap, x - 1, y):
        return MOUNT_LEFT
    return MOUNT_RIGHT if _supports(tilemap, x + 1, y) else MOUNT_FLOOR


CLING_STANDING = 0
"""Texture variant of a clinging block on a floor."""
CLING_HANGING = 1
"""Texture variant of a clinging block under a ceiling."""


def cling_variant(tilemap: TileMap, x: int, y: int) -> int | None:
    """Pick how a clinging block, like a crystal, holds on.

    Returns:
        int | None: Standing if there is a floor, else hanging if there is
        a ceiling, `None` if neither.

    """
    if _supports(tilemap, x, y + 1):
        return CLING_STANDING
    if _supports(tilemap, x, y - 1):
        return CLING_HANGING
    return None


def cling_held(tilemap: TileMap, x: int, y: int, variant: int) -> bool:
    """Whether a clinging block still has its floor, or its ceiling.

    Returns:
        bool: True while what it clings to is there.

    """
    below = variant == CLING_STANDING
    return _supports(tilemap, x, y + 1 if below else y - 1)


def mount_held(tilemap: TileMap, x: int, y: int) -> bool:
    """Whether a mounted block at a tile still has something to hang on.

    Returns:
        bool: True if any side is supported.

    """
    return any(
        _supports(tilemap, x + dx, y + dy)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0))
    )


def _supports(tilemap: TileMap, x: int, y: int) -> bool:
    """Whether blocks can be built against a tile.

    Solid blocks, logs, crafting stations and ladders can.

    Returns:
        bool: True for support.

    """
    if tilemap.is_solid(x, y):
        return True
    block = tilemap.blocks.get(tilemap.get(x, y))
    return block is not None and (
        block.spec.tree is TreePart.TRUNK
        or block.spec.crafting_side is not None
        or block.spec.climbable
    )
