# Copyright (c) 2026 Schunche
"""Streamed world generation: chunks appear as players walk."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.session import Game, GameSetup
from sch5n.net.protocol import decode_chunks, encode_chunks
from sch5n.world.save import World, load_world, save_world
from sch5n.world.terrain import BASE, Terrain
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content
    from sch5n.net.client import ClientSession
    from sch5n.server.server import Server

SEED = 11
NIGHT_TICKS = 1500


def streamed(content: Content, seed: int = 7) -> TileMap:
    """Make a map with terrain of this seed and nothing made yet.

    Returns:
        TileMap: The map.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, seed)
    return tilemap


def test_chunks_follow_the_player(content: Content) -> None:
    """Walking far makes new chunks; staying makes none."""
    tilemap = streamed(content)
    game = Game(content, tilemap, GameSetup())
    before = len(tilemap.generated)
    assert before > 0
    game.tick({})
    assert len(tilemap.generated) == before
    game.player.body.x += 40 * 32
    game.tick({})
    assert len(tilemap.generated) > before


def test_player_spawns_on_the_ground(content: Content) -> None:
    """The spawn column's surface is where the player stands."""
    tilemap = streamed(content)
    game = Game(content, tilemap, GameSetup())
    for _ in range(30):
        game.tick({})
    body = game.player.body
    assert tilemap.is_solid(
        int(body.center[0] // 32), int((body.y + body.h) // 32)
    )


def test_order_does_not_matter(content: Content) -> None:
    """A chunk is the same whichever chunk was made first."""
    a, b = streamed(content), streamed(content)
    a.ensure(0, 0)
    a.ensure(5, 0)
    b.ensure(5, 0)
    b.ensure(0, 0)
    assert (a.region(0, 0, 32, 32) == b.region(0, 0, 32, 32)).all()
    assert (a.region(160, 0, 192, 32) == b.region(160, 0, 192, 32)).all()


def test_emptied_chunks_stay_empty(content: Content) -> None:
    """Digging a chunk empty does not make it grow back."""
    tilemap = streamed(content)
    tilemap.ensure(0, 3)
    for x, y, _block, _variant in list(tilemap.iter_tiles()):
        tilemap.set(x, y, 0)
    tilemap.chunks.clear()
    tilemap.ensure(0, 3)
    assert (0, 3) not in tilemap.chunks


def test_edits_survive_saving(content: Content, tmp_path: Path) -> None:
    """A saved streamed world loads with its edits and its seed."""
    tilemap = streamed(content, seed=SEED)
    tilemap.ensure_area(0, 0, 64, 64)
    stone = content.blocks.id_of("stone")
    tilemap.set(3, 20, stone, 0)
    tilemap.set(4, 20, 0)
    path = tmp_path / "w.json"
    save_world(path, "w", tilemap, {})
    loaded: World = load_world(path, content)
    assert loaded.tilemap.terrain is not None
    assert loaded.tilemap.terrain.seed == SEED
    assert loaded.tilemap.get(3, 20) == stone
    assert loaded.tilemap.get(4, 20) == 0
    assert loaded.tilemap.generated == tilemap.generated
    assert (
        loaded.tilemap.region(0, 0, 64, 64) == tilemap.region(0, 0, 64, 64)
    ).all()


def test_fresh_chunks_reach_clients(content: Content) -> None:
    """Chunks made while `fresh` is a list can be sent on."""
    tilemap = streamed(content)
    tilemap.fresh = []
    tilemap.ensure(2, 1)
    assert tilemap.fresh == [(2, 1)]
    copy = TileMap(content.blocks)
    decode_chunks(encode_chunks(tilemap, tilemap.fresh), copy)
    assert (
        copy.region(64, 32, 96, 64) == tilemap.region(64, 32, 96, 64)
    ).all()


def test_clients_receive_chunks_as_they_walk(content: Content) -> None:
    """A guest sees land the server generated after it joined."""
    from sch5n.game.config import GameMode  # ruff: ignore[import-outside-top-level]
    from sch5n.net.client import ClientSession, SessionState  # ruff: ignore[import-outside-top-level]
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]

    server = Server(content, streamed(content), GameSetup(), name="t")
    session = ClientSession(
        server.connect_local(), content, "alice", GameMode.SURVIVAL
    )
    server.step()
    session.poll()
    assert session.state is SessionState.PLAYING
    assert session.world is not None
    server.game.players[session.world.local_id].body.x += 60 * 32
    for _ in range(3):
        server.step()
        session.poll()
    far = (server.game.players[session.world.local_id].body.x // 32) + 20
    ours, theirs = session.world.tilemap, server.game.tilemap
    x0 = int(far)
    assert (
        ours.region(x0, 0, x0 + 8, 80) == theirs.region(x0, 0, x0 + 8, 80)
    ).all()
    assert theirs.region(x0, 0, x0 + 8, 80).any()


def test_creatures_spawn_in_a_streamed_world(content: Content) -> None:
    """Night brings creatures near the player, on the generated land."""
    from sch5n.game.daylight import DAY_SECONDS, START  # ruff: ignore[import-outside-top-level]

    game = Game(content, streamed(content), GameSetup(seed=3))
    game.ticks = int(((0.0 - START) % 1) * DAY_SECONDS * game.config.tick_rate)
    for _ in range(NIGHT_TICKS):
        game.tick({})
    assert game.mobs


def test_seed_command_tells_the_seed(content: Content) -> None:
    """`/seed` says the seed of a generated world, and says so for others."""
    from sch5n.game.config import GameMode  # ruff: ignore[import-outside-top-level]
    from sch5n.net.client import ClientSession  # ruff: ignore[import-outside-top-level]
    from sch5n.net.protocol import ChatSend  # ruff: ignore[import-outside-top-level]
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]

    server = Server(content, streamed(content), GameSetup(), name="t")
    session = ClientSession(
        server.connect_local(), content, "alice", GameMode.SURVIVAL
    )
    server.step()
    session.poll()
    session.connection.send(ChatSend(text="/seed"))
    for _ in range(3):
        server.step()
        session.poll()
    assert any("Seed: 7" in message.text for message in session.chat)


