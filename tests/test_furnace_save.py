# Copyright (c) 2026 Schunche
"""A burning furnace keeps its fuel and progress through a save."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from sch5n.game.inventory import ItemStack
from sch5n.game.smelting import FUEL, INPUT, OUTPUT, Furnace
from sch5n.server.server import Server
from sch5n.world.save import load_world, world_path
from tests.test_server import SETUP, join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content
    from sch5n.game.session import Game

TILE = (2, 9)
ORE = "copper_ore"
ORES = 3
FUEL_ITEM = "stick"
STARTED = 40
"""Ticks the furnace works before the world is saved."""


def lit_server(content: Content, name: str = "forge") -> Server:
    """Build a server with a furnace at `TILE` that has been burning a while.

    Returns:
        Server: The server; the ore is in, the last piece of fuel is lit.

    """
    tilemap = flat_world(content)
    tilemap.set(*TILE, content.blocks.id_of("furnace"))
    server = Server(content, tilemap, SETUP, name=name)
    slots = server.game.chest_at(*TILE)
    assert slots is not None
    slots.slots[INPUT] = ItemStack(content.items[ORE], ORES)
    slots.slots[FUEL] = ItemStack(content.items[FUEL_ITEM], 1)
    step(server, [], STARTED)
    return server


def block_name(game: Game, content: Content) -> str:
    """Name the block of the furnace.

    Returns:
        str: Its block name.

    """
    block = content.blocks.get(game.tilemap.get(*TILE))
    assert block is not None
    return block.name


def finish(server: Server, ticks: int) -> list[int]:
    """Run on and tell how much ore, fuel and ingots the furnace has.

    Returns:
        list[int]: Ore, fuel and output amounts.

    """
    step(server, [], ticks)
    slots = server.game.chest_at(*TILE)
    assert slots is not None
    return [
        0 if (stack := slots.slots[slot]) is None else stack.amount
        for slot in (INPUT, FUEL, OUTPUT)
    ]


def reload(
    content: Content, server: Server, tmp_path: Path
) -> tuple[Server, Furnace | None]:
    """Save a server's world and start another one from the file.

    Returns:
        tuple[Server, Furnace | None]: The new server, and the saved fire.

    """
    path = world_path(tmp_path, server.name)
    server.save(path)
    world = load_world(path, content)
    again = Server(
        content,
        world.tilemap,
        SETUP,
        name=server.name,
        inventories=world.inventories,
        chests=world.chests,
        furnaces=world.furnaces,
    )
    return again, world.furnaces.get(TILE)


def test_a_burning_furnace_goes_on_after_a_load(
    content: Content, tmp_path: Path
) -> None:
    """Fuel left and progress are the same, so the ore is done on time."""
    straight = lit_server(content)
    fire = straight.game.furnaces[TILE]
    assert fire.burning > 0
    assert fire.progress > 0
    burning, progress = fire.burning, fire.progress

    again, saved = reload(content, lit_server(content), tmp_path)
    assert saved == fire
    assert again.game.furnaces[TILE] == fire
    assert (again.game.furnaces[TILE].burning, progress) == (burning, progress)

    # The last stick burned: only the saved fire keeps it going, and the
    # furnace never goes cold on the way.
    for _ in range(burning - 1):
        step(straight, [])
        step(again, [])
        assert block_name(again.game, content) == "furnace_lit"
    assert finish(straight, 0) == finish(again, 0)


def test_the_last_fuel_is_not_lost_with_the_save(
    content: Content, tmp_path: Path
) -> None:
    """Without the saved fire the half done ore would restart cold."""
    server = lit_server(content)
    slots = server.game.chest_at(*TILE)
    assert slots is not None
    assert slots.slots[FUEL] is None
    again, _ = reload(content, server, tmp_path)
    assert finish(again, STARTED) == finish(server, STARTED)


def test_the_lit_picture_follows_the_fire_after_a_load(
    content: Content, tmp_path: Path
) -> None:
    """Burning shows the lit furnace at once; a spent one goes cold."""
    server = lit_server(content)
    assert block_name(server.game, content) == "furnace_lit"
    again, _ = reload(content, server, tmp_path)
    step(again, [])
    assert block_name(again.game, content) == "furnace_lit"
    slots = again.game.chest_at(*TILE)
    assert slots is not None
    slots.slots[INPUT] = None
    step(again, [], again.game.furnaces[TILE].burning + 2)
    assert block_name(again.game, content) == "furnace"
    again, saved = reload(content, again, tmp_path)
    assert saved is None
    step(again, [])
    assert block_name(again.game, content) == "furnace"


def test_a_client_sees_the_burning_furnace_after_a_load(
    content: Content, tmp_path: Path
) -> None:
    """A player joining the loaded world gets the lit furnace and its fire."""
    again, _ = reload(content, lit_server(content), tmp_path)
    alice = join(again, content)
    step(again, [alice], 3)
    assert alice.world is not None
    block = content.blocks.get(alice.world.tilemap.get(*TILE))
    assert block is not None
    assert block.name == "furnace_lit"
    assert again.game.furnaces[TILE].burning > 0


def test_a_world_saved_before_has_no_fires_to_load(
    content: Content, tmp_path: Path
) -> None:
    """The field is optional, and odd entries in it are skipped."""
    server = lit_server(content)
    path = world_path(tmp_path, server.name)
    server.save(path)
    data = json.loads(path.read_text())
    assert list(data["furnaces"]) == [f"{TILE[0]};{TILE[1]}"]
    del data["furnaces"]
    path.write_text(json.dumps(data))
    assert load_world(path, content).furnaces == {}
    data["furnaces"] = {
        "2;9": {"burning": "lots", "progress": -4},
        "x;1": {"burning": 5},
        "3;9": 7,
    }
    path.write_text(json.dumps(data))
    fires = load_world(path, content).furnaces
    assert fires == {TILE: Furnace()}


def test_a_removed_furnace_is_not_saved(content: Content) -> None:
    """A fire whose furnace is gone leaves nothing in the world file."""
    server = lit_server(content)
    server.game.tilemap.set(*TILE, 0)
    assert server.game.furnace_fires() == {}
