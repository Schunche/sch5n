# Copyright (c) 2026 Schunche
"""Speed: the shortcuts give what the plain way gave, and stay fast.

The budgets are generous on purpose, several times what a slow computer
needs: they catch an operation turning from milliseconds into seconds, not
a slightly slower day.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.client.render.lightmap import (
    SKY_FADE,
    SKY_SLANTS,
    SKY_STEPS,
    Memo,
    light_reach,
    sky_light,
)
from sch5n.game.session import (
    STREAM_ORDER,
    STREAM_PER_TICK,
    STREAM_RADIUS,
    Game,
    GameSetup,
)
from sch5n.net.client import ClientSession
from sch5n.server.server import Server
from sch5n.world.terrain import Terrain, hash2
from sch5n.world.tilemap import CHUNK_SHIFT, CHUNK_SIZE, TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

CHUNK_BUDGET = 0.25
"""Seconds one chunk of land may take, on average."""
TICK_BUDGET = 0.03
"""Seconds a server tick with four players may take, on average."""
LIGHT_BUDGET = 0.1
"""Seconds the sky light of a whole screen may take, at best of a few
tries: it takes about 0.02 on a quiet computer."""
LIGHT_TRIES = 3
DEEP_LIGHT_BUDGET = 0.05
"""Seconds the sky light of a view 600 rows down may take: about 0.001."""
PLAYERS = 4
CHUNKS = 12
SETTLE_TICKS = 40
"""Ticks that let the land around a player be made in full."""
TICKS = 120
WALK_CHUNKS = 6
"""Chunk widths a walk covers in `test_no_single_tick_stalls...`."""
WALK_QUIET_TICKS = 40
"""Ticks the walk rests between chunks, which warm up the caves ahead."""
TICK_STALL = 0.1
"""CPU seconds no single tick of a walk may take: the worst is about 0.015."""
HOME_SPOT = 600
FAR_AWAY = 4000
SCALAR_HASH = 587937495
"""What `hash2(99, -17, 4242)` has always been."""


HALF = 0.5
SOME = 0.4


def scatter(
    rng: np.random.Generator, shape: tuple[int, int], share: float
) -> np.ndarray:
    """Pick tiles at random.

    Returns:
        np.ndarray: Boolean array, True for about `share` of the tiles.

    """
    return rng.random(shape) < share


def spread_neighbours(level: np.ndarray) -> np.ndarray:
    """Find the highest of the eight neighbours of every tile, the plain way.

    Returns:
        np.ndarray: An array like `level`.

    """
    padded = np.pad(level, 1)
    rows, columns = level.shape
    near = np.zeros_like(level)
    for dy in range(3):
        for dx in range(3):
            if (dy, dx) != (1, 1):
                near = np.maximum(
                    near, padded[dy : dy + rows, dx : dx + columns]
                )
    return near


def plain_light_reach(radii: np.ndarray, solid: np.ndarray) -> np.ndarray:
    """Work out which tiles a light sees, as it was first written.

    Returns:
        np.ndarray: Boolean array, True where a light may shine.

    """
    level = radii.astype(np.int16)
    for _ in range(int(radii.max(initial=0))):
        new = np.where(
            solid, 0, np.maximum(level, spread_neighbours(level) - 1)
        )
        if np.array_equal(new, level):
            break
        level = new
    open_lit = level > 0
    return open_lit | (
        solid & (spread_neighbours(open_lit.astype(np.int16)) > 0)
    )


def plain_sky_light(solid: np.ndarray, walled: np.ndarray) -> np.ndarray:
    """Work out the sunlight of every tile, row by row from the sky.

    Returns:
        np.ndarray: Sunlight from 0 to 1.

    """
    shaded = solid | walled
    covered = np.cumsum(shaded, axis=0) - shaded
    level = np.where(~shaded & (covered == 0), SKY_STEPS, 0).astype(np.int16)
    width = shaded.shape[1]
    for slant, light in SKY_SLANTS:
        for side in (1, -1):
            # Whether the beam into each tile of a row met shade above it.
            blocked = np.zeros(width, dtype=bool)
            for row in range(1, len(shaded)):
                came = np.clip(np.arange(width) - side * slant, 0, width - 1)
                blocked = (blocked | shaded[row - 1])[came]
                lit = ~shaded[row] & ~blocked
                level[row] = np.where(
                    lit, np.maximum(level[row], light), level[row]
                )
    for _ in range(SKY_STEPS // SKY_FADE + 1):
        padded = np.pad(level, 1)
        near = np.maximum(
            np.maximum(padded[:-2, 1:-1], padded[2:, 1:-1]),
            np.maximum(padded[1:-1, :-2], padded[1:-1, 2:]),
        )
        level = np.where(solid, 0, np.maximum(level, near - SKY_FADE))
    padded = np.pad(level, 1)
    near = np.maximum(
        np.maximum(padded[:-2, 1:-1], padded[2:, 1:-1]),
        np.maximum(padded[1:-1, :-2], padded[1:-1, 2:]),
    )
    level = np.where(solid, np.maximum(near - SKY_FADE, 0), level)
    return (level / SKY_STEPS).astype(np.float32)


def test_light_reach_is_what_it_was() -> None:
    """Looking at a block of three by three finds the same lit tiles."""
    rng = np.random.default_rng(1)
    for _ in range(40):
        height, width = (int(v) for v in rng.integers(4, 40, size=2))
        solid = scatter(rng, (height, width), rng.random() * HALF)
        radii = np.zeros((height, width), dtype=np.uint8)
        for _ in range(int(rng.integers(0, 5))):
            radii[rng.integers(0, height), rng.integers(0, width)] = (
                rng.integers(1, 12)
            )
        assert (
            light_reach(radii, solid) == plain_light_reach(radii, solid)
        ).all()


def test_sky_light_of_some_rows_is_those_rows() -> None:
    """Leaving far off rows out of the work changes nothing for the rest."""
    rng = np.random.default_rng(2)
    for _ in range(25):
        height, width = int(rng.integers(60, 200)), int(rng.integers(10, 40))
        solid = scatter(rng, (height, width), HALF)
        solid[0] = False
        walled = scatter(rng, (height, width), SOME)
        first = int(rng.integers(0, height - 5))
        last = int(rng.integers(first + 1, height + 1))
        whole = plain_sky_light(solid, walled)
        assert (sky_light(solid, walled) == whole).all()
        assert (
            sky_light(solid, walled, rows=(first, last)) == whole[first:last]
        ).all()


def test_sky_light_follows_slanting_beams_down_pits_and_ledges() -> None:
    """Shafts, overhangs and narrow views light as the row by row trace."""
    rng = np.random.default_rng(4)
    for width in (1, 2, 3, 5, 9, 30):
        for _ in range(8):
            height = int(rng.integers(20, 120))
            # Rock with shafts of every depth, so beams run a long way down
            # and meet ledges; row 0 is the open sky.
            depth = rng.integers(0, height, size=width)
            solid = np.arange(height)[:, None] >= depth[None, :]
            solid &= ~scatter(rng, (height, width), 0.1)
            solid[0] = False
            walled = scatter(rng, (height, width), SOME) & solid
            whole = plain_sky_light(solid, walled)
            assert (sky_light(solid, walled) == whole).all()
            first = int(rng.integers(0, height - 1))
            assert (
                sky_light(solid, walled, rows=(first, height)) == whole[first:]
            ).all()


def test_the_sky_light_of_a_deep_view_costs_no_more_than_a_shallow_one() -> (
    None
):
    """A cave far under the ground does not pay for the rock above it."""
    rng = np.random.default_rng(6)
    took = {}
    for depth in (60, 600):
        solid = np.ones((depth + 30, 100), dtype=bool)
        solid[0] = False
        solid[depth : depth + 25, 10:90] = scatter(rng, (25, 80), SOME)
        walled = solid.copy()
        best = 1.0
        for _ in range(LIGHT_TRIES):
            started = time.perf_counter()
            sky_light(solid, walled, rows=(depth, depth + 25))
            best = min(best, time.perf_counter() - started)
        took[depth] = best
    # It used to grow with the square of the depth: 15 times for 10 times
    # deeper was 100.
    assert took[600] < DEEP_LIGHT_BUDGET
    assert took[600] < took[60] * 15 + 0.005


def test_the_light_of_a_screen_is_quick() -> None:
    """The sky light of a tall column of rows, down to a deep cave, is fast."""
    rng = np.random.default_rng(3)
    solid = scatter(rng, (300, 100), HALF)
    solid[0] = False
    walled = scatter(rng, (300, 100), HALF)
    took = []
    for _ in range(LIGHT_TRIES):
        started = time.perf_counter()
        sky_light(solid, walled, rows=(240, 280))
        took.append(time.perf_counter() - started)
    # The best try says how fast it is; the others may meet a busy moment.
    assert min(took) < LIGHT_BUDGET


def test_a_memo_gives_back_only_what_is_still_right() -> None:
    """A remembered result goes when its key, tiles or beat change."""
    memo = Memo()
    tiles = np.arange(6).reshape(2, 3)
    value = np.ones(3)
    assert memo.recall("a", (tiles,)) is None
    memo.keep("a", (tiles,), value)
    assert memo.recall("a", (tiles.copy(),)) is value
    assert memo.recall("a", (tiles.copy(),), step=9) is value
    assert memo.recall("b", (tiles,)) is None
    assert memo.recall("a", (tiles + 1,)) is None
    assert memo.recall("a", (tiles[:, :2],)) is None
    memo.keep("a", (tiles,), value, step=4)
    assert memo.recall("a", (tiles,), step=4) is value
    assert memo.recall("a", (tiles,), step=5) is None


def test_hashes_of_whole_numbers_never_changed() -> None:
    """Worlds depend on these exact numbers, so they stay as they were."""
    assert hash2(12345, np.arange(-3, 4), 7).tolist() == [
        2053868834,
        1052777533,
        2396593906,
        306793662,
        3628622332,
        178908374,
        832919198,
    ]
    assert int(hash2(99, -17, 4242)) == SCALAR_HASH
    big = hash2(2**40 + 5, np.array([2**35, -(2**35), 0]), np.array([1, 2, 3]))
    assert big.tolist() == [2244168491, 1770653078, 3237585750]
    assert big.dtype == np.uint64


def test_chunks_are_made_quickly(content: Content) -> None:
    """A chunk of land takes a fraction of a second, never seconds."""
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, 3)
    # CPU time of this process, so other programs on a busy machine do
    # not count.
    started = time.process_time()
    for cx in range(CHUNKS):
        tilemap.ensure(cx, 1)
    assert (time.process_time() - started) / CHUNKS < CHUNK_BUDGET


def test_the_spawn_column_is_found_once(content: Content) -> None:
    """Asking for dry land again gives the same answer from memory."""
    terrain = Terrain(content.blocks, 3)
    column = terrain.dry_column(HOME_SPOT)
    assert terrain.dry_column(HOME_SPOT) == column
    assert terrain.is_land(column, 0, 0) == terrain.is_land(column, 0, 0)


def streamed_game(content: Content) -> Game:
    """Make a game on generated land.

    Returns:
        Game: The game, its first player at the spawn.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, 5)
    return Game(content, tilemap, GameSetup())