def test_pos_command_tells_the_tile(content: Content) -> None:
    """`/pos` answers with the tile the player stands on."""
    from sch5n.game.config import GameMode  # ruff: ignore[import-outside-top-level]
    from sch5n.net.client import ClientSession  # ruff: ignore[import-outside-top-level]
    from sch5n.net.protocol import ChatSend  # ruff: ignore[import-outside-top-level]
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]

    server = Server(content, streamed(content), GameSetup(), name="t")
    session = ClientSession(
        server.connect_local(), content, "alice", GameMode.SURVIVAL
    )
    server.step()
    session.poll()
    session.connection.send(ChatSend(text="/pos"))
    for _ in range(3):
        server.step()
        session.poll()
    assert any("You are at x " in message.text for message in session.chat)


def test_sky_darkens_below_the_ground_not_the_horizon(
    content: Content,
) -> None:
    """The underground starts at the ground, far below the sky's top."""
    game = Game(content, streamed(content), GameSetup(seed=3))
    assert game.surface > game.horizon
    assert game.surface == BASE * content.game.tile_size


def test_biome_command_names_the_biome(content: Content) -> None:
    """`/biome` answers with the biome under the player."""
    from sch5n.game.config import GameMode  # ruff: ignore[import-outside-top-level]
    from sch5n.net.client import ClientSession  # ruff: ignore[import-outside-top-level]
    from sch5n.net.protocol import ChatSend  # ruff: ignore[import-outside-top-level]
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]

    server = Server(content, streamed(content), GameSetup(), name="t")
    session = ClientSession(
        server.connect_local(), content, "alice", GameMode.SURVIVAL
    )
    server.step()
    session.poll()
    session.connection.send(ChatSend(text="/biome"))
    for _ in range(3):
        server.step()
        session.poll()
    assert any("You are in the " in message.text for message in session.chat)


