# Copyright (c) 2026 Schunche
"""Connected tiles: edges, fades and overhangs between neighbouring blocks.

Blocks are drawn one tile at a time, so without help every tile edge would
show: between two stones as much as between stone and air. This module makes
tiles join up. It makes a few small overlay images (white shapes with alpha,
tinted when drawn, one art pixel being a 2x2 block like everywhere else),
looks at the four sides and four corners of every block, and picks the
overlays that go over it:

- Where a block meets air, or something that is not a full block, a shaded
  rim runs along that side. Where it meets another material the rim is
  fainter. Between tiles of the same material (or ones that `joins` it)
  nothing is drawn, so they join up seamlessly.
- Where a block `blends` into its neighbour, a ragged fringe of the
  neighbour's colour creeps into it instead, so dirt fades into stone.
  Blending goes by material: what blends into dirt also blends into grass,
  which `joins` dirt, and an ore blends like the stone it sits in.
- Capped soil with `overhang` lets its cap creep down an open side. Where
  its cap ends against a natural neighbour (one of its material, or one it
  blends with), a tuft of the cap spills onto that neighbour: over its top
  corner when both are open above.
- A notch in a wall gets a dark inner corner.
- Leaves are cut into a ragged, rounded outline where they meet the air:
  tiles of leafy blocks get a version of their texture with the open sides
  eaten into and shaded (`leaf_shapes`), and tiles inside a crown stay whole.
- Background walls get the same rim where they end in open air, and fade
  into the walls they `blend` with like blocks do.

The result is worked out per chunk and cached; see `TileRenderer`.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.batch import INSTANCE_FLOATS, sprite_instances
from sch5n.game.content import TreePart, shaded

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sch5n.client.render.atlas import Region
    from sch5n.game.content import BlockRegistry

ART = 16
"""Art pixels along a tile."""
NORTH, EAST, SOUTH, WEST = range(4)
"""Sides, also the bit each one has in the masks."""
CORNERS = ((-1, 1), (1, 1), (1, -1), (-1, -1))
"""Row and column step to the diagonal neighbour of each corner bit: north
east, south east, south west, north west."""
type Tiles = tuple[np.ndarray, ...]
"""Row and column indices of tiles, as `np.nonzero` makes them."""
PATTERNS = 3
"""Ragged shapes of every fade and overhang, picked per tile."""
PREFIX = "connect/"
"""Start of the names of the overlay images in the atlas."""

RIM_LIGHT = 0.5
"""Strength of the rim on the sides that face the light (north, west)."""
RIM_DARK = 1.0
"""Strength of the rim on the shaded sides (south, east)."""
RIM_SOFT = 0.3
"""Strength of the second row of the rim on the shaded sides."""
RIM_SHADE = 0.38
"""How much of the block's own colour the rim keeps."""
ALPHA_OPEN = 0.62
"""Opacity of the rim along air."""
ALPHA_OTHER = 0.3
"""Opacity of the rim between two different materials."""
ALPHA_CORNER = 0.55
ALPHA_FADE = 0.95
HANG_ROWS = (5, 7, 6)
"""How many art rows an overhang reaches down, per pattern."""
TUFT_ROWS = ((5, 4, 3, 2), (6, 4, 3, 1, 1), (4, 4, 2, 2, 1))
"""Art pixels a tuft over a neighbour's top corner reaches across, per row
from the top, per pattern."""
FOOT_ROWS = ((4, 2), (3, 1), (5, 2, 1))
"""Art pixels a tuft at the foot of a neighbour's side climbs, per column
from the side, per pattern."""
HASH_X = 73856093
HASH_Y = 19349663
HASH_SIDE = 83492791
HASH_MASK = 0x7FFFFFFF
"""Mix a tile's position into which ragged shape it shows."""
OPAQUE = 128
"""Alpha from which a texture pixel counts as there."""
CAP_ROWS = (1, 3)
"""Art rows of a capped soil that give the colour of its cap."""

FADE_ROWS = (0.78, 0.42, 0.12)
"""Share of the columns that a fade covers in its first, second and third
row, counted from the edge."""
SPECKS = (0.28, 0.28)
"""Share of the pixels of a fade that are specks in the neighbour's dark
tone, and (without overlapping) in its light tone: a fringe of one flat
colour reads as a smudge against a busy texture like gravel's, specks of
its darks and lights make it read as that texture creeping in."""
TONE_SHARE = 0.3
"""Share of a texture's pixels, darkest and lightest, whose mean colour is
its dark and light tone."""
SHAPE_DEPTH = 3
"""Most art rows a ragged crown edge is eaten into."""
SHAPE_ROUND = 12
"""Art pixels across the quarter circle a corner between two open sides is
rounded off by; the textures vary it by one either way."""
SHAPE_SEED = 5171
SPECK_SEED = 7907
PROFILE_DOWN = 0.3
"""Chance per step that a ragged edge gets one row shallower, and with
`PROFILE_UP` the chance that it gets one deeper."""
PROFILE_UP = 0.6
SHAPE_DARK = 0.68
"""How much of its colour a leaf keeps on the shaded side of the outline."""
SHAPE_LIGHT = 0.88
"""... and on the side that faces the light."""
ALPHA_WALL = 0.95
"""Opacity of the rim of a wall along air: walls are dim, so it is firmer
than the rim of a block."""
WALL_LIGHT = 6.0
"""How much lighter than the dark rim of a wall the rim is on the sides
that face the light."""
BARK_DEPTH = 3
"""Art rows the leaves of a leafy log leave of the bark below them, where
the bare trunk goes on under it, on top of the ragged depth."""
BARK_SHADE = 0.72
"""How much of its colour the bark keeps just under the leaves."""
TRUNK_COLUMNS = (5, 11)
"""Art columns the trunk of a leafy log fills: its top and bottom are not
cut."""


def _scaled(art: np.ndarray, size: int) -> np.ndarray:
    """Blow an art grid of alphas up to a white image of `size` pixels.

    Returns:
        np.ndarray: RGBA pixels, white with the grid as alpha.

    """
    index = np.arange(size) * ART // size
    alpha = art[index][:, index]
    image = np.full((size, size, 4), 255, dtype=np.uint8)
    image[..., 3] = np.rint(np.clip(alpha, 0.0, 1.0) * 255)
    return image


