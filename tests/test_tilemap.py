# Copyright (c) 2026 Schunche
"""Chunked tile storage."""

from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import AIR
from sch5n.world.tilemap import CHUNK_SIZE, MAX_DAMAGED, TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content


def test_set_get_including_negative_coordinates(tilemap: TileMap) -> None:
    """Tiles can be stored anywhere, also at negative coordinates."""
    stone = tilemap.blocks.id_of("stone")
    positions = [(0, 0), (-1, -1), (CHUNK_SIZE, 3), (-CHUNK_SIZE - 5, 70)]
    for x, y in positions:
        tilemap.set(x, y, stone, 0)
        assert tilemap.get(x, y) == stone
        assert tilemap.is_solid(x, y)
    assert len(tilemap) == len(positions)
    assert tilemap.get(1, 0) == AIR


def test_empty_chunks_are_dropped(tilemap: TileMap) -> None:
    """Chunks without tiles are freed."""
    tilemap.set(3, 3, 1)
    assert len(tilemap.chunks) == 1
    tilemap.set(3, 3, AIR)
    assert not tilemap.chunks
    tilemap.set(5, 5, AIR)  # Setting air in nowhere creates nothing.
    assert not tilemap.chunks


def test_revision_changes_on_write(tilemap: TileMap) -> None:
    """Writing to a chunk bumps its revision."""
    tilemap.set(0, 0, 1)
    chunk = tilemap.chunks[0, 0]
    before = chunk.revision
    tilemap.set(1, 0, 1)
    assert chunk.revision > before


def test_revisions_tell_whether_chunks_in_a_rectangle_changed(
    tilemap: TileMap,
) -> None:
    """The answer changes when a chunk the rectangle touches changes."""
    tilemap.set(0, 0, 1)
    tilemap.set(CHUNK_SIZE, 0, 1)
    near = (0, 0, CHUNK_SIZE + 1, 1)
    before = tilemap.revisions(*near)
    assert len(before) == 2  # ruff: ignore[magic-value-comparison]
    assert tilemap.revisions(*near) == before
    tilemap.set(2, 3, 1)
    assert tilemap.revisions(*near) != before
    changed = tilemap.revisions(*near)
    # A chunk the rectangle does not touch changes nothing.
    tilemap.set(-1, 0, 1)
    assert tilemap.revisions(*near) == changed
    # A chunk that is not there is told apart from one that is.
    assert tilemap.revisions(0, 500, 1, 501) == (None,)


def test_set_clears_damage(tilemap: TileMap) -> None:
    """Replacing a block forgets its damage."""
    tilemap.set(0, 0, 1)
    tilemap.damage[0, 0] = 5
    tilemap.set(0, 0, 2)
    assert (0, 0) not in tilemap.damage


def test_region_spans_chunks(tilemap: TileMap) -> None:
    """Regions are assembled across chunk borders."""
    first, second = 1, 2
    tilemap.set(-1, -1, first)
    tilemap.set(CHUNK_SIZE, 0, second)
    region = tilemap.region(-2, -2, CHUNK_SIZE + 1, 1)
    assert region.shape == (3, CHUNK_SIZE + 3)
    assert region[1, 1] == first
    assert region[2, CHUNK_SIZE + 2] == second
    assert int(np.count_nonzero(region)) == len((first, second))


def test_any_solid_agrees_with_the_region_it_looks_in(
    content: Content,
) -> None:
    """The quick look inside one chunk and the copy of a region match."""
    tilemap = TileMap(content.blocks)
    rng = np.random.default_rng(3)
    stone = tilemap.blocks.id_of("stone")
    for _ in range(60):
        tilemap.set(
            int(rng.integers(-40, 40)), int(rng.integers(-40, 40)), stone
        )
    tilemap.floor = 20
    solid = tilemap.blocks.solid
    for _ in range(400):
        x, y = int(rng.integers(-45, 45)), int(rng.integers(-45, 45))
        w, h = int(rng.integers(0, 4)), int(rng.integers(0, 4))
        expected = bool(solid[tilemap.region(x, y, x + w, y + h)].any())
        assert tilemap.any_solid(x, y, x + w, y + h) == expected, (x, y, w, h)


