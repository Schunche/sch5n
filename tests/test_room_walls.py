# Copyright (c) 2026 Schunche
"""Huts and shrines have a background wall behind their roofed rooms."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.world.terrain import (
    HUT_WIDTH,
    ROOM_WALLS,
    ROOMS_VERSION,
    WALL_DEPTH,
    Terrain,
    hut_room,
    shrine_room,
)
from sch5n.world.tilemap import CHUNK_SIZE, TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content

SEEDS = range(1, 41)
CELLS = range(-12, 13)
"""Cells looked at for buildings in every world, some 3000 columns."""
FEWEST = 40
"""Fewest buildings that the worlds must hold for the test to mean much."""
ROOF = 6
"""Rows above the floor, and columns to each side, that are searched for
walls that belong to no room."""


def world(content: Content, seed: int, version: int) -> TileMap:
    """Make a tile map that generates the terrain of a seed.

    Returns:
        TileMap: The map, empty until chunks are asked for.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, seed, version=version)
    return tilemap


def load(tilemap: TileMap, left: int, floor: int, width: int) -> None:
    """Generate the chunks round a building, down to the floor's row.

    Nothing below the floor is looked at (the rooms stand on it), and the
    chunks of the caves down there are what takes the time.
    """
    for cx in range(
        (left - ROOF) // CHUNK_SIZE, (left + width + ROOF) // CHUNK_SIZE + 1
    ):
        for cy in range(
            (floor - ROOF - 4) // CHUNK_SIZE, floor // CHUNK_SIZE + 1
        ):
            tilemap.ensure(cx, cy)


def buildings(
    terrain: Terrain,
) -> list[tuple[int, int, int, str, set[tuple[int, int]]]]:
    """Find the huts and shrines of a world with the tiles of their rooms.

    Returns:
        list: Left column, floor row, width, name of the wall block the room
        should have behind it and the room's tiles, of each.

    """
    found = []
    for cell in CELLS:
        hut = terrain._hut_spot(cell)  # ruff: ignore[private-member-access]
        if hut is not None:
            found.append((
                hut[0],
                hut[1],
                HUT_WIDTH,
                "plank_backwall",
                set(hut_room(*hut)),
            ))
        shrine = terrain._shrine_at(cell)  # ruff: ignore[private-member-access]
        if shrine is not None:
            left, floor, kind = shrine
            rows, block = terrain._shrine_design(kind)  # ruff: ignore[private-member-access]
            found.append((
                left,
                floor,
                len(rows[0]),
                ROOM_WALLS[block],
                set(shrine_room(rows, left, floor)),
            ))
    return found


def test_every_room_has_its_wall_and_no_wall_is_open_to_the_sky(
    content: Content,
) -> None:
    """Rooms are walled in the material of the building, and only they are."""
    ids = {wall.name: wall.id for wall in content.blocks.walls}
    door = content.blocks.id_of("wooden_door_open")
    count = 0
    for seed in SEEDS:
        tilemap = world(content, seed, ROOMS_VERSION)
        terrain = tilemap.terrain
        assert terrain is not None
        for left, floor, width, wall, room in buildings(terrain):
            count += 1
            assert room
            load(tilemap, left, floor, width)
            for x, y in room:
                assert tilemap.get_wall(x, y) == ids[wall], (seed, x, y)
            # A wall tile of the room never borders open air (but for the
            # doorway of a hut, which is open on purpose).
            for x, y in room:
                if tilemap.get(x, y) == door:
                    continue
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    assert (nx, ny) in room or tilemap.is_solid(nx, ny), (
                        seed,
                        nx,
                        ny,
                    )
            # No other wall stands in the air round the building.
            for x in range(left - ROOF, left + width + ROOF):
                ground = terrain.surface(x) + WALL_DEPTH
                for y in range(floor - ROOF - 4, min(floor, ground)):
                    if (x, y) not in room:
                        assert tilemap.get_wall(x, y) == 0, (seed, x, y)
    assert count >= FEWEST


def test_the_buildings_themselves_are_unchanged(content: Content) -> None:
    """Only walls are added: the blocks of every chunk are the same."""
    checked = 0
    for seed in range(1, 9):
        old = world(content, seed, ROOMS_VERSION - 1)
        new = world(content, seed, ROOMS_VERSION)
        terrain = new.terrain
        assert terrain is not None
        for left, floor, width, _, _ in buildings(terrain):
            for cx in range(
                left // CHUNK_SIZE, (left + width) // CHUNK_SIZE + 1
            ):
                for cy in range(
                    (floor - ROOF) // CHUNK_SIZE, floor // CHUNK_SIZE + 1
                ):
                    a = old.terrain.chunk(cx, cy)  # type: ignore[union-attr]
                    b = terrain.chunk(cx, cy)
                    assert a is not None
                    assert b is not None
                    assert np.array_equal(a.blocks, b.blocks)
                    assert np.array_equal(a.variants, b.variants)
            checked += 1
    assert checked


def test_older_versions_leave_the_rooms_open(content: Content) -> None:
    """Terrain version 24 has no wall behind a hut."""
    old = world(content, 3, ROOMS_VERSION - 1)
    terrain = old.terrain
    assert terrain is not None
    huts = [h for h in buildings(terrain) if h[3] == "plank_backwall"]
    assert huts
    left, floor, width, _, room = huts[0]
    load(old, left, floor, width)
    assert all(old.get_wall(x, y) == 0 for x, y in room)