def _rim(mask: int) -> np.ndarray:
    """Alphas of the rim along the sides whose bits are set in `mask`.

    Returns:
        np.ndarray: An art grid.

    """
    art = np.zeros((ART, ART))
    if mask >> NORTH & 1:
        art[0, :] = RIM_LIGHT
    if mask >> WEST & 1:
        art[:, 0] = np.maximum(art[:, 0], RIM_LIGHT)
    if mask >> SOUTH & 1:
        art[ART - 2, :] = np.maximum(art[ART - 2, :], RIM_SOFT)
        art[ART - 1, :] = RIM_DARK
    if mask >> EAST & 1:
        art[:, ART - 2] = np.maximum(art[:, ART - 2], RIM_SOFT)
        art[:, ART - 1] = RIM_DARK
    return art


def _corner(mask: int) -> np.ndarray:
    """Alphas of single dark pixels in the corners whose bits are set.

    Returns:
        np.ndarray: An art grid.

    """
    art = np.zeros((ART, ART))
    for bit, (row, column) in enumerate(CORNERS):
        if mask >> bit & 1:
            art[0 if row < 0 else ART - 1, 0 if column < 0 else ART - 1] = 1.0
    return art


def _fade(pattern: int) -> np.ndarray:
    """Make a ragged fringe along the top of a tile.

    Returns:
        np.ndarray: An art grid; deeper rows are sparser.

    """
    rng = np.random.default_rng(31 + pattern)
    noise = rng.random(ART)
    smooth = (noise + np.roll(noise, 1) + np.roll(noise, -1)) / 3
    smooth = (smooth - smooth.min()) / (smooth.max() - smooth.min())
    art = np.zeros((ART, ART))
    reach = np.ones(ART, dtype=bool)
    for row, share in enumerate(FADE_ROWS):
        reach &= smooth >= 1 - share
        art[row, :] = reach
    return art


def _specks(pattern: int, side: int) -> tuple[np.ndarray, np.ndarray]:
    """Pick which pixels of a fade are dark and which are light specks.

    Returns:
        tuple[np.ndarray, np.ndarray]: Two art grids that never overlap,
        each a part of the fade.

    """
    rng = np.random.default_rng(SPECK_SEED + 8 * pattern + side)
    fade = _turned(_fade(pattern), side)
    roll = rng.random((ART, ART))
    dark = (fade > 0) & (roll < SPECKS[0])
    light = (fade > 0) & (roll >= SPECKS[0]) & (roll < sum(SPECKS))
    return dark.astype(float), light.astype(float)


def _hang(pattern: int) -> np.ndarray:
    """Make a cap running down the left side of a tile, wider at the top.

    Returns:
        np.ndarray: An art grid.

    """
    art = np.zeros((ART, ART))
    art[: HANG_ROWS[pattern], 0] = 1.0
    art[:2, 1] = 1.0
    return art


def _tuft(pattern: int) -> np.ndarray:
    """Make a tuft of cap spilling over the top left corner of a tile.

    Returns:
        np.ndarray: An art grid.

    """
    art = np.zeros((ART, ART))
    for row, reach in enumerate(TUFT_ROWS[pattern]):
        art[row, :reach] = 1.0
    return art


def _turned(art: np.ndarray, side: int) -> np.ndarray:
    """Turn a grid drawn for the north side to another side.

    Returns:
        np.ndarray: The grid.

    """
    if side == NORTH:
        return art
    if side == SOUTH:
        return art[::-1]
    if side == WEST:
        return art.T
    return art.T[:, ::-1]


_GRID = np.mgrid[0:ART, 0:ART]
"""Row and column of every art pixel of a tile."""


@functools.cache
def _profile(variant: int, side: int) -> np.ndarray:
    """Make how deep a crown edge is eaten away, along one side.

    Returns:
        np.ndarray: Art rows (or columns) to cut at each of 16 positions,
        from 0 to `SHAPE_DEPTH`, changing by at most one at a time.

    """
    rng = np.random.default_rng(SHAPE_SEED + 8 * variant + side)
    depth = np.zeros(ART, dtype=np.int64)
    here = int(rng.integers(SHAPE_DEPTH + 1))
    for column in range(ART):
        depth[column] = here
        step = float(rng.random())
        if step < PROFILE_DOWN:
            here = max(here - 1, 0)
        elif step < PROFILE_UP:
            here = min(here + 1, SHAPE_DEPTH)
    return depth


def _ragged(
    mask: int, variant: int, *, trunk: bool, bark: bool = False
) -> np.ndarray:
    """Find the art pixels the open sides of a tile are eaten into.

    Args:
        mask: Bits of the open sides.
        variant: Texture variant, which picks the ragged shape.
        trunk: Whether a trunk runs through the middle of the tile.
        bark: Whether the bark of the trunk shows where the south side is
            cut, so the cut may cross the trunk there.

    Returns:
        np.ndarray: Boolean art grid, True where the tile is cut.

    """
    cut = np.zeros((ART, ART), dtype=np.bool_)
    rows, columns = _GRID
    for side in range(4):
        if not mask >> side & 1:
            continue
        depth = _profile(variant, side).copy()
        if side == SOUTH and bark:
            depth += BARK_DEPTH
        elif trunk and side in {NORTH, SOUTH}:
            depth[TRUNK_COLUMNS[0] : TRUNK_COLUMNS[1]] = 0
        if side == NORTH:
            cut |= rows < depth[columns]
        elif side == SOUTH:
            cut |= rows >= ART - depth[columns]
        elif side == WEST:
            cut |= columns < depth[rows]
        else:
            cut |= columns >= ART - depth[rows]
    return cut


