# Copyright (c) 2026 Schunche
"""The world map: keys, explored land, pings, waypoints, pan and zoom."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import numpy as np
import pytest
from pydantic import ValidationError

from sch5n.client import keys
from sch5n.client.keybinds import Action, Binding, Context, Keybinds
from sch5n.client.world_map import (
    CAVE,
    DEFAULT_SCALE,
    MAX_SCALE,
    MIN_SCALE,
    SKY,
    UNSEEN,
    MapView,
    WorldMap,
    clamp_to_screen,
    map_pixels,
    wrap_hint,
)
from sch5n.game.config import Settings
from sch5n.game.inventory import Inventory
from sch5n.game.session import GameSetup, TickInput
from sch5n.game.worldmap import (
    MAX_VIEW_TILES,
    MAX_WAYPOINT_NAME,
    MAX_WAYPOINTS,
    PING_BURST,
    PING_REFILL_TICKS,
    Bucket,
    Explored,
    Waypoint,
    clean_waypoint_name,
    view_area,
    waypoints_from_json,
)
from sch5n.math.rect import Rect
from sch5n.net.client import MAX_SHOWN_PINGS
from sch5n.net.protocol import (
    MapPing,
    MapPingEvent,
    MapState,
    ProtocolError,
    WaypointRemove,
    WaypointSet,
    decode_client_message,
    decode_server_message,
    encode,
)
from sch5n.server.server import Server
from sch5n.world.save import (
    inventory_from_json,
    inventory_to_json,
    load_world,
    save_world,
    world_path,
)
from sch5n.world.tilemap import TileMap
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content
    from sch5n.net.client import ClientSession

SETUP = GameSetup(seed=1, spawn=(0, 0))
SCREEN = (1280, 720)
VIEW = Rect(0, 0, 320, 240)
"""What a small window sees, in world pixels."""
FAR = 5000
"""A tile far from any player."""
LATER = 50
"""A tile pinged after the rate limit has refilled."""
FLOOD = 20
"""Waypoints sent at once, far more than the limit's burst."""
SURFACE_ROW = 9
"""A tile near the spawn, in view of a player standing on the flat world."""


@pytest.fixture
def server(content: Content) -> Server:
    """Run a server on a flat world.

    Returns:
        Server: The server.

    """
    return Server(content, flat_world(content), SETUP, name="test")


def look(server: Server, session: ClientSession, ticks: int = 2) -> None:
    """Let a player stand still with a small view for a few ticks."""
    for _ in range(ticks):
        session.send_input(TickInput(view=VIEW))
        step(server, [session])


# Keys


def game_keys(config: dict[str, list[str]]) -> Keybinds:
    """Build the bindings from saved settings.

    Returns:
        Keybinds: What the game would use.

    """
    return Keybinds(
        Settings.model_validate({"keybinds": {"game": config}}).keybinds
    )


def test_n_is_the_minimap_and_m_the_world_map_by_default() -> None:
    """The defaults of the two maps."""
    binds = Keybinds()[Context.GAME]
    assert binds.action_for(Binding.key(keys.KEY_N)) is Action.MINIMAP
    assert binds.action_for(Binding.key(keys.KEY_M)) is Action.WORLD_MAP


def test_the_old_minimap_key_moves_to_n() -> None:
    """Settings saved while the minimap was on M still mean "the default"."""
    binds = game_keys({"minimap": ["key:M"], "jump": ["key:K"]})[Context.GAME]
    assert binds.action_for(Binding.key(keys.KEY_N)) is Action.MINIMAP
    assert binds.action_for(Binding.key(keys.KEY_M)) is Action.WORLD_MAP
    assert binds.action_for(Binding.key(keys.KEY_K)) is Action.JUMP


def test_the_hint_names_the_zoom_keys_by_their_signs() -> None:
    """Besides the wheel, the hint says + and - zoom, not Equal and Minus."""
    app = SimpleNamespace(keybinds=game_keys({}))
    hint = WorldMap._hint_line(SimpleNamespace(app=app))  # ruff: ignore[private-member-access]  # pyright: ignore[reportArgumentType]
    assert "Wheel, + or -: zoom" in hint


