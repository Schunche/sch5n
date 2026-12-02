# Copyright (c) 2026 Schunche
"""Creative mode: no harm, endless blocks, instant breaking, the palette."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from sch5n.client.item_palette import ItemPalette
from sch5n.client.style import Style
from sch5n.client.ui import InventoryLayout
from sch5n.game.config import GameMode
from sch5n.game.content import AIR, load_ui
from sch5n.game.inventory import ItemStack
from sch5n.game.mobs import KINDS
from sch5n.game.session import SMASH_TICKS, Game, GameSetup, TickInput
from sch5n.game.vitals import MAX_HEALTH, MAX_HUNGER
from sch5n.i18n import set_language
from sch5n.net.client import SessionState
from sch5n.net.protocol import (
    InventoryAction,
    InventoryMessage,
    Welcome,
    decode_server_message,
    encode,
)
from sch5n.server.server import Server
from sch5n.utility import path
from sch5n.world.save import (
    World,
    list_worlds,
    load_world,
    save_world,
    world_path,
)
from tests.test_mobs import GROUND, TILE, add_slime, make_game
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content

SLOT = 2
EMPTY = 8
"""A hotbar slot with nothing in it."""
STACK = 3
BREAK_TICKS = 60
WALK_TICKS = 30
FALL_TILES = 20
PALETTE_AREA = (400.0, 20.0, 900.0, 700.0)
UI_PIXEL = 4
ROCK = (1, GROUND // TILE - 1)
"""A tile above the ground of the flat world."""


def creative(content: Content) -> Game:
    """Start a creative game on flat ground.

    Returns:
        Game: The game.

    """
    return make_game(content, GameMode.CREATIVE)


def creative_server(content: Content) -> Server:
    """Start a server for a creative world.

    Returns:
        Server: The server, with nobody on it.

    """
    return Server(
        content,
        flat_world(content),
        GameSetup(seed=1, spawn=(0, 0), mode=GameMode.CREATIVE),
        name="test",
    )


def test_the_mode_is_saved_and_loaded(
    tmp_path: Path, content: Content
) -> None:
    """A creative world comes back creative, and is listed as such."""
    file = world_path(tmp_path, "Free")
    save_world(file, "Free", flat_world(content), {}, mode=GameMode.CREATIVE)
    assert load_world(file, content).mode is GameMode.CREATIVE
    assert [w.mode for w in list_worlds(tmp_path)] == [GameMode.CREATIVE]


def test_old_worlds_load_as_survival(tmp_path: Path, content: Content) -> None:
    """A save without a mode, or with a strange one, is survival."""
    file = world_path(tmp_path, "old")
    save_world(file, "old", flat_world(content), {})
    data = json.loads(file.read_text(encoding="utf-8"))
    del data["mode"]
    file.write_text(json.dumps(data), encoding="utf-8")
    assert load_world(file, content).mode is GameMode.SURVIVAL
    assert list_worlds(tmp_path)[0].mode is GameMode.SURVIVAL
    data["mode"] = "hardcore"
    file.write_text(json.dumps(data), encoding="utf-8")
    assert load_world(file, content).mode is GameMode.SURVIVAL


def test_the_command_line_may_override_the_mode(content: Content) -> None:
    """Playing in a mode other than survival wins over the world's own."""
    world = World("w", flat_world(content), {}, mode=GameMode.CREATIVE)
    assert world.play_mode(GameMode.SURVIVAL) is GameMode.CREATIVE
    assert world.play_mode(GameMode.ADMIN) is GameMode.ADMIN


def test_the_server_saves_the_worlds_own_mode(
    tmp_path: Path, content: Content
) -> None:
    """An override for one session is not written into the save."""
    server = Server(
        content,
        flat_world(content),
        GameSetup(mode=GameMode.ADMIN),
        name="w",
    )
    server.saved_mode = GameMode.CREATIVE
    file = world_path(tmp_path, "w")
    server.save(file)
    assert load_world(file, content).mode is GameMode.CREATIVE


def test_creative_players_take_no_harm(content: Content) -> None:
    """Touches, falls and hunger do nothing."""
    game = creative(content)
    player = game.player
    add_slime(game, player.body.x)
    game.hurt_player(player, 5, "was slain")
    game.tick(TickInput())
    assert player.vitals.health == MAX_HEALTH
    player.vitals.hunger = 0
    game.tick(TickInput())
    assert player.vitals.hunger == MAX_HUNGER
    player.body.y -= FALL_TILES * TILE
    for _ in range(WALK_TICKS * 3):
        game.tick(TickInput())
    assert player.vitals.health == MAX_HEALTH