def test_bounds_and_surface(tilemap: TileMap) -> None:
    """Bounds cover every tile; the surface is the top solid tile."""
    assert tilemap.bounds() is None
    tilemap.set(2, 10, tilemap.blocks.id_of("log"))  # Not solid.
    ground = 12
    tilemap.set(2, ground, tilemap.blocks.id_of("stone"))
    tilemap.set(-3, 40, tilemap.blocks.id_of("stone"))
    assert tilemap.bounds() == (-3, 10, 3, 41)
    assert tilemap.surface_y(2, 0, 100) == ground
    assert tilemap.surface_y(7, 0, 100) is None


def test_iter_tiles(tilemap: TileMap) -> None:
    """Iteration yields every tile with its coordinates."""
    tilemap.set(-40, 7, 3, 0)
    tilemap.set(1, 2, 1, 0)
    assert sorted(tilemap.iter_tiles()) == [(-40, 7, 3, 0), (1, 2, 1, 0)]


def test_small_and_large_queries_give_the_same_answer(
    content: Content,
) -> None:
    """A body's few tiles are looked up one by one, a big area as a block."""
    rng = np.random.default_rng(4)
    blocks = content.blocks
    tilemap = TileMap(blocks)
    ids = [blocks.id_of(name) for name in ("stone", "water", "dirt")]
    for _ in range(60):
        x, y = rng.integers(-40, 40, 2)
        tilemap.set(int(x), int(y), int(rng.choice(ids)))
    for _ in range(600):
        x0, y0 = (int(v) for v in rng.integers(-45, 45, 2))
        x1, y1 = x0 + int(rng.integers(0, 5)), y0 + int(rng.integers(0, 5))
        region = tilemap.region(x0, y0, x1, y1)
        for table, answer in (
            (blocks.solid, tilemap.any_solid(x0, y0, x1, y1)),
            (blocks.liquid, tilemap.any_liquid(x0, y0, x1, y1)),
        ):
            assert answer == bool(table[region].any())


def test_a_tile_left_alone_heals_and_a_new_blow_starts_the_wait_over(
    tilemap: TileMap,
) -> None:
    """Damage fades `idle` ticks after the last blow on that tile."""
    idle = 50
    tilemap.set(0, 0, 1)
    tilemap.set(1, 0, 1)
    tilemap.hurt(0, 0, 5)
    tilemap.hurt(1, 0, 5)
    for _ in range(idle - 1):
        tilemap.heal_damage(idle)
    # A fresh blow on one of them.
    tilemap.hurt(1, 0, 3)
    tilemap.heal_damage(idle)
    assert tilemap.damage == {(1, 0): 3}
    for _ in range(idle - 1):
        tilemap.heal_damage(idle)
    assert not tilemap.damage
    assert not tilemap.damage_at


def test_damage_written_directly_heals_too(tilemap: TileMap) -> None:
    """Code that fills `damage` by hand is picked up and timed."""
    tilemap.damage[0, 0] = 5
    for _ in range(4):
        tilemap.heal_damage(3)
    assert not tilemap.damage
    assert not tilemap.damage_at
    # Damage cleared by hand leaves no stale time behind.
    tilemap.hurt(1, 1, 4)
    tilemap.damage.clear()
    tilemap.heal_damage(3)
    assert not tilemap.damage_at


def test_the_oldest_damage_goes_when_there_is_too_much(
    tilemap: TileMap,
) -> None:
    """The memory of half broken tiles is bounded."""
    for x in range(MAX_DAMAGED + 10):
        tilemap.hurt(x, 0, 5)
    assert len(tilemap.damage) == MAX_DAMAGED
    assert (0, 0) not in tilemap.damage
    assert (MAX_DAMAGED + 9, 0) in tilemap.damage


def test_set_forgets_the_time_of_a_blow_too(tilemap: TileMap) -> None:
    """Replacing a block leaves nothing of its damage behind."""
    tilemap.set(0, 0, 1)
    tilemap.hurt(0, 0, 5)
    tilemap.set(0, 0, 2)
    assert not tilemap.damage_at
