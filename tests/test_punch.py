# Copyright (c) 2026 Schunche
"""Punching with a bare hand or a plain item is a visible jab."""

from __future__ import annotations

import itertools
from typing import TYPE_CHECKING

import pytest

from sch5n.game.config import GameMode
from sch5n.game.inventory import ItemStack
from sch5n.game.mining import HAND_USE_TICKS
from sch5n.game.session import GameSetup, TickInput
from sch5n.server.server import Server
from tests.test_mobs import TILE, add_slime, make_game
from tests.test_server import LAG_TICKS, join, lagged, own_player, play, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.game.session import Game

EMPTY = 8
"""A hotbar slot with nothing in it."""
SLOT = 2
BESIDE = (1, 10)
"""The dirt just beside the player on the flat world."""
SETUP = GameSetup(seed=1, spawn=(0, 0))
TOUGH = 1000
MIN_JABS = 3
"""Jabs four hand blows' time must hold, at least."""
RESTED = 10**6
"""A use cooldown long over."""


def jabs(game: Game, ticks: int, target: tuple[int, int]) -> list[int]:
    """Hold use on a tile and note the ticks at which a new jab starts.

    Returns:
        list[int]: Ticks of the new swings.

    """
    started = []
    last = None
    for tick in range(ticks):
        game.tick(TickInput(use=True, target=target))
        swing = game.player.swing
        if swing is not None and swing is not last:
            started.append(tick)
        last = swing
    return started


def hold(game: Game, content: Content, item: str) -> None:
    """Put an item in a hotbar slot and select it."""
    game.inventory.slots[SLOT] = ItemStack(content.items[item])
    game.inventory.select(SLOT)


def test_a_bare_hand_punching_a_block_jabs(content: Content) -> None:
    """The jab is a punch swing with nothing in hand, as long as configured."""
    game = make_game(content)
    game.inventory.select(EMPTY)
    game.player.use_cooldown = RESTED
    game.tick(TickInput(use=True, target=BESIDE))
    swing = game.player.swing
    assert swing is not None
    assert swing.item is None
    assert swing.punch
    jab = round(content.game.player.jab_seconds * content.game.tick_rate)
    assert swing.duration == jab
    assert swing.target is None  # the hand's blow lands at once


def test_a_jab_faces_what_it_hits(content: Content) -> None:
    """Punching to the left turns the player that way."""
    game = make_game(content)
    game.inventory.select(EMPTY)
    game.player.use_cooldown = RESTED
    game.tick(TickInput(use=True, target=(-2, 10)))
    assert game.player.facing_left


def test_blocks_are_punched_at_the_hand_rate(content: Content) -> None:
    """A held button jabs once per hand blow, never faster."""
    game = make_game(content)
    game.inventory.select(EMPTY)
    started = jabs(game, HAND_USE_TICKS * 4, BESIDE)
    assert len(started) >= MIN_JABS
    gaps = {b - a for a, b in itertools.pairwise(started)}
    assert gaps == {HAND_USE_TICKS}


