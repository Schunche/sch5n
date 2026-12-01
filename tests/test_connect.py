# Copyright (c) 2026 Schunche
"""Connected tiles: which overlays go over which blocks."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.client.render.atlas import Region
from sch5n.client.render.connect import (
    ALPHA_FADE,
    ALPHA_OPEN,
    ALPHA_OTHER,
    BARK_DEPTH,
    EAST,
    NORTH,
    SHAPE_DARK,
    SHAPE_DEPTH,
    SOUTH,
    TRUNK_COLUMNS,
    WALL_LIGHT,
    WEST,
    ConnectTable,
    chunk_overlays,
    crown_masks,
    look_at,
    overlay_images,
    ragged_tile,
    shape_images,
    shape_name,
    wall_overlays,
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
    walls = {wall.id: [stone] for wall in blocks.walls}
    return ConnectTable.build(blocks, atlas, tiles, regions, walls)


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
    # The specks of the fringe's dark and light tones belong to the fade.
    specks = [
        *table.speck_uv[0, EAST].tolist(),
        *table.speck_uv[1, EAST].tolist(),
    ]
    fade += specks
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
    instances, covered = chunk_overlays(table, walled, (0, 0), SIZE)
    hangs = {tuple(uv) for uv in table.hang_uv.reshape(-1, 4).tolist()}
    assert not any(
        tuple(row[4:8].tolist()) in hangs for row in rows_at(instances, 5, 5)
    )
    # The caps that are left spill onto the dirt beside it, not down it.
    assert all(row[0] != 4 * SIZE for row in instances[covered])


def uvs_in(rows: list[np.ndarray], table: np.ndarray, side: int) -> bool:
    """Tell whether any of the rows shows one of a side's overlay shapes.

    Returns:
        bool: Whether one does.

    """
    shapes = table[side].tolist()
    return any(row[4:8].tolist() in shapes for row in rows)


def test_a_cap_ends_in_a_tuft_over_bare_soil(content: Content) -> None:
    """Grass beside bare dirt at one height spills over the dirt's corner.

    Not over a block of another kind, like planks.
    """
    table = build(content)
    ids = lay(content, {(5, 5): "grass", (6, 5): "dirt", (4, 5): "oak_planks"})
    instances, capped = chunk_overlays(table, ids, (0, 0), SIZE)
    dirt = rows_at(instances, 6, 5)
    assert uvs_in(dirt, table.tuft_uv, WEST)
    tuft = next(
        r for r in dirt if r[4:8].tolist() in table.tuft_uv[WEST].tolist()
    )
    grass = content.blocks.id_of("grass")
    assert tuft[8:11].tolist() == pytest.approx(table.cap[grass].tolist())
    assert capped[[r[0] == 5 * SIZE for r in instances]].sum() == 1
    assert not uvs_in(rows_at(instances, 4, 5), table.tuft_uv, EAST)
    # Under a block the dirt's top is not open: no tuft.
    ids = lay(content, {(5, 5): "grass", (6, 5): "dirt", (6, 4): "stone"})
    instances, _ = chunk_overlays(table, ids, (0, 0), SIZE)
    assert not uvs_in(rows_at(instances, 6, 5), table.tuft_uv, WEST)


def test_a_cap_does_not_climb_a_higher_neighbor(content: Content) -> None:
    """Grass at the foot of a dirt step leaves the step's side clean."""
    table = build(content)
    ids = lay(
        content,
        {(5, 5): "grass", (6, 5): "dirt", (6, 4): "dirt", (6, 3): "dirt"},
    )
    instances, _ = chunk_overlays(table, ids, (0, 0), SIZE)
    assert not uvs_in(rows_at(instances, 6, 4), table.tuft_uv, WEST)


