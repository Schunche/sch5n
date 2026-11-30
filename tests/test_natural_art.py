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
CAPPED = ("grass", "jungle_grass", "snow")
"""Soils with a covering on top: they only join side by side."""
FOLDERS = (
    "dirt",
    "grass",
    "jungle_grass",
    "snow",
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
    pygame.init()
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
        pixels = load(TILES.parent / f"{texture}.png")
        step = pixels.shape[0] // 16
        out.append(pixels[::step, ::step])
    return out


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


@pytest.mark.parametrize("name", NATURAL)
def test_variants_tile_with_each_other(content: Content, name: str) -> None:
    """Any two variants (and a variant with itself) fit side by side."""
    tiles = textures_of(content, name)
    axes = (1,) if name in CAPPED else (0, 1)
    for first, second in product(tiles, repeat=2):
        for axis in axes:
            assert fits(first, second, axis), (name, axis)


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
        assert len(layered) == len(logs) == len(leaves)
        for pair, log, leaf in zip(layered, logs, leaves, strict=True):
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