def test_hostile_creatures_leave_creative_players_alone(
    content: Content,
) -> None:
    """Hostile creatures take no notice of a creative player."""
    game = creative(content)
    slime = add_slime(game, game.player.body.x + 6 * TILE)
    assert game.ignores(slime, game.player)
    assert not game.ignores(slime, None)
    slime.tamed = True
    assert not game.ignores(slime, game.player)
    survival = make_game(content)
    assert not survival.ignores(
        add_slime(survival, survival.player.body.x), survival.player
    )
    assert KINDS["slime"].damage > 0


def test_endless_blocks(content: Content) -> None:
    """Placing a block does not use it up."""
    game = creative(content)
    assert game.inventory.endless
    game.inventory.slots[SLOT] = ItemStack(content.items["dirt_block"], STACK)
    game.inventory.select(SLOT)
    for _ in range(40):
        game.tick(TickInput(place=True, target=(3, 9)))
    assert game.tilemap.get(3, 9) == content.blocks.id_of("dirt")
    held = game.inventory[SLOT]
    assert held is not None
    assert held.amount == STACK


def test_survival_does_not_get_endless_blocks(content: Content) -> None:
    """The endless stacks are for creative only."""
    assert not make_game(content).inventory.endless


def test_breaking_is_instant(content: Content) -> None:
    """Bare hands break stone at once, and tools do not wear."""
    game = creative(content)
    stone = content.blocks.id_of("stone")
    game.tilemap.set(*ROCK, stone)
    game.inventory.select(EMPTY)
    for _ in range(SMASH_TICKS + 1):
        game.tick(TickInput(use=True, target=ROCK))
    assert game.tilemap.get(*ROCK) == AIR
    pick = ItemStack(content.items["iron_pickaxe"])
    game.inventory.slots[SLOT] = pick
    game.tilemap.set(*ROCK, stone)
    for _ in range(BREAK_TICKS):
        game.tick(TickInput(use=True, target=ROCK))
    assert game.tilemap.get(*ROCK) == AIR
    assert pick.wear == 0


def test_survival_does_not_break_stone_by_hand(content: Content) -> None:
    """Only creative smashes any block with an empty hand."""
    game = make_game(content)
    stone = content.blocks.id_of("stone")
    game.tilemap.set(*ROCK, stone)
    game.inventory.select(EMPTY)
    for _ in range(BREAK_TICKS):
        game.tick(TickInput(use=True, target=ROCK))
    assert game.tilemap.get(*ROCK) == stone


def test_the_palette_gives_full_stacks_in_creative(content: Content) -> None:
    """Asking for an item puts a full stack on the cursor."""
    server = creative_server(content)
    session = join(server, content)
    session.inventory(InventoryAction.TAKE_ITEM, item="dirt_block")
    step(server, [session], 2)
    assert session.world is not None
    cursor = session.world.inventory.cursor
    assert cursor is not None
    assert cursor.item.name == "dirt_block"
    assert cursor.amount == content.items["dirt_block"].spec.max_stack


def test_the_palette_is_refused_in_survival(content: Content) -> None:
    """The server ignores the request outside creative worlds."""
    server = Server(content, flat_world(content), GameSetup(seed=1), name="t")
    session = join(server, content)
    session.inventory(InventoryAction.TAKE_ITEM, item="dirt_block")
    step(server, [session], 2)
    assert session.world is not None
    assert session.world.inventory.cursor is None
    assert session.state is SessionState.PLAYING


def test_an_unknown_palette_item_sends_the_client_away(
    content: Content,
) -> None:
    """Only real items may be asked for."""
    server = creative_server(content)
    session = join(server, content)
    session.inventory(InventoryAction.TAKE_ITEM, item="laser")
    step(server, [session], 2)
    assert session.state is SessionState.CLOSED


def test_the_message_carries_the_item_name() -> None:
    """The wire form of the request names the item."""
    message = InventoryMessage(action=InventoryAction.TAKE_ITEM, item="stick")
    again = InventoryMessage.model_validate_json(message.model_dump_json())
    assert again.item == "stick"


