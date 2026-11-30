# Copyright (c) 2026 Schunche
"""Connected tiles: which overlays go over which blocks."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.client.render.atlas import Region
from sch5n.client.render.connect import (
    ALPHA_OPEN,
    ALPHA_OTHER,
    EAST,
    NORTH,
    SOUTH,
    WEST,
    ConnectTable,
    chunk_overlays,
    look_at,
    overlay_images,
)
from sch5n.world.tilemap import CHUNK_SIZE

if TYPE_CHECKING:
    from sch5n.game.content import Content

SIZE = 32
"""Tile size the overlays are made for."""
BORDER = CHUNK_SIZE + 2
"""Side of the ids around a chunk, with a one tile border."""
ATLAS = 64
ALPHA = 11
"""Column of the colour alpha in an instance row."""
N, E, S, W = (1 << side for side in (NORTH, EAST, SOUTH, WEST))
DIRT_RGB = (120, 80, 40)
STONE_RGB = (130, 130, 140)
CORNER_SOUTH_EAST = 2
WHITE = 255
CAP_PARTS = 2
"""A cap creeps down both open sides."""
MIN_PARTS = 3
"""Rim, and a cap on each side."""


def test_overlay_images_are_white_masks_with_alpha() -> None:
    """Overlays are drawn tinted, so they carry only shape in alpha."""
    images = overlay_images(SIZE)
    assert images["connect/rim/15"].shape == (SIZE, SIZE, 4)
    for image in images.values():
        assert (image[..., :3] == WHITE).all()
        assert image[..., 3].any()
    # One art pixel is a 2x2 block of world pixels.
    alpha = images["connect/rim/15"][..., 3]
    assert np.array_equal(alpha[::2, ::2], alpha[1::2, 1::2])


def test_look_at_finds_solid_edges_and_colors() -> None:
    """A texture with a see-through top row gets no rim on its top."""
    solid = np.full((SIZE, SIZE, 4), 255, dtype=np.uint8)
    tufted = solid.copy()
    tufted[:2, ::4, 3] = 0
    look = look_at([solid, tufted])
    assert not look.sides & N
    assert look.sides & (E | S | W) == E | S | W
    assert look.mean.shape == (3,)
    assert look_at([solid]).sides == N | E | S | W


def build(content: Content, *, tufted: bool = False) -> ConnectTable:
    """Build tables from real blocks and flat stand-in pixels.

    Returns:
        ConnectTable: The tables.

    """
    blocks = content.blocks
    images = overlay_images(SIZE)
    regions = {
        name: Region(i / 1000, 0.0, (i + 1) / 1000, 1.0, 1, 1)
        for i, name in enumerate(images)
    }
    atlas = np.zeros((ATLAS, ATLAS, 4), dtype=np.uint8)
    atlas[:SIZE, :SIZE] = (*STONE_RGB, 255)
    atlas[SIZE : 2 * SIZE, :SIZE] = (*DIRT_RGB, 255)
    stone = Region(0.0, 0.0, SIZE / ATLAS, SIZE / ATLAS, SIZE, SIZE)
    dirt = Region(0.0, 0.5, SIZE / ATLAS, 1.0, SIZE, SIZE)
    if tufted:
        atlas[:2, :SIZE, 3] = 0
    tiles = {}
    for block in blocks:
        tiles[block.id] = [dirt if block.name == "dirt" else stone]
    return ConnectTable.build(blocks, atlas, tiles, regions)


def lay(content: Content, tiles: dict[tuple[int, int], str]) -> np.ndarray:
    """Place blocks on the ids of a chunk and its border.

    Returns:
        np.ndarray: The ids, row first, with the border.

    """
    ids = np.zeros((BORDER, BORDER), dtype=np.uint16)
    for (x, y), name in tiles.items():
        ids[y, x] = content.blocks.id_of(name)
    return ids


def uv_of(table: ConnectTable, mask: int) -> list[float]:
    """Texture coordinates of the rim overlay for a mask of sides.

    Returns:
        list[float]: The four coordinates.

    """
    return table.rim_uv[mask].tolist()


def rows_at(instances: np.ndarray, x: int, y: int) -> list[np.ndarray]:
    """Pick the instance rows drawn for tile `(x, y)` of the chunk.

    Returns:
        list[np.ndarray]: The rows, with the border taken off.

    """
    return [
        row
        for row in instances
        if (row[0], row[1]) == ((x - 1) * SIZE, (y - 1) * SIZE)
    ]


def test_a_lone_block_is_rimmed_on_every_side(content: Content) -> None:
    """Where a block meets air, a rim follows all four sides."""
    table = build(content)
    ids = lay(content, {(5, 5): "stone"})
    instances, _ = chunk_overlays(table, ids, (0, 0), SIZE)
    rows = rows_at(instances, 5, 5)
    assert len(rows) == 1
    assert rows[0][4:8].tolist() == pytest.approx(uv_of(table, N | E | S | W))
    assert rows[0][ALPHA] == pytest.approx(ALPHA_OPEN)


def test_same_material_neighbors_join_seamlessly(content: Content) -> None:
    """Two stones side by side have no rim between them."""
    table = build(content)
    ids = lay(content, {(5, 5): "stone", (6, 5): "stone"})
    instances, _ = chunk_overlays(table, ids, (0, 0), SIZE)
    (left,) = rows_at(instances, 5, 5)
    (right,) = rows_at(instances, 6, 5)
    assert left[4:8].tolist() == pytest.approx(uv_of(table, N | S | W))
    assert right[4:8].tolist() == pytest.approx(uv_of(table, N | E | S))


def test_a_block_filled_with_the_same_material_has_no_edges(
    content: Content,
) -> None:
    """Inside a solid mass nothing is drawn, only along its outline."""
    table = build(content)
    tiles = {(x, y): "stone" for x in range(4, 9) for y in range(4, 9)}
    instances, _ = chunk_overlays(table, lay(content, tiles), (0, 0), SIZE)
    for x in range(5, 8):
        for y in range(5, 8):
            assert not rows_at(instances, x, y)
    assert rows_at(instances, 4, 4)


def test_ores_join_the_stone_around_them(content: Content) -> None:
    """An ore sits in stone without an outline of its own."""
    table = build(content)
    tiles = {(x, y): "stone" for x in range(4, 9) for y in range(4, 9)}
    tiles[6, 6] = "copper"
    instances, _ = chunk_overlays(table, lay(content, tiles), (0, 0), SIZE)
    assert not rows_at(instances, 6, 6)


def test_other_materials_get_a_fainter_rim(content: Content) -> None:
    """Stone against planks: both sides keep a faint line."""
    table = build(content)
    ids = lay(content, {(5, 5): "stone", (6, 5): "oak_planks"})
    instances, _ = chunk_overlays(table, ids, (0, 0), SIZE)
    alphas = {row[ALPHA] for row in rows_at(instances, 5, 5)}
    assert any(a == pytest.approx(ALPHA_OTHER) for a in alphas)


def test_a_block_that_blends_fades_into_its_neighbor(
    content: Content,
) -> None:
    """Stone fades into dirt, with a fringe of dirt on the stone.

    The dirt side stays clean, and neither has a rim along the join.
    """
    table = build(content)
    ids = lay(content, {(5, 5): "stone", (6, 5): "dirt"})
    instances, _ = chunk_overlays(table, ids, (0, 0), SIZE)
    stone_rows = rows_at(instances, 5, 5)
    fade = table.fade_uv[EAST].tolist()
    assert any(row[4:8].tolist() in fade for row in stone_rows)
    # No rim along the east side of the stone, whichever way it is judged.
    rim = [r for r in stone_rows if r[4:8].tolist() not in fade]
    assert rim
    for row in rim:
        assert row[4:8].tolist() == pytest.approx(uv_of(table, N | S | W))
    dirt_rows = rows_at(instances, 6, 5)
    assert dirt_rows[0][4:8].tolist() == pytest.approx(uv_of(table, N | E | S))
    # The fringe is the dirt's colour.
    fringe = next(r for r in stone_rows if r[4:8].tolist() in fade)
    assert fringe[8:11].tolist() == pytest.approx(
        (np.array(DIRT_RGB) / 255).tolist(), abs=0.01
    )


def test_capped_soil_hangs_its_cap_down_open_sides(content: Content) -> None:
    """Grass with air at its sides lets the cap creep down them."""
    table = build(content)
    ids = lay(content, {(5, 5): "grass", (5, 6): "dirt"})
    instances, capped = chunk_overlays(table, ids, (0, 0), SIZE)
    assert capped.sum() == CAP_PARTS
    assert len(rows_at(instances, 5, 5)) >= MIN_PARTS
    walled = lay(content, {(5, 5): "grass", (4, 5): "dirt", (6, 5): "dirt"})
    _, covered = chunk_overlays(table, walled, (0, 0), SIZE)
    assert not covered.any()


def test_a_notch_in_a_wall_gets_an_inner_corner(content: Content) -> None:
    """Where two sides are blocks and the diagonal is open, it is darkened."""
    table = build(content)
    ids = lay(
        content,
        {(5, 5): "stone", (6, 5): "stone", (5, 6): "stone"},
    )
    instances, _ = chunk_overlays(table, ids, (0, 0), SIZE)
    corner = table.corner_uv[CORNER_SOUTH_EAST].tolist()
    assert any(
        row[4:8].tolist() == pytest.approx(corner)
        for row in rows_at(instances, 5, 5)
    )


def test_see_through_edges_get_no_rim(content: Content) -> None:
    """A block whose top row has gaps keeps its top free of the rim."""
    table = build(content, tufted=True)
    ids = lay(content, {(5, 5): "stone"})
    instances, _ = chunk_overlays(table, ids, (0, 0), SIZE)
    (row,) = rows_at(instances, 5, 5)
    assert row[4:8].tolist() == pytest.approx(uv_of(table, E | S | W))


def test_edges_are_empty_without_blocks(content: Content) -> None:
    """An empty chunk makes no overlays."""
    table = build(content)
    instances, capped = chunk_overlays(
        table, np.zeros((BORDER, BORDER), dtype=np.uint16), (0, 0), SIZE
    )
    assert len(instances) == len(capped) == 0
