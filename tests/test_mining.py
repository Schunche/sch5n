# Copyright (c) 2026 Schunche
"""Breaking blocks."""

from typing import TYPE_CHECKING

import pytest

from sch5n.game.content import AIR, BlockDef, Content, ItemDef, ItemRegistry
from sch5n.game.mining import (
    HAND_USE_TICKS,
    Hit,
    HitResult,
    as_fast_as_hand,
    can_place,
    durability_fraction,
    hand_hit,
    hit_tile,
    tool_power,
)
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from collections.abc import Callable

LOPPER_SNIPS = 2
"""Snips a leaf takes."""


def test_needs_the_right_tool(tilemap: TileMap, items: ItemRegistry) -> None:
    """Only a matching tool damages a block."""
    tilemap.set(0, 0, tilemap.blocks.id_of("stone"))
    assert hit_tile(tilemap, 0, 0, items["axe"]).result is HitResult.WRONG_TOOL
    assert hit_tile(tilemap, 0, 0, items["rock"]).result is HitResult.NOTHING
    assert hit_tile(tilemap, 0, 0, None).result is HitResult.NOTHING
    assert hit_tile(tilemap, 5, 5, items["pick"]).result is HitResult.NOTHING
    assert durability_fraction(tilemap, 0, 0) == pytest.approx(1.0)


def test_breaks_after_enough_hits(
    tilemap: TileMap, items: ItemRegistry
) -> None:
    """Durability goes down per hit until the block breaks."""
    tilemap.set(
        0, 0, tilemap.blocks.id_of("stone")
    )  # 100 durability, 40 per hit.
    assert hit_tile(tilemap, 0, 0, items["pick"]).result is HitResult.DAMAGED
    assert durability_fraction(tilemap, 0, 0) == pytest.approx(0.6)
    assert hit_tile(tilemap, 0, 0, items["pick"]).result is HitResult.DAMAGED
    hit = hit_tile(tilemap, 0, 0, items["pick"])
    assert hit.result is HitResult.BROKEN
    assert hit.block is not None
    assert hit.block.name == "stone"
    assert tilemap.get(0, 0) == AIR
    assert not tilemap.damage


@pytest.mark.parametrize(
    ("neighbour", "allowed"),
    [
        ((0, -1), True),
        ((0, 1), True),
        ((-1, 0), True),
        ((1, 0), True),
        ((1, 1), False),
        ((-1, -1), False),
        ((0, 2), False),
    ],
)
def test_placing_needs_a_solid_neighbour(
    tilemap: TileMap, neighbour: tuple[int, int], *, allowed: bool
) -> None:
    """Blocks go only beside a solid block, never in thin air."""
    assert not can_place(tilemap, 0, 0)
    tilemap.set(*neighbour, tilemap.blocks.id_of("stone"))
    assert can_place(tilemap, 0, 0) is allowed
    assert not can_place(tilemap, *neighbour)  # Taken.


def test_a_wall_behind_holds_a_block(tilemap: TileMap) -> None:
    """In front of a background wall a block needs no neighbour."""
    assert not can_place(tilemap, 0, 0)
    tilemap.set_wall(0, 0, 1)
    assert can_place(tilemap, 0, 0)
    assert not can_place(tilemap, 3, 3)  # No wall there.


@pytest.mark.parametrize(
    ("block", "allowed"),
    [("oak_log", True), ("oak_log_leaf", True), ("oak_leaf", False)],
)
def test_logs_give_support_but_leaves_do_not(
    content: Content, block: str, *, allowed: bool
) -> None:
    """Logs, leafy ones too, can be built on although they are not solid."""
    tilemap = TileMap(content.blocks)
    tilemap.set(0, 1, content.blocks.id_of(block))
    assert can_place(tilemap, 0, 0) is allowed


def test_transforming_block(tilemap: TileMap, items: ItemRegistry) -> None:
    """Some blocks leave another block behind."""
    tilemap.set(0, 0, tilemap.blocks.id_of("leaf"))
    for _ in range(4):
        hit_tile(tilemap, 0, 0, items["axe"])
    assert tilemap.get(0, 0) == tilemap.blocks.id_of("log")
    assert (0, 0) not in tilemap.damage


