# Copyright (c) 2026 Schunche
"""Moment to moment feel: stepping, buffered jumps and the server agreeing."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import numpy as np
import pytest

from sch5n.client.render.batch import WHITE
from sch5n.client.world_view import (
    BLINK_TINT,
    HURT_FLASH_TICKS,
    HURT_TINT,
    Flashes,
    hurt_tint,
)
from sch5n.game.ambient import DEBRIS_LIFE, NUMBER_LIFE, Ambience
from sch5n.game.floating_item import FloatingItem
from sch5n.game.inventory import ItemStack
from sch5n.game.mobs import CONTACT_COOLDOWN, KINDS, Mob
from sch5n.game.player import STRIKE_AT, Player
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.game.vitals import Vitals
from sch5n.net.client import CRUMBS_HIT, CRUMBS_WALL
from sch5n.server.server import Server
from sch5n.world.tilemap import TileMap
from tests.test_server import SETUP, join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sch5n.game.content import Content

STEP_COLUMN = 3
CRUMB_COUNT = 9
MAGNET_TICKS = 45
"""Half a second or so."""
ARRIVED = 12
"""Pixels from the player at which an item counts as arrived."""
EDGE_OF_RANGE = 0.75
"""Share of the magnet range at which a far item starts."""
SURFACE_ROW = 10
WALK_TICKS = 160
EARLY_JUMPS = (5, 45, 70, 71, 95)
"""Ticks on which jump is pressed, some of them in the air."""


@pytest.fixture
def server(content: Content) -> Server:
    """Run a server on flat ground with a one block step to the right.

    Returns:
        Server: The server.

    """
    tilemap = flat_world(content)
    dirt = content.blocks.id_of("dirt")
    for x in range(STEP_COLUMN, 30):
        tilemap.set(x, SURFACE_ROW - 1, dirt)
    return Server(content, tilemap, SETUP, name="test")


def test_prediction_matches_the_server_over_steps_and_buffered_jumps(
    server: Server, content: Content
) -> None:
    """Walking into a step and buffered jumps run in `Player.tick`.

    So the client's prediction never differs from the server's player.
    """
    alice = join(server, content)
    assert alice.world is not None
    step(server, [alice], 90)  # fall and settle
    for tick in range(WALK_TICKS):
        alice.send_input(
            TickInput(
                move_x=1 if tick < WALK_TICKS // 2 else -1,
                jump=tick in EARLY_JUMPS,
                jump_held=tick in EARLY_JUMPS,
            )
        )
        step(server, [alice])
    mine = alice.world.player
    assert mine is not None
    theirs = next(iter(server.game.players.values()))
    assert (mine.body.x, mine.body.y) == (theirs.body.x, theirs.body.y)
    assert mine.jump_buffer == theirs.jump_buffer
    assert alice.world.corrections == 0


@pytest.fixture
def game(content: Content) -> Game:
    """Start a game on flat ground; the player holds an iron pickaxe.

    Returns:
        Game: The game, player at tile column 0.

    """
    return Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))


def swing_until_strike(game: Game, target: tuple[int, int]) -> int:
    """Hold use on a tile until its durability drops.

    Returns:
        int: Ticks the swing was in when the tile was hurt.

    """
    for _ in range(100):
        game.tick(TickInput(use=True, target=target))
        if game.tilemap.damage:
            swing = game.player.swing
            assert swing is not None
            return swing.age
    pytest.fail("the tile was never hurt")


def test_a_tool_hurts_the_tile_when_it_lands(game: Game) -> None:
    """The block is damaged late in the swing, not as it starts."""
    held = game.inventory.held
    assert held is not None
    use_time = held.item.spec.use_time
    age = swing_until_strike(game, (1, 10))
    assert age >= STRIKE_AT * use_time
    assert age < use_time


def test_putting_the_tool_away_spoils_the_blow(game: Game) -> None:
    """Switching items mid swing leaves the tile untouched."""
    game.tick(TickInput(use=True, target=(1, 10)))
    game.inventory.select(1)
    for _ in range(40):
        game.tick(TickInput())
    assert not game.tilemap.damage


def test_stepping_out_of_reach_spoils_the_blow(game: Game) -> None:
    """A tile that is out of reach when the tool lands is not hurt."""
    game.tick(TickInput(use=True, target=(1, 10)))
    game.player.body.x += 20 * game.config.tile_size
    for _ in range(40):
        game.tick(TickInput())
    assert not game.tilemap.damage


def test_hits_and_breaks_crumble_on_the_client(
    server: Server, content: Content
) -> None:
    """Blows and breaks toss crumbs on the client, which hears the blows."""
    alice = join(server, content)
    assert alice.world is not None
    step(server, [alice], 60)
    target = (-1, SURFACE_ROW)
    hit_seen = False
    broke = False
    most = 0
    for _ in range(400):
        alice.send_input(TickInput(use=True, target=target))
        step(server, [alice])
        world = alice.world
        hit_seen = hit_seen or bool(world.tile_hits)
        broke = broke or any(new == 0 for *_, new in world.tile_changes)
        most = max(most, len(world.ambience.chips))
        if broke:
            break
    assert hit_seen
    assert broke
    assert most >= CRUMBS_HIT


def test_a_wall_taken_down_crumbles_on_the_client(
    server: Server, content: Content
) -> None:
    """Pulling down a background wall tosses crumbs of the wall."""
    alice = join(server, content)
    assert alice.world is not None
    step(server, [alice], 60)
    wall = content.blocks.wall_id_of("stone_backwall")
    server.game.tilemap.set_wall(1, SURFACE_ROW + 4, wall)
    step(server, [alice], 3)
    assert not any(c.wall for c in alice.world.ambience.chips)
    server.game.tilemap.set_wall(1, SURFACE_ROW + 4, 0)
    step(server, [alice], 3)
    chips = [c for c in alice.world.ambience.chips if c.wall]
    assert len(chips) >= CRUMBS_WALL
    assert {c.block for c in chips} == {wall}


def test_the_damage_a_creature_takes_floats_up(
    server: Server, content: Content
) -> None:
    """The client shows how much health a creature lost."""
    alice = join(server, content)
    assert alice.world is not None
    slime = Mob(KINDS["slime"], (4 * 32, SURFACE_ROW * 32 - 40))
    server.game.mobs[0] = slime
    step(server, [alice], 2)
    health = slime.health
    slime.hit(2, 0)
    step(server, [alice])
    numbers = alice.world.ambience.numbers
    assert [n.text for n in numbers] == [str(health - slime.health)]
    assert not numbers[0].of_player


def test_the_killing_blow_shows_the_health_it_took(
    server: Server, content: Content
) -> None:
    """A creature that dies shows the health it had left."""
    alice = join(server, content)
    assert alice.world is not None
    slime = Mob(KINDS["slime"], (4 * 32, SURFACE_ROW * 32 - 40))
    server.game.mobs[0] = slime
    step(server, [alice], 2)
    left = slime.health
    slime.hit(left + 5, 0)
    server.game._mob_died(0)  # ruff: ignore[private-member-access]
    step(server, [alice])
    numbers = alice.world.ambience.numbers
    assert [n.text for n in numbers] == [str(left)]
    assert not numbers[0].of_player


def test_the_damage_a_player_takes_floats_up_too(
    server: Server, content: Content
) -> None:
    """Hurt players, others and the own, show the health they lost."""
    alice = join(server, content)
    bob = join(server, content, "bob")
    assert alice.world is not None
    step(server, [alice, bob], 30)
    hurt = server.game.players[alice.world.local_id].inventory.vitals
    hurt.health -= 4
    step(server, [alice, bob])
    for session in (alice, bob):
        assert session.world is not None
        numbers = session.world.ambience.numbers
        assert [n.text for n in numbers] == ["4"]
        # Red, to tell it from the blows that land on creatures.
        assert numbers[0].of_player


def test_a_hurt_player_blinks_and_flashes() -> None:
    """A hit tints the player red; the protection after it blinks."""
    assert hurt_tint(0) == WHITE
    assert hurt_tint(CONTACT_COOLDOWN, flash=3) == HURT_TINT
    assert hurt_tint(0, flash=1) == HURT_TINT
    seen = {hurt_tint(left) for left in range(1, CONTACT_COOLDOWN)}
    assert seen == {WHITE, BLINK_TINT}


def test_any_loss_of_health_flashes_the_player_red_once() -> None:
    """Arrows, falls and lava flash too, a respawn's protection does not."""
    players = {
        7: SimpleNamespace(vitals=Vitals(), hurt_cooldown=0),
        8: SimpleNamespace(vitals=Vitals(), hurt_cooldown=0),
    }
    flashes = Flashes()
    flashes.tick(cast("Mapping[int, Player]", players))
    assert flashes.left(7) == 0
    players[7].vitals.health -= 3
    flashes.tick(cast("Mapping[int, Player]", players))
    assert flashes.left(7) == HURT_FLASH_TICKS
    assert flashes.left(8) == 0
    # Healing, or the same health, adds nothing; the flash runs out.
    players[7].vitals.health += 2
    for _ in range(HURT_FLASH_TICKS):
        flashes.tick(cast("Mapping[int, Player]", players))
    assert flashes.left(7) == 0
    # A respawn with a long protection time: no red in the middle of it.
    players[8].hurt_cooldown = 180
    for left in range(180, 0, -1):
        players[8].hurt_cooldown = left
        flashes.tick(cast("Mapping[int, Player]", players))
        assert flashes.left(8) == 0
    del players[7]
    flashes.tick(cast("Mapping[int, Player]", players))
    assert flashes.left(7) == 0