def test_caves_are_dark_all_day_and_creatures_stay(content: Content) -> None:
    """Deep below the ground creatures are not chased off by daylight."""
    game = Game(content, streamed(content), GameSetup(seed=3))
    size = content.game.tile_size
    assert not game._in_caves(game.surface)  # ruff: ignore[private-member-access]
    assert game._in_caves(game.surface + 40 * size)  # ruff: ignore[private-member-access]
    flat = Game(content, TileMap(content.blocks), GameSetup(seed=3))
    assert not flat._in_caves(1e9)  # ruff: ignore[private-member-access]


def test_locate_command_finds_a_real_vault_chest(content: Content) -> None:
    """`/locate vault` names the tile of a treasure chest."""
    import re  # ruff: ignore[import-outside-top-level]

    from sch5n.game.config import GameMode  # ruff: ignore[import-outside-top-level]
    from sch5n.net.client import ClientSession  # ruff: ignore[import-outside-top-level]
    from sch5n.net.protocol import ChatSend  # ruff: ignore[import-outside-top-level]
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]

    tiles = streamed(content)
    server = Server(content, tiles, GameSetup(), name="t")
    server.host = "alice"
    session = ClientSession(
        server.connect_local(), content, "alice", GameMode.SURVIVAL
    )
    server.step()
    session.poll()
    session.connection.send(ChatSend(text="/locate vault"))
    for _ in range(3):
        server.step()
        session.poll()
    found = [
        re.search(r"x (-?\d+), y (-?\d+)", m.text)
        for m in session.chat
        if "Nearest vault" in m.text
    ]
    assert found
    match = found[0]
    assert match is not None
    x, y = int(match.group(1)), int(match.group(2))
    tiles.ensure_area(x, y, x + 1, y + 1)
    assert tiles.get(x, y) == content.blocks.id_of("treasure_chest")


def test_locate_command_finds_a_real_hut_chest(content: Content) -> None:
    """`/locate hut` names the tile of a treasure chest."""
    import re  # ruff: ignore[import-outside-top-level]

    from sch5n.game.config import GameMode  # ruff: ignore[import-outside-top-level]
    from sch5n.net.client import ClientSession  # ruff: ignore[import-outside-top-level]
    from sch5n.net.protocol import ChatSend  # ruff: ignore[import-outside-top-level]
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]

    tiles = streamed(content)
    server = Server(content, tiles, GameSetup(), name="t")
    server.host = "alice"
    session = ClientSession(
        server.connect_local(), content, "alice", GameMode.SURVIVAL
    )
    server.step()
    session.poll()
    session.connection.send(ChatSend(text="/locate hut"))
    for _ in range(3):
        server.step()
        session.poll()
    found = [
        re.search(r"x (-?\d+), y (-?\d+)", m.text)
        for m in session.chat
        if "Nearest hut" in m.text
    ]
    assert found
    match = found[0]
    assert match is not None
    x, y = int(match.group(1)), int(match.group(2))
    tiles.ensure_area(x, y, x + 1, y + 1)
    assert tiles.get(x, y) == content.blocks.id_of("treasure_chest")


def test_locate_command_finds_a_real_mine_chest(content: Content) -> None:
    """`/locate mine` names the tile of a treasure chest."""
    import re  # ruff: ignore[import-outside-top-level]

    from sch5n.game.config import GameMode  # ruff: ignore[import-outside-top-level]
    from sch5n.net.client import ClientSession  # ruff: ignore[import-outside-top-level]
    from sch5n.net.protocol import ChatSend  # ruff: ignore[import-outside-top-level]
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]

    tiles = streamed(content)
    server = Server(content, tiles, GameSetup(), name="t")
    server.host = "alice"
    session = ClientSession(
        server.connect_local(), content, "alice", GameMode.SURVIVAL
    )
    server.step()
    session.poll()
    session.connection.send(ChatSend(text="/locate mine"))
    for _ in range(3):
        server.step()
        session.poll()
    found = [
        re.search(r"x (-?\d+), y (-?\d+)", m.text)
        for m in session.chat
        if "Nearest mine" in m.text
    ]
    assert found
    match = found[0]
    assert match is not None
    x, y = int(match.group(1)), int(match.group(2))
    tiles.ensure_area(x, y, x + 1, y + 1)
    assert tiles.get(x, y) == content.blocks.id_of("treasure_chest")