def test_a_step_into_new_land_makes_a_chunk_a_tick(content: Content) -> None:
    """Crossing into the next chunk never makes a whole row at once."""
    game = streamed_game(content)
    for _ in range(SETTLE_TICKS):
        game.tick({})
    complete = len(game.tilemap.generated)
    assert complete >= (2 * STREAM_RADIUS[0] + 1) * (2 * STREAM_RADIUS[1] + 1)
    game.player.body.x += CHUNK_SIZE * content.game.tile_size
    most = 0
    for _ in range(len(STREAM_ORDER)):
        before = len(game.tilemap.generated)
        game.tick({})
        most = max(most, len(game.tilemap.generated) - before)
    assert most <= STREAM_PER_TICK
    # ... and in the end the whole ring around the new place is there.
    column = int(game.player.body.x // content.game.tile_size) >> CHUNK_SHIFT
    row = int(game.player.body.y // content.game.tile_size) >> CHUNK_SHIFT
    for dx, dy in STREAM_ORDER:
        assert (column + dx, row + dy) in game.tilemap.generated


def test_no_single_tick_stalls_on_a_walk_into_new_land(
    content: Content,
) -> None:
    """The land of a walk is made a little a tick: none of them is a stall."""
    game = streamed_game(content)
    for _ in range(SETTLE_TICKS):
        game.tick({})
    worst = 0.0
    for _ in range(WALK_CHUNKS):
        game.player.body.x += CHUNK_SIZE * content.game.tile_size
        for _ in range(len(STREAM_ORDER) + WALK_QUIET_TICKS):
            # CPU time of this process, so a busy computer does not count.
            started = time.process_time()
            game.tick({})
            worst = max(worst, time.process_time() - started)
    assert worst < TICK_STALL


def test_a_jump_far_away_makes_the_land_at_once(content: Content) -> None:
    """Landing somewhere new has ground under the player straight away."""
    game = streamed_game(content)
    game.tick({})
    game.player.body.x += FAR_AWAY * content.game.tile_size
    game.tick({})
    column = int(game.player.body.x // content.game.tile_size) >> CHUNK_SHIFT
    row = int(game.player.body.y // content.game.tile_size) >> CHUNK_SHIFT
    assert (column, row) in game.tilemap.generated


@pytest.mark.parametrize("walking", [False, True])
def test_a_server_with_four_players_ticks_quickly(
    content: Content, *, walking: bool
) -> None:
    """Four players on generated land leave plenty of time in a tick."""
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, 5)
    server = Server(content, tilemap, GameSetup())
    sessions = [
        ClientSession(server.connect_local(), content, f"Player {n}")
        for n in range(PLAYERS)
    ]
    for _ in range(SETTLE_TICKS):
        server.step()
        for session in sessions:
            session.poll()
    # CPU time of this process, so other programs on a busy machine do
    # not count.
    started = time.process_time()
    for _ in range(TICKS):
        if walking:
            for player in server.game.players.values():
                player.body.x += 4.0
        server.step()
        for session in sessions:
            session.poll()
    assert (time.process_time() - started) / TICKS < TICK_BUDGET