def test_blending_goes_by_material(content: Content) -> None:
    """What blends into dirt blends into grass, and ores blend like stone.

    The fringe in front of grass is the colour of its soil, and the grass
    keeps its side clean.
    """
    table = build(content)
    blocks = content.blocks
    red_sand, grass = blocks.id_of("red_sand"), blocks.id_of("grass")
    copper, dirt = blocks.id_of("copper"), blocks.id_of("dirt")
    assert table.blends[red_sand, grass]
    assert table.blends[copper, dirt]
    assert not table.blends[grass, red_sand]
    ids = lay(content, {(5, 5): "red_sand", (6, 5): "grass"})
    instances, _ = chunk_overlays(table, ids, (0, 0), SIZE)
    sand = rows_at(instances, 5, 5)
    fringe = next(
        r for r in sand if r[4:8].tolist() in table.fade_uv[EAST].tolist()
    )
    assert fringe[8:11].tolist() == pytest.approx(table.fringe[grass].tolist())
    for row in rows_at(instances, 6, 5):
        assert row[4:8].tolist() not in table.fade_uv[WEST].tolist()
        assert row[ALPHA] != pytest.approx(ALPHA_OTHER)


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


ART = 16
LEAF = (60, 140, 40, 255)
"""A plain, opaque leaf tile to cut."""
OUTSIDE = 0
"""Alpha of a pixel that was cut away."""
MIN_CUT = 4
"""Pixels a rounded corner takes off at least."""


def leaf_tile() -> np.ndarray:
    """Make a fully opaque tile of leaves.

    Returns:
        np.ndarray: RGBA pixels of one tile.

    """
    return np.full((SIZE, SIZE, 4), LEAF, dtype=np.uint8)


def art_alpha(tile: np.ndarray) -> np.ndarray:
    """Read the alpha of every art pixel of a tile.

    Returns:
        np.ndarray: A 16 by 16 grid.

    """
    return tile[::2, ::2, 3]


@pytest.mark.parametrize("variant", range(4))
def test_leaves_are_cut_only_along_open_sides(variant: int) -> None:
    """A tile with an open north side loses pixels there and nowhere else."""
    cut = art_alpha(ragged_tile(leaf_tile(), N, variant))
    assert (cut[SHAPE_DEPTH:] > OUTSIDE).all()
    assert (cut[:SHAPE_DEPTH] == OUTSIDE).any()
    whole = ragged_tile(leaf_tile(), 0, variant)
    assert np.array_equal(whole, leaf_tile())