def _rounded(mask: int, variant: int) -> np.ndarray:
    """Find the art pixels a corner between two open sides is rounded off by.

    Returns:
        np.ndarray: Boolean art grid, True where the tile is cut.

    """
    cut = np.zeros((ART, ART), dtype=np.bool_)
    rows, columns = np.mgrid[0:ART, 0:ART]
    reach = SHAPE_ROUND + variant % 3 - 1
    for first, second, row_far, column_far in (
        (NORTH, WEST, False, False),
        (NORTH, EAST, False, True),
        (SOUTH, WEST, True, False),
        (SOUTH, EAST, True, True),
    ):
        if mask >> first & 1 and mask >> second & 1:
            near_row = ART - 1 - rows if row_far else rows
            near_column = ART - 1 - columns if column_far else columns
            across = (near_row + 0.5 - reach) ** 2 + (
                near_column + 0.5 - reach
            ) ** 2
            cut |= (
                (near_row < reach)
                & (near_column < reach)
                & (across > reach**2)
            )
    return cut


def _outline(left: np.ndarray, cut: np.ndarray, mask: int) -> np.ndarray:
    """Work out how much of its colour each pixel keeps along the new edge.

    Args:
        left: Pixels that are still there.
        cut: Pixels that were removed.
        mask: Bits of the open sides, beyond which is air.

    Returns:
        np.ndarray: A multiplier per art pixel: darker on the sides that
        face away from the light, a little darker towards it, 1 elsewhere.

    """
    gone = np.pad(cut, 1)
    for side in range(4):
        if mask >> side & 1:
            edge = [gone[0, :], gone[:, -1], gone[-1, :], gone[:, 0]][side]
            edge[:] = True
    facing_dark = gone[2:, 1:-1] | gone[1:-1, 2:]
    facing_light = gone[:-2, 1:-1] | gone[1:-1, :-2]
    shade = np.ones((ART, ART), dtype=np.float32)
    shade[left & facing_light] = SHAPE_LIGHT
    shade[left & facing_dark] = SHAPE_DARK
    return shade


def _bark(cut: np.ndarray, mask: int) -> np.ndarray:
    """Find the cut pixels where a leafy log shows its bark.

    Its south side is open where the bare trunk goes on below. Then the
    whole tile is trunk, with the leaves draped over it: wherever they are
    cut, along the bottom in a ragged hem and along any open side, the
    bark shows, so the trunk runs up into the crown. A leafy log higher up
    is inside the crown, and its open sides face the air.

    Returns:
        np.ndarray: Boolean art grid.

    """
    if not mask >> SOUTH & 1:
        return np.zeros((ART, ART), dtype=np.bool_)
    return cut


@functools.cache
def _eaten(mask: int, variant: int, trunk: bool, bark: bool) -> np.ndarray:  # ruff: ignore[boolean-type-hint-positional-argument]
    """Find the art pixels that open sides and rounded corners eat away.

    The same for every texture, so it is worked out once.

    Returns:
        np.ndarray: Boolean art grid; do not change it.

    """
    return _ragged(mask, variant, trunk=trunk, bark=bark) | _rounded(
        mask, variant
    )


def ragged_tile(
    tile: np.ndarray,
    mask: int,
    variant: int,
    *,
    trunk: bool = False,
    under: np.ndarray | None = None,
) -> np.ndarray:
    """Eat a leafy tile away along its open sides and shade the new edge.

    Args:
        tile: RGBA pixels of the tile, art pixels being blocks of them.
        mask: Bits of the open sides.
        variant: Texture variant, which picks the ragged shape.
        trunk: Whether a trunk runs through the middle of the tile.
        under: For a leafy log, the log under its leaves, which shows
            where the leaves are cut along the south side (see `_bark`).

    Returns:
        np.ndarray: The cut tile, in the size of `tile`.

    """
    size = tile.shape[0]
    index = np.arange(ART) * size // ART
    art = tile[index][:, index].astype(np.float32)
    was = art[..., 3] >= OPAQUE
    bark_cut = under is not None
    cut = _eaten(mask, variant, trunk, bark_cut) & was
    art[cut, 3] = 0
    art[..., :3] *= _outline(was & ~cut, cut, mask)[..., None]
    if under is not None:
        bark = _bark(cut, mask)
        art[bark] = under[index][:, index][bark]
        # The leaves cast a shadow on the bark just under them.
        shaded = bark & np.pad(~cut, ((1, 0), (0, 0)))[:-1]
        art[shaded, :3] *= BARK_SHADE
    big = np.arange(size) * ART // size
    return np.rint(art[big][:, big]).astype(np.uint8)