def test_a_changed_minimap_key_stays() -> None:
    """Somebody who chose their own key for the minimap keeps it."""
    binds = game_keys({"minimap": ["key:J"]})[Context.GAME]
    assert binds.action_for(Binding.key(keys.KEY_J)) is Action.MINIMAP
    assert binds.action_for(Binding.key(keys.KEY_M)) is Action.WORLD_MAP
    assert binds.action_for(Binding.key(keys.KEY_N)) is None


def test_unbound_and_extra_minimap_keys_stay() -> None:
    """Only the exact old default moves."""
    cleared = game_keys({"minimap": []})[Context.GAME]
    assert Action.MINIMAP not in {
        cleared.action_for(Binding.key(k)) for k in (keys.KEY_M, keys.KEY_N)
    }
    extra = game_keys({"minimap": ["key:M", "key:K"]})[Context.GAME]
    assert extra.action_for(Binding.key(keys.KEY_K)) is Action.MINIMAP


def test_settings_that_know_the_world_map_are_not_touched() -> None:
    """A minimap on M next to a world map elsewhere was on purpose.

    The migration does not run twice.
    """
    binds = game_keys({"minimap": ["key:M"], "world_map": ["key:K"]})[
        Context.GAME
    ]
    assert binds.action_for(Binding.key(keys.KEY_M)) is Action.MINIMAP
    assert binds.action_for(Binding.key(keys.KEY_K)) is Action.WORLD_MAP
    saved = Keybinds()
    saved[Context.GAME].bind(Action.MINIMAP, 0, Binding.key(keys.KEY_N))
    again = Settings.model_validate({"keybinds": saved.to_config()})
    assert again.keybinds["game"]["minimap"] == ("key:N",)
    assert again.keybinds["game"]["world_map"] == ("key:M",)


def test_the_minimap_stays_unbound_when_n_is_taken() -> None:
    """The migration never gives one key two actions."""
    binds = game_keys({"minimap": ["key:M"], "chat": ["key:N"]})[Context.GAME]
    assert binds.action_for(Binding.key(keys.KEY_N)) is Action.CHAT
    assert binds.action_for(Binding.key(keys.KEY_M)) is Action.WORLD_MAP


def test_the_map_keys_clash_with_nothing() -> None:
    """Every default input is used by one action of the game."""
    binds = Keybinds()[Context.GAME]
    inputs = [str(b) for _, slots in binds for b in slots if b is not None]
    assert len(inputs) == len(set(inputs))


# Explored land


def test_marking_covers_exactly_the_rectangle() -> None:
    """A rectangle across chunks and across zero is marked, no more."""
    explored = Explored()
    assert explored.mark(-3, -2, 40, 5)
    assert (-3, -2) in explored
    assert (39, 4) in explored
    assert (40, 4) not in explored
    assert (39, 5) not in explored
    assert (-4, 0) not in explored
    assert explored.region(-3, -2, 40, 5).all()
    assert not explored.region(-10, -10, -3, 10).any()


def test_marking_again_changes_nothing_and_costs_nothing() -> None:
    """Only new tiles count as news, so a standing player is cheap."""
    explored = Explored()
    assert explored.mark(0, 0, 10, 10)
    chunks = dict(explored.chunks)
    assert not explored.mark(2, 2, 9, 9)
    assert not explored.mark(5, 5, 5, 9)
    assert explored.chunks.keys() == chunks.keys()
    assert explored.mark(5, 5, 12, 9)
    assert len(explored) == 1


def test_the_region_of_nothing_is_empty() -> None:
    """Asking about a far away, never seen area is fine."""
    explored = Explored()
    explored.mark(0, 0, 4, 4)
    assert explored.region(FAR, FAR, FAR + 8, FAR + 8).shape == (8, 8)
    assert not explored.region(FAR, FAR, FAR + 8, FAR + 8).any()
    assert explored.region(3, 3, 3, 9).shape == (6, 0)
    assert explored.bounds() == (0, 0, 32, 32)
    assert Explored().bounds() is None


