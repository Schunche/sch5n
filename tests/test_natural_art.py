# Copyright (c) 2026 Schunche
"""Natural blocks: one art pixel density, and variants that tile together."""

from __future__ import annotations

from itertools import product
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pygame
import pytest

from sch5n.client.render.image import load_rgba

if TYPE_CHECKING:
    from sch5n.game.content import Content

TILES = Path(__file__).resolve().parent.parent / "assets/textures/tile"
ART_PIXEL = 2
"""World pixels per art pixel."""
TILE = 32
"""Size of a world tile, in pixels."""
NATURAL = (
    "dirt",
    "grass",
    "jungle_grass",
    "snow",
    "snowy_grass",
    "sand",
    "red_sand",
    "gravel",
    "mud",
    "terracotta",
    "stone",
    "ice",
    "farmland",
    "cobblestone",
    "sandstone",
    "red_sandstone",
    "copper",
    "tin",
    "iron",
    "lead",
    "silver",
    "tungsten",
    "gold",
    "platinum",
    "oak_log",
    "birch_log",
    "pine_log",
    "jungle_log",
    "acacia_log",
    "oak_leaf",
    "birch_leaf",
    "pine_leaf",
    "jungle_leaf",
    "acacia_leaf",
)
"""Blocks of the land and its trees: all have variants."""
MIN_VARIANTS = 3
LEAF_VARIANTS = 4
"""The leaf textures make a two by two picture."""
LOGS = ("oak_log", "birch_log", "pine_log", "jungle_log", "acacia_log")
"""Trunks: they only chain vertically, bark runs on from tile to tile."""
BARK_ROWS = 2
"""Rows at both ends of a trunk texture that every variant shares."""
TRUNK_VARIANTS = 8
MIN_TRUNK_DIFFERENCE = 0.02
"""Share of the pixels in which two trunk variants differ at least."""
"""Trunks have many looks so a tall one does not repeat."""
CAPPED = ("grass", "jungle_grass", "snowy_grass")
"""Soils with a covering on top: they only join side by side."""
FOLDERS = (
    "dirt",
    "grass",
    "jungle_grass",
    "snow",
    "snowy_grass",
    "sand",
    "red_sand",
    "gravel",
    "mud",
    "terracotta",
    "stone",
    "ice",
    "farmland",
    "cobblestone",
    "sandstone",
    "red_sandstone",
    "copper",
    "tin",
    "iron",
    "lead",
    "silver",
    "tungsten",
    "gold",
    "platinum",
    "glow_crystal",
    "oakLog",
    "birchLog",
    "pineLog",
    "jungleLog",
    "acaciaLog",
    "oakLeaf",
    "birchLeaf",
    "pineLeaf",
    "jungleLeaf",
    "acaciaLeaf",
    "tall_grass",
    "fern",
    "daisy",
    "dandelion",
    "poppy",
    "bluebell",
    "mushroom",
    "cactus",
    "dead_bush",
    "cattail",
    "lily_pad",
    "wheat",
    "carrot",
    "potato",
    "water",
    "lava",
    "acaciaPlanks",
)
"""Texture folders drawn by the natural art pass."""
SEAM_SLACK, SEAM_BASE = 1.35, 4.0
"""A seam may jump this much more than the pixels inside a tile, plus a bit."""
OPAQUE = 128
FLAT = 110.0
"""Brightness counted for a see-through pixel."""


def load(path: Path) -> np.ndarray:
    """Read a texture.

    Returns:
        np.ndarray: RGBA pixels, shape `(height, width, 4)`.

    """
    surface = pygame.image.load(str(path))
    data = pygame.image.tobytes(surface, "RGBA")
    width, height = surface.get_size()
    return np.frombuffer(data, np.uint8).reshape(height, width, 4)


def luma(pixels: np.ndarray) -> np.ndarray:
    """Brightness of pixels, a fixed grey for see-through ones.

    Returns:
        np.ndarray: One value per pixel.

    """
    value = pixels[..., :3].astype(float) @ np.array([0.3, 0.59, 0.11])
    return np.where(pixels[..., 3] < OPAQUE, FLAT, value)


def inner(tile: np.ndarray, axis: int) -> float:
    """Mean brightness step between neighbours inside a tile.

    Returns:
        float: The mean.

    """
    return float(np.abs(np.diff(luma(tile), axis=axis)).mean())


def seam(first: np.ndarray, second: np.ndarray, axis: int) -> float:
    """Mean brightness jump where `second` sits right of or below `first`.

    Returns:
        float: The mean over the edge.

    """
    if axis == 1:
        edges = first[:, -1], second[:, 0]
    else:
        edges = first[-1, :], second[0, :]
    return float(np.abs(luma(edges[0]) - luma(edges[1])).mean())


def fits(first: np.ndarray, second: np.ndarray, axis: int) -> bool:
    """Whether two tiles may touch along an axis without a visible seam.

    Returns:
        bool: True if the jump is no bigger than inside the tiles.

    """
    reference = (inner(first, axis) + inner(second, axis)) / 2
    return seam(first, second, axis) <= SEAM_SLACK * reference + SEAM_BASE


