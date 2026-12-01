# Copyright (c) 2026 Schunche
"""Player movement."""

import pytest

from sch5n.game.config import GameConfig, GameMode
from sch5n.game.inventory import Inventory
from sch5n.game.player import WEB_SPEED, Action, Player
from tests.conftest import floor
lazy from sch5n.game.content import Content
lazy from sch5n.world.tilemap import TileMap

CONFIG = GameConfig()


def make_player(
    mode: GameMode = GameMode.SURVIVAL, pos: tuple[float, float] = (0, 0)
) -> Player:
    """Create a player with an empty inventory.

    Returns:
        Player: The player.

    """
    return Player(CONFIG, Inventory(10), pos, mode)


def settle(player: Player, tilemap: TileMap, ticks: int = 120) -> None:
    """Let the player stand still for a while."""
    for _ in range(ticks):
        player.tick(tilemap, 0)


def test_falls_and_lands(tilemap: TileMap) -> None:
    """The player falls onto the ground and idles."""
    floor(tilemap, 4)
    player = make_player()
    settle(player, tilemap)
    assert player.body.y == 4 * 32 - CONFIG.player.size[1]
    assert player.action is Action.IDLE


def test_runs_and_accelerates(tilemap: TileMap) -> None:
    """Running speeds up to the maximum speed."""
    floor(tilemap, 4, -100, 100)
    player = make_player()
    settle(player, tilemap)
    x0 = player.body.x
    for _ in range(60):
        player.tick(tilemap, -1)
    assert player.action is Action.RUN
    assert player.facing_left
    assert player.body.vx == pytest.approx(-CONFIG.player.max_speed)
    assert player.body.x < x0 - 60


def test_survival_has_one_jump(tilemap: TileMap) -> None:
    """Survival players cannot jump in the air."""
    floor(tilemap, 4)
    player = make_player()
    settle(player, tilemap)
    assert player.jump()
    player.tick(tilemap, 0)
    assert not player.jump()
    assert player.body.vy < 0


def test_admin_can_jump_in_the_air() -> None:
    """Admin players can jump again mid air."""
    player = make_player(GameMode.ADMIN)
    assert player.jump()
    assert player.jump()


def wall_world(tilemap: TileMap) -> None:
    """Build a tall stone wall in column 3."""
    stone = tilemap.blocks.id_of("stone")
    for y in range(-20, 20):
        tilemap.set(3, y, stone)


def against_wall(tilemap: TileMap, player: Player) -> None:
    """Let a player fall along the wall, pushing against it."""
    for _ in range(30):
        player.tick(tilemap, 1)


def test_wall_slide_and_wall_jump(tilemap: TileMap) -> None:
    """Sliding down a wall slows the fall; wall jumps push away (admin)."""
    wall_world(tilemap)
    width = CONFIG.player.size[0]
    player = make_player(GameMode.ADMIN, pos=(3 * 32 - width - 1, 0))
    against_wall(tilemap, player)
    assert player.wall_slide
    assert player.action is Action.WALL_SLIDE
    assert player.body.vy <= CONFIG.player.wall_slide_speed
    assert not player.facing_left

    player.jump()
    assert player.body.vx < 0  # Pushed away from the wall.
    assert player.body.vy == -CONFIG.player.wall_jump_velocity[1]


def jump_height(tilemap: TileMap, *, hold: bool) -> float:
    """Jump from the ground and measure how high the player gets.

    Returns:
        float: Peak height in pixels.

    """
    floor(tilemap, 4, -100, 100)
    player = make_player()
    settle(player, tilemap)
    ground = player.body.y
    player.jump()
    peak = ground
    for _ in range(120):
        player.tick(tilemap, 0, jump_held=hold)
        peak = min(peak, player.body.y)
    return ground - peak


def test_holding_jump_jumps_higher(tilemap: TileMap) -> None:
    """A tap is a hop; holding the key reaches several tiles."""
    tap = jump_height(tilemap, hold=False)
    held = jump_height(tilemap, hold=True)
    tile = CONFIG.tile_size
    assert tap < 1.5 * tile
    assert held > 3 * tile
    assert held > 2 * tap


def test_rising_and_falling_actions(tilemap: TileMap) -> None:
    """The action tells rising from falling, for the animations."""
    floor(tilemap, 4, -100, 100)
    player = make_player()
    settle(player, tilemap)
    player.jump()
    seen: list[Action] = []
    for _ in range(120):
        player.tick(tilemap, 0)
        if not seen or seen[-1] is not player.action:
            seen.append(player.action)
    assert seen == [Action.JUMP, Action.FALL, Action.IDLE]