def test_the_welcome_carries_the_mode(content: Content) -> None:
    """Clients learn the mode from the server, not from their own option."""
    server = creative_server(content)
    session = join(server, content)
    assert session.world is not None
    assert session.world.mode is GameMode.CREATIVE
    assert session.world.inventory.endless
    player = session.world.player
    assert player is not None
    assert player.mode is GameMode.CREATIVE
    plain = Welcome(player_id=0, server_name="x", chunks=[])
    assert plain.mode is GameMode.SURVIVAL
    sent = Welcome(
        player_id=0, server_name="x", chunks=[], mode=GameMode.CREATIVE
    )
    again = decode_server_message(encode(sent))
    assert isinstance(again, Welcome)
    assert again.mode is GameMode.CREATIVE


def test_the_palette_lists_every_item_and_searches(content: Content) -> None:
    """Typing narrows the grid; the frame fits the free area."""
    config = load_ui(path.DATA_DIR)
    style = Style(config, config.default_theme)
    palette = ItemPalette(content)
    assert len(palette.items) == len(list(content.items))
    palette.place(
        InventoryLayout.create(10, 40, style, UI_PIXEL), PALETTE_AREA
    )
    assert palette.grid is not None
    assert palette.frame.right <= PALETTE_AREA[2]
    assert palette.frame.bottom <= PALETTE_AREA[3]
    palette.search.text = "pickaxe"
    palette.refresh()
    assert palette.shown
    assert all("pickaxe" in item.name for item in palette.shown)
    assert palette.grid is not None
    first = palette.grid.slot_rect(0).center
    assert palette.item_at(first) is palette.shown[0]
    palette.search.text = "zzzzz"
    palette.refresh()
    assert not palette.shown
    assert palette.item_at(first) is None


def test_the_palette_searches_in_both_languages(content: Content) -> None:
    """A Hungarian name finds its item, with or without the accents."""
    palette = ItemPalette(content)
    set_language("hu")
    for query in ("tölgy deszka", "tolgy deszka"):
        palette.search.text = query
        palette.refresh()
        assert [item.name for item in palette.shown] == ["oak_planks"]
    palette.search.text = "oak planks"
    palette.refresh()
    assert [item.name for item in palette.shown] == ["oak_planks"]
    set_language("en")
    palette.search.text = "OAK  planks"
    palette.refresh()
    assert [item.name for item in palette.shown] == ["oak_planks"]


def test_the_palette_search_ignores_apostrophes(content: Content) -> None:
    """The search finds the Mason's Table as masons, and the Bird's Nest."""
    palette = ItemPalette(content)
    for query in ("masons", "mason's", "birds nest"):
        palette.search.text = query
        palette.refresh()
        assert palette.shown, query
    assert [item.name for item in palette.shown] == ["bird_nest"]


def test_the_palette_groups_by_kind_not_by_a_name_prefix(
    content: Content,
) -> None:
    """Hoes sit with the tools; blocks do not start with wood and stone."""
    names = [item.name for item in ItemPalette(content).items]
    assert names.index("iron_hoe") < names.index("wooden_sword")
    assert names.index("iron_hoe") < names.index("copper_ingot")
    assert names.index("acacia_log") < names.index("stone_block")
    assert names.index("cloth_block") < names.index("wooden_door")


@pytest.mark.parametrize(
    ("item", "target"),
    [
        ("water_bucket", (3, 9)),
        ("lava_bucket", (3, 9)),
        ("swiftness_potion", None),
    ],
)
def test_using_an_item_leaves_no_empty_bottles(
    content: Content, item: str, target: tuple[int, int] | None
) -> None:
    """Pouring or drinking in creative leaves no bucket or bottle behind."""
    game = creative(content)
    game.inventory.slots[SLOT] = ItemStack(content.items[item])
    game.inventory.select(SLOT)
    for _ in range(BREAK_TICKS * 2):
        game.tick(TickInput(use=True, place=True, target=target))
    names = [s.item.name for s in game.inventory.slots if s]
    assert "bucket" not in names
    assert "glass_bottle" not in names
    held = game.inventory[SLOT]
    assert held is not None
    assert held.item.name == item


def test_survival_still_gets_the_empty_bucket(content: Content) -> None:
    """The leftover is only skipped for endless stacks."""
    game = make_game(content)
    game.inventory.slots[SLOT] = ItemStack(content.items["water_bucket"])
    game.inventory.select(SLOT)
    for _ in range(BREAK_TICKS):
        game.tick(TickInput(use=True, place=True, target=(3, 9)))
    held = game.inventory[SLOT]
    assert held is not None
    assert held.item.name == "bucket"
