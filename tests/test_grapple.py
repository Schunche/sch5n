# Copyright (c) 2026 Schunche
"""The grappling hook: flying, latching, pulling, letting go and drawing."""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest

from sch5n.client.world_view import ROPE_STEP, draw_hooks, rope_points
from sch5n.game.content import AIR
from sch5n.game.crafting import crafted
from sch5n.game.grapple import Hook, HookState
from sch5n.game.inventory import ItemStack
from sch5n.game.session import Game, TickInput
from sch5n.net.protocol import PROTOCOL_VERSION
from sch5n.server.server import Server, player_state
from tests import test_server as net
from tests.test_mobs import make_game
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.client.assets import ClientAssets
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.game.content import Content
    from sch5n.game.player import Player

TILE = 32
ANCHOR = (5, 4)
"""A dirt block hanging in the air, up and to the right of the player."""
FAR = (30, 6)
"""Open sky, too far for the hook."""
FLIGHT_TICKS = 80
"""More than enough for a hook to cross its whole range."""
PULL_TICKS = 25
HOOK_PROTOCOL = 24
"""Protocol version that added the hook to player states."""
COLOR_PARTS = 4
"""Red, green, blue and alpha."""
ROPE_ENDS = 2
"""Points of a rope too short to need any between its ends."""
GROUND = 10 * TILE
"""World y of the top of the flat ground."""


def hooked(content: Content) -> Game:
    """Start a game with the player holding a grappling hook.

    A block hangs in the air to latch onto.

    Returns:
        Game: The game.

    """
    game = make_game(content)
    inventory = game.player.inventory
    inventory.slots[inventory.selected] = ItemStack(
        content.items["grappling_hook"]
    )
    game.tilemap.set(*ANCHOR, content.blocks.id_of("dirt"))
    for _ in range(30):
        game.tick(TickInput())
    return game


def shoot(game: Game, target: tuple[int, int] = ANCHOR) -> None:
    """Press use once with the cursor on a tile, then let go."""
    game.tick(TickInput(use=True, target=target))
    game.tick(TickInput())


def latch(game: Game) -> Player:
    """Shoot at the anchor and wait for the hook to stick.

    Returns:
        Player: The player, with a latched hook.

    """
    shoot(game)
    for _ in range(FLIGHT_TICKS):
        hook = game.player.hook
        if hook is not None and hook.state is HookState.LATCHED:
            break
        game.tick(TickInput())
    hook = game.player.hook
    assert hook is not None
    assert hook.state is HookState.LATCHED
    return game.player


def distance_to_hook(player: Player) -> float:
    """Measure how far the middle of the player is from its hook.

    Returns:
        float: Pixels.

    """
    hook = player.hook
    assert hook is not None
    cx, cy = player.body.center
    return math.hypot(hook.x - cx, hook.y - cy)


def test_recipe_makes_the_hook_from_iron_and_string(content: Content) -> None:
    """Three iron ingots and two string craft a grappling hook at a smithy."""
    game = Game(content, flat_world(content))
    inventory = game.inventory
    inventory.resize_crafting(3)
    inventory.stations = frozenset({"smithy"})
    iron, string = content.items["iron_ingot"], content.items["string"]
    for index in (0, 1, 4):
        inventory.crafting[index] = ItemStack(iron)
    for index in (6, 7):
        inventory.crafting[index] = ItemStack(string)
    result = crafted(inventory, content)
    assert result is not None
    assert result.item.name == "grappling_hook"
    assert content.items["grappling_hook"].spec.description