def test_sort_command_tidies_the_backpack(content: Content) -> None:
    """`/sort` merges stacks outside the hotbar on the server."""
    from sch5n.game.config import GameMode  # ruff: ignore[import-outside-top-level]
    from sch5n.game.inventory import HOTBAR_SIZE, ItemStack  # ruff: ignore[import-outside-top-level]
    from sch5n.net.client import ClientSession  # ruff: ignore[import-outside-top-level]
    from sch5n.net.protocol import ChatSend  # ruff: ignore[import-outside-top-level]
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]

    tiles = streamed(content)
    server = Server(content, tiles, GameSetup(), name="t")
    session = ClientSession(
        server.connect_local(), content, "alice", GameMode.SURVIVAL
    )
    server.step()
    session.poll()
    player = next(iter(server.game.players.values()))
    player.inventory.slots[HOTBAR_SIZE] = ItemStack(content.items["stick"], 2)
    player.inventory.slots[HOTBAR_SIZE + 3] = ItemStack(
        content.items["stick"], 3
    )
    session.connection.send(ChatSend(text="/sort"))
    for _ in range(3):
        server.step()
        session.poll()
    stack = player.inventory.slots[HOTBAR_SIZE]
    assert stack is not None
    assert stack.amount == 5  # ruff: ignore[magic-value-comparison]
    assert player.inventory.slots[HOTBAR_SIZE + 3] is None


def test_streamed_deserts_have_a_sandstone_layer(content: Content) -> None:
    """Desert ground reaches a firm sandstone layer under the sand."""
    tilemap = streamed(content, seed=3)
    sandstone = content.blocks.id_of("sandstone")
    found = 0
    for cx in range(-40, 40):
        for cy in range(-1, 3):
            tilemap.ensure(cx, cy)
    for _x, _y, block, _ in tilemap.iter_tiles():
        found += block == sandstone
    assert found > 0


def test_pets_command_lists_and_calls_wolves(content: Content) -> None:
    """`/pets` lists tamed wolves; `/pets call` brings them over."""
    from sch5n.game.config import GameMode  # ruff: ignore[import-outside-top-level]
    from sch5n.game.mobs import KINDS, Mob  # ruff: ignore[import-outside-top-level]
    from sch5n.net.client import ClientSession  # ruff: ignore[import-outside-top-level]
    from sch5n.net.protocol import ChatSend  # ruff: ignore[import-outside-top-level]
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]

    server = Server(content, streamed(content), GameSetup(), name="t")
    session = ClientSession(
        server.connect_local(), content, "alice", GameMode.SURVIVAL
    )
    server.step()
    session.poll()

    def ask(text: str) -> None:
        session.connection.send(ChatSend(text=text))
        for _ in range(3):
            server.step()
            session.poll()

    ask("/pets")
    assert any("no tamed wolves" in m.text for m in session.chat)
    wolf = Mob(KINDS["wolf"], (5000.0, 0.0))
    wolf.tamed = True
    server.game.mobs[900] = wolf
    ask("/pets")
    assert any("Wolf at x" in m.text for m in session.chat)
    ask("/pets call")
    assert any("Called 1 wolves" in m.text for m in session.chat)
    assert abs(wolf.body.x - 5000.0) > 100  # ruff: ignore[magic-value-comparison]


