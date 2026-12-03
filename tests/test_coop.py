# Copyright (c) 2026 Schunche
"""Playing together: tags, chat looks, deaths, rally banners, player list."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.client.camera import Camera
from sch5n.client.chat import ChatBox, format_line
from sch5n.client.chat_style import (
    KIND_COLORS,
    WHISPER_VERB,
    clock_text,
    name_marks,
)
from sch5n.client.name_tags import (
    FAINTEST,
    FAR_TILES,
    GONE,
    NEAR_TILES,
    NameTags,
    TagView,
    distance_alpha,
    health_color,
)
from sch5n.client.player_colors import PALETTE, player_color
from sch5n.client.player_list import (
    HOST_MARK,
    NO_PING,
    place_text,
    player_rows,
)
from sch5n.game.chat import (
    TYPING_BURST,
    TYPING_EXPIRE_TICKS,
    TYPING_MIN_GAP,
    TYPING_REFRESH_TICKS,
    ChatKind,
    TypingGate,
)
from sch5n.game.config import GameMode
from sch5n.game.content import AIR
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import (
    SPAWN_SHIELD_TICKS,
    Game,
    GameSetup,
    TickInput,
)
from sch5n.game.vitals import MAX_HEALTH
from sch5n.net.protocol import (
    ChatMessage,
    TypingState,
    decode_client_message,
    encode,
)
from sch5n.server.server import Server
from sch5n.world.biomes import BIOMES
from sch5n.world.save import load_world, world_path
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import TileMap
from tests.test_server import SETUP, SURFACE, join, server, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content
    from sch5n.game.player import Player

TILE = 32
GROUND = SURFACE * TILE
SCREEN = (1280.0, 720.0)
HALF = 0.5
MID_DISTANCE = 26.0
"""Tiles: between where tags start to fade and where they are faintest."""
FADE_FRAMES = 60
"""Frames long enough for a tag to fade out."""
__all__ = ["server"]

DANGER = 3
"""Health that counts as in danger."""
REPEATS = 2
"""Times a typing flag is sent again while typing goes on, at least."""
MOST_FLAGS = 4
"""Most flags a client sends while it flicks the chat open and shut for
`FLICKER_TICKS`."""
FLICKER_TICKS = 4 * TYPING_MIN_GAP
OLD_STAMP = 86_400
"""A day after 1970."""
DEEP = 100
"""Tiles below the ground, in the caves."""


def make_game(content: Content) -> Game:
    """Start a game on flat ground with nobody in it.

    Returns:
        Game: The game.

    """
    return Game(
        content,
        flat_world(content),
        GameSetup(seed=1, spawn=(0, 0), host_player=False),
    )


def two_players(game: Game, apart: float) -> tuple[Player, Player]:
    """Add Ann and Bob, Bob `apart` tiles to the right of Ann.

    Returns:
        tuple[Player, Player]: Ann, then Bob.

    """
    ann = game.players[game.add_player("Ann")]
    bob = game.players[game.add_player("Bob")]
    bob.body.x = ann.body.x + apart * TILE
    return ann, bob


def view_of(game: Game, player: Player) -> TagView:
    """Look at a game from a player, from the middle of the screen.

    Returns:
        TagView: Camera, screen and world.

    """
    camera = Camera()
    camera.center_x, camera.center_y = player.body.center
    return TagView(camera, SCREEN, game.tilemap, TILE)


def plan(game: Game, tags: NameTags, local: Player) -> list[str]:
    """Plan the tags Ann sees.

    Returns:
        list[str]: Names of the tags that show.

    """
    ids = {p: i for i, p in game.players.items()}
    found = tags.plan(game.players, ids[local], view_of(game, local))
    return [tag.name for tag in found]


def settle(game: Game, tags: NameTags, local: Player) -> list[str]:
    """Plan tags for long enough that fades are over.

    Returns:
        list[str]: Names of the tags that show then.

    """
    shown: list[str] = []
    for _ in range(FADE_FRAMES):
        shown = plan(game, tags, local)
    return shown


# Colours of names.


def test_a_name_always_has_the_same_colour() -> None:
    """The colour comes from the name alone, whatever the case."""
    assert player_color("Ann") == player_color("Ann")
    assert player_color("Ann") == player_color("ANN")
    assert player_color("Ann") in PALETTE
    names = [f"player {n}" for n in range(40)]
    assert len({player_color(name) for name in names}) > len(PALETTE) // 2


# Name tags.


def test_distance_fades_a_tag_but_never_to_nothing() -> None:
    """Near players are at full strength, far ones are faint."""
    assert distance_alpha(0) == pytest.approx(1.0)
    assert distance_alpha(NEAR_TILES) == pytest.approx(1.0)
    middle = distance_alpha(MID_DISTANCE)
    assert FAINTEST < middle < 1.0
    assert distance_alpha(FAR_TILES) == pytest.approx(FAINTEST)
    assert distance_alpha(10 * FAR_TILES) == pytest.approx(FAINTEST)


def test_health_bars_change_colour_as_players_get_hurt() -> None:
    """Green when well, yellow when hurt, red in danger."""
    colours = [health_color(share) for share in (1.0, 0.5, 0.1)]
    assert len(set(colours)) == len(colours)


def test_tags_show_for_others_only(content: Content) -> None:
    """A tag floats over each other player, never over the looking one."""
    game = make_game(content)
    ann, _bob = two_players(game, 4)
    assert plan(game, NameTags(), ann) == ["Bob"]


def test_a_tag_carries_health_and_typing(content: Content) -> None:
    """The bar only shows for a hurt player; typing shows while it lasts."""
    game = make_game(content)
    ann, bob = two_players(game, 4)
    ids = {p: i for i, p in game.players.items()}
    tags = NameTags()
    (tag,) = tags.plan(game.players, ids[ann], view_of(game, ann))
    assert tag.health is None
    assert not tag.typing
    assert tag.color == player_color("Bob")
    bob.vitals.health = MAX_HEALTH // 2
    bob.typing = True
    (tag,) = tags.plan(game.players, ids[ann], view_of(game, ann))
    assert tag.health == pytest.approx(HALF)
    assert tag.typing


def test_tags_keep_one_place_over_the_head_at_any_zoom(
    content: Content,
) -> None:
    """The tag is put on the screen, so zooming only moves where it is."""
    game = make_game(content)
    ann, bob = two_players(game, 4)
    ids = {p: i for i, p in game.players.items()}
    heads = []
    for zoom in (HALF, 1.0, 2.0):
        view = view_of(game, ann)
        view.camera.zoom = zoom
        (tag,) = NameTags().plan(game.players, ids[ann], view)
        heads.append(tag.head)
        middle = SCREEN[0] / 2
        assert tag.head[0] - middle == pytest.approx(
            (bob.body.center[0] - ann.body.center[0]) * zoom
        )
    assert len(set(heads)) == len(heads)


def test_far_players_have_fainter_tags(content: Content) -> None:
    """The tag of a player far away is fainter than a near one's."""
    game = make_game(content)
    ann, bob = two_players(game, 3)
    ids = {p: i for i, p in game.players.items()}
    near = NameTags().plan(game.players, ids[ann], view_of(game, ann))[0]
    bob.body.x = ann.body.x + MID_DISTANCE * TILE
    camera = view_of(game, ann)
    camera.camera.zoom = HALF
    far = NameTags().plan(game.players, ids[ann], camera)[0]
    assert far.alpha < near.alpha