def test_gravity_is_snappy(tilemap: TileMap) -> None:
    """Falling 5 tiles takes well under a second."""
    floor(tilemap, 10, -100, 100)
    player = make_player(pos=(0, 10 * 32 - CONFIG.player.size[1] - 5 * 32))
    ticks = 0
    while not player.body.collisions.down:
        player.tick(tilemap, 0)
        ticks += 1
    assert ticks < CONFIG.tick_rate * 0.6


def test_a_cobweb_holds_a_falling_player(content: Content) -> None:
    """Inside a web the player drifts down slowly and lands unhurt."""
    web = content.blocks.id_of("cobweb")
    tiles = TileMap(content.blocks)
    for x in range(-2, 3):
        for y in range(-20, 4):
            tiles.set(x, y, web)
        tiles.set(x, 4, content.blocks.id_of("stone"))
    player = make_player(pos=(0, -20 * 32))
    fastest = 0.0
    for _ in range(2000):
        player.tick(tiles, 0)
        fastest = max(fastest, player.body.vy)
    assert fastest <= WEB_SPEED + 1e-6
    assert player.landed_from == 0


def pool(content: Content, rise: int) -> TileMap:
    """Build a pool 4 wide and 5 deep, its bank `rise` tiles above the water.

    Returns:
        TileMap: The pool and the ground around it.

    """
    tiles = TileMap(content.blocks)
    water = content.blocks.id_of("water")
    stone = content.blocks.id_of("stone")
    for x in range(-12, 80):
        for y in range(10, 16):
            tiles.set(x, y, stone)  # ground; the water surface is row 10
    for x in range(-2, 2):
        for y in range(10, 15):
            tiles.set(x, y, water)
    for x in range(2, 80):
        for y in range(10 - rise, 10):
            tiles.set(x, y, stone)
    return tiles


@pytest.mark.parametrize("rise", [0, 1, 2])
@pytest.mark.parametrize("tap", [False, True])
def test_a_swimmer_can_climb_out_onto_the_bank(
    content: Content, rise: int, *, tap: bool
) -> None:
    """Holding jump towards a bank, even two tiles high, gets out of water."""
    tiles = pool(content, rise)
    player = make_player(pos=(-1 * 32, 12 * 32))
    for _ in range(60):
        player.tick(tiles, 0)
    tap_every, hold_for = 20, 10
    for step in range(400):
        if (not tap and step == 0) or (tap and step % tap_every == 0):
            player.jump()  # the press; holding comes after
        held = not tap or step % tap_every < hold_for
        player.tick(tiles, 1, jump_held=held)
    bank = (10 - rise) * 32
    assert player.body.x > 2 * 32
    assert player.body.y + player.body.h <= bank + 1


def walk_off_ledge(tilemap: TileMap) -> Player:
    """Walk a player off the right end of a short floor.

    Returns:
        Player: The player on the first tick with no ground under it.

    """
    floor(tilemap, 4, -20, 3)
    player = make_player(pos=(0, 0))
    settle(player, tilemap)
    for _ in range(200):
        player.tick(tilemap, 1)
        if player.air_time > 1:  # standing still counts a tick now and then
            return player
    pytest.fail("never left the ledge")


def test_a_jump_just_after_the_ledge_still_works(tilemap: TileMap) -> None:
    """Coyote time: a late jump press still lifts the player."""
    player = walk_off_ledge(tilemap)
    while player.air_time < CONFIG.player.coyote_ticks:
        player.tick(tilemap, 1)
    assert player.jump()
    assert player.body.vy < 0


def test_survival_cannot_jump_long_after_the_ledge(tilemap: TileMap) -> None:
    """Past the grace there is no extra jump in mid air."""
    player = walk_off_ledge(tilemap)
    while player.air_time <= CONFIG.player.coyote_ticks:
        player.tick(tilemap, 1)
    assert not player.jump()


def falling_player(tilemap: TileMap, drop: int) -> Player:
    """Build a player that fell for a while, `drop` pixels above a floor.

    Returns:
        Player: The player, far enough into its fall to have no coyote time.

    """
    floor(tilemap, 40, -100, 100)
    top = 40 * CONFIG.tile_size - CONFIG.player.size[1]
    player = make_player(pos=(0, top - 200))
    while player.body.y < top - drop:
        player.tick(tilemap, 0)
    return player


def test_a_jump_pressed_early_fires_on_landing(tilemap: TileMap) -> None:
    """Jump buffering: pressing a few ticks before landing still jumps."""
    player = falling_player(tilemap, drop=12)
    assert not player.jump()
    assert player.jump_buffer == CONFIG.player.jump_buffer_ticks
    for _ in range(CONFIG.player.jump_buffer_ticks):
        player.tick(tilemap, 0)
        if player.body.vy < 0:
            break
    assert player.body.vy < 0
    assert player.jump_buffer == 0