def test_locate_command_finds_shrines_and_biomes(content: Content) -> None:
    """`/locate shrine` names a chest and `/locate jungle` a jungle column."""
    import re  # ruff: ignore[import-outside-top-level]

    from sch5n.game.config import GameMode  # ruff: ignore[import-outside-top-level]
    from sch5n.net.client import ClientSession  # ruff: ignore[import-outside-top-level]
    from sch5n.net.protocol import ChatSend  # ruff: ignore[import-outside-top-level]
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]

    tiles = streamed(content)
    server = Server(content, tiles, GameSetup(), name="t")
    server.host = "alice"
    session = ClientSession(
        server.connect_local(), content, "alice", GameMode.SURVIVAL
    )
    server.step()
    session.poll()
    for text in ("/locate shrine", "/locate jungle"):
        session.connection.send(ChatSend(text=text))
    for _ in range(4):
        server.step()
        session.poll()
    shrine = [
        re.search(r"x (-?\d+), y (-?\d+)", m.text)
        for m in session.chat
        if "Nearest shrine" in m.text
    ]
    assert shrine
    match = shrine[0]
    assert match is not None
    x, y = int(match.group(1)), int(match.group(2))
    tiles.ensure_area(x, y, x + 1, y + 1)
    assert tiles.get(x, y) == content.blocks.id_of("treasure_chest")
    jungle = [
        re.search(r"x (-?\d+)", m.text)
        for m in session.chat
        if "Nearest jungle" in m.text
    ]
    assert jungle
    found = jungle[0]
    assert found is not None
    assert tiles.terrain is not None
    import numpy as np  # ruff: ignore[import-outside-top-level]

    column = int(found.group(1))
    assert tiles.terrain.biome_names(np.array([column]))[0] == "jungle"


def exchange(
    server: Server, sessions: list[ClientSession], steps: int
) -> None:
    """Step the server and let every client read what it sent."""
    for _ in range(steps):
        server.step()
        for session in sessions:
            session.poll()


def test_signs_are_written_by_text_box_and_reach_every_client(
    content: Content,
) -> None:
    """A placed sign asks its owner for text; all clients then see it."""
    from sch5n.game.config import GameMode  # ruff: ignore[import-outside-top-level]
    from sch5n.net.client import ClientSession  # ruff: ignore[import-outside-top-level]
    from sch5n.net.protocol import ChatSend  # ruff: ignore[import-outside-top-level]
    from sch5n.server.server import Server  # ruff: ignore[import-outside-top-level]

    server = Server(content, streamed(content), GameSetup(), name="t")
    sessions = [
        ClientSession(server.connect_local(), content, name, GameMode.SURVIVAL)
        for name in ("alice", "bob")
    ]
    exchange(server, sessions, 3)
    alice = next(iter(server.game.players.values()))
    size = content.game.tile_size
    tile = (
        int(alice.body.center[0] // size) + 1,
        int(alice.body.center[1] // size),
    )
    server.game.tilemap.set(*tile, content.blocks.id_of("sign"))
    server.game.new_signs.append((next(iter(server.game.players)), tile))
    exchange(server, sessions, 1)
    assert sessions[0].sign_to_edit == tile  # only the placer is asked
    assert sessions[1].sign_to_edit is None
    sessions[0].write_sign(*tile, "Beware of slimes")
    exchange(server, sessions, 3)
    for session in sessions:
        assert session.world is not None
        assert session.world.signs[tile] == "Beware of slimes"
    server.game.tilemap.set(*tile, 0)
    server.game._broken(  # ruff: ignore[private-member-access]
        content.blocks.by_name("sign"), tile
    )
    exchange(server, sessions, 2)
    for session in sessions:
        assert session.world is not None
        assert tile not in session.world.signs
    server.step()
    late = ClientSession(
        server.connect_local(), content, "carol", GameMode.SURVIVAL
    )
    server.game.signs[1, 1] = "old"
    server.game.tilemap.set(1, 1, content.blocks.id_of("sign"))
    exchange(server, [late], 3)
    assert late.world is not None
    assert late.world.signs.get((1, 1)) == "old"  # sent with the welcome
    sessions[0].connection.send(ChatSend(text="/sign hi"))  # still works