def hits_to_break(tilemap: TileMap, tool: ItemDef) -> int:
    """Hit a fresh tile at the origin until it breaks.

    Returns:
        int: Number of hits it took.

    """
    for hits in range(1, 100):
        if hit_tile(tilemap, 0, 0, tool).result is HitResult.BROKEN:
            return hits
    pytest.fail("never broke")


def test_shovel_is_made_for_dirt(content: Content) -> None:
    """A shovel digs dirt best; a pickaxe still can, more slowly."""
    dirt = content.blocks.by_name("dirt")
    shovel = content.items["iron_shovel"]
    pickaxe = content.items["copper_pickaxe"]
    assert 0 < tool_power(pickaxe, dirt) < tool_power(shovel, dirt)
    assert tool_power(content.items["copper_axe"], dirt) == 0

    tilemap = TileMap(content.blocks)
    tilemap.set(0, 0, dirt.id)
    by_shovel = hits_to_break(tilemap, shovel)
    tilemap.set(0, 0, dirt.id)
    by_pickaxe = hits_to_break(tilemap, pickaxe)
    assert by_shovel < by_pickaxe
    # Measured in time, too: the shovel is also quicker to swing.
    assert (
        by_shovel * shovel.spec.use_time < by_pickaxe * pickaxe.spec.use_time
    )
    # A shovel is no pickaxe.
    assert tool_power(shovel, content.blocks.by_name("stone")) == 0


@pytest.mark.parametrize("tier", ["wooden", "stone", "copper", "tin"])
def test_an_early_shovel_beats_the_pickaxe_on_dirt(
    content: Content, tier: str
) -> None:
    """A shovel of the same tier digs dirt in well under 2/3 of the time."""
    dirt = content.blocks.by_name("dirt")
    tilemap = TileMap(content.blocks)

    def seconds(tool: ItemDef) -> float:
        tilemap.set(0, 0, dirt.id)
        # The first blow lands at once, so only the waits count.
        return (hits_to_break(tilemap, tool) - 1) * tool.spec.use_time

    shovel = seconds(content.items[f"{tier}_shovel"])
    pickaxe = seconds(content.items[f"{tier}_pickaxe"])
    assert shovel * 3 < pickaxe * 2


def test_lopper_is_made_for_leaves(content: Content) -> None:
    """A lopper cuts leaves in two snips; an axe still can, more slowly."""
    leaf = content.blocks.by_name("oak_leaf")
    lopper = content.items["copper_lopper"]
    axe = content.items["copper_axe"]
    tilemap = TileMap(content.blocks)
    tilemap.set(0, 0, leaf.id)
    by_lopper = hits_to_break(tilemap, lopper)
    assert by_lopper == LOPPER_SNIPS
    tilemap.set(0, 0, leaf.id)
    by_axe = hits_to_break(tilemap, axe)
    assert by_lopper * lopper.spec.use_time < by_axe * axe.spec.use_time
    # Loppers are no axes.
    assert tool_power(lopper, content.blocks.by_name("oak_log")) == 0


MAX_BLOWS = 10_000
"""A safety stop for the loops that hit a block until it gives."""
CACTUS_HAND_BLOWS = 2
"""Blows a bare hand needs on a cactus (durability 20, hand power 10)."""
MIN_CHECKED = 1000
"""Pairs of block and tool the speed test must have looked at."""
SLOW_SWING = 44
POWER = 7
STRONG = 50


type Blows = tuple[int, HitResult] | None


def blows_until_done(
    tilemap: TileMap, block: BlockDef, blow: Callable[[], Hit]
) -> Blows:
    """Hit a fresh block until it breaks or is trimmed.

    Returns:
        Blows: How many blows it took and how it ended, `None` if it never
        gave.

    """
    tilemap.damage.clear()
    tilemap.set(0, 0, block.id)
    for count in range(1, MAX_BLOWS):
        result = blow().result
        if result in {HitResult.BROKEN, HitResult.TRIMMED}:
            return count, result
    return None