def test_hook_latches_on_a_solid_tile(content: Content) -> None:
    """A hook shot at a block sticks to it, at the block's face."""
    game = hooked(content)
    player = latch(game)
    hook = player.hook
    assert hook is not None
    assert hook.tile == ANCHOR
    assert game.tilemap.is_solid(*ANCHOR)
    assert not game.tilemap.is_solid(int(hook.x // TILE), int(hook.y // TILE))
    assert abs(hook.x - (ANCHOR[0] + 0.5) * TILE) <= TILE
    assert abs(hook.y - (ANCHOR[1] + 0.5) * TILE) <= TILE


def test_latched_hook_pulls_the_player_closer(content: Content) -> None:
    """While latched, the player is dragged towards the hook point."""
    game = hooked(content)
    player = latch(game)
    before = distance_to_hook(player)
    for _ in range(PULL_TICKS):
        game.tick(TickInput())
    assert distance_to_hook(player) < before / 2
    assert player.body.y < GROUND - player.body.h  # Lifted off the ground.


def test_hanging_player_falls_slower(content: Content) -> None:
    """Gravity is weaker while the hook holds."""
    game = hooked(content)
    player = latch(game)
    hook = player.hook
    assert hook is not None
    # Put the hook on the player, so the pull is nothing but hanging there.
    hook.x, hook.y = player.body.center
    player.body.vx = player.body.vy = 0.0
    player.tick(game.tilemap, 0)
    gravity = game.config.physics.gravity
    assert 0 < player.body.vy < gravity


def test_jump_releases_and_keeps_momentum(content: Content) -> None:
    """Jumping lets go; the player keeps flying the way it was pulled."""
    game = hooked(content)
    player = latch(game)
    for _ in range(10):
        game.tick(TickInput())
    vx, vy = player.body.vx, player.body.vy
    assert vy < 0
    game.tick(TickInput(jump=True))
    assert player.hook is None
    assert player.body.vy < 0
    assert abs(player.body.vx) > abs(vx) / 2
    assert abs(player.body.vy) > abs(vy) / 2
    game.tick(TickInput())
    assert player.hook is None


def test_using_the_hook_again_lets_go(content: Content) -> None:
    """A second click takes the hook back; it does not shoot a new one."""
    game = hooked(content)
    player = latch(game)
    game.tick(TickInput(use=True, target=ANCHOR))
    assert player.hook is None
    game.tick(TickInput())
    assert player.hook is None


def test_holding_use_shoots_only_once(content: Content) -> None:
    """Only a fresh press acts, so a held button does not flicker the hook."""
    game = hooked(content)
    for _ in range(3):
        game.tick(TickInput(use=True, target=ANCHOR))
    assert game.player.hook is not None


def test_out_of_range_hook_comes_back(content: Content) -> None:
    """A hook that finds nothing in 12 tiles turns round and is caught."""
    game = hooked(content)
    shoot(game, FAR)
    seen = set()
    farthest = 0.0
    for _ in range(FLIGHT_TICKS):
        hook = game.player.hook
        if hook is None:
            break
        seen.add(hook.state)
        cx, cy = game.player.body.center
        farthest = max(farthest, math.hypot(hook.x - cx, hook.y - cy))
        game.tick(TickInput())
    assert game.player.hook is None
    assert seen == {HookState.FLYING, HookState.RETURNING}
    reach = content.items["grappling_hook"].spec.hook_range * TILE
    assert reach * 0.9 < farthest < reach + 2 * TILE
    assert game.player.body.vx == 0  # Nothing pulled the player.


def test_breaking_the_latched_tile_releases(content: Content) -> None:
    """When the block the hook is in goes, so does the hook."""
    game = hooked(content)
    player = latch(game)
    game.tilemap.set(*ANCHOR, AIR)
    game.tick(TickInput())
    assert player.hook is None


def test_putting_the_hook_away_releases(content: Content) -> None:
    """Switching to another item drops the hook."""
    game = hooked(content)
    player = latch(game)
    player.inventory.slots[player.inventory.selected] = None
    game.tick(TickInput())
    assert player.hook is None


def test_hook_latches_on_the_first_solid_tile(content: Content) -> None:
    """The hook sticks to what is in the way, not to the cursor's tile."""
    game = hooked(content)
    dirt = content.blocks.id_of("dirt")
    for y in range(4, 9):
        game.tilemap.set(3, y, dirt)
    player = latch(game)
    assert player.hook is not None
    assert player.hook.tile is not None
    assert player.hook.tile[0] < ANCHOR[0]


def test_respawning_drops_the_hook(content: Content) -> None:
    """A player sent back to spawn does not stay on a line."""
    game = hooked(content)
    player = latch(game)
    game.hurt_player(player, 10**3, "was hooked")
    assert player.hook is None


def test_protocol_version_was_bumped() -> None:
    """Every player now carries a hook, which older peers do not know."""
    assert PROTOCOL_VERSION >= HOOK_PROTOCOL


def test_rope_runs_from_hand_to_hook() -> None:
    """The rope is drawn as evenly spaced points, ends included."""
    points = rope_points((0.0, 0.0), (30.0, 40.0))
    assert points[0] == (0.0, 0.0)
    assert points[-1] == (30.0, 40.0)
    gaps = list(map(math.dist, points, points[1:], strict=False))
    assert max(gaps) <= ROPE_STEP + 1e-6
    assert len(rope_points((3.0, 3.0), (3.0, 3.0))) == ROPE_ENDS


def test_hook_is_told_to_everyone(content: Content) -> None:
    """A player's state carries the hook, so every client can draw it."""
    game = hooked(content)
    assert player_state(0, game.player).hook is None
    player = latch(game)
    hook = player.hook
    assert isinstance(hook, Hook)
    state = player_state(0, player).hook
    assert state is not None
    assert (state.x, state.y) == (hook.x, hook.y)
    assert state.state == "latched"


@pytest.fixture
def server(content: Content) -> Server:
    """Run a server on a flat world with a block hanging in the air.

    Returns:
        Server: The server.

    """
    server = Server(content, flat_world(content), net.SETUP, name="test")
    server.game.tilemap.set(*ANCHOR, content.blocks.id_of("dirt"))
    return server


def test_prediction_agrees_with_the_pull(
    server: Server, content: Content
) -> None:
    """A lagging client predicts the pull and ends up where the server is."""
    session = net.lagged(server, content)
    world = session.world
    assert world is not None
    player = net.own_player(session)
    on_server = server.game.players[world.local_id]
    inventory = on_server.inventory
    inventory.slots[inventory.selected] = ItemStack(
        content.items["grappling_hook"]
    )
    on_server.use_cooldown = net.LAG_TICKS * 3  # Ready to shoot.
    net.play(server, session, 1, TickInput())
    net.play(server, session, 1, TickInput(use=True, target=ANCHOR))
    net.play(server, session, 4 * net.LAG_TICKS, TickInput())
    # The own player is pulled on the client as well, ahead of the server.
    assert player.hook is not None
    assert player.body.y < GROUND - player.body.h
    assert player.body.y < on_server.body.y
    net.step(server, [session], 3 * net.LAG_TICKS)
    assert not world.pending
    assert (player.body.x, player.body.y) == (
        on_server.body.x,
        on_server.body.y,
    )
    assert on_server.hook is not None
    assert (player.hook.x, player.hook.y) == (
        on_server.hook.x,
        on_server.hook.y,
    )

    # Letting go by jumping is predicted too, and the server agrees.
    net.play(server, session, 1, TickInput(jump=True))
    assert player.hook is None
    net.step(server, [session], 3 * net.LAG_TICKS)
    assert on_server.hook is None
    assert (player.body.x, player.body.y) == (
        on_server.body.x,
        on_server.body.y,
    )


class Recorder:
    """Stands in for a sprite batch and remembers what is queued."""

    def __init__(self) -> None:
        """Start with nothing queued."""
        self.shapes: list[tuple[float, float, float, float]] = []
        self.sprites: list[tuple[float, float, float, float]] = []

    def shape(
        self,
        rect: tuple[float, float, float, float],
        color: tuple[float, ...],
        *,
        pixel: float,
    ) -> None:
        """Remember a shape."""
        assert len(color) == COLOR_PARTS
        assert pixel == 0
        self.shapes.append(rect)

    def sprite(
        self,
        atlas: object,
        rect: tuple[float, float, float, float],
        *_: object,
    ) -> None:
        """Remember a sprite."""
        assert atlas is None
        self.sprites.append(rect)


def test_rope_and_head_are_drawn_for_every_player(content: Content) -> None:
    """Each player with a hook out gets a rope and a head, others none."""
    game = hooked(content)
    latch(game)
    other = hooked(content).player
    region = SimpleNamespace(width=16, height=16)
    assets = SimpleNamespace(atlas=None, shots={"grappling_hook": region})
    batch = Recorder()
    draw_hooks(
        cast("SpriteBatch", batch),
        cast("ClientAssets", assets),
        {1: game.player, 2: other},
    )
    assert len(batch.sprites) == 1
    assert len(batch.shapes) > 1


def test_hotbar_changes_wait_for_inputs_sent_before_them(
    content: Content,
) -> None:
    """A hook in hand stays in hand for the inputs queued ahead of a switch."""
    from sch5n.net.protocol import InventoryAction

    server = Server(content, flat_world(content), net.SETUP, name="test")
    session = net.join(server, content)
    player = server.game.players[server.clients[0].player_id or 0]
    inventory = player.inventory
    inventory.slots[inventory.selected] = ItemStack(
        content.items["grappling_hook"]
    )
    start = inventory.selected
    burst = 6
    for _ in range(burst):
        session.send_input(TickInput())
    session.inventory(InventoryAction.SELECT, (start + 1) % 9)
    server.step()
    assert server.clients[0].inputs
    assert inventory.selected == start
    while server.clients[0].inputs:
        assert inventory.selected == start
        server.step()
    server.step()
    assert inventory.selected == (start + 1) % 9