@pytest.mark.parametrize("mode", [GameMode.SURVIVAL, GameMode.CREATIVE])
def test_creatures_are_punched_at_the_punch_rate(
    content: Content, mode: GameMode
) -> None:
    """A jab goes with each punch at a creature: two a second."""
    game = make_game(content, mode)
    slime = add_slime(game, game.player.body.x + TILE)
    slime.health = TOUGH
    # Slimes hop at random; one that hops off would dodge a punch.
    slime.hop_wait = RESTED
    game.inventory.select(EMPTY)
    rate = content.game.tick_rate
    for _ in range(rate):
        game.tick(TickInput())
    tile = (
        int(slime.body.center[0] // TILE),
        int(slime.body.center[1] // TILE),
    )
    started = jabs(game, rate, tile)
    assert len(started) == round(1 / content.game.player.punch_seconds)
    assert TOUGH - slime.health == len(started)


def test_a_punch_at_air_or_hard_stone_does_not_jab(content: Content) -> None:
    """Nothing is hit: no swing, so nothing animates for no reason."""
    game = make_game(content)
    game.inventory.select(EMPTY)
    game.tilemap.set(2, 9, content.blocks.id_of("stone"))
    assert not jabs(game, HAND_USE_TICKS * 2, (2, 8))  # air
    assert not jabs(game, HAND_USE_TICKS * 2, (2, 9))  # stone, by hand


def test_picking_a_plant_jabs(content: Content) -> None:
    """A sapling comes up whole in the hand, with a jab."""
    game = make_game(content)
    game.inventory.select(EMPTY)
    game.tilemap.set(1, 9, content.blocks.id_of("oak_sapling"))
    game.tick(TickInput(use=True, target=(1, 9)))
    assert game.tilemap.get(1, 9) == 0
    swing = game.player.swing
    assert swing is not None
    assert swing.punch


@pytest.mark.parametrize("item", ["apple", "dirt_block", "torch"])
def test_a_plain_item_punches_with_the_item_in_hand(
    content: Content, item: str
) -> None:
    """The jab holds the item."""
    game = make_game(content)
    hold(game, content, item)
    game.player.use_cooldown = RESTED
    game.tick(TickInput(use=True, target=BESIDE))
    swing = game.player.swing
    assert swing is not None
    assert swing.punch
    assert swing.item is content.items[item]


def test_tools_and_weapons_do_not_jab_at_blocks(content: Content) -> None:
    """A pickaxe swings and a sword never punches a block."""
    game = make_game(content)
    hold(game, content, "iron_pickaxe")
    game.player.use_cooldown = RESTED
    game.tick(TickInput(use=True, target=BESIDE))
    assert game.player.swing is not None
    assert not game.player.swing.punch
    game = make_game(content)
    hold(game, content, "iron_sword")
    game.player.use_cooldown = RESTED
    game.tick(TickInput(use=True, target=BESIDE))
    assert game.player.swing is None or not game.player.swing.punch


def test_a_jab_does_no_blade_damage(content: Content) -> None:
    """A tool in the fist hurts a creature only by the punch itself."""
    game = make_game(content)
    slime = add_slime(game, game.player.body.x + TILE)
    slime.health = TOUGH
    hold(game, content, "iron_pickaxe")
    game.player.start_swing(content.items["iron_pickaxe"], 100, punch=True)
    for _ in range(10):
        game.tick(TickInput())
    assert slime.health == TOUGH


@pytest.fixture
def server(content: Content) -> Server:
    """Run a server on a flat world.

    Returns:
        Server: The server.

    """
    return Server(content, flat_world(content), SETUP, name="test")


def test_other_players_see_the_jab(server: Server, content: Content) -> None:
    """A punch by one client is in the snapshot another gets."""
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob], 3)
    assert alice.world is not None
    assert bob.world is not None
    mine = server.game.players[alice.world.local_id]
    mine.inventory.select(EMPTY)
    mine.use_cooldown = RESTED
    seen = []
    for _ in range(HAND_USE_TICKS):
        alice.send_input(TickInput(use=True, target=BESIDE))
        step(server, [alice, bob])
        other = bob.world.players[alice.world.local_id]
        if other.swing is not None:
            seen.append((other.swing.item, other.swing.punch))
    assert seen
    assert set(seen) == {(None, True)}


def test_the_own_client_jabs_before_the_server_answers(
    server: Server, content: Content
) -> None:
    """The punch is predicted like a tool swing, and matches the server."""
    session = lagged(server, content)
    world = session.world
    assert world is not None
    player = own_player(session)
    on_server = server.game.players[world.local_id]
    on_server.inventory.select(EMPTY)
    play(server, session, HAND_USE_TICKS + 3 * LAG_TICKS, TickInput())
    assert world.inventory.selected == EMPTY
    play(server, session, 1, TickInput(use=True, target=BESIDE))
    assert player.swing is not None  # a round trip before the server's
    assert player.swing.punch
    assert player.swing.item is None
    assert on_server.swing is None
    play(server, session, 2 * LAG_TICKS, TickInput(use=True, target=BESIDE))
    assert on_server.swing is not None
    assert on_server.swing.punch


def test_the_client_does_not_jab_at_nothing(
    server: Server, content: Content
) -> None:
    """Air gets no predicted jab."""
    session = lagged(server, content)
    world = session.world
    assert world is not None
    player = own_player(session)
    server.game.players[world.local_id].inventory.select(EMPTY)
    play(server, session, HAND_USE_TICKS + 3 * LAG_TICKS, TickInput())
    play(server, session, 4, TickInput(use=True, target=(2, 5)))
    assert player.swing is None