def test_crumbs_and_numbers_die_out(content: Content) -> None:
    """Crumbs fall and vanish; numbers rise and vanish."""
    ambience = Ambience(content.game, np.random.default_rng(0))
    ambience.crumble((0, 0), content.blocks.id_of("stone"), 0, 32, 9)
    ambience.float_number("3", (10.0, 100.0))
    assert len(ambience.chips) == CRUMB_COUNT
    top = ambience.numbers[0].y
    ambience.tick(TileMap(content.blocks), None, 32)
    assert ambience.numbers[0].y < top
    assert all(chip.vy != 0 for chip in ambience.chips)
    for _ in range(max(NUMBER_LIFE, DEBRIS_LIFE[1])):
        ambience.tick(TileMap(content.blocks), None, 32)
    assert not ambience.chips
    assert not ambience.numbers


def test_a_dropped_item_far_in_range_comes_soon(content: Content) -> None:
    """An item near the edge of the magnet's range is not left dawdling."""
    config = content.game.floating_item
    tiles = TileMap(content.blocks)
    for x in range(-20, 20):
        tiles.set(x, SURFACE_ROW, content.blocks.id_of("dirt"))
    player = (0.0, SURFACE_ROW * 32 - 23.0)
    item = FloatingItem(
        ItemStack(content.items["dirt_block"], 1),
        (EDGE_OF_RANGE * config.magnet_range * 32, SURFACE_ROW * 32 - 16),
    )
    ticks = 0
    while abs(item.body.center[0] - player[0]) >= ARRIVED:
        item.tick(tiles, 32, config, player)
        ticks += 1
        assert ticks < MAGNET_TICKS