def textures_of(content: Content, name: str) -> list[np.ndarray]:
    """Load the variants of a block.

    Returns:
        list[np.ndarray]: One array of pixels per variant, on the art grid.

    """
    out = []
    for texture in content.blocks.by_name(name).spec.textures:
        assert isinstance(texture, str), name
        out.append(art_grid(TILES.parent / f"{texture}.png"))
    return out


def wall_textures_of(content: Content, name: str) -> list[np.ndarray]:
    """Load the variants of a backwall.

    Returns:
        list[np.ndarray]: One array of pixels per variant, on the art grid.

    """
    wall = content.blocks.wall(content.blocks.wall_id_of(name))
    assert wall is not None
    spec = wall.spec
    return [
        art_grid(TILES.parent / f"{texture}.png")
        for texture in (spec.texture, *spec.variants)
    ]


def art_grid(path: Path) -> np.ndarray:
    """Load a texture and thin it to one pixel per art pixel.

    Returns:
        np.ndarray: RGBA pixels, shape `(16, 16, 4)`.

    """
    pixels = load(path)
    step = pixels.shape[0] // 16
    return pixels[::step, ::step]


@pytest.mark.parametrize("folder", FOLDERS)
def test_natural_textures_use_one_art_pixel(folder: str) -> None:
    """A 32 pixel texture is made of whole 2x2 blocks: no finer detail."""
    for file in sorted((TILES / folder).glob("*.png")):
        pixels = load(file)
        height, width = pixels.shape[:2]
        assert height == width, file
        if height < TILE:
            continue  # A 16 pixel texture is drawn twice as large.
        top_left = pixels[::ART_PIXEL, ::ART_PIXEL]
        for dy, dx in product(range(ART_PIXEL), repeat=2):
            assert np.array_equal(
                top_left, pixels[dy::ART_PIXEL, dx::ART_PIXEL]
            ), file


@pytest.mark.parametrize("name", NATURAL)
def test_natural_blocks_have_variants(content: Content, name: str) -> None:
    """Every block of the land has at least three textures."""
    block = content.blocks.by_name(name)
    assert len(block.spec.textures) >= MIN_VARIANTS
    if name.endswith("_log"):
        leafy = content.blocks.by_name(f"{name}_leaf")
        assert len(leafy.spec.textures) >= MIN_VARIANTS


LEAVES = tuple(name for name in NATURAL if name.endswith("_leaf"))
"""Leaves show the texture of their place, two by two, not a random one."""


@pytest.mark.parametrize("name", LEAVES)
def test_leaves_run_on_across_the_crown(content: Content, name: str) -> None:
    """Leaf tiles chain by position.

    The variant is the tile's x parity plus twice its y parity, so across and
    down the pictures join and wrap.
    """
    block = content.blocks.by_name(name)
    assert block.spec.leafy
    assert len(block.spec.textures) == LEAF_VARIANTS
    tiles = textures_of(content, name)
    for left, right in ((0, 1), (1, 0), (2, 3), (3, 2)):
        assert fits(tiles[left], tiles[right], 1), (name, left, right)
    for above, below in ((0, 2), (2, 0), (1, 3), (3, 1)):
        assert fits(tiles[above], tiles[below], 0), (name, above, below)
    assert not np.array_equal(tiles[0], tiles[1])


@pytest.mark.parametrize("name", [n for n in NATURAL if n not in LEAVES])
def test_variants_tile_with_each_other(content: Content, name: str) -> None:
    """Any two variants (and a variant with itself) fit side by side."""
    tiles = textures_of(content, name)
    axes = (1,) if name in CAPPED else (0,) if name in LOGS else (0, 1)
    for first, second in product(tiles, repeat=2):
        for axis in axes:
            assert fits(first, second, axis), (name, axis)


WALLS = ("plank_backwall", "sandstone_backwall", "stone_brick_backwall")
"""Backwalls with a pattern that random variants must continue."""
GRIDDED = ("plank_backwall", "stone_brick_backwall")
"""Walls drawn with lines (plank gaps, mortar) every variant must share."""
LINE_DIP = 8.0
"""How much darker than the tile's average a column counts as a line."""


def line_columns(tile: np.ndarray) -> list[int]:
    """Columns that hold a dark line (a plank gap or a mortar joint).

    Returns:
        list[int]: Indices of the dark columns.

    """
    columns = luma(tile).mean(axis=0)
    return [
        int(x) for x in np.flatnonzero(columns < columns.mean() - LINE_DIP)
    ]


