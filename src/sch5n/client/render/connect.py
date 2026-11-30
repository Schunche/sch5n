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
- Capped soil with `overhang` lets its cap creep down an open side.
- A notch in a wall gets a dark inner corner.

The result is worked out per chunk and cached; see `TileRenderer`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.batch import INSTANCE_FLOATS, sprite_instances
from sch5n.game.content import shaded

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


def _hang(pattern: int) -> np.ndarray:
    """Make a cap running down the left side of a tile, wider at the top.

    Returns:
        np.ndarray: An art grid.

    """
    art = np.zeros((ART, ART))
    art[: HANG_ROWS[pattern], 0] = 1.0
    art[:2, 1] = 1.0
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
        hang = _hang(pattern)
        images[f"{PREFIX}hang/{WEST}/{pattern}"] = _scaled(hang, size)
        images[f"{PREFIX}hang/{EAST}/{pattern}"] = _scaled(hang[:, ::-1], size)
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
    sides: int
    """Bits of the sides whose edge is solid in every variant."""
    corners: int
    """Bits of the corners whose pixel is solid in every variant."""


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
        capped = top[top[..., 3] >= OPAQUE][:, :3]
        caps.append(capped if len(capped) else colors[-1])
    mean = np.concatenate(colors).mean(axis=0) / 255 if colors else 0
    cap = np.concatenate(caps).mean(axis=0) / 255 if caps else 0
    return Look(
        np.asarray(mean, dtype=np.float32),
        np.asarray(cap, dtype=np.float32),
        sides,
        corners,
    )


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
    hang_uv: np.ndarray
    """`hang_uv[side, pattern]` likewise; only east and west are used."""

    @classmethod
    def build(
        cls,
        blocks: BlockRegistry,
        pixels: np.ndarray,
        tiles: Mapping[int, Sequence[Region]],
        regions: Mapping[str, Region],
    ) -> ConnectTable:
        """Study every block and find the overlays.

        Returns:
            ConnectTable: The tables.

        """
        count = len(blocks)
        outlined = np.zeros(count, dtype=np.bool_)
        hangs = np.zeros(count, dtype=np.bool_)
        sides = np.zeros(count, dtype=np.uint8)
        corners = np.zeros(count, dtype=np.uint8)
        blends = np.zeros((count, count), dtype=np.bool_)
        mean = np.zeros((count, 3), dtype=np.float32)
        cap = np.zeros((count, 3), dtype=np.float32)
        pairs: list[tuple[int, int]] = []
        for block in blocks:
            spec = block.spec
            outlined[block.id] = shaded(spec)
            hangs[block.id] = spec.overhang
            pairs.extend((block.id, blocks.id_of(n)) for n in spec.joins)
            for name in spec.blends:
                blends[block.id, blocks.id_of(name)] = True
            if outlined[block.id] and tiles.get(block.id):
                look = look_at([_patch(pixels, r) for r in tiles[block.id]])
                mean[block.id], cap[block.id] = look.mean, look.cap
                sides[block.id], corners[block.id] = look.sides, look.corners
        group = _union(count, pairs)
        group[0] = -1
        uvs = {name: region.uv for name, region in regions.items()}
        zero = (0.0, 0.0, 0.0, 0.0)
        return cls(
            outlined=outlined,
            group=group,
            blends=blends,
            hangs=hangs,
            sides=sides,
            corners=corners,
            mean=mean,
            rim=mean * RIM_SHADE,
            cap=cap,
            rim_uv=np.array(
                [uvs.get(f"{PREFIX}rim/{m}", zero) for m in range(16)],
                dtype=np.float32,
            ),
            corner_uv=np.array(
                [uvs.get(f"{PREFIX}corner/{m}", zero) for m in range(16)],
                dtype=np.float32,
            ),
            fade_uv=np.array(
                [
                    [uvs[f"{PREFIX}fade/{side}/{p}"] for p in range(PATTERNS)]
                    for side in range(4)
                ],
                dtype=np.float32,
            ),
            hang_uv=np.array(
                [
                    [
                        uvs.get(f"{PREFIX}hang/{side}/{p}", zero)
                        for p in range(PATTERNS)
                    ]
                    for side in range(4)
                ],
                dtype=np.float32,
            ),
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
        fades = solid & table.blends[centre, neighbor] & ~same
        faded_by = table.blends[neighbor, centre]
        usable = outlined & ((table.sides[centre] >> side) & 1 == 1)
        bit = np.uint8(1 << side)
        open_mask |= np.where(usable & ~solid, bit, 0).astype(np.uint8)
        other_mask |= np.where(
            usable & solid & ~same & ~fades & ~faded_by, bit, 0
        ).astype(np.uint8)
        tiles = np.nonzero(usable & fades)
        if len(tiles[0]):
            pieces.add(
                tiles,
                table.fade_uv[side, pieces.pick(tiles, side)],
                _color(table.mean[neighbor[tiles]], ALPHA_FADE),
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
    if not pieces.rects:
        return empty
    rects = np.concatenate(pieces.rects)
    instances = sprite_instances(rects, np.concatenate(pieces.uvs))
    instances[:, 8:12] = np.concatenate(pieces.colors)
    return instances, np.concatenate(pieces.capped)
