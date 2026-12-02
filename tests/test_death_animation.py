# Copyright (c) 2026 Schunche
"""Deaths are shown going: the game is done at once, clients animate."""

from __future__ import annotations

from typing import TYPE_CHECKING

import moderngl
import numpy as np
import pytest

from sch5n.client.death_fx import (
    PLAYER_TIMING,
    TIMINGS,
    Deaths,
    Fall,
    Style,
    style_of,
    timing_of,
)
from sch5n.client.render.atlas import Region
from sch5n.game.death import MAX_DEATHS, PLAYER, Death
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.math.rect import Rect
from sch5n.net.protocol import DeathState, ProtocolError, Snapshot
from sch5n.server.server import SEND_REACH_X, SEND_REACH_Y, Server, nearby
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App
    from sch5n.game.content import Content

TILE = 32
GROUND = 10 * TILE
"""Top of the flat world's dirt."""
SETUP = GameSetup(seed=1, spawn=(0, 0), cheats=True)
SHEEP_ID = 7
ZOMBIE_ID = 42
SHORTEST = 24
"""Ticks of the shortest death allowed: 0.4 seconds."""
LONGEST = 48
"""Ticks of the longest: 0.8 seconds."""
PICTURE = Region(0.0, 0.0, 0.1, 0.1, 32, 32)
"""Some picture in the atlas, for deaths that are not drawn."""


def put(game: Game, kind: str, x: float, mob_id: int = 7) -> Mob:
    """Stand a creature on the ground.

    Returns:
        Mob: The creature.

    """
    mob = Mob(KINDS[kind], (x, GROUND - KINDS[kind].size[1]))
    game.mobs[mob_id] = mob
    return mob


def test_a_creature_is_gone_at_once_and_its_death_noted(
    content: Content,
) -> None:
    """The game drops it the tick it dies; the death says where it was."""
    game = Game(content, flat_world(content), SETUP)
    sheep = put(game, "sheep", 64.0, SHEEP_ID)
    sheep.facing_left = True
    game._mob_died(SHEEP_ID)  # ruff: ignore[private-member-access]
    assert SHEEP_ID not in game.mobs
    (death,) = game.deaths
    assert death.kind == "sheep"
    assert death.mob == SHEEP_ID
    assert death.player is None
    assert (death.x, death.y) == (sheep.body.x, sheep.body.y)
    assert (death.w, death.h) == (sheep.body.w, sheep.body.h)
    assert death.facing_left


def test_loot_still_drops_the_tick_it_dies(content: Content) -> None:
    """The animation waits for nothing: the drop is there at once."""
    dropped = False
    for seed in range(20):
        game = Game(
            content, flat_world(content), GameSetup(seed=seed, spawn=(0, 0))
        )
        put(game, "slime", 0.0)
        game._mob_died(7)  # ruff: ignore[private-member-access]
        assert not game.mobs
        dropped = dropped or bool(game.floating_items)
    assert dropped


def test_a_player_death_is_noted_where_it_fell(content: Content) -> None:
    """Noted before the player is sent back to spawn, but not in the void."""
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    player = game.player
    game.tick(TickInput())
    player.body.x += 200
    where = (player.body.x, player.body.y)
    assert game.hurt_player(player, 1000, "was tested")
    (death,) = game.deaths
    assert death.kind == PLAYER
    assert death.player == 0
    assert (death.x, death.y) == where
    assert player.body.x != where[0]
    game.deaths.clear()
    player.body.y = game.void_y + 100
    game.tick(TickInput())
    assert player.deaths == 2  # ruff: ignore[magic-value-comparison]
    assert not game.deaths


def test_old_deaths_are_let_go(content: Content) -> None:
    """A game nobody serves does not keep deaths without end."""
    game = Game(content, flat_world(content), SETUP)
    for index in range(MAX_DEATHS + 10):
        put(game, "slime", 0.0, index)
        game._mob_died(index)  # ruff: ignore[private-member-access]
    assert len(game.deaths) == MAX_DEATHS
    assert game.deaths[-1].mob == MAX_DEATHS + 9


