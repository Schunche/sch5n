# Copyright (c) 2026 Schunche
"""Obsidian: where water meets still lava, hard to break, and it drops."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.content import AIR
from sch5n.game.inventory import ItemStack
from sch5n.game.mining import tool_power
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.utility import path
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

FLOW_TICKS = 120
DIG_TICKS = 900
VARIANTS = 6
IRON_POWER = 50


def basin(content: Content) -> tuple[Game, TileMap]:
    """Make a stone floor under a game that stands far away.

    Returns:
        tuple[Game, TileMap]: The game and its map.

    """
    tiles = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    for x in range(-8, 9):
        tiles.set(x, 10, stone)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0.0, -400.0)))
    return game, tiles


def test_obsidian_has_art_and_text(content: Content) -> None:
    """Six textures, an item that places it, and a description."""
    block = content.blocks.by_name("obsidian")
    assert len(block.spec.textures) >= VARIANTS
    for texture in block.spec.textures:
        assert (path.TEXTURES_DIR / f"{texture}.png").is_file()
    item = content.items["obsidian"]
    assert item.spec.places == "obsidian"
    assert item.spec.description
    assert block.spec.drop == "obsidian"


def test_water_beside_still_lava_makes_obsidian(content: Content) -> None:
    """Lava that sits still and meets water is obsidian, with no cobble."""
    game, tiles = basin(content)
    lava = content.blocks.id_of("lava")
    water = content.blocks.id_of("water")
    tiles.set(0, 9, lava)
    game.fluids.active.clear()
    tiles.set(1, 9, water)
    for _ in range(FLOW_TICKS):
        game.tick(TickInput())
    assert tiles.get(0, 9) == content.blocks.id_of("obsidian")
    assert tiles.get(1, 9) == water


def test_water_falling_on_still_lava_makes_obsidian(content: Content) -> None:
    """Water poured over a pool of lava turns the pool it lands on to glass."""
    game, tiles = basin(content)
    lava = content.blocks.id_of("lava")
    water = content.blocks.id_of("water")
    tiles.set(0, 9, lava)
    tiles.set(0, 6, water)
    for _ in range(FLOW_TICKS):
        game.tick(TickInput())
    assert tiles.get(0, 9) == content.blocks.id_of("obsidian")


def test_running_lava_cools_to_cobblestone(content: Content) -> None:
    """Lava that is flowing when it meets the water makes plain rock."""
    game, tiles = basin(content)
    lava = content.blocks.id_of("lava")
    water = content.blocks.id_of("water")
    tiles.set(1, 9, water)
    game.fluids.active.clear()
    tiles.set(0, 6, lava)
    for _ in range(FLOW_TICKS):
        game.tick(TickInput())
    assert tiles.get(0, 9) == content.blocks.id_of("cobblestone")
    assert tiles.get(1, 9) == water


def test_obsidian_needs_an_iron_pickaxe_or_better(content: Content) -> None:
    """Weaker pickaxes cannot touch it; iron and up can."""
    block = content.blocks.by_name("obsidian")
    assert block.spec.min_power == IRON_POWER
    assert block.durability > content.blocks.by_name("platinum").durability
    for name, breaks in (
        ("wooden_pickaxe", False),
        ("stone_pickaxe", False),
        ("copper_pickaxe", False),
        ("lead_pickaxe", False),
        ("iron_pickaxe", True),
        ("gold_pickaxe", True),
        ("platinum_pickaxe", True),
    ):
        assert (tool_power(content.items[name], block) > 0) is breaks
    assert tool_power(content.items["iron_axe"], block) == 0
    assert tool_power(None, block) == 0


def dig(game: Game, tile: tuple[int, int]) -> int:
    """Dig at a tile until it breaks.

    Returns:
        int: Ticks it took, `DIG_TICKS` if it never did.

    """
    for tick in range(DIG_TICKS):
        game.tick(TickInput(use=True, target=tile))
        if game.tilemap.get(*tile) == AIR:
            return tick
    return DIG_TICKS


def test_digging_obsidian_gives_obsidian(content: Content) -> None:
    """An iron pickaxe breaks it, slower than stone, and it drops itself."""
    tiles = TileMap(content.blocks)
    dirt = content.blocks.id_of("dirt")
    for x in range(-8, 9):
        tiles.set(x, 10, dirt)
    tiles.set(2, 9, content.blocks.id_of("obsidian"))
    tiles.set(-2, 9, content.blocks.id_of("stone"))
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0.0, 0.0)))
    game.tick(TickInput())
    inventory = game.player.inventory
    for index in range(len(inventory)):
        inventory.slots[index] = None
    inventory.slots[inventory.selected] = ItemStack(
        content.items["stone_pickaxe"]
    )
    assert dig(game, (2, 9)) == DIG_TICKS  # too weak
    inventory.slots[inventory.selected] = ItemStack(
        content.items["iron_pickaxe"]
    )
    stone_ticks = dig(game, (-2, 9))
    obsidian_ticks = dig(game, (2, 9))
    assert stone_ticks < obsidian_ticks < DIG_TICKS
    for _ in range(300):
        game.tick(TickInput(move_x=1))  # Walks up: the magnet reaches little.
    held = [s for s in game.inventory if s and s.item.name == "obsidian"]
    assert sum(s.amount for s in held) == 1