@pytest.mark.parametrize("variant", range(4))
def test_leaf_corners_are_rounded_where_two_open_sides_meet(
    variant: int,
) -> None:
    """Open north and west take a round bite out of the corner between."""
    both = art_alpha(ragged_tile(leaf_tile(), N | W, variant))
    one = art_alpha(ragged_tile(leaf_tile(), N, variant))
    assert both[0, 0] == OUTSIDE
    assert (both == OUTSIDE).sum() >= (one == OUTSIDE).sum() + MIN_CUT
    # Rounded: the far corner and the middle stay.
    assert both[ART - 1, ART - 1] > OUTSIDE
    assert both[ART // 2, ART // 2] > OUTSIDE


def test_cut_leaves_keep_one_pixel_density() -> None:
    """Cutting keeps the 2x2 blocks of an art pixel whole."""
    tile = ragged_tile(leaf_tile(), N | E | S | W, 1)
    for channel in range(4):
        plane = tile[..., channel]
        assert np.array_equal(plane[::2, ::2], plane[1::2, 1::2])
        assert np.array_equal(plane[::2, ::2], plane[::2, 1::2])


def test_the_new_edge_is_shaded_darker_away_from_the_light() -> None:
    """Pixels on the south edge are darker than the ones inside."""
    tile = ragged_tile(leaf_tile(), S, 0)
    alpha = art_alpha(tile)
    edge = [
        int(np.flatnonzero(alpha[:, column] > OUTSIDE).max())
        for column in range(ART)
    ]
    inside = tile[0, 0, 1]
    for column, row in enumerate(edge):
        assert tile[row * 2, column * 2, 1] == round(inside * SHAPE_DARK)
    assert tile[0, 0, 1] == LEAF[1]


def test_a_trunk_keeps_its_top_and_bottom_whole() -> None:
    """The middle columns of a leafy log are not cut at north and south."""
    cut = art_alpha(ragged_tile(leaf_tile(), N | S, 0, trunk=True))
    first, last = TRUNK_COLUMNS
    assert (cut[0, first:last] > OUTSIDE).all()
    assert (cut[ART - 1, first:last] > OUTSIDE).all()
    plain = art_alpha(ragged_tile(leaf_tile(), N | S, 0))
    assert (plain == OUTSIDE).sum() >= (cut == OUTSIDE).sum()


def test_every_mask_has_its_own_cut_image() -> None:
    """Fifteen images, one per non empty mask, named by block and variant."""
    images = shape_images("oak_leaf", 2, leaf_tile())
    assert set(images) == {shape_name("oak_leaf", 2, m) for m in range(1, 16)}
    assert all(image.shape == (SIZE, SIZE, 4) for image in images.values())
    again = shape_images("oak_leaf", 2, leaf_tile())
    assert all(np.array_equal(images[k], again[k]) for k in images)
    other = shape_images("oak_leaf", 3, leaf_tile())
    assert any(
        not np.array_equal(
            images[shape_name("oak_leaf", 2, m)],
            other[shape_name("oak_leaf", 3, m)],
        )
        for m in range(1, 16)
    )


def test_leaves_inside_a_crown_stay_whole(content: Content) -> None:
    """Only sides that meet air are open; leaves, logs and blocks close."""
    table = build(content)
    row = {(x, 5): "oak_leaf" for x in range(4, 9)}
    row[6, 6] = "oak_log"
    row[4, 6] = "stone"
    row[9, 5] = "birch_leaf"
    masks = crown_masks(table, lay(content, row))[4, 3:8]
    # Stone under the first closes its south; the log under the third closes
    # its south; the leaves of another wood next to the last count as air.
    assert masks.tolist() == [N | W, N | S, N, N | S, N | E | S]


def test_a_leafy_log_on_a_bare_log_opens_its_bottom(content: Content) -> None:
    """The trunk runs into the crown: the leafy log's south side is open.

    On another leafy log, or on leaves, it stays closed.
    """
    table = build(content)
    tiles = {
        (5, 3): "birch_log_leaf",
        (5, 4): "birch_log_leaf",
        (5, 5): "birch_log",
        (4, 4): "birch_leaf",
        (6, 4): "birch_leaf",
    }
    masks = crown_masks(table, lay(content, tiles))
    assert masks[3, 4] & S
    assert not masks[2, 4] & S
    # Leaves on the bare log keep it closed: they are not trunk.
    masks = crown_masks(
        table, lay(content, {(5, 4): "birch_leaf", (5, 5): "birch_log"})
    )
    assert not masks[3, 4] & S


def test_a_leafy_log_shows_its_bark_where_it_opens_on_the_trunk() -> None:
    """Cut along the bottom, the leaves of a leafy log reveal the log.

    Elsewhere in the crown, the cut leaves show the air.
    """
    bark = np.full((SIZE, SIZE, 4), (220, 210, 190, 255), dtype=np.uint8)
    on_trunk = ragged_tile(leaf_tile(), S | W | E, 0, trunk=True, under=bark)
    art = on_trunk[::2, ::2]
    assert (art[..., 3] == WHITE).all()
    # The bottom rows are bark, a little shaded under the leaves.
    assert (art[-BARK_DEPTH:, :, 0] > LEAF[0]).all()
    assert (art[:BARK_DEPTH, ART // 2, :3] == LEAF[:3]).all()
    in_crown = ragged_tile(leaf_tile(), W | E, 0, trunk=True, under=bark)
    assert (art_alpha(in_crown) == OUTSIDE).any()


def test_only_leafy_blocks_have_crown_edges(content: Content) -> None:
    """Stone next to air has no cut sides."""
    table = build(content)
    masks = crown_masks(table, lay(content, {(5, 5): "stone"}))
    assert not masks.any()
    assert table.leafy[content.blocks.id_of("oak_leaf")]
    assert table.leafy[content.blocks.id_of("jungle_log_leaf")]
    assert not table.leafy[content.blocks.id_of("oak_log")]


def walls_around(
    content: Content, walls: dict[tuple[int, int], str]
) -> np.ndarray:
    """Place background walls on a chunk with a border.

    Returns:
        np.ndarray: Wall ids, row first, with the border.

    """
    ids = np.zeros((BORDER, BORDER), dtype=np.uint8)
    for (x, y), name in walls.items():
        ids[y, x] = content.blocks.wall_id_of(name)
    return ids


def rim_masks(table: ConnectTable, rows: list[np.ndarray]) -> set[int]:
    """Tell which sides the rim overlays among some rows run along.

    Returns:
        set[int]: The masks of the rim images the rows use.

    """
    return {
        mask
        for row in rows
        for mask in range(1, 16)
        if row[4:8].tolist() == pytest.approx(uv_of(table, mask))
    }


def test_a_lone_wall_is_rimmed_on_every_side(content: Content) -> None:
    """Where a wall meets open air, a rim follows its sides.

    It is lighter on the sides that face the light.
    """
    table = build(content)
    walls = walls_around(content, {(5, 5): "plank_backwall"})
    instances = wall_overlays(table, walls, lay(content, {}), (0, 0), SIZE)
    rows = rows_at(instances, 5, 5)
    assert rim_masks(table, rows) == {N | W, E | S}
    shades = {
        mask: row[8:11]
        for row in rows
        for mask in (N | W, E | S)
        if row[4:8].tolist() == pytest.approx(uv_of(table, mask))
    }
    assert shades[N | W].sum() > shades[E | S].sum()
    base = table.wall_rim[content.blocks.wall_id_of("plank_backwall")]
    assert shades[N | W].tolist() == pytest.approx(
        np.minimum(base * WALL_LIGHT, 1.0).tolist()
    )


def test_walls_join_each_other_and_blocks_cover_their_edge(
    content: Content,
) -> None:
    """No rim between two tiles of one wall, nor under a block in front."""
    table = build(content)
    walls = walls_around(
        content, {(5, 5): "plank_backwall", (6, 5): "plank_backwall"}
    )
    ids = lay(content, {(5, 4): "stone"})
    instances = wall_overlays(table, walls, ids, (0, 0), SIZE)
    # East is joined and north has a block in front: only west and south.
    assert rim_masks(table, rows_at(instances, 5, 5)) == {W, S}
    assert rim_masks(table, rows_at(instances, 6, 5)) == {N, E | S}


def test_another_wall_makes_a_fainter_rim(content: Content) -> None:
    """Planks next to stone bricks keep a faint line along the join."""
    table = build(content)
    walls = walls_around(
        content, {(5, 5): "plank_backwall", (6, 5): "stone_brick_backwall"}
    )
    instances = wall_overlays(table, walls, lay(content, {}), (0, 0), SIZE)
    rows = rows_at(instances, 5, 5)
    assert any(row[ALPHA] == pytest.approx(ALPHA_OTHER) for row in rows)
    assert E in rim_masks(table, rows)


def test_a_notch_in_a_wall_of_walls_gets_an_inner_corner(
    content: Content,
) -> None:
    """Where two neighbours have walls and the diagonal has none."""
    table = build(content)
    walls = walls_around(
        content,
        {
            (5, 5): "plank_backwall",
            (6, 5): "plank_backwall",
            (5, 6): "plank_backwall",
        },
    )
    instances = wall_overlays(table, walls, lay(content, {}), (0, 0), SIZE)
    corner = table.corner_uv[CORNER_SOUTH_EAST].tolist()
    assert any(
        row[4:8].tolist() == pytest.approx(corner)
        for row in rows_at(instances, 5, 5)
    )


def test_a_wall_fades_into_the_wall_it_blends_with(content: Content) -> None:
    """Stone walls take a ragged fringe of the dirt wall beside them."""
    table = build(content)
    walls = walls_around(
        content, {(5, 5): "stone_backwall", (6, 5): "dirt_backwall"}
    )
    instances = wall_overlays(table, walls, lay(content, {}), (0, 0), SIZE)
    stone = rows_at(instances, 5, 5)
    assert uvs_in(stone, table.fade_uv, EAST)
    assert E not in rim_masks(table, stone)
    assert W not in rim_masks(table, rows_at(instances, 6, 5))


def test_no_walls_no_rims(content: Content) -> None:
    """A chunk without walls makes no rows."""
    table = build(content)
    nothing = np.zeros((BORDER, BORDER), dtype=np.uint8)
    rows = wall_overlays(table, nothing, lay(content, {}), (0, 0), SIZE)
    assert len(rows) == 0


def test_blocks_that_blend_both_ways_fade_only_one_way(
    content: Content,
) -> None:
    """Dirt and sand blend into each other, but only one fringe is drawn."""
    table = build(content)
    blocks = content.blocks
    dirt, sand = blocks.id_of("dirt"), blocks.id_of("sand")
    assert table.blends[dirt, sand]
    assert table.blends[sand, dirt]
    ids = lay(content, {(5, 5): "dirt", (6, 5): "sand"})
    instances, _ = chunk_overlays(table, ids, (0, 0), SIZE)
    fades = {
        (x, side)
        for x in (5, 6)
        for row in rows_at(instances, x, 5)
        for side in (EAST, WEST)
        if row[4:8].tolist() in table.fade_uv[side].tolist()
    }
    assert len({x for x, _ in fades}) == 1


def test_the_specks_of_a_fade_are_part_of_it() -> None:
    """The dark and light specks sit on fringe pixels and never overlap."""
    images = overlay_images(SIZE)
    for side in range(4):
        for pattern in range(3):
            fade = images[f"connect/fade/{side}/{pattern}"][..., 3] > 0
            dark = images[f"connect/speck/0/{side}/{pattern}"][..., 3] > 0
            light = images[f"connect/speck/1/{side}/{pattern}"][..., 3] > 0
            assert dark.any()
            assert light.any()
            assert not (dark & light).any()
            assert not (dark & ~fade).any()
            assert not (light & ~fade).any()


def test_a_fringe_shows_the_dark_and_light_of_its_neighbor(
    content: Content,
) -> None:
    """Besides the flat colour, specks of the neighbour's tones are drawn."""
    blocks = content.blocks
    table = build(content)
    stone, dirt = blocks.id_of("stone"), blocks.id_of("dirt")
    darker = np.array([[10, 10, 10], [250, 250, 250]]) / 255
    tones = table.fringe_tones.copy()
    tones[dirt] = darker
    table = replace(table, fringe_tones=tones)
    ids = lay(content, {(5, 5): "stone", (6, 5): "dirt"})
    instances, _ = chunk_overlays(table, ids, (0, 0), SIZE)
    rows = rows_at(instances, 5, 5)
    for tone in range(2):
        specks = table.speck_uv[tone, EAST].tolist()
        row = next(r for r in rows if r[4:8].tolist() in specks)
        assert row[8:11].tolist() == pytest.approx(darker[tone].tolist())
        assert row[11] == pytest.approx(ALPHA_FADE)
    assert stone != dirt


def test_look_at_finds_the_dark_and_light_tones() -> None:
    """The tones are the means of the darkest and lightest pixels."""
    pixels = np.full((SIZE, SIZE, 4), 255, dtype=np.uint8)
    pixels[: SIZE // 2, :, :3] = 40
    pixels[SIZE // 2 :, :, :3] = 200
    look = look_at([pixels])
    assert look.tones[0].tolist() == pytest.approx([40 / 255] * 3)
    assert look.tones[1].tolist() == pytest.approx([200 / 255] * 3)
    assert look.body_tones[0].tolist() == pytest.approx([200 / 255] * 3)


def test_walls_that_blend_both_ways_fade_only_one_way(
    content: Content,
) -> None:
    """Sandstone and terracotta walls blend into each other: one fringe."""
    table = build(content)
    walls = content.blocks
    sandstone = walls.wall_id_of("sandstone_backwall")
    terracotta = walls.wall_id_of("terracotta_backwall")
    assert table.wall_blends[sandstone, terracotta]
    assert table.wall_blends[terracotta, sandstone]
    around = walls_around(
        content,
        {(5, 5): "sandstone_backwall", (6, 5): "terracotta_backwall"},
    )
    instances = wall_overlays(table, around, lay(content, {}), (0, 0), SIZE)
    fades = {
        x
        for x in (5, 6)
        for row in rows_at(instances, x, 5)
        for side in (EAST, WEST)
        if row[4:8].tolist() in table.fade_uv[side].tolist()
    }
    assert len(fades) == 1