def test_a_buffered_jump_expires(tilemap: TileMap) -> None:
    """A press that long precedes landing is forgotten."""
    player = falling_player(tilemap, drop=150)
    assert not player.jump()
    for _ in range(CONFIG.player.jump_buffer_ticks + 1):
        player.tick(tilemap, 0)
    assert player.jump_buffer == 0
    assert player.body.vy > 0


def step_world(tilemap: TileMap, rise: int) -> Player:
    """Build a floor with a block pile `rise` tiles high at column 3.

    Returns:
        Player: A player standing on the floor left of the pile.

    """
    floor(tilemap, 4, -20, 20)
    for y in range(4 - rise, 4):
        floor(tilemap, y, 3, 20)
    player = make_player(pos=(0, 0))
    settle(player, tilemap)
    return player


def test_a_plain_player_does_not_step_up(tilemap: TileMap) -> None:
    """Without the ability a one block step is a wall."""
    player = step_world(tilemap, 1)
    assert not player.can_step_up
    for _ in range(90):
        player.tick(tilemap, 1)
    assert player.body.x < 3 * CONFIG.tile_size
    assert player.body.collisions.right


def test_walking_steps_up_a_single_block_with_the_ability(
    tilemap: TileMap,
) -> None:
    """A one block step is climbed without jumping."""
    player = step_world(tilemap, 1)
    player.can_step_up = True
    for _ in range(90):
        player.tick(tilemap, 1)
    assert player.body.x > 3 * CONFIG.tile_size
    assert player.body.y == 3 * CONFIG.tile_size - CONFIG.player.size[1]
    assert player.action is not Action.FALL


def test_two_blocks_are_a_wall(tilemap: TileMap) -> None:
    """Higher than one block needs a jump."""
    player = step_world(tilemap, 2)
    for _ in range(90):
        player.tick(tilemap, 1)
    assert player.body.x < 3 * CONFIG.tile_size
    assert player.body.collisions.right


def test_no_stepping_up_without_room_overhead(tilemap: TileMap) -> None:
    """A low ceiling over the step blocks it."""
    player = step_world(tilemap, 1)
    player.can_step_up = True
    floor(tilemap, 1, 2, 20)  # leaves a gap of one tile over the step
    for _ in range(90):
        player.tick(tilemap, 1)
    assert player.body.x < 3 * CONFIG.tile_size


def test_standing_still_against_a_step_does_not_climb(
    tilemap: TileMap,
) -> None:
    """Only walking into the step climbs it."""
    player = step_world(tilemap, 1)
    player.can_step_up = True
    y = player.body.y
    for _ in range(30):
        player.tick(tilemap, 0)
    assert player.body.y == y


def test_stepping_works_to_the_left_too(tilemap: TileMap) -> None:
    """The step works in both directions."""
    floor(tilemap, 4, -20, 20)
    floor(tilemap, 3, -20, -2)
    player = make_player(pos=(0, 0))
    player.can_step_up = True
    settle(player, tilemap)
    for _ in range(120):
        player.tick(tilemap, -1)
    assert player.body.x < -2 * CONFIG.tile_size
    assert player.body.y == 3 * CONFIG.tile_size - CONFIG.player.size[1]


def test_mining_and_placing_turn_the_player_to_the_target(
    content: Content,
) -> None:
    """Facing follows the target even when out of reach or mid-walk."""
    from sch5n.game.session import TickInput, face_target
    from tests.test_mobs import make_game

    game = make_game(content)
    player = game.player
    size = game.config.tile_size
    cx = int(player.body.center[0] // size)
    face_target(player, TickInput(use=True, target=(cx - 5, 3)), size)
    assert player.facing_left
    face_target(player, TickInput(place=True, target=(cx + 5, 3)), size)
    assert not player.facing_left
    # Straight above or below: no flipping about.
    player.facing_left = True
    face_target(player, TickInput(use=True, target=(cx, 5)), size)
    assert player.facing_left
    # Nothing to work at: the facing stays.
    face_target(player, TickInput(target=(cx + 5, 3)), size)
    assert player.facing_left
    # Walking the other way while mining a tile on the left keeps it facing.
    game.step_player(
        game.local_id if hasattr(game, "local_id") else next(iter(game.players)),
        TickInput(move_x=1, use=True, target=(cx - 3, 3)),
    )
    assert player.facing_left