def test_clients_hear_of_deaths(content: Content) -> None:
    """Every client near gets the death, with the creature as last seen."""
    server = Server(content, flat_world(content), SETUP, name="test")
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob], 3)
    game = server.game
    put(game, "zombie", 96.0, ZOMBIE_ID)
    step(server, [alice, bob])
    seen = alice.world
    assert seen is not None
    assert ZOMBIE_ID in seen.mobs
    game._mob_died(ZOMBIE_ID)  # ruff: ignore[private-member-access]
    assert ZOMBIE_ID not in game.mobs
    step(server, [alice, bob])
    assert not game.deaths
    for session in (alice, bob):
        world = session.world
        assert world is not None
        assert ZOMBIE_ID not in world.mobs
        (death,) = world.take_deaths()
        assert death.kind == "zombie"
        assert death.mob == ZOMBIE_ID
        assert death.seen is not None
        assert death.seen.kind is KINDS["zombie"]
        assert world.take_deaths() == []
    step(server, [alice, bob])
    assert alice.world is not None
    assert alice.world.take_deaths() == []


def test_any_death_near_is_heard_with_its_voice(content: Content) -> None:
    """Killed by anything, nobody swinging, a creature still cries out."""
    server = Server(content, flat_world(content), SETUP, name="test")
    alice = join(server, content, "alice")
    step(server, [alice], 3)
    game = server.game
    put(game, "zombie", 96.0, ZOMBIE_ID)
    put(game, "sheep", 128.0, SHEEP_ID)
    step(server, [alice])
    world = alice.world
    assert world is not None
    assert all(player.swing is None for player in world.players.values())
    world.take_mob_hits()
    game._mob_died(ZOMBIE_ID)  # ruff: ignore[private-member-access]
    game._mob_died(SHEEP_ID)  # ruff: ignore[private-member-access]
    step(server, [alice])
    hits = world.take_mob_hits()
    assert sorted((hit.kind, hit.mob) for hit in hits if hit.killed) == [
        ("sheep", SHEEP_ID),
        ("zombie", ZOMBIE_ID),
    ]
    zombie = next(hit for hit in hits if hit.kind == "zombie")
    assert zombie.x == pytest.approx(
        96.0 + KINDS["zombie"].size[0] / 2, abs=TILE
    )
    assert world.take_mob_hits() == []


def test_a_creature_that_only_leaves_is_not_a_death_cry(
    content: Content,
) -> None:
    """Gone without a death in the snapshot, no voice is made up for it."""
    server = Server(content, flat_world(content), SETUP, name="test")
    alice = join(server, content, "alice")
    step(server, [alice], 3)
    game = server.game
    put(game, "zombie", 96.0, ZOMBIE_ID)
    step(server, [alice])
    world = alice.world
    assert world is not None
    world.take_mob_hits()
    del game.mobs[ZOMBIE_ID]
    step(server, [alice])
    assert ZOMBIE_ID not in world.mobs
    assert world.take_mob_hits() == []


def test_a_player_hears_of_its_own_death_from_spawn(content: Content) -> None:
    """Far from where it now stands, its own death is still sent."""
    server = Server(content, flat_world(content), SETUP, name="test")
    alice = join(server, content, "alice")
    step(server, [alice], 3)
    world = alice.world
    assert world is not None
    player = server.game.players[world.local_id]
    server.game.hurt_player(player, 1000, "was tested")
    step(server, [alice])
    (death,) = world.take_deaths()
    assert death.player == world.local_id
    assert player.deaths == 1


def test_far_creature_deaths_are_not_sent() -> None:
    """Only what a player could see dying is sent; players always are."""
    far = DeathState(kind="slime", x=SEND_REACH_X * 2, y=0, w=10, h=10)
    near = DeathState(kind="slime", x=10, y=0, w=10, h=10)
    player = DeathState(
        kind=PLAYER, x=SEND_REACH_X * 2, y=0, w=10, h=10, player=1
    )
    snapshot = Snapshot(
        tick=0, wind=0, players=[], items=[], deaths=[far, near, player]
    )
    sent = nearby(snapshot, 0, 0, (SEND_REACH_X, SEND_REACH_Y))
    assert sent.deaths == [near, player]