@pytest.mark.parametrize("name", WALLS)
def test_wall_variants_join(content: Content, name: str) -> None:
    """Any two variants of a wall touch without a seam of their own.

    A wall that is drawn with edge lines keeps them; the jump between two
    variants is then no bigger than between a variant and itself.
    """
    tiles = wall_textures_of(content, name)
    for first, second in product(tiles, repeat=2):
        for axis in (0, 1):
            own = max(seam(first, first, axis), seam(second, second, axis))
            assert (
                fits(first, second, axis)
                or seam(first, second, axis) <= own + SEAM_BASE
            ), (name, axis)


@pytest.mark.parametrize("name", GRIDDED)
def test_wall_variants_share_their_lines(content: Content, name: str) -> None:
    """Plank gaps and mortar joints sit in the same columns in all variants."""
    tiles = wall_textures_of(content, name)
    lines = [line_columns(tile) for tile in tiles]
    assert lines[0]
    assert all(each == lines[0] for each in lines), (name, lines)


@pytest.mark.parametrize("name", CAPPED)
def test_covered_soils_sit_on_dirt(content: Content, name: str) -> None:
    """The bottom of a grassy or snowy tile meets dirt without a seam."""
    dirt = textures_of(content, "dirt")
    for top in textures_of(content, name):
        for below in dirt:
            assert fits(top, below, 0), name


def test_leafy_logs_layer_matching_variants(content: Content) -> None:
    """A leafy log has one texture per variant of its log and its leaves."""
    for wood in ("oak", "birch", "pine", "jungle", "acacia"):
        layered = content.blocks.by_name(f"{wood}_log_leaf").spec.textures
        logs = content.blocks.by_name(f"{wood}_log").spec.textures
        leaves = content.blocks.by_name(f"{wood}_leaf").spec.textures
        assert len(layered) == len(leaves) <= len(logs)
        for pair, log, leaf in zip(
            layered, logs[: len(layered)], leaves, strict=True
        ):
            assert tuple(pair) == (log, leaf)


def test_every_tree_wood_has_its_own_textures(content: Content) -> None:
    """No two kinds of tree share a log or leaf picture."""
    seen: dict[str, str] = {}
    for wood in ("oak", "birch", "pine", "jungle", "acacia"):
        for part in ("log", "leaf"):
            for texture in content.blocks.by_name(
                f"{wood}_{part}"
            ).spec.textures:
                assert isinstance(texture, str)
                assert texture not in seen, (texture, seen.get(texture))
                seen[texture] = wood


def test_no_tile_texture_shows_the_colour_key() -> None:
    """After loading, no visible tile pixel is magenta (the colour key).

    Transparency in the tiles is real alpha, so nothing relies on the key.
    """
    keys = ((255, 0, 254), (255, 0, 255))
    for file in sorted(TILES.glob("*/*.png")):
        for key in keys:
            pixels = load_rgba(file, key)
            visible = pixels[pixels[..., 3] > 0][:, :3]
            assert (
                not (visible == np.asarray(key, dtype=np.uint8))
                .all(axis=1)
                .any()
            ), file
        raw = load(file)
        shown = raw[raw[..., 3] > 0][:, :3]
        assert (
            not (shown == np.asarray(keys[1], dtype=np.uint8))
            .all(axis=1)
            .any()
        ), file


@pytest.mark.parametrize("name", LOGS)
def test_trunk_bark_runs_on_between_tiles(content: Content, name: str) -> None:
    """Every trunk variant starts and ends with the same bark.

    So any variant may sit on any other and the plates run on unbroken.
    """
    tiles = textures_of(content, name)
    assert len(tiles) >= TRUNK_VARIANTS
    for tile in tiles:
        assert np.array_equal(tile[:BARK_ROWS], tiles[0][:BARK_ROWS]), name
        assert np.array_equal(tile[-BARK_ROWS:], tiles[0][-BARK_ROWS:]), name
    assert np.array_equal(tiles[0][0], tiles[0][-1]), name


@pytest.mark.parametrize("name", LOGS)
def test_trunk_variants_differ_clearly(content: Content, name: str) -> None:
    """Trunk variants are not near copies of each other.

    Each differs from every other in a good share of its pixels (knots,
    scars, cracks, moss).
    """
    tiles = textures_of(content, name)
    for first, second in product(range(len(tiles)), repeat=2):
        if first < second:
            changed = (tiles[first] != tiles[second]).any(axis=2).mean()
            assert changed > MIN_TRUNK_DIFFERENCE, (name, first, second)


@pytest.mark.parametrize("name", LOGS)
def test_trunk_ends_exist(content: Content, name: str) -> None:
    """A trunk has a root and a top texture that join the plain bark."""
    ends = content.blocks.by_name(name).spec.ends
    assert ends is not None
    plain = textures_of(content, name)[0]
    for texture, rows in (
        (ends.root, slice(None, BARK_ROWS)),
        (ends.top, slice(-BARK_ROWS, None)),
    ):
        path = TILES.parent / f"{texture}.png"
        pixels = load(path)[::ART_PIXEL, ::ART_PIXEL]
        assert pixels.shape == plain.shape
        assert np.array_equal(pixels[rows], plain[rows]), texture
