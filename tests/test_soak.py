# Copyright (c) 2026 Schunche
"""Things a long scripted session turned up: stuck players, mobs, items."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.content import AIR
from sch5n.game.floating_item import FloatingItem
from sch5n.game.inventory import ItemStack
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import (
    DAMAGE_HEAL_SECONDS,
    TRAPPED_EVERY,
    TRAPPED_LOOKS,
    Game,
    GameSetup,
    TickInput,
)
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import TileMap
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content

TILE = 32
GROUND = 10
"""Top row of `flat_world`."""
PLACE_TICKS = 60
"""Long enough to place one block."""
SEEDS = (1, 2, 3)
BUILT_ROWS = 4
"""Rows of blocks piled on the ground of the spawn column."""


def hold(game: Game, content: Content, item: str) -> None:
    """Hold a stack of an item."""
    game.inventory.slots[4] = ItemStack(content.items[item], 5)
    game.inventory.select(4)


def terrain_game(content: Content, seed: int) -> Game:
    """Start a game on generated terrain, with the player at rest.

    Returns:
        Game: The game.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, seed)
    return Game(content, tilemap, GameSetup(seed=seed, spawn=(0.0, 0.0)))


def has_room(game: Game) -> bool:
    """Tell whether the first player's body is clear of solid blocks.

    Returns:
        bool: True when nothing solid is in the body.

    """
    body = game.player.body
    return not game.tilemap.any_solid(
        int(body.x // TILE),
        int(body.y // TILE),
        int((body.x + body.w - 1) // TILE) + 1,
        int((body.y + body.h - 1) // TILE) + 1,
    )


def test_a_solid_block_is_not_built_into_a_creature(
    content: Content,
) -> None:
    """A creature in the way keeps a block from going up; a torch may."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    tile = (4, GROUND - 1)
    kind = KINDS["zombie"]
    mob = Mob(kind, (tile[0] * TILE, GROUND * TILE - kind.size[1]))
    game.mobs[1] = mob
    hold(game, content, "dirt_block")
    for _ in range(PLACE_TICKS):
        # The creature stays where it is, as it would standing still.
        mob.body.x, mob.body.y = tile[0] * TILE, GROUND * TILE - kind.size[1]
        game.tick(TickInput(place=True, target=tile))
    assert game.tilemap.get(*tile) == AIR
    hold(game, content, "torch")
    for _ in range(PLACE_TICKS):
        mob.body.x, mob.body.y = tile[0] * TILE, GROUND * TILE - kind.size[1]
        game.tick(TickInput(place=True, target=tile))
    assert game.tilemap.get(*tile) != AIR


def test_dropped_items_are_set_on_top_of_a_block_built_on_them(
    content: Content,
) -> None:
    """An item under a new block ends up on it, not inside it."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    tile = (4, GROUND - 1)
    # Its owner's magnet leaves it be for a while.
    item = FloatingItem(
        ItemStack(content.items["stick"]),
        (tile[0] * TILE, tile[1] * TILE),
        game.player,
    )
    game.floating_items.append(item)
    hold(game, content, "dirt_block")
    for _ in range(PLACE_TICKS):
        game.tick(TickInput(place=True, target=tile))
    assert game.tilemap.get(*tile) != AIR
    assert item in game.floating_items
    assert item.body.y + item.body.h <= tile[1] * TILE


def test_an_item_left_inside_rock_rises_out(content: Content) -> None:
    """A magnet may let go of an item in the ground; it is not lost there."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    item = FloatingItem(
        ItemStack(content.items["torch"]), (20 * TILE, (GROUND + 2) * TILE)
    )
    game.floating_items.append(item)
    for _ in range(PLACE_TICKS):
        game.tick(TickInput())
    assert item in game.floating_items
    assert item.body.y + item.body.h <= GROUND * TILE


def test_respawn_climbs_out_of_what_was_built_on_the_ground(
    content: Content,
) -> None:
    """The terrain knows nothing of a house built on the spawn column."""
    for seed in SEEDS:
        game = terrain_game(content, seed)
        player = game.player
        column = int(player.body.center[0] // TILE)
        surface = game.tilemap.terrain.surface(column)  # type: ignore[union-attr]
        stone = content.blocks.id_of("stone")
        for x in range(column - 3, column + 4):
            for y in range(surface - BUILT_ROWS, surface):
                game.tilemap.set(x, y, stone)
        game._respawn(player)  # ruff: ignore[private-member-access]
        assert has_room(game), seed
        assert player.body.y + player.body.h <= (surface - BUILT_ROWS) * TILE


def test_a_walled_in_bed_does_not_bury_the_player(
    content: Content,
) -> None:
    """With no room to stand over the bed, the player spawns elsewhere."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    player = game.player
    spot = (2, GROUND - 1)
    game.tilemap.set(*spot, content.blocks.id_of("bed"))
    assert game.sleep_in(player, spot)
    game.tilemap.set(spot[0], spot[1] - 1, content.blocks.id_of("stone"))
    game._respawn(player)  # ruff: ignore[private-member-access]
    assert has_room(game)
    assert int(player.body.center[0] // TILE) != spot[0]


def test_holding_the_button_breaks_a_tile_before_it_can_heal(
    content: Content,
) -> None:
    """Damage fades only for tiles left alone: mining on keeps it all."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    tile = (3, GROUND)
    hold(game, content, "iron_pickaxe")
    stone = content.blocks.id_of("stone")
    game.tilemap.set(*tile, stone)
    hurt = False
    for _ in range(DAMAGE_HEAL_SECONDS * game.config.tick_rate):
        game.tick(TickInput(use=True, target=tile))
        hurt = hurt or tile in game.tilemap.damage
        if game.tilemap.get(*tile) == AIR:
            break
    assert hurt
    assert game.tilemap.get(*tile) == AIR
    # A tile hit once and left alone is whole again after the wait.
    other = (4, GROUND)
    game.tilemap.set(*other, stone)
    game.tilemap.hurt(*other, 1)
    for _ in range(DAMAGE_HEAL_SECONDS * game.config.tick_rate + 1):
        game.tick(TickInput())
    assert not game.tilemap.damage


def bury(game: Game, content: Content, rows: int) -> list[tuple[int, int]]:
    """Set stone into the tiles of the player's body, to `rows` tiles up.

    Returns:
        list[tuple[int, int]]: The tiles set.

    """
    body = game.player.body
    stone = content.blocks.id_of("stone")
    column = int(body.center[0] // TILE)
    top = int(body.y // TILE)
    tiles = [(column, y) for y in range(top - rows, top + 2)]
    for tile in tiles:
        game.tilemap.set(*tile, stone)
    return tiles


def test_a_player_stuck_inside_blocks_is_lifted_out(content: Content) -> None:
    """A block that fell on a player, then a step, can leave it in rock."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    for _ in range(PLACE_TICKS):
        game.tick(TickInput())
    assert has_room(game)
    bury(game, content, 2)
    assert not has_room(game)
    for _ in range(TRAPPED_EVERY * (TRAPPED_LOOKS + 1)):
        game.tick(TickInput())
    assert has_room(game)
    assert game.player.body.y + game.player.body.h <= GROUND * TILE


def test_a_block_only_passing_through_a_player_does_not_lift_it(
    content: Content,
) -> None:
    """Blocks gone again before the third look leave the player alone."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    for _ in range(PLACE_TICKS):
        game.tick(TickInput())
    y = game.player.body.y
    tiles = bury(game, content, 0)
    for _ in range(TRAPPED_EVERY * (TRAPPED_LOOKS - 1)):
        game.tick(TickInput())
    for tile in tiles:
        game.tilemap.set(*tile, AIR)
    for _ in range(TRAPPED_EVERY * 3):
        game.tick(TickInput())
    assert game.player.body.y >= y