def test_the_explored_mask_packs_and_unpacks() -> None:
    """What goes through text comes back the same."""
    explored = Explored()
    explored.mark(-70, -3, 5, 4)
    explored.mark(100, 200, 105, 201)
    back = Explored.unpack(explored.pack())
    assert back.chunks.keys() == explored.chunks.keys()
    assert back.region(-80, -10, 120, 210).sum() == (
        explored.region(-80, -10, 120, 210).sum()
    )
    assert (104, 200) in back
    assert Explored.unpack("").chunks == {}
    assert not Explored().pack()


@pytest.mark.parametrize("text", ["!!!", "AAAA", "eJxLTEoGAAJNASc="])
def test_a_broken_mask_is_refused(text: str) -> None:
    """Bad text raises a `ValueError` instead of making a strange mask."""
    with pytest.raises(ValueError, match=r"[Ee]xplored"):
        Explored.unpack(text)


def test_merging_keeps_both() -> None:
    """The client joins what it saw with what the server remembers."""
    mine, theirs = Explored(), Explored()
    mine.mark(0, 0, 4, 4)
    theirs.mark(2, 2, 40, 40)
    mine.merge(theirs)
    assert (0, 0) in mine
    assert (39, 39) in mine
    assert (39, 39) not in Explored()
    copied = mine.copy()
    copied.mark(500, 500, 501, 501)
    assert (500, 500) not in mine


def test_the_area_a_player_sees_is_limited() -> None:
    """A huge zoomed out view still marks a bounded area."""
    left, top, right, bottom = view_area((0.0, 0.0), (320.0, 240.0), 16)
    assert (right - left, bottom - top) == (22, 18)
    wide = view_area((0.0, 0.0), (10_000_000.0, 10_000_000.0), 16)
    assert wide[2] - wide[0] <= MAX_VIEW_TILES + 2
    moved = view_area((-8.0, 0.0), (320.0, 240.0), 16)
    assert moved[0] == left - 1


def test_the_server_marks_what_a_player_sees(
    server: Server, content: Content
) -> None:
    """Each player has their own mask, filled from where they stand."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    look(server, alice)
    inventories = server.game.inventories()
    mine = inventories["alice"].explored
    assert (0, SURFACE_ROW) in mine
    assert (FAR, 0) not in mine
    assert len(inventories["bob"].explored) == 0
    bob.close()
    look(server, alice)


def test_explored_land_is_saved_with_the_world_by_player_name(
    server: Server, content: Content, tmp_path: Path
) -> None:
    """Saving and loading the world keeps each player's mask."""
    alice = join(server, content, "alice")
    look(server, alice, 3)
    path = world_path(tmp_path, "mapped")
    server.save(path)
    world = load_world(path, content)
    assert set(world.inventories) == {"alice"}
    saved = world.inventories["alice"].explored
    assert (
        saved.chunks.keys()
        == server.game.inventories()["alice"].explored.chunks.keys()
    )
    assert (0, SURFACE_ROW) in saved

    again = Server(
        content,
        world.tilemap,
        SETUP,
        name="test",
        inventories=world.inventories,
    )
    returning = join(again, content, "alice")
    step(again, [returning])
    assert returning.world is not None
    assert (0, SURFACE_ROW) in returning.world.inventory.explored


def test_a_new_client_gets_the_saved_mask_and_keeps_what_it_saw(
    server: Server, content: Content
) -> None:
    """Joining merges the server's mask into the client's own."""
    session = join(server, content, "alice")
    assert session.world is not None
    land = session.world.inventory.explored
    assert (0, SURFACE_ROW) not in land
    session.world.inventory.explored.mark(FAR, FAR, FAR + 2, FAR + 2)
    look(server, session)
    server.game.inventories()["alice"].explored.mark(7, 7, 9, 9)
    state = MapState(
        explored=server.game.inventories()["alice"].explored.pack()
    )
    session.world.apply_map(state)
    assert (FAR, FAR) in land
    assert (8, 8) in land


def test_a_corrupt_mask_from_the_server_is_refused(
    server: Server, content: Content
) -> None:
    """The client does not trust the mask it is sent."""
    session = join(server, content, "alice")
    assert session.world is not None
    with pytest.raises(ProtocolError, match="explored map is invalid"):
        session.world.apply_map(MapState(explored="!!!"))