def shape_images(
    name: str,
    variant: int,
    tile: np.ndarray,
    *,
    trunk: bool = False,
    under: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """Make the cut versions of one leafy texture, for every open side mask.

    Returns:
        dict[str, np.ndarray]: RGBA tiles by atlas name; the mask 0 tile is
        the texture itself and is not made again.

    """
    return {
        shape_name(name, variant, mask): ragged_tile(
            tile, mask, variant, trunk=trunk, under=under
        )
        for mask in range(1, 1 << 4)
    }


def shape_name(name: str, variant: int, mask: int) -> str:
    """Name of a cut leaf tile in the atlas.

    Returns:
        str: The name.

    """
    return f"{PREFIX}shape/{name}/{variant}/{mask}"


def overlay_images(size: int) -> dict[str, np.ndarray]:
    """Make every overlay image for tiles of `size` pixels.

    Returns:
        dict[str, np.ndarray]: RGBA images by name, to pack into the atlas.

    """
    images: dict[str, np.ndarray] = {}
    for mask in range(1, 1 << 4):
        images[f"{PREFIX}rim/{mask}"] = _scaled(_rim(mask), size)
        images[f"{PREFIX}corner/{mask}"] = _scaled(_corner(mask), size)
    for pattern in range(PATTERNS):
        for side in range(4):
            fade = _turned(_fade(pattern), side)
            images[f"{PREFIX}fade/{side}/{pattern}"] = _scaled(fade, size)
            for tone, art in enumerate(_specks(pattern, side)):
                images[f"{PREFIX}speck/{tone}/{side}/{pattern}"] = _scaled(
                    art, size
                )
        for kind, art in (
            ("hang", _hang(pattern)),
            ("tuft", _tuft(pattern)),
        ):
            images[f"{PREFIX}{kind}/{WEST}/{pattern}"] = _scaled(art, size)
            images[f"{PREFIX}{kind}/{EAST}/{pattern}"] = _scaled(
                art[:, ::-1], size
            )
    return images


def _patch(pixels: np.ndarray, region: Region) -> np.ndarray:
    """Cut the pixels of an atlas region out of the atlas.

    Returns:
        np.ndarray: RGBA pixels of the region.

    """
    height, width = pixels.shape[:2]
    x, y = round(region.u0 * width), round(region.v0 * height)
    return pixels[y : y + region.height, x : x + region.width]


def _union(count: int, pairs: Sequence[tuple[int, int]]) -> np.ndarray:
    """Group ids joined in pairs.

    Returns:
        np.ndarray: For every id the lowest id of its group.

    """
    parent = list(range(count))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    for first, second in pairs:
        low, high = sorted((find(first), find(second)))
        parent[high] = low
    return np.array([find(i) for i in range(count)], dtype=np.int32)


@dataclass(frozen=True, slots=True)
class Look:
    """What the pixels of a block's textures say about its edges."""

    mean: np.ndarray
    """Average colour, 0 to 1."""
    cap: np.ndarray
    """Colour of the topmost rows, 0 to 1."""
    body: np.ndarray
    """Colour of the bottom half, 0 to 1: under a cap, the soil."""
    sides: int
    """Bits of the sides whose edge is solid in every variant."""
    corners: int
    """Bits of the corners whose pixel is solid in every variant."""
    tones: np.ndarray = field(default_factory=lambda: np.zeros((2, 3)))
    """Dark and light tone of the whole texture, 0 to 1."""
    body_tones: np.ndarray = field(default_factory=lambda: np.zeros((2, 3)))
    """Dark and light tone of the bottom half."""


def _tones(colors: list[np.ndarray]) -> np.ndarray:
    """Find the darkest and lightest colours of some textures.

    Returns:
        np.ndarray: `(2, 3)`: the mean colour of the darkest `TONE_SHARE`
        of the pixels and of the lightest, 0 to 1.

    """
    rows = np.concatenate(colors).astype(np.float32)
    if len(rows) == 0:
        return np.zeros((2, 3), dtype=np.float32)
    order = np.argsort(rows @ np.array([0.299, 0.587, 0.114], np.float32))
    take = max(int(len(rows) * TONE_SHARE), 1)
    return (
        np.stack([
            rows[order[:take]].mean(axis=0),
            rows[order[-take:]].mean(axis=0),
        ]).astype(np.float32)
        / 255
    )


def _opaque(pixels: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    """Pick the colours of the pixels that are there.

    Returns:
        np.ndarray: RGB rows, or `fallback` if none is there.

    """
    there = pixels[pixels[..., 3] >= OPAQUE][:, :3]
    return there if len(there) else fallback


def _mean(colors: list[np.ndarray]) -> np.ndarray:
    """Average RGB rows from several textures.

    Returns:
        np.ndarray: The colour, 0 to 1.

    """
    mean = np.concatenate(colors).mean(axis=0) / 255 if colors else 0
    return np.asarray(mean, dtype=np.float32)


def look_at(patches: Sequence[np.ndarray]) -> Look:
    """Study the textures of one block.

    Returns:
        Look: Its colours and where its edge is solid.

    """
    size = patches[0].shape[0]
    step = max(size // ART, 1)
    sides = (1 << 4) - 1
    corners = (1 << 4) - 1
    colors: list[np.ndarray] = []
    caps: list[np.ndarray] = []
    bodies: list[np.ndarray] = []
    for patch in patches:
        solid = patch[..., 3] >= OPAQUE
        inside = slice(step, -step)
        edges = (
            solid[:step, inside].all(),
            solid[inside, -step:].all(),
            solid[-step:, inside].all(),
            solid[inside, :step].all(),
        )
        for side, whole in enumerate(edges):
            if not whole:
                sides &= ~(1 << side)
        for bit, (row, column) in enumerate(CORNERS):
            rows = slice(None, step) if row < 0 else slice(-step, None)
            columns = slice(None, step) if column < 0 else slice(-step, None)
            if not solid[rows, columns].all():
                corners &= ~(1 << bit)
        colors.append(patch[solid][:, :3])
        top = patch[CAP_ROWS[0] * step : CAP_ROWS[1] * step]
        caps.append(_opaque(top, colors[-1]))
        bodies.append(_opaque(patch[size // 2 :], colors[-1]))
    return Look(
        _mean(colors),
        _mean(caps),
        _mean(bodies),
        sides,
        corners,
        _tones(colors),
        _tones(bodies),
    )


def _overlay_uvs(regions: Mapping[str, Region]) -> dict[str, np.ndarray]:
    """Find where the overlay images are in the atlas.

    Returns:
        dict[str, np.ndarray]: The `rim_uv`, `corner_uv`, `fade_uv`,
        `hang_uv` and `tuft_uv` tables.

    """
    uvs = {name: region.uv for name, region in regions.items()}
    zero = (0.0, 0.0, 0.0, 0.0)
    return {
        "rim_uv": np.array(
            [uvs.get(f"{PREFIX}rim/{m}", zero) for m in range(16)],
            dtype=np.float32,
        ),
        "corner_uv": np.array(
            [uvs.get(f"{PREFIX}corner/{m}", zero) for m in range(16)],
            dtype=np.float32,
        ),
        "fade_uv": np.array(
            [
                [uvs[f"{PREFIX}fade/{side}/{p}"] for p in range(PATTERNS)]
                for side in range(4)
            ],
            dtype=np.float32,
        ),
        "speck_uv": np.array(
            [
                [
                    [
                        uvs.get(f"{PREFIX}speck/{tone}/{side}/{p}", zero)
                        for p in range(PATTERNS)
                    ]
                    for side in range(4)
                ]
                for tone in range(2)
            ],
            dtype=np.float32,
        ),
        **{
            f"{kind}_uv": np.array(
                [
                    [
                        uvs.get(f"{PREFIX}{kind}/{side}/{p}", zero)
                        for p in range(PATTERNS)
                    ]
                    for side in range(4)
                ],
                dtype=np.float32,
            )
            for kind in ("hang", "tuft")
        },
    }


def _leaf_shapes(
    blocks: BlockRegistry,
    tiles: Mapping[int, Sequence[Region]],
    regions: Mapping[str, Region],
) -> dict[str, np.ndarray]:
    """Find the leafy blocks and where their cut textures are in the atlas.

    Returns:
        dict[str, np.ndarray]: Which blocks are `leafy`, and
        `shape_uv[block, variant, mask]`.

    """
    leafy = np.zeros(len(blocks), dtype=np.bool_)
    variants = max((len(r) for r in tiles.values()), default=1)
    shape_uv = np.zeros((len(blocks), variants, 16, 4), dtype=np.float32)
    for block in blocks:
        if not block.spec.leafy:
            continue
        leafy[block.id] = True
        for variant in range(variants):
            for mask in range(16):
                key = shape_name(block.name, variant, mask)
                if key in regions:
                    shape_uv[block.id, variant, mask] = regions[key].uv
    return {"leafy": leafy, "shape_uv": shape_uv}


def _wall_looks(
    blocks: BlockRegistry,
    pixels: np.ndarray,
    walls: Mapping[int, Sequence[Region]],
) -> dict[str, np.ndarray]:
    """Study the textures of the background walls.

    Returns:
        dict[str, np.ndarray]: Per wall id its `wall_mean` colour and the
        colour of its `wall_rim`, the bits of the `wall_sides` and
        `wall_corners` that may be shaded, and which walls it
        `wall_blends` into.

    """
    count = max(walls, default=0) + 1
    mean = np.zeros((count, 3), dtype=np.float32)
    tones = np.zeros((count, 2, 3), dtype=np.float32)
    sides = np.zeros(count, dtype=np.uint8)
    corners = np.zeros(count, dtype=np.uint8)
    blends = np.zeros((count, count), dtype=np.bool_)
    for wall_id, wall_tiles in walls.items():
        look = look_at([_patch(pixels, r) for r in wall_tiles])
        mean[wall_id], tones[wall_id] = look.mean, look.tones
        sides[wall_id], corners[wall_id] = look.sides, look.corners
    for wall in blocks.walls:
        for name in wall.spec.blends:
            other = blocks.wall_id_of(name)
            if wall.id < count and other < count:
                blends[wall.id, other] = True
    return {
        "wall_mean": mean,
        "wall_rim": mean * RIM_SHADE,
        "wall_tones": tones,
        "wall_sides": sides,
        "wall_corners": corners,
        "wall_blends": blends,
    }


def _by_material(
    blends: np.ndarray, group: np.ndarray, hangs: np.ndarray
) -> np.ndarray:
    """Let blocks blend like the rest of their material.

    A block fades into every block joined with one it blends into, and
    blends like the blocks it is joined with: an ore in stone fades into
    dirt like the stone, and stone fades into grass like into dirt. Capped
    soil keeps to its own list, so no fringe covers its cap.

    Returns:
        np.ndarray: `blends`, spread over the groups.

    """
    same = (group[:, None] == group[None, :]).astype(np.int32)
    spread = (same @ blends.astype(np.int32) @ same) > 0
    spread[hangs] = blends[hangs]
    return spread


@dataclass(frozen=True, slots=True)
class ConnectTable:
    """Lookup tables by block id, and where the overlays are in the atlas."""

    outlined: np.ndarray
    """Whether the edges of a block are shaded."""
    group: np.ndarray
    """Lowest id of the blocks that are the same material, -1 for air."""
    blends: np.ndarray
    """`blends[block, other]`: whether `block` fades into `other`."""
    hangs: np.ndarray
    """Whether a block's cap creeps down open sides."""
    sides: np.ndarray
    """Bits of the sides of a block that may be shaded."""
    corners: np.ndarray
    """Bits of the corners of a block that may be shaded."""
    mean: np.ndarray
    """Average colour per block."""
    rim: np.ndarray
    """Colour of the rim per block."""
    cap: np.ndarray
    """Cap colour per block."""
    rim_uv: np.ndarray
    """`rim_uv[mask]`: texture coordinates of the rim overlays."""
    corner_uv: np.ndarray
    """`corner_uv[mask]` likewise."""
    fade_uv: np.ndarray
    """`fade_uv[side, pattern]` likewise."""
    speck_uv: np.ndarray
    """`speck_uv[tone, side, pattern]`: the pixels of a fade that show the
    dark (0) and the light (1) tone of the neighbour."""
    hang_uv: np.ndarray
    """`hang_uv[side, pattern]` likewise; only east and west are used."""
    tuft_uv: np.ndarray
    """`tuft_uv[side, pattern]`: a cap spilling over the top corner on that
    side; only east and west are used."""
    fringe: np.ndarray
    """Colour per block of the fringe it makes in the blocks that fade into
    it: its own colour, or under a cap the soil's."""
    fringe_tones: np.ndarray
    """`fringe_tones[block, tone]`: the dark and light colour of the fringe
    it makes, like `fringe`."""
    leafy: np.ndarray
    """Whether a block is leaves: positioned textures, cut edges."""
    trunk: np.ndarray
    """Whether a block is part of a tree's trunk, leafy or bare."""
    shape_uv: np.ndarray
    """`shape_uv[block, variant, mask]`: texture coordinates of a leafy
    block's texture cut along the open sides in `mask`."""
    wall_mean: np.ndarray
    """Average colour of every background wall."""
    wall_rim: np.ndarray
    """Colour of the rim of every background wall."""
    wall_tones: np.ndarray
    """Dark and light tone of every background wall, for the specks of its
    fringes."""
    wall_blends: np.ndarray
    """`wall_blends[wall, other]`: whether `wall` fades into `other`."""
    wall_sides: np.ndarray
    """Bits of the sides of a wall that may be shaded."""
    wall_corners: np.ndarray
    """Bits of the corners of a wall that may be shaded."""

    @classmethod
    def build(
        cls,
        blocks: BlockRegistry,
        pixels: np.ndarray,
        tiles: Mapping[int, Sequence[Region]],
        regions: Mapping[str, Region],
        walls: Mapping[int, Sequence[Region]] | None = None,
    ) -> ConnectTable:
        """Study every block and wall and find the overlays.

        Returns:
            ConnectTable: The tables.

        """
        count = len(blocks)
        outlined = np.zeros(count, dtype=np.bool_)
        hangs = np.zeros(count, dtype=np.bool_)
        trunk = np.zeros(count, dtype=np.bool_)
        sides = np.zeros(count, dtype=np.uint8)
        corners = np.zeros(count, dtype=np.uint8)
        blends = np.zeros((count, count), dtype=np.bool_)
        mean = np.zeros((count, 3), dtype=np.float32)
        cap = np.zeros((count, 3), dtype=np.float32)
        body = np.zeros((count, 3), dtype=np.float32)
        tones = np.zeros((count, 2, 2, 3), dtype=np.float32)
        pairs: list[tuple[int, int]] = []
        for block in blocks:
            spec = block.spec
            outlined[block.id] = shaded(spec)
            hangs[block.id] = spec.overhang
            trunk[block.id] = spec.tree == TreePart.TRUNK
            pairs.extend((block.id, blocks.id_of(n)) for n in spec.joins)
            for name in spec.blends:
                blends[block.id, blocks.id_of(name)] = True
            if outlined[block.id] and tiles.get(block.id):
                look = look_at([_patch(pixels, r) for r in tiles[block.id]])
                mean[block.id], cap[block.id] = look.mean, look.cap
                body[block.id] = look.body
                tones[block.id] = (look.tones, look.body_tones)
                sides[block.id], corners[block.id] = look.sides, look.corners
        group = _union(count, pairs)
        blends = _by_material(blends, group, hangs)
        group[0] = -1
        return cls(
            outlined=outlined,
            group=group,
            blends=blends,
            hangs=hangs,
            trunk=trunk,
            sides=sides,
            corners=corners,
            mean=mean,
            rim=mean * RIM_SHADE,
            cap=cap,
            fringe=np.where(hangs[:, None], body, mean),
            fringe_tones=np.where(
                hangs[:, None, None], tones[:, 1], tones[:, 0]
            ),
            **_overlay_uvs(regions),
            **_leaf_shapes(blocks, tiles, regions),
            **_wall_looks(blocks, pixels, walls or {}),
        )


@dataclass(slots=True)
class Pieces:
    """Overlay sprites being collected, as arrays that grow in step."""

    origin: tuple[int, int]
    """Tile coordinates of the chunk's first tile."""
    size: int
    """Tile size in pixels."""
    rects: list[np.ndarray] = field(default_factory=list)
    uvs: list[np.ndarray] = field(default_factory=list)
    colors: list[np.ndarray] = field(default_factory=list)
    capped: list[np.ndarray] = field(default_factory=list)
    """Whether each part belongs to a cap, which biomes tint."""

    def add(
        self,
        tiles: Tiles,
        uvs: np.ndarray,
        colors: np.ndarray,
        *,
        capped: bool = False,
    ) -> None:
        """Queue overlays at tiles given as row and column arrays."""
        rows, columns = tiles
        if len(rows) == 0:
            return
        xs = (columns + self.origin[0]) * self.size
        ys = (rows + self.origin[1]) * self.size
        full = np.full_like(xs, self.size)
        self.rects.append(np.stack([xs, ys, full, full], axis=1))
        self.uvs.append(uvs)
        self.colors.append(colors)
        self.capped.append(np.full(len(rows), capped))

    def pick(self, tiles: Tiles, side: int) -> np.ndarray:
        """Pick a ragged shape for tiles from their position.

        Returns:
            np.ndarray: A pattern number per tile.

        """
        rows, columns = tiles
        scatter = (
            ((columns + self.origin[0]).astype(np.int64) * HASH_X)
            ^ ((rows + self.origin[1]).astype(np.int64) * HASH_Y)
            ^ (side * HASH_SIDE)
        )
        return (scatter & HASH_MASK) % PATTERNS


def _color(rgb: np.ndarray, alpha: float) -> np.ndarray:
    """Join colours and one opacity into RGBA rows.

    Returns:
        np.ndarray: Float rows.

    """
    return np.concatenate(
        [rgb, np.full((len(rgb), 1), alpha, dtype=np.float32)], axis=1
    )


@dataclass(frozen=True, slots=True)
class Surroundings:
    """The block ids of a chunk and the ones next to each tile."""

    centre: np.ndarray
    """Block ids of the chunk."""
    around: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]
    """Ids of the neighbour to the north, east, south and west of every
    tile."""
    diagonals: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]
    """Ids of the neighbour at the north east, south east, south west and
    north west corner of every tile."""

    @classmethod
    def of(cls, ids: np.ndarray) -> Surroundings:
        """Cut the neighbours out of ids that have a one tile border.

        Returns:
            Surroundings: The views.

        """
        return cls(
            ids[1:-1, 1:-1],
            (ids[:-2, 1:-1], ids[1:-1, 2:], ids[2:, 1:-1], ids[1:-1, :-2]),
            (ids[:-2, 2:], ids[2:, 2:], ids[2:, :-2], ids[:-2, :-2]),
        )


def _sides(
    table: ConnectTable, near: Surroundings, pieces: Pieces
) -> tuple[np.ndarray, np.ndarray]:
    """Queue fades and overhangs, and find where rims go.

    Returns:
        tuple[np.ndarray, np.ndarray]: Per tile the bits of the sides with
        a rim along open space, and with a fainter one against another
        material.

    """
    centre = near.centre
    outlined = table.outlined[centre]
    open_mask = np.zeros(centre.shape, dtype=np.uint8)
    other_mask = np.zeros(centre.shape, dtype=np.uint8)
    for side, neighbor in enumerate(near.around):
        solid = table.outlined[neighbor]
        same = table.group[neighbor] == table.group[centre]
        faded_by = table.blends[neighbor, centre]
        # Two blocks that blend into each other (dirt and sand) would each
        # creep ragged pixels onto the other and make a dithered seam, so
        # only the one with the lower id fades.
        fades = (
            solid
            & table.blends[centre, neighbor]
            & ~same
            & (~faded_by | (centre < neighbor))
        )
        usable = outlined & ((table.sides[centre] >> side) & 1 == 1)
        bit = np.uint8(1 << side)
        open_mask |= np.where(usable & ~solid, bit, 0).astype(np.uint8)
        other_mask |= np.where(
            usable & solid & ~same & ~fades & ~faded_by, bit, 0
        ).astype(np.uint8)
        tiles = np.nonzero(usable & fades)
        if len(tiles[0]):
            picks = pieces.pick(tiles, side)
            pieces.add(
                tiles,
                table.fade_uv[side, picks],
                _color(table.fringe[neighbor[tiles]], ALPHA_FADE),
            )
            for tone in range(2):
                pieces.add(
                    tiles,
                    table.speck_uv[tone, side, picks],
                    _color(
                        table.fringe_tones[neighbor[tiles], tone], ALPHA_FADE
                    ),
                )
        if side in {EAST, WEST}:
            tiles = np.nonzero(outlined & table.hangs[centre] & ~solid)
            if len(tiles[0]):
                pieces.add(
                    tiles,
                    table.hang_uv[side, pieces.pick(tiles, side)],
                    _color(table.cap[centre[tiles]], 1.0),
                    capped=True,
                )
    return open_mask, other_mask


def _notches(table: ConnectTable, near: Surroundings) -> np.ndarray:
    """Find the corners that look into a notch of a wall.

    Returns:
        np.ndarray: Per tile the bits of the corners where both sides are
        blocks and the diagonal is open.

    """
    centre = near.centre
    outlined = table.outlined[centre]
    mask = np.zeros(centre.shape, dtype=np.uint8)
    for bit, (diagonal, (first, second)) in enumerate(
        zip(
            near.diagonals,
            ((NORTH, EAST), (SOUTH, EAST), (SOUTH, WEST), (NORTH, WEST)),
            strict=True,
        )
    ):
        notch = (
            outlined
            & ~table.outlined[diagonal]
            & table.outlined[near.around[first]]
            & table.outlined[near.around[second]]
            & ((table.corners[centre] >> bit) & 1 == 1)
        )
        mask |= np.where(notch, np.uint8(1 << bit), 0).astype(np.uint8)
    return mask


def _natural(
    table: ConnectTable, first: np.ndarray, second: np.ndarray
) -> np.ndarray:
    """Tell which pairs of blocks are one landscape.

    Returns:
        np.ndarray: Whether the blocks are of one material, or one blends
        into the other.

    """
    return (
        (table.group[first] == table.group[second])
        | table.blends[first, second]
        | table.blends[second, first]
    )


def _tufts(table: ConnectTable, near: Surroundings, pieces: Pieces) -> None:
    """Queue tufts where a cap ends against a natural neighbour.

    Where capped soil and its neighbour both lie open above, the cap spills
    over the neighbour's top corner rather than stopping in a straight cut.
    """
    centre = near.centre
    outlined = table.outlined[centre]
    open_above = ~table.outlined[near.around[NORTH]]
    for side, above in ((EAST, 0), (WEST, 3)):
        beside = near.around[side]
        over = near.diagonals[above]
        spill = (
            outlined
            & ~table.hangs[centre]
            & open_above
            & table.hangs[beside]
            & ~table.outlined[over]
            & _natural(table, centre, beside)
        )
        tiles = np.nonzero(spill)
        if len(tiles[0]):
            pieces.add(
                tiles,
                table.tuft_uv[side, pieces.pick(tiles, side)],
                _color(table.cap[beside[tiles]], 1.0),
                capped=True,
            )


def chunk_overlays(
    table: ConnectTable,
    ids: np.ndarray,
    origin: tuple[int, int],
    size: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Work out the overlay sprites of one chunk.

    Args:
        table: What the blocks look like.
        ids: Block ids of the chunk with a border of one tile around it.
        origin: Tile coordinates of the chunk's first tile.
        size: Tile size in pixels.

    Returns:
        tuple[np.ndarray, np.ndarray]: Instance rows, and which of them
        are caps that biomes tint.

    """
    near = Surroundings.of(ids)
    empty = (
        np.zeros((0, INSTANCE_FLOATS), dtype=np.float32),
        np.zeros(0, dtype=np.bool_),
    )
    if not table.outlined[near.centre].any():
        return empty
    pieces = Pieces(origin, size)
    open_mask, other_mask = _sides(table, near, pieces)
    rim = table.rim[near.centre]
    for mask, alpha in ((other_mask, ALPHA_OTHER), (open_mask, ALPHA_OPEN)):
        tiles = np.nonzero(mask)
        pieces.add(tiles, table.rim_uv[mask[tiles]], _color(rim[tiles], alpha))
    notches = _notches(table, near)
    tiles = np.nonzero(notches)
    pieces.add(
        tiles,
        table.corner_uv[notches[tiles]],
        _color(rim[tiles], ALPHA_CORNER),
    )
    # Last, so the rim of the tile they spill onto does not cross them.
    _tufts(table, near, pieces)
    if not pieces.rects:
        return empty
    rects = np.concatenate(pieces.rects)
    instances = sprite_instances(rects, np.concatenate(pieces.uvs))
    instances[:, 8:12] = np.concatenate(pieces.colors)
    return instances, np.concatenate(pieces.capped)


def crown_masks(table: ConnectTable, ids: np.ndarray) -> np.ndarray:
    """Find which sides of every leafy tile are open to the air.

    A side is closed by a block of the same material (leaves, the leafy log
    and log of the same wood, joined in the data) or by a full block. The
    one exception is the bottom of a leafy log on a bare log: it counts as
    open, and its cut shows the bark (`ragged_tile`), so the trunk runs up
    into the crown instead of stopping at a straight line.

    Args:
        table: What the blocks look like.
        ids: Block ids of the chunk with a border of one tile around it.

    Returns:
        np.ndarray: Per tile the bits of its open sides; 0 for tiles that
        are not leafy.

    """
    near = Surroundings.of(ids)
    centre = near.centre
    leafy = table.leafy[centre]
    mask = np.zeros(centre.shape, dtype=np.uint8)
    for side, neighbor in enumerate(near.around):
        closed = table.outlined[neighbor] | (
            table.group[neighbor] == table.group[centre]
        )
        if side == SOUTH:
            closed &= ~(
                table.trunk[centre]
                & table.trunk[neighbor]
                & ~table.leafy[neighbor]
            )
        mask |= np.where(leafy & ~closed, np.uint8(1 << side), 0).astype(
            np.uint8
        )
    return mask


def _wall_notches(table: ConnectTable, walls: np.ndarray) -> np.ndarray:
    """Find the corners that look into a notch of a wall of walls.

    Returns:
        np.ndarray: Per tile the bits of the corners where both sides have
        a wall and the diagonal has none.

    """
    centre = walls[1:-1, 1:-1]
    around = (
        walls[:-2, 1:-1],
        walls[1:-1, 2:],
        walls[2:, 1:-1],
        walls[1:-1, :-2],
    )
    diagonals = (
        walls[:-2, 2:],
        walls[2:, 2:],
        walls[2:, :-2],
        walls[:-2, :-2],
    )
    notches = np.zeros(centre.shape, dtype=np.uint8)
    for bit, (diagonal, (first, second)) in enumerate(
        zip(
            diagonals,
            ((NORTH, EAST), (SOUTH, EAST), (SOUTH, WEST), (NORTH, WEST)),
            strict=True,
        )
    ):
        notch = (
            (centre != 0)
            & (diagonal == 0)
            & (around[first] != 0)
            & (around[second] != 0)
            & ((table.wall_corners[centre] >> bit) & 1 == 1)
        )
        notches |= np.where(notch, np.uint8(1 << bit), 0).astype(np.uint8)
    return notches


def _wall_sides(
    table: ConnectTable, walls: np.ndarray, ids: np.ndarray, pieces: Pieces
) -> tuple[np.ndarray, np.ndarray]:
    """Queue the fades between walls, and find where the rims of walls go.

    Fades go where a wall blends into the wall beside it.

    Returns:
        tuple[np.ndarray, np.ndarray]: Per tile the bits of the sides with
        open air beyond (no wall, and no full block in front of it), and
        those where another wall begins that neither fades into the other.

    """
    centre = walls[1:-1, 1:-1]
    around = (
        walls[:-2, 1:-1],
        walls[1:-1, 2:],
        walls[2:, 1:-1],
        walls[1:-1, :-2],
    )
    blocked = (ids[:-2, 1:-1], ids[1:-1, 2:], ids[2:, 1:-1], ids[1:-1, :-2])
    open_mask = np.zeros(centre.shape, dtype=np.uint8)
    other_mask = np.zeros(centre.shape, dtype=np.uint8)
    for side in range(4):
        usable = (centre != 0) & ((table.wall_sides[centre] >> side) & 1 == 1)
        bit = np.uint8(1 << side)
        neighbor = around[side]
        free = (neighbor == 0) & ~table.outlined[blocked[side]]
        other = (neighbor != 0) & (neighbor != centre)
        faded_by = table.wall_blends[neighbor, centre]
        # Like blocks: of two walls that blend into each other only the
        # lower id creeps onto the other, or the seam is a dithered double.
        fades = (
            other
            & table.wall_blends[centre, neighbor]
            & (~faded_by | (centre < neighbor))
        )
        open_mask |= np.where(usable & free, bit, 0).astype(np.uint8)
        other_mask |= np.where(
            usable & other & ~fades & ~faded_by, bit, 0
        ).astype(np.uint8)
        tiles = np.nonzero(usable & fades)
        if len(tiles[0]):
            picks = pieces.pick(tiles, side)
            pieces.add(
                tiles,
                table.fade_uv[side, picks],
                _color(table.wall_mean[neighbor[tiles]], ALPHA_FADE),
            )
            for tone in range(2):
                pieces.add(
                    tiles,
                    table.speck_uv[tone, side, picks],
                    _color(
                        table.wall_tones[neighbor[tiles], tone], ALPHA_FADE
                    ),
                )
    return open_mask, other_mask


def wall_overlays(
    table: ConnectTable,
    walls: np.ndarray,
    ids: np.ndarray,
    origin: tuple[int, int],
    size: int,
) -> np.ndarray:
    """Work out the rim overlays of the background walls of one chunk.

    A rim runs along a side of a wall tile where the tile next to it has no
    wall and no full block in front (open air), and a fainter one where
    another wall begins, unless one of the two walls fades into the other.
    Notches in a wall get a dark inner corner.

    Args:
        table: What the walls look like.
        walls: Wall ids of the chunk with a border of one tile around it.
        ids: Block ids of the same area.
        origin: Tile coordinates of the chunk's first tile.
        size: Tile size in pixels.

    Returns:
        np.ndarray: Instance rows, colours not yet dimmed like the walls.

    """
    centre = walls[1:-1, 1:-1]
    behind = centre != 0
    pieces = Pieces(origin, size)
    if not behind.any():
        return np.zeros((0, INSTANCE_FLOATS), dtype=np.float32)
    open_mask, other_mask = _wall_sides(table, walls, ids, pieces)
    rim = table.wall_rim[centre]
    lit = np.uint8(1 << NORTH | 1 << WEST)
    for mask, shade, alpha in (
        (other_mask, rim, ALPHA_OTHER),
        (open_mask & ~lit, rim, ALPHA_WALL),
        (open_mask & lit, np.minimum(rim * WALL_LIGHT, 1.0), ALPHA_WALL),
    ):
        tiles = np.nonzero(mask)
        pieces.add(
            tiles, table.rim_uv[mask[tiles]], _color(shade[tiles], alpha)
        )
    notches = _wall_notches(table, walls)
    tiles = np.nonzero(notches)
    pieces.add(
        tiles,
        table.corner_uv[notches[tiles]],
        _color(rim[tiles], ALPHA_CORNER),
    )
    if not pieces.rects:
        return np.zeros((0, INSTANCE_FLOATS), dtype=np.float32)
    rects = np.concatenate(pieces.rects)
    instances = sprite_instances(rects, np.concatenate(pieces.uvs))
    instances[:, 8:12] = np.concatenate(pieces.colors)
    return instances