def test_unknown_creatures_are_refused(content: Content) -> None:
    """A death of a kind the client does not know is a protocol error."""
    server = Server(content, flat_world(content), SETUP, name="test")
    alice = join(server, content, "alice")
    world = alice.world
    assert world is not None
    bad = Snapshot(
        tick=1,
        wind=0,
        players=[],
        items=[],
        deaths=[DeathState(kind="dragon", x=0, y=0, w=1, h=1)],
    )
    with pytest.raises(ProtocolError):
        world.apply_snapshot(bad)


@pytest.mark.parametrize(
    ("kind", "style"),
    [
        ("zombie", Style.TOPPLE),
        ("sheep", Style.TOPPLE),
        ("slime", Style.SPLAT),
        ("slime_baron", Style.SPLAT),
        ("bird", Style.DROP),
        ("bat", Style.DROP),
        ("fish", Style.FLOAT),
        (PLAYER, Style.TOPPLE),
    ],
)
def test_every_kind_has_a_way_to_die(kind: str, style: Style) -> None:
    """Slimes splat, fliers drop, swimmers float, the rest topple."""
    assert style_of(kind) is style


def test_deaths_are_short_and_bosses_bigger() -> None:
    """0.4 to 0.8 seconds at 60 ticks; a boss longer, with more motes."""
    for kind in KINDS:
        life = timing_of(kind).life
        assert SHORTEST <= life <= LONGEST, kind
    assert SHORTEST <= PLAYER_TIMING.life <= LONGEST
    boss = timing_of("slime_baron")
    assert boss.life > TIMINGS[Style.SPLAT].life
    assert boss.motes > TIMINGS[Style.SPLAT].motes


def death_of(kind: str, x: float = 100.0, player: int | None = None) -> Death:
    """Make a death standing on the ground at `x`.

    Returns:
        Death: The death.

    """
    w, h = (20, 50) if kind == PLAYER else KINDS[kind].size
    return Death(kind, x, GROUND - h, w, h, player=player)


@pytest.mark.parametrize("kind", [*KINDS, PLAYER])
def test_a_death_plays_and_cleans_up(content: Content, kind: str) -> None:
    """It flashes, turns, bursts into motes, fades and is gone."""
    deaths = Deaths()
    fall = Fall(death_of(kind), PICTURE, (32, 32), ((10, 200, 10),))
    deaths.start(fall)
    tint = fall.tint()
    assert tint[0] > 1 or tint[1] < 1  # flashing
    tilemap = flat_world(content)
    poses = []
    for _ in range(fall.timing.life * 3):
        if not deaths:
            break
        poses.append(fall.pose())
        deaths.tick(tilemap, TILE)
    assert not deaths
    assert fall.done
    assert fall.timing.life <= fall.age <= fall.timing.life * 2
    assert poses[-1].tint[3] < poses[0].tint[3]
    assert poses[0].rect != poses[-1].rect or (
        poses[0].transform != poses[-1].transform
    )


def test_fliers_land_on_the_ground(content: Content) -> None:
    """A dead bird drops onto the ground, not through it."""
    death = Death("bird", 100, GROUND - 100, 20, 16)
    fall = Fall(death, PICTURE, (20, 16))
    tilemap = flat_world(content)
    for _ in range(fall.timing.life):
        fall.tick(tilemap, TILE)
    assert fall.landed
    assert death.y + death.h + fall.shift == pytest.approx(GROUND)


def test_a_death_bursts_into_its_own_colours() -> None:
    """Its motes take the creature's colours (and dust)."""
    fall = Fall(death_of("slime"), None, (32, 32), ((1, 2, 3),))
    assert fall.motes
    assert {mote.color for mote in fall.motes} <= {(1, 2, 3)}


