# Copyright (c) 2026 Schunche
"""Climbing claws: wall sliding and wall jumping have to be earned."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client.hints import CLAWS, pick
from sch5n.game.config import GameConfig, GameMode
from sch5n.game.crafting import crafted
from sch5n.game.inventory import ARMOR_PARTS, Inventory, ItemStack
from sch5n.game.player import Action, Player
from sch5n.game.session import TickInput
from sch5n.server.server import Server
from sch5n.world.save import inventory_from_json, inventory_to_json
from tests.test_hints import situation
from tests.test_server import SETUP, join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.world.tilemap import TileMap

CONFIG = GameConfig()
WALL = 3
"""Tile column of the wall."""
ACCESSORY = ARMOR_PARTS.index("accessory")
FALL_TICKS = 30
WALL_ROWS = range(-20, 20)


def make_player(
    content: Content,
    *,
    claws: bool,
    mode: GameMode = GameMode.SURVIVAL,
) -> Player:
    """Make a player next to the wall, wearing the claws or not.

    Returns:
        Player: The player, high in the air left of the wall.

    """
    inventory = Inventory(10)
    if claws:
        inventory.armor[ACCESSORY] = ItemStack(content.items["climbing_claws"])
    width = CONFIG.player.size[0]
    return Player(CONFIG, inventory, (WALL * 32 - width - 1, 0), mode)


def build_wall(tilemap: TileMap) -> None:
    """Build a tall stone wall."""
    stone = tilemap.blocks.id_of("stone")
    for y in WALL_ROWS:
        tilemap.set(WALL, y, stone)


def fall_against_wall(tilemap: TileMap, player: Player) -> None:
    """Let a player fall along the wall, pushing against it."""
    for _ in range(FALL_TICKS):
        player.tick(tilemap, 1)


def test_no_wall_slide_or_jump_without_claws(
    tilemap: TileMap, content: Content
) -> None:
    """A bare player drops past the wall and cannot push off it."""
    build_wall(tilemap)
    player = make_player(content, claws=False)
    fall_against_wall(tilemap, player)
    assert not player.wall_slide
    assert player.wall_touch
    assert player.action is not Action.WALL_SLIDE
    assert player.body.vy > CONFIG.player.wall_slide_speed
    vy = player.body.vy
    assert not player.jump()
    assert player.body.vy == vy
    assert player.body.vx >= 0  # Not pushed away from the wall.


def test_claws_slide_and_wall_jump(tilemap: TileMap, content: Content) -> None:
    """Wearing the claws gives the slide and the jump off the wall."""
    build_wall(tilemap)
    player = make_player(content, claws=True)
    fall_against_wall(tilemap, player)
    assert player.wall_slide
    assert player.action is Action.WALL_SLIDE
    assert player.body.vy <= CONFIG.player.wall_slide_speed
    assert player.jump()
    assert player.body.vx < 0
    assert player.body.vy == -CONFIG.player.wall_jump_velocity[1]


def test_taking_the_claws_off_takes_the_grip(
    tilemap: TileMap, content: Content
) -> None:
    """The ability follows what is worn, tick by tick."""
    build_wall(tilemap)
    player = make_player(content, claws=True)
    fall_against_wall(tilemap, player)
    assert player.wall_slide
    player.inventory.armor[ACCESSORY] = None
    player.tick(tilemap, 1)
    assert not player.wall_slide


def test_admins_keep_their_wall_jump(
    tilemap: TileMap, content: Content
) -> None:
    """Admin mode needs no claws."""
    build_wall(tilemap)
    player = make_player(content, claws=False, mode=GameMode.ADMIN)
    fall_against_wall(tilemap, player)
    assert player.wall_slide
    assert player.jump()
    assert player.body.vx < 0


def test_claws_go_only_into_the_accessory_slot(content: Content) -> None:
    """They do not fit a boots slot, and shift click wears them."""
    inventory = Inventory(10)
    inventory.cursor = ItemStack(content.items["climbing_claws"])
    inventory.armor_click(ARMOR_PARTS.index("feet"))
    assert not any(inventory.armor)
    inventory.armor_click(ACCESSORY)
    assert inventory.armor[ACCESSORY] is not None
    assert inventory.wall_climb
    assert inventory.defense == 0

    other = Inventory(10)
    other.slots[0] = ItemStack(content.items["climbing_claws"])
    other.quick_move(0)
    assert other.armor[ACCESSORY] is not None


def test_claws_are_saved_and_old_saves_load(content: Content) -> None:
    """The accessory slot is kept; a save with four slots still loads."""
    inventory = Inventory(10)
    inventory.armor[ACCESSORY] = ItemStack(content.items["climbing_claws"])
    data = inventory_to_json(inventory)
    again = inventory_from_json(data, content.items, 10)
    assert again.wall_climb
    armor = data["armor"]
    assert isinstance(armor, list)
    del armor[ACCESSORY:]
    old = inventory_from_json(data, content.items, 10)
    assert not old.wall_climb


def test_claws_are_crafted_from_iron_and_leather(content: Content) -> None:
    """Two iron ingots and two leather make the claws."""
    inventory = Inventory(10)
    inventory.stations = frozenset({"smithy"})
    for index, name in enumerate((
        "iron_ingot",
        "leather",
        "iron_ingot",
        "leather",
    )):
        inventory.crafting[index] = ItemStack(content.items[name])
    result = crafted(inventory, content)
    assert result is not None
    assert result.item.name == "climbing_claws"


def test_the_tip_mentions_the_claws() -> None:
    """Pressing against a wall without a grip shows the tip, once calm."""
    assert pick(situation()) is None
    assert pick(situation(walled=True)) is CLAWS


def test_prediction_matches_the_server_with_and_without_claws(
    content: Content,
) -> None:
    """The client predicts wall slides and jumps exactly like the server."""
    tilemap = flat_world(content)
    stone = content.blocks.id_of("stone")
    for y in range(-30, 10):
        tilemap.set(WALL, y, stone)
    server = Server(content, tilemap, SETUP, name="test")
    alice = join(server, content)
    assert alice.world is not None
    theirs = next(iter(server.game.players.values()))
    step(server, [alice], 5)
    mine = alice.world.player
    assert mine is not None
    for claws in (False, True, False):
        theirs.inventory.armor[ACCESSORY] = (
            ItemStack(content.items["climbing_claws"]) if claws else None
        )
        theirs.body.x = WALL * 32 - theirs.body.w - 1
        theirs.body.y = -400.0
        theirs.body.vx = theirs.body.vy = 0.0
        theirs.jump_buffer = mine.jump_buffer = 0
        step(server, [alice], 2)  # The client takes in the new place.
        assert mine.can_wall_climb == claws
        for _ in range(FALL_TICKS):
            alice.send_input(TickInput(move_x=1))
            step(server, [alice])
        assert mine.wall_slide == theirs.wall_slide == claws
        alice.send_input(TickInput(move_x=1, jump=True, jump_held=True))
        step(server, [alice])
        assert (mine.body.x, mine.body.y) == (theirs.body.x, theirs.body.y)
        assert (mine.body.vx, mine.body.vy) == (theirs.body.vx, theirs.body.vy)
        assert (mine.body.vx < 0) == claws


def test_a_one_block_step_is_no_reason_for_the_tip(
    tilemap: TileMap, content: Content
) -> None:
    """Pressing against a step the jump clears is not 'a wall'."""
    stone = tilemap.blocks.id_of("stone")
    tilemap.set(WALL, 0, stone)
    player = make_player(content, claws=False)
    player.body.y = -CONFIG.tile_size * 0.5
    player.air_time = 99
    player.tick(tilemap, 1)
    assert not player.wall_high
    build_wall(tilemap)
    player = make_player(content, claws=False)
    fall_against_wall(tilemap, player)
    assert player.wall_high