def test_an_unreadable_saved_mask_is_dropped(content: Content) -> None:
    """A damaged mask costs the player only their map."""
    fresh = Inventory(content.game.inventory.size)
    fresh.explored.mark(0, 0, 3, 3)
    data = inventory_to_json(fresh)
    data["explored"] = "garbage"
    loaded = inventory_from_json(
        data, content.items, content.game.inventory.size
    )
    assert len(loaded.explored) == 0
    data["explored"] = 5
    assert (
        len(
            inventory_from_json(
                data, content.items, content.game.inventory.size
            ).explored
        )
        == 0
    )


# Death point, bed and spawn


def test_the_death_point_is_remembered_and_told(
    server: Server, content: Content
) -> None:
    """Dying notes the tile, and the client's map hears of it."""
    session = join(server, content, "alice")
    step(server, [session])
    player = next(iter(server.game.players.values()))
    column = int(player.body.center[0] // content.game.tile_size)
    server.game.hurt_player(player, 1000, "fell")
    step(server, [session], 2)
    assert player.inventory.death is not None
    assert abs(player.inventory.death[0] - column) <= 1
    assert session.world is not None
    assert session.world.inventory.death == player.inventory.death
    assert session.spawn is not None


def test_the_bed_is_told_to_the_map(server: Server, content: Content) -> None:
    """The map shows the bed a player last slept in."""
    session = join(server, content, "alice")
    player = next(iter(server.game.players.values()))
    player.inventory.home = (3, 9)
    step(server, [session], 2)
    assert session.world is not None
    assert session.world.inventory.home == (3, 9)


# Pings


def test_a_ping_reaches_every_player_with_the_senders_name(
    server: Server, content: Content
) -> None:
    """The server relays it to all, the sender included."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    alice.ping_map(12, -7)
    step(server, [alice, bob])
    for session in (alice, bob):
        assert [(p.x, p.y, p.sender) for p in session.map_pings] == [
            (12, -7, "alice")
        ]
        assert session.ping_count == 1


def test_pings_are_rate_limited_per_player_and_refill(
    server: Server, content: Content
) -> None:
    """A burst gets through, the rest is dropped, a wait brings more."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    for index in range(PING_BURST + 4):
        alice.ping_map(index, 0)
    bob.ping_map(99, 99)
    step(server, [alice, bob])
    from_alice = [p for p in bob.map_pings if p.sender == "alice"]
    assert len(from_alice) == PING_BURST
    assert [p.x for p in from_alice] == list(range(PING_BURST))
    assert [p.sender for p in bob.map_pings].count("bob") == 1
    step(server, [alice, bob], PING_REFILL_TICKS + 1)
    alice.ping_map(LATER, 0)
    step(server, [alice, bob])
    assert bob.map_pings[-1].x == LATER


def test_the_bucket_spends_and_refills_tokens() -> None:
    """The rate limit on its own."""
    bucket = Bucket(2, 10)
    assert bucket.allow(0)
    assert bucket.allow(0)
    assert not bucket.allow(0)
    assert not bucket.allow(5)
    assert bucket.allow(10)
    assert not bucket.allow(10)
    assert bucket.allow(1000)
    assert bucket.allow(1000)
    assert not bucket.allow(1000)


def test_pings_beyond_the_world_are_not_valid() -> None:
    """Coordinates are bounded on the wire."""
    with pytest.raises(ValidationError):
        MapPing(x=2**40, y=0)
    raw = b'{"type": "map_ping", "x": 1e30, "y": 0}'
    with pytest.raises(ProtocolError, match="Invalid client message"):
        decode_client_message(raw)


def test_map_messages_survive_the_wire() -> None:
    """Every new message encodes and decodes to itself."""
    for client_message in (
        MapPing(x=1, y=-2),
        WaypointSet(x=3, y=4, name="Home"),
        WaypointRemove(x=3, y=4),
    ):
        assert decode_client_message(encode(client_message)) == client_message
    for server_message in (
        MapPingEvent(x=1, y=2, sender="bob"),
        MapState(
            explored="",
            waypoints=[(1, 2, "A")],
            death=(3, 4),
            home=(5, 6),
            spawn=(0, 0),
        ),
    ):
        assert decode_server_message(encode(server_message)) == server_message


def test_a_ping_pushes_out_the_oldest_when_many_pile_up(
    server: Server, content: Content
) -> None:
    """The client keeps a few pings, not endless ones."""
    alice = join(server, content, "alice")
    for _ in range(40):
        alice.ping_map(1, 1)
        step(server, [alice], PING_REFILL_TICKS)
    assert len(alice.map_pings) <= MAX_SHOWN_PINGS


# Waypoints


def test_waypoints_are_added_renamed_and_removed(
    server: Server, content: Content
) -> None:
    """Each change reaches the client's own map."""
    alice = join(server, content, "alice")
    assert alice.world is not None
    alice.set_waypoint(5, 6, "  Camp \n fire ")
    step(server, [alice], 2)
    assert alice.world.inventory.waypoints == [Waypoint(5, 6, "Camp fire")]
    alice.set_waypoint(5, 6, "Base")
    step(server, [alice], PING_REFILL_TICKS)
    assert alice.world.inventory.waypoints == [Waypoint(5, 6, "Base")]
    alice.remove_waypoint(5, 6)
    step(server, [alice], 2)
    assert alice.world.inventory.waypoints == []


def test_waypoints_are_personal(server: Server, content: Content) -> None:
    """Another player does not see them."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    alice.set_waypoint(1, 1, "Mine")
    step(server, [alice, bob], 2)
    assert bob.world is not None
    assert bob.world.inventory.waypoints == []


def test_waypoints_are_limited(server: Server, content: Content) -> None:
    """Too many are refused, with a word to the player."""
    alice = join(server, content, "alice")
    inventory = server.game.inventories()["alice"]
    inventory.waypoints = [Waypoint(i, 0, "x") for i in range(MAX_WAYPOINTS)]
    alice.set_waypoint(999, 0, "one too many")
    step(server, [alice], 2)
    assert len(inventory.waypoints) == MAX_WAYPOINTS
    assert any("too many waypoints" in line.text for line in alice.chat)
    alice.set_waypoint(3, 0, "renamed")
    step(server, [alice], PING_REFILL_TICKS * 2)
    assert Waypoint(3, 0, "renamed") in inventory.waypoints


def test_waypoint_changes_are_rate_limited(
    server: Server, content: Content
) -> None:
    """Flooding the server with waypoints does not get far."""
    alice = join(server, content, "alice")
    for index in range(FLOOD):
        alice.set_waypoint(index, 0, "w")
    step(server, [alice], 2)
    assert len(server.game.inventories()["alice"].waypoints) < FLOOD


def test_names_are_cleaned_and_cut() -> None:
    """Waypoint names are plain text of limited length."""
    assert clean_waypoint_name("") == "Waypoint"
    assert clean_waypoint_name("\x00\x1b") == "Waypoint"
    assert len(clean_waypoint_name("x" * 500)) == MAX_WAYPOINT_NAME
    assert clean_waypoint_name("a\tb") == "a b"


def test_waypoints_are_saved_and_loaded_by_player_name(
    server: Server, content: Content, tmp_path: Path
) -> None:
    """A saved world gives them back to the player who made them."""
    alice = join(server, content, "alice")
    alice.set_waypoint(-4, 9, "Cave")
    alice.set_waypoint(8, 2, "Tower")
    step(server, [alice], 2)
    path = world_path(tmp_path, "marked")
    server.save(path)
    world = load_world(path, content)
    assert world.inventories["alice"].waypoints == [
        Waypoint(-4, 9, "Cave"),
        Waypoint(8, 2, "Tower"),
    ]
    again = Server(
        content, world.tilemap, SETUP, inventories=world.inventories
    )
    returning = join(again, content, "alice")
    step(again, [returning], 2)
    assert returning.world is not None
    assert [w.name for w in returning.world.inventory.waypoints] == [
        "Cave",
        "Tower",
    ]


def test_unreadable_waypoints_are_skipped() -> None:
    """A damaged list gives the good entries."""
    found = waypoints_from_json([
        [1, 2, "ok"],
        "nope",
        [1, 2],
        [10**12, 0, "far"],
        [3, 4, "\x00"],
        [1, 2, "same tile"],
    ])
    assert found == [Waypoint(3, 4, "Waypoint"), Waypoint(1, 2, "same tile")]
    assert waypoints_from_json(None) == []
    assert waypoints_from_json({"a": 1}) == []


def test_death_and_waypoints_survive_a_plain_inventory_save(
    content: Content, tmp_path: Path
) -> None:
    """The map data rides along with the inventory file."""
    inventory = Inventory(content.game.inventory.size)
    inventory.death = (4, -5)
    inventory.waypoints = [Waypoint(1, 2, "A")]
    inventory.explored.mark(0, 0, 64, 64)
    path = world_path(tmp_path, "w")
    save_world(path, "w", flat_world(content), {"Ann": inventory})
    loaded = load_world(path, content).inventories["Ann"]
    assert loaded.death == (4, -5)
    assert loaded.waypoints == [Waypoint(1, 2, "A")]
    assert len(loaded.explored) == len(inventory.explored)


# Pan and zoom


def test_a_tile_lands_on_whole_pixels() -> None:
    """At every zoom the picture sits on whole screen pixels."""
    view = MapView((12.37, -4.81), 3)
    for scale in range(MIN_SCALE, MAX_SCALE + 1):
        view.scale = scale
        x, y = view.to_screen((20.0, 5.0), SCREEN)
        assert x == int(x)
        assert y == int(y)
        assert view.to_screen((21.0, 5.0), SCREEN)[0] - x == scale


def test_the_middle_of_the_screen_shows_the_center() -> None:
    """The view looks at its center."""
    view = MapView((100.0, 50.0), 4)
    x, y = view.to_screen((100.0, 50.0), SCREEN)
    assert (x, y) == (SCREEN[0] // 2, SCREEN[1] // 2)
    tile = view.to_tile((SCREEN[0] / 2, SCREEN[1] / 2), SCREEN)
    assert tile == pytest.approx((100.0, 50.0))


def test_dragging_moves_the_map_with_the_mouse() -> None:
    """A drag to the right shows land further left, tile for tile."""
    view = MapView((0.0, 0.0), 4)
    before = view.to_screen((10.0, 10.0), SCREEN)
    view.pan(40, -20)
    after = view.to_screen((10.0, 10.0), SCREEN)
    assert after[0] - before[0] == pytest.approx(40, abs=1)
    assert after[1] - before[1] == pytest.approx(-20, abs=1)


def test_zooming_goes_in_whole_steps_within_limits() -> None:
    """The scale is a whole number between the limits."""
    view = MapView((0.0, 0.0))
    assert view.scale == DEFAULT_SCALE
    view.zoom(1, (10, 10), SCREEN)
    assert view.scale == DEFAULT_SCALE + 1
    view.zoom(100, (10, 10), SCREEN)
    assert view.scale == MAX_SCALE
    view.zoom(-100, (10, 10), SCREEN)
    assert view.scale == MIN_SCALE
    view.zoom(-1, (10, 10), SCREEN)
    assert view.scale == MIN_SCALE
    assert MapView((0.0, 0.0), 999).scale == MAX_SCALE


def test_zooming_keeps_the_tile_under_the_mouse() -> None:
    """The point being looked at does not slide away."""
    view = MapView((33.3, -12.7), 4)
    pivot = (900.0, 200.0)
    for steps in (1, 1, -1, 2, -4):
        tile = view.to_tile(pivot, SCREEN)
        view.zoom(steps, pivot, SCREEN)
        moved = view.to_tile(pivot, SCREEN)
        assert moved[0] == pytest.approx(tile[0], abs=1 / view.scale)
        assert moved[1] == pytest.approx(tile[1], abs=1 / view.scale)


def test_the_visible_tiles_cover_the_screen() -> None:
    """Every pixel of the screen belongs to a visible tile."""
    view = MapView((7.5, 3.25), 6)
    x0, y0, x1, y1 = view.visible(SCREEN)
    left, top = view.to_screen((float(x0), float(y0)), SCREEN)
    right, bottom = view.to_screen((float(x1), float(y1)), SCREEN)
    assert left <= 0
    assert top <= 0
    assert right >= SCREEN[0]
    assert bottom >= SCREEN[1]
    assert right - left < SCREEN[0] + 2 * view.scale


def test_the_center_can_be_set() -> None:
    """Recentering puts a position in the middle."""
    view = MapView((0.0, 0.0), 2)
    view.pan(500, 500)
    view.center_on((4.0, 5.0))
    assert view.to_tile((SCREEN[0] / 2, SCREEN[1] / 2), SCREEN) == (
        pytest.approx((4.0, 5.0))
    )


def test_a_ping_off_screen_points_at_the_edge() -> None:
    """The marker stays on screen, nearest the ping."""
    inside, moved = clamp_to_screen((100.0, 100.0), SCREEN, 20)
    assert inside == (100.0, 100.0)
    assert not moved
    edge, moved = clamp_to_screen((-500.0, 2000.0), SCREEN, 20)
    assert edge == (20.0, SCREEN[1] - 20.0)
    assert moved


def test_map_pixels_paint_known_sky_cave_and_dark_tiles(
    content: Content,
) -> None:
    """Each kind of tile gets its color, unexplored ones the dark."""
    blocks = content.blocks
    tilemap = TileMap(blocks)
    stone, wall = blocks.id_of("stone"), 1
    tilemap.set(1, 1, stone)
    tilemap.set_wall(2, 1, wall)
    tilemap.set(9, 1, stone)
    explored = Explored()
    explored.mark(0, 0, 5, 3)
    colors = np.zeros((len(blocks), 4), dtype=np.uint8)
    colors[stone] = (1, 2, 3, 255)
    pixels = map_pixels(tilemap, explored, colors, (0, 0, 10, 3))
    assert pixels.shape == (3, 10, 4)
    assert tuple(pixels[1, 1]) == (1, 2, 3, 255)
    assert tuple(pixels[0, 0]) == SKY
    assert tuple(pixels[1, 2]) == CAVE
    assert tuple(pixels[1, 9]) == UNSEEN
    assert tuple(pixels[0, 7]) == UNSEEN


class _Ruler:
    """A text measure of one pixel per character."""

    @staticmethod
    def measure(text: str, size: int) -> tuple[int, int]:
        return len(text), size


def test_the_key_hint_breaks_between_items_and_keeps_their_gaps() -> None:
    """Narrow windows wrap the hint between items, not inside them."""
    hint = "Drag: move   Wheel: zoom   Click: ping"
    ruler: Any = _Ruler()
    assert wrap_hint(ruler, hint, 16, 100) == [hint]
    assert wrap_hint(ruler, hint, 16, 30) == [
        "Drag: move   Wheel: zoom",
        "Click: ping",
    ]


def test_markers_on_one_spot_stack_their_names() -> None:
    """A bed beside the spawn does not print its name over the spawn's."""
    drawn: list[tuple[str, float]] = []
    text = SimpleNamespace(
        measure=_Ruler.measure,
        draw_shadowed=lambda _batch, words, at, _style: drawn.append((
            words,
            at[1],
        )),
    )
    app = SimpleNamespace(
        text=text,
        batch=SimpleNamespace(shape=lambda *_a, **_k: None),
        screen=(800, 600),
    )
    view = MapView()
    view.center_on((0.0, 0.0))
    marks: Any = WorldMap.__new__(WorldMap)
    marks.app, marks.view, marks._named = app, view, []  # ruff: ignore[private-member-access]
    marks._marker((0, 0), (1, 2, 3), "Spawn")  # ruff: ignore[private-member-access]
    marks._marker((0, 0), (1, 2, 3), "Bed")  # ruff: ignore[private-member-access]
    marks._marker((40, 0), (1, 2, 3), "Far")  # ruff: ignore[private-member-access]
    tops = dict(drawn)
    assert tops["Bed"] > tops["Spawn"]
    assert tops["Far"] == tops["Spawn"]