def blows_with(tilemap: TileMap, block: BlockDef, tool: ItemDef) -> Blows:
    """Count the blows a tool needs, working like a hand if it does not suit.

    Returns:
        Blows: The blows and the outcome, `None` if nothing gave.

    """
    tilemap.damage.clear()
    tilemap.set(0, 0, block.id)
    if hit_tile(tilemap, 0, 0, tool).result is not HitResult.WRONG_TOOL:
        return blows_until_done(
            tilemap, block, lambda: hit_tile(tilemap, 0, 0, tool)
        )
    return blows_until_done(
        tilemap,
        block,
        lambda: hand_hit(tilemap, 0, 0, tool.spec.use_time),
    )


def test_a_tool_is_never_slower_than_a_hand(content: Content) -> None:
    """For every block and tool, the first to last blow takes no longer.

    The first blow lands at once, so the time is the blows after the first
    times the wait between them. A wooden axe on a cactus used to lose to
    bare hands (44 ticks a blow against 24). A tool that does not suit the
    block works like a hand, and must not be slower than one either.
    """
    tilemap = TileMap(content.blocks)
    checked = 0
    for block in content.blocks:
        hand = blows_until_done(
            tilemap, block, lambda: hand_hit(tilemap, 0, 0)
        )
        if hand is None:
            continue
        for tool in content.items:
            if not tool.is_tool:
                continue
            done = blows_with(tilemap, block, tool)
            assert done is not None, (block.name, tool.name)
            if done[1] is not hand[1]:
                continue  # Felling a leafy log is not what a hand does.
            tool_time = (done[0] - 1) * tool.spec.use_time
            hand_time = (hand[0] - 1) * HAND_USE_TICKS
            assert tool_time <= hand_time, (block.name, tool.name)
            checked += 1
    assert checked > MIN_CHECKED


def test_a_wooden_axe_fells_a_cactus_faster_than_a_hand(
    content: Content,
) -> None:
    """The reported case: a soft block and a slow tool."""
    tilemap = TileMap(content.blocks)
    cactus = content.blocks.by_name("cactus")
    axe = content.items["wooden_axe"]
    by_hand = blows_until_done(
        tilemap, cactus, lambda: hand_hit(tilemap, 0, 0)
    )
    assert by_hand == (CACTUS_HAND_BLOWS, HitResult.BROKEN)
    assert blows_with(tilemap, cactus, axe) == (1, HitResult.BROKEN)


def test_hard_blocks_keep_the_tool_tiers(content: Content) -> None:
    """The floor only matters where a hand could do the job."""
    stone = content.blocks.by_name("stone")
    assert stone.spec.hand_power == 0
    assert as_fast_as_hand(POWER, 0, stone.durability, SLOW_SWING) == POWER
    # A stronger tool keeps its own power.
    assert as_fast_as_hand(STRONG, 10, 20, SLOW_SWING) == STRONG


def test_a_tile_hit_and_left_alone_heals_after_a_while(
    tilemap: TileMap, items: ItemRegistry
) -> None:
    """Mining on after a pause keeps the damage; a long one lets it go."""
    idle = 100
    tilemap.set(0, 0, tilemap.blocks.id_of("stone"))
    hit_tile(tilemap, 0, 0, items["pick"])
    for _ in range(idle - 1):
        tilemap.heal_damage(idle)
    assert durability_fraction(tilemap, 0, 0) == pytest.approx(0.6)
    # The next blow, after a pause, adds to the damage that is still there.
    assert hit_tile(tilemap, 0, 0, items["pick"]).result is HitResult.DAMAGED
    assert durability_fraction(tilemap, 0, 0) == pytest.approx(0.2)
    for _ in range(idle):
        tilemap.heal_damage(idle)
    assert durability_fraction(tilemap, 0, 0) == pytest.approx(1.0)
    assert not tilemap.damage