def test_no_ghosts_are_left() -> None:
    """Deaths far out of view, or of players who left, are let go."""
    deaths = Deaths()
    deaths.start(Fall(death_of("zombie", 100), None, (32, 32)))
    deaths.start(Fall(death_of("zombie", 90_000), None, (32, 32)))
    deaths.start(Fall(death_of(PLAYER, 120, player=3), None, (20, 50)))
    deaths.start(Fall(death_of(PLAYER, 140, player=4), None, (20, 50)))
    deaths.tick(view=Rect(0, 0, 800, 600), players={4})
    assert [fall.death.x for fall in deaths] == [100, 140]
    deaths.clear()
    assert not deaths


def test_the_camera_waits_on_a_fallen_player() -> None:
    """Its own player's body is held while shown, then let go."""
    deaths = Deaths()
    fall = Fall(death_of(PLAYER, 300, player=1), PICTURE, (20, 50))
    deaths.start(fall)
    assert deaths.held(1) == fall.death.center
    assert deaths.held(2) is None
    assert deaths.held(None) is None
    for _ in range(PLAYER_TIMING.life):
        deaths.tick()
    assert deaths.held(1) is None


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with its own settings file.

    Yields:
        App: The application.

    """
    import glfw  # ruff: ignore[import-outside-top-level]

    from sch5n.client.app import App, Options  # ruff: ignore[import-outside-top-level]
    from sch5n.client.window import WindowError  # ruff: ignore[import-outside-top-level]

    user = tmp_path_factory.mktemp("user")
    try:
        application = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


def test_a_death_is_drawn_in_a_game_and_goes(app: App) -> None:
    """In single player a killed creature is drawn falling, then nothing."""
    from sch5n.client.scenes.play import PlayScene  # ruff: ignore[import-outside-top-level]

    play = PlayScene.singleplayer(app)
    server = play.server
    assert server is not None
    game = server.game
    for _ in range(5):
        play.tick()
    player = game.player
    kind = KINDS["zombie"]
    mob = Mob(kind, (player.body.x + 120, player.body.y))
    game.mobs[999] = mob
    play.tick()
    game._mob_died(999)  # ruff: ignore[private-member-access]
    play.tick()
    deaths = play.renderer.deaths
    assert len(deaths) == 1
    (fall,) = deaths
    assert fall.region is not None
    assert fall.colors != ()

    def drawn() -> np.ndarray:
        play.render()
        app.batch.flush()
        _, _, w, h = app.ctx.viewport
        data = app.ctx.screen.read(viewport=(0, 0, w, h), components=4)
        return np.frombuffer(data, np.uint8).reshape(h, w, 4)[::-1, :, :3]

    with_body = drawn()
    for _ in range(fall.timing.life * 2):
        play.tick()
    assert not deaths
    without = drawn()
    offset = play.camera.offset(app.screen)
    zoom = play.camera.zoom
    x = round((fall.death.center[0] - offset[0]) * zoom)
    y = round((fall.death.center[1] - offset[1]) * zoom)
    near = (slice(max(0, y - 40), y + 40), slice(max(0, x - 40), x + 40))
    assert not np.array_equal(with_body[near], without[near])
    play.leave()


def test_a_player_death_keeps_the_death_screen(app: App) -> None:
    """The death screen still shows, while the body falls where it died."""
    from sch5n.client.scenes.play import PlayScene  # ruff: ignore[import-outside-top-level]

    play = PlayScene.singleplayer(app)
    server = play.server
    assert server is not None
    for _ in range(5):
        play.tick()
    player = server.game.players[play.world.local_id]
    player.body.x += 200
    for _ in range(30):
        play.tick()
    where = player.body.center
    server.game.hurt_player(player, 1000, "was tested")
    play.tick()
    assert play.death_ticks > 0
    held = play.renderer.deaths.held(play.world.local_id)
    assert held is not None
    assert held[0] == pytest.approx(where[0])
    for _ in range(PLAYER_TIMING.life * 2):
        play.tick()
    assert play.renderer.deaths.held(play.world.local_id) is None
    assert not play.renderer.deaths
    play.leave()