def test_tags_hide_behind_solid_blocks_and_fade_back(
    content: Content,
) -> None:
    """A wall between two players hides the tag, gently."""
    game = make_game(content)
    ann, bob = two_players(game, 6)
    tags = NameTags()
    assert plan(game, tags, ann) == ["Bob"]
    stone = content.blocks.id_of("stone")
    column = int(ann.body.center[0] // TILE) + 3
    for row in range(SURFACE - 6, SURFACE):
        game.tilemap.set(column, row, stone)
    assert bob.body.x > column * TILE
    assert plan(game, tags, ann) == ["Bob"]  # still fading out
    assert settle(game, tags, ann) == []
    for row in range(SURFACE - 6, SURFACE):
        game.tilemap.set(column, row, AIR)
    assert settle(game, tags, ann) == ["Bob"]
    assert GONE < 1.0


def test_a_player_walled_in_from_the_start_has_no_tag(
    content: Content,
) -> None:
    """Tags of players never seen before do not pop up behind blocks."""
    game = make_game(content)
    ann, _bob = two_players(game, 6)
    stone = content.blocks.id_of("stone")
    column = int(ann.body.center[0] // TILE) + 3
    for row in range(SURFACE - 6, SURFACE):
        game.tilemap.set(column, row, stone)
    assert plan(game, NameTags(), ann) == []


# Telling the server about typing.


def test_the_typing_gate_sends_changes_and_repeats() -> None:
    """A flag goes out when it changes, and again while typing goes on."""
    gate = TypingGate()
    sent: list[tuple[int, bool]] = []
    for tick in range(1, 2 * TYPING_REFRESH_TICKS + 3 * TYPING_MIN_GAP):
        flag = gate.step(
            typing=TYPING_MIN_GAP <= tick < 2 * TYPING_REFRESH_TICKS
        )
        if flag is not None:
            sent.append((tick, flag))
    flags = [flag for _tick, flag in sent]
    assert flags[0] is True
    assert flags[-1] is False
    assert flags.count(True) >= REPEATS


def test_the_typing_gate_waits_between_flags() -> None:
    """Flicking the chat open and shut does not flood the server."""
    gate = TypingGate()
    sent = [gate.step(typing=tick % 2 == 0) for tick in range(FLICKER_TICKS)]
    assert len([flag for flag in sent if flag is not None]) <= MOST_FLAGS


def test_typing_travels_to_the_other_players(
    server: Server, content: Content
) -> None:
    """Who has the chat open shows as typing to everyone, and expires."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob], 2)
    assert alice.world is not None
    bob_id = next(i for i, p in alice.world.players.items() if p.name == "bob")
    assert not alice.world.players[bob_id].typing
    bob.set_typing(typing=True)
    step(server, [alice, bob], 2)
    assert alice.world.players[bob_id].typing
    bob.set_typing(typing=False)
    step(server, [alice, bob], 2)
    assert not alice.world.players[bob_id].typing
    bob.set_typing(typing=True)
    step(server, [alice, bob], TYPING_EXPIRE_TICKS + 2)
    assert not alice.world.players[bob_id].typing


def test_the_server_limits_typing_flags(
    server: Server, content: Content
) -> None:
    """A client that flips its flag all the time is not obeyed every time."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob], 2)
    assert alice.world is not None
    bob_id = next(i for i, p in alice.world.players.items() if p.name == "bob")
    flags = [index % 2 == 0 for index in range(5 * TYPING_BURST)]
    for flag in flags:
        bob.set_typing(typing=flag)
    step(server, [alice, bob], 2)
    expected = flags[TYPING_BURST - 1]
    assert alice.world.players[bob_id].typing is expected


def test_typing_flags_are_valid_messages() -> None:
    """The flag is a small message the server can read."""
    message = decode_client_message(encode(TypingState(typing=True)))
    assert message == TypingState(typing=True)


# The chat.


def test_chat_lines_have_stamps_and_whispers_name_both() -> None:
    """Lines say when; whispers say from whom to whom."""
    whisper = ChatMessage(
        kind=ChatKind.WHISPER, sender="Ann", target="Bob", text="psst"
    )
    assert format_line(whisper) == f"Ann{WHISPER_VERB}Bob: psst"
    first, second = name_marks(whisper)
    line = format_line(whisper)
    assert line[first.start : first.start + first.length] == "Ann"
    assert line[second.start : second.start + second.length] == "Bob"
    assert first.color == player_color("Ann")
    assert second.color == player_color("Bob")


def test_names_in_chat_lines_are_marked() -> None:
    """The speaker of a line gets their colour, joins and leaves too."""
    said = ChatMessage(sender="Ann", text="hi")
    (mark,) = name_marks(said)
    assert format_line(said)[mark.start : mark.start + mark.length] == "Ann"
    joined = ChatMessage(kind=ChatKind.JOIN, sender="Cy")
    (mark,) = name_marks(joined)
    assert mark.start == 0
    assert not name_marks(ChatMessage(kind=ChatKind.SYSTEM, text="Day 2"))


def test_every_line_the_game_writes_has_its_own_colour() -> None:
    """Joins, leaves, deaths, achievements and whispers look different."""
    written = [
        k for k in ChatKind if k not in {ChatKind.CHAT, ChatKind.SYSTEM}
    ]
    assert set(written) == set(KIND_COLORS)
    assert len(set(KIND_COLORS.values())) == len(KIND_COLORS)


def test_the_chat_shows_when_a_line_was_said() -> None:
    """Lines keep the server's time, or the time they arrived."""
    box = ChatBox()
    box.add(ChatMessage(sender="Ann", text="old", stamp=OLD_STAMP), 0)
    box.add(ChatMessage(sender="Ann", text="new"), 1)
    old, new = box.entries
    assert old.stamp == OLD_STAMP
    assert new.stamp > old.stamp
    assert len(clock_text(old.stamp)) == len("12:00")
    assert not clock_text(0)


# Deaths.


def test_a_death_is_told_to_everyone_with_its_cause(
    server: Server, content: Content
) -> None:
    """The chat of every player names who died, and of what."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob], 2)
    victim = next(p for p in server.game.players.values() if p.name == "bob")
    server.game.hurt_player(victim, MAX_HEALTH * 2, "fell from a high place")
    step(server, [alice, bob], 2)
    for session in (alice, bob):
        deaths = [m for m in session.chat if m.kind is ChatKind.DEATH]
        assert [m.text for m in deaths] == ["bob fell from a high place"]
        assert deaths[0].stamp > 0
    assert any(m.kind is ChatKind.ACHIEVEMENT for m in alice.chat)


def test_creatures_are_named_in_the_cause(content: Content) -> None:
    """A player a slime kills was slain by a slime."""
    game = make_game(content)
    player = game.players[game.add_player("ann")]
    player.vitals.health = 1
    slime = KINDS["slime"]
    game.mobs[1] = Mob(slime, (player.body.x, GROUND - slime.size[1]))
    game.tick(TickInput())
    assert "ann was slain by a slime" in game.announcements
    assert (
        game.announcement_kinds["ann was slain by a slime"] is ChatKind.DEATH
    )


def test_falling_out_of_the_world_is_a_death_too(content: Content) -> None:
    """Players are told they fell out of the world, and it is counted."""
    game = make_game(content)
    player = game.players[game.add_player("ann")]
    player.body.y = game.void_y + TILE
    player.vitals.health = 2
    game.tick(TickInput())
    assert (
        game.announcement_kinds["ann fell out of the world"] is ChatKind.DEATH
    )
    assert player.deaths == 1
    assert player.vitals.health == MAX_HEALTH, "back fed and well, as told"
    assert "oops" in player.inventory.achievements


def test_falling_out_of_a_harmless_world_is_told_but_not_a_death(
    content: Content,
) -> None:
    """In creative mode the player is put back and told why, uncounted."""
    game = Game(
        content,
        flat_world(content),
        GameSetup(
            seed=1,
            spawn=(0, 0),
            host_player=False,
            mode=GameMode.CREATIVE,
        ),
    )
    player = game.players[game.add_player("ann")]
    player.body.y = game.void_y + TILE
    game.tick(TickInput())
    assert "ann fell out of the world" in game.announcements
    assert game.announcement_kinds.get("ann fell out of the world") is None
    assert player.deaths == 0
    assert player.body.y < game.void_y


def test_a_player_who_just_respawned_cannot_be_hurt(content: Content) -> None:
    """For a couple of seconds nothing hurts; then things do again."""
    game = make_game(content)
    player = game.players[game.add_player("ann")]
    player.vitals.health = 1
    assert game.hurt_player(player, 2, "was slain")
    assert player.spawn_shield == SPAWN_SHIELD_TICKS
    assert not game.hurt_player(player, MAX_HEALTH, "fell from a high place")
    assert player.vitals.health == MAX_HEALTH
    for _ in range(SPAWN_SHIELD_TICKS):
        game.tick(TickInput())
    assert player.spawn_shield == 0
    game.hurt_player(player, DANGER, "was slain")
    assert player.vitals.health == MAX_HEALTH - DANGER


# The rally banner.


def put_banner(game: Game, content: Content, ahead: int) -> tuple[int, int]:
    """Stand a rally banner on the ground `ahead` tiles from the first player.

    Returns:
        tuple[int, int]: Its tile.

    """
    player = next(iter(game.players.values()))
    tile = (int(player.body.center[0] // TILE) + ahead, SURFACE - 1)
    game.tilemap.set(*tile, content.blocks.id_of("rally_banner"))
    return tile


def test_a_rally_banner_is_crafted_at_the_loom(content: Content) -> None:
    """It comes from cloth and sticks, at the loom, and can be placed."""
    recipe = next(
        r for r in content.recipes if r.result.item == "rally_banner"
    )
    assert recipe.station == "loom"
    assert content.items["rally_banner"].spec.places == "rally_banner"
    banner = content.blocks.get(content.blocks.id_of("rally_banner"))
    assert banner is not None
    assert banner.spec.rally


def test_anyone_can_set_the_rally_point(content: Content) -> None:
    """Using a banner makes it the world's rally point, in reach only."""
    game = make_game(content)
    ann, bob = two_players(game, 1)
    tile = put_banner(game, content, 2)
    assert game.rally_tile() is None
    assert game.use_rally(bob, tile)
    assert game.rally == tile
    assert any("Bob set the rally point" in t for t in game.announcements)
    assert not game.use_rally(ann, (tile[0], tile[1] - 3))  # not a banner
    far = (tile[0] + 40, tile[1])
    game.tilemap.set(*far, content.blocks.id_of("rally_banner"))
    assert not game.use_rally(ann, far)
    assert game.rally == tile


def test_the_rally_point_brings_players_back(content: Content) -> None:
    """Without a bed a player returns to the banner; a bed comes first."""
    game = make_game(content)
    ann, bob = two_players(game, 1)
    tile = put_banner(game, content, 3)
    assert game.use_rally(ann, tile)
    ann.body.x += 20 * TILE
    ann.vitals.health = 1
    game.hurt_player(ann, 2, "was slain")
    assert ann.body.x == pytest.approx(
        tile[0] * TILE + (TILE - ann.body.w) / 2
    )
    assert ann.body.y + ann.body.h == pytest.approx((tile[1] + 1) * TILE)
    bed = (tile[0] - 2, SURFACE - 1)
    game.tilemap.set(*bed, content.blocks.id_of("bed"))
    assert game.sleep_in(bob, bed)
    bob.body.x += 20 * TILE
    bob.vitals.health = 1
    game.hurt_player(bob, 2, "was slain")
    assert bob.body.x < tile[0] * TILE  # at the bed, not the banner


def test_a_broken_banner_is_forgotten(content: Content) -> None:
    """Without its banner the rally point is gone and spawn is used."""
    game = make_game(content)
    (ann,) = (game.players[game.add_player("Ann")],)
    spawn = ann.body.x
    tile = put_banner(game, content, 3)
    assert game.use_rally(ann, tile)
    game.tilemap.set(*tile, AIR)
    assert game.rally_tile() is None
    ann.body.x += 20 * TILE
    ann.vitals.health = 1
    game.hurt_player(ann, 2, "was slain")
    assert ann.body.x == pytest.approx(spawn)


def test_the_rally_point_reaches_every_map_and_the_save(
    server: Server, content: Content, tmp_path: Path
) -> None:
    """Players see it on their maps; saving and loading keeps it."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob], 2)
    tile = put_banner(server.game, content, 2)
    alice.open_chest(*tile)
    step(server, [alice, bob], 3)
    assert alice.world is not None
    assert bob.world is not None
    assert alice.world.rally == tile
    assert bob.world.rally == tile
    path = world_path(tmp_path, "rally")
    server.save(path)
    world = load_world(path, content)
    assert world.rally == tile
    again = Server(content, world.tilemap, SETUP, rally=world.rally)
    assert again.game.rally_tile() == tile
    server.game.tilemap.set(*tile, AIR)
    step(server, [alice, bob], 3)
    assert alice.world.rally is None


# The player list.


def test_where_a_player_is_reads_plainly() -> None:
    """Biome and depth, with or without biomes."""
    assert place_text("forest", cave=False) == "Forest, surface"
    assert place_text("badlands", cave=True) == "Badlands, cave"
    assert place_text("", cave=True) == "Cave"
    assert place_text("", cave=False) == "Surface"


def test_the_player_list_has_pings_places_and_the_host(
    server: Server, content: Content
) -> None:
    """Every row says who, whether they host, where and how fast."""
    server.host = "alice"
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob], 2)
    assert alice.world is not None
    rows = player_rows(alice.world)
    assert [row.name for row in rows] == ["alice", "bob"]
    assert [row.host for row in rows] == [True, False]
    assert all(row.place.lower().endswith("surface") for row in rows)
    assert all(row.ping == NO_PING or row.ping.endswith(" ms") for row in rows)
    assert HOST_MARK
    assert [row.you for row in rows] == [True, False]


def test_players_are_placed_in_biomes_and_caves(content: Content) -> None:
    """The server says which biome a player is in and whether it is a cave."""
    tiles = TileMap(content.blocks)
    tiles.terrain = Terrain(content.blocks, 2)
    game = Game(content, tiles, GameSetup(seed=1, spawn=(0, 0)))
    player = game.player
    biome, cave = game.place_of(player)
    assert biome in BIOMES
    assert not cave
    player.body.y = game.surface + DEEP * TILE
    assert game.place_of(player) == (biome, True)
