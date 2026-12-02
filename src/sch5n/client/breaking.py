# Copyright (c) 2026 Schunche
"""How a block being mined looks: cracks, a jolt on every blow, and chips.

Cracks are drawn in art pixels, like the blocks themselves. Every damaged
tile gets a crack pattern of its own that starts where it was hit (the side
facing the nearest player) and branches out from there. Each art pixel of
the pattern knows how far along the crack it lies; the block's mining
progress, in `STAGES` steps, says how far the crack reaches, so a stage only
ever adds to the one before. The crack is a dark line with a soft shadow on
one side and a pale lip on the other, kept to the block's own opaque pixels.

Every blow jolts the tile an art pixel away from the player for a few ticks.
Chips and debris are simulated in `game.ambient`; `chip_rows` turns them into
whole art pixels cut from the block's own texture.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.render.batch import INSTANCE_FLOATS, Kind
from sch5n.client.render.connect import ART
from sch5n.game.ambient import nearest
from sch5n.game.mining import durability_fraction

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    import moderngl

    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.render.veins import VeinTable
    from sch5n.game.ambient import Chip
    from sch5n.world.tilemap import TileMap

STAGES = 6
"""Steps the crack grows in, from the first blow to the last."""
GROW = 0.45
"""Share of the way to its new reach a crack grows each tick, so a blow
shows as the crack running on rather than a sudden new picture."""
JOLT = (1, 1, 0, -1, 0)
"""Art pixels a tile is pushed away from the player on the ticks after a
blow: out, back and a small rebound."""
ORIGIN_REACH = 4
"""Art pixels from the middle towards the player where a crack starts."""
PATTERNS = 8
"""Different crack patterns per starting point."""
FORK_AFTER = 2
"""Art pixels a main branch of a crack runs before it may fork."""
FORK_CHANCE = 0.3
"""Chance, per art pixel after that, that a main branch forks once."""
CORE = (0.02, 0.01, 0.01)
CORE_ALPHA = (0.9, 1.0)
"""Opacity of the crack line at the first stage and at the last."""
SHADE = (0.0, 0.0, 0.0, 0.5)
"""The soft darkening above and left of the line."""
LIP = (1.0, 0.96, 0.88, 0.35)
"""The pale broken edge below and right of the line."""
DARK_BELOW = 0.2
"""Average brightness (0 to 1) of a block's picture under which its cracks are
drawn pale: a dark line is lost on obsidian."""
DARK_CORE = (0.82, 0.78, 0.94)
DARK_SHADE = (0.0, 0.0, 0.0, 0.55)
DARK_LIP = (1.0, 1.0, 1.0, 0.18)
"""The line, soft shadow and edge of a crack in a dark block."""
LUMA = (0.2126, 0.7152, 0.0722)
MAX_CHANNEL = 255.0


def crack_stage(fraction: float) -> int:
    """Stage of the crack of a block with `fraction` of its durability left.

    Returns:
        int: 0 for an undamaged block, else 1 up to `STAGES`.

    """
    if fraction >= 1:
        return 0
    worn = 1.0 - max(fraction, 0.0)
    return min(max(math.ceil(worn * STAGES - 1e-9), 1), STAGES)


@functools.cache
def crack_pattern(origin: tuple[int, int], seed: int) -> np.ndarray:
    """Branching crack from an art pixel, as distances along it.

    Returns:
        np.ndarray: `(ART, ART)` floats: how far along the crack each art
        pixel lies, 0 at `origin` up to 1 at its farthest end; infinite
        where the crack does not go.

    """
    rng = np.random.default_rng(seed)
    dist = np.full((ART, ART), np.inf, dtype=np.float32)
    col, row = origin
    dist[row, col] = 0.0

    def walk(
        x: float, y: float, angle: float, length: float, start: float
    ) -> None:
        forks = 1 if start == 0 else 0
        travelled = start
        for step in range(int(length)):
            angle += float(rng.uniform(-0.5, 0.5))
            x += math.cos(angle)
            y += math.sin(angle)
            c, r = math.floor(x), math.floor(y)
            if not (0 <= c < ART and 0 <= r < ART):
                return
            travelled += 1
            dist[r, c] = min(dist[r, c], travelled)
            if forks and step >= FORK_AFTER and rng.random() < FORK_CHANCE:
                forks -= 1
                side = int(rng.choice((-1, 1)))
                walk(
                    x,
                    y,
                    angle + side * float(rng.uniform(0.7, 1.3)),
                    length * 0.5,
                    travelled,
                )

    branches = 3 + int(rng.integers(0, 2))
    first = float(rng.uniform(0, math.tau))
    for branch in range(branches):
        angle = first + branch * math.tau / branches
        walk(
            col + 0.5,
            row + 0.5,
            angle + float(rng.uniform(-0.4, 0.4)),
            float(rng.uniform(9, 14)),
            0.0,
        )
    finite = dist[np.isfinite(dist)]
    dist /= max(float(finite.max()), 1.0)
    dist.setflags(write=False)
    return dist


def crack_pixels(
    pattern: np.ndarray, reach: float, opaque: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Which art pixels of a tile the crack darkens, at `reach` of its length.

    Only the block's `opaque` art pixels are touched.

    Returns:
        tuple: Boolean `(ART, ART)` masks of the line, its shade and its lip.

    """
    core = (pattern <= reach + 1e-6) & opaque
    after = np.zeros_like(core)
    after[1:, :] |= core[:-1, :]
    after[:, 1:] |= core[:, :-1]
    before = np.zeros_like(core)
    before[:-1, :] |= core[1:, :]
    before[:, :-1] |= core[:, 1:]
    lip = after & ~core & opaque
    shade = before & ~core & ~lip & opaque
    return core, shade, lip


def toward(
    tile: tuple[int, int], point: tuple[float, float] | None, tile_size: int
) -> tuple[int, int]:
    """Step along the main axis from a tile's middle towards `point`.

    Returns:
        tuple[int, int]: `(0, -1)` (from above) when there is no point.

    """
    if point is None:
        return (0, -1)
    dx = point[0] - (tile[0] + 0.5) * tile_size
    dy = point[1] - (tile[1] + 0.5) * tile_size
    if abs(dx) >= abs(dy):
        return (1 if dx >= 0 else -1, 0)
    return (0, 1 if dy >= 0 else -1)


@dataclass(slots=True)
class Crack:
    """What is shown of one damaged tile."""

    origin: tuple[int, int]
    """Art pixel the crack starts from."""
    seed: int
    hitter: tuple[int, int]
    """Unit step towards the player who hit it."""
    left: float
    """Durability left after the last blow seen."""
    reach: float = 0.0
    """How far along its pattern the crack shows, eased towards its stage."""
    since_hit: int = 0
    """Ticks since the last blow."""

    @property
    def jolt(self) -> tuple[int, int]:
        """Art pixels the tile is pushed away from the player now."""
        if self.since_hit >= len(JOLT):
            return (0, 0)
        push = JOLT[self.since_hit]
        return (-self.hitter[0] * push, -self.hitter[1] * push)


def start_crack(
    tile: tuple[int, int],
    left: float,
    hitter: tuple[float, float] | None,
    tile_size: int,
) -> Crack:
    """Begin the crack of a tile hit for the first time.

    Returns:
        Crack: Starting off the middle, towards the player.

    """
    step = toward(tile, hitter, tile_size)
    scatter = (tile[0] * 73856093) ^ (tile[1] * 19349663)
    middle = ART // 2
    jitter = (scatter >> 3) % 3 - 1
    across = (jitter * step[1], jitter * step[0])
    origin = (
        min(max(middle + step[0] * ORIGIN_REACH + across[0], 1), ART - 2),
        min(max(middle + step[1] * ORIGIN_REACH + across[1], 1), ART - 2),
    )
    return Crack(origin, scatter % PATTERNS, step, left)


class Breaking:
    """Follows the damaged tiles of a map and draws their cracks and jolts."""

    def __init__(self, tile_size: int) -> None:
        """Watch tiles `tile_size` pixels across."""
        self.tile_size = tile_size
        self.cracks: dict[tuple[int, int], Crack] = {}
        self.dark: np.ndarray | None = None
        """`dark[block, variant]`: pictures cracks are drawn pale on."""

    def tick(
        self, tilemap: TileMap, hitters: Iterable[tuple[float, float]]
    ) -> None:
        """Note new blows, and grow the cracks towards their stage.

        `hitters` are where the players are: a blow is put down to the
        nearest one.
        """
        damage = tilemap.damage
        for tile in self.cracks.keys() - damage.keys():
            del self.cracks[tile]
        points = list(hitters)
        size = self.tile_size
        for tile, left in damage.items():
            crack = self.cracks.get(tile)
            centre = ((tile[0] + 0.5) * size, (tile[1] + 0.5) * size)
            if crack is None:
                crack = start_crack(tile, left, nearest(points, centre), size)
                self.cracks[tile] = crack
            elif left < crack.left:
                crack.since_hit = 0
                crack.hitter = toward(tile, nearest(points, centre), size)
                crack.left = left
            else:
                crack.since_hit += 1
                crack.left = left
            target = crack_stage(durability_fraction(tilemap, *tile)) / STAGES
            crack.reach += (target - crack.reach) * GROW
            if abs(target - crack.reach) < 1 / (4 * STAGES):
                crack.reach = target

    def jolt(self, tile: tuple[int, int]) -> tuple[float, float]:
        """World pixels a tile is drawn off its place, after a blow.

        Returns:
            tuple[float, float]: Offset, `(0, 0)` when it is not jolted.

        """
        crack = self.cracks.get(tile)
        if crack is None:
            return (0.0, 0.0)
        pixel = self.tile_size / ART
        dx, dy = crack.jolt
        return (dx * pixel, dy * pixel)

    def crack_rows(
        self,
        tilemap: TileMap,
        block_alpha: np.ndarray,
        origin: tuple[float, float] = (0.0, 0.0),
    ) -> np.ndarray:
        """Instance rows of every crack, one plain square per art pixel.

        `block_alpha[block, variant]` says which art pixels of a block are
        opaque; the cracks keep to those. The pictures marked in `dark` get
        a pale line instead of a dark one. `origin` is taken off the
        positions while they are still 64 bit.

        Returns:
            np.ndarray: `(n, INSTANCE_FLOATS)` rows, in world pixels.

        """
        pixel = self.tile_size / ART
        parts: list[np.ndarray] = []
        last_variant = block_alpha.shape[1] - 1
        for tile, crack in self.cracks.items():
            if crack.reach <= 0:
                continue
            block = tilemap.get(*tile)
            if not 0 <= block < block_alpha.shape[0]:
                continue
            variant = min(tilemap.get_variant(*tile), last_variant)
            masks = crack_pixels(
                crack_pattern(crack.origin, crack.seed),
                crack.reach,
                block_alpha[block, variant],
            )
            dx, dy = self.jolt(tile)
            left, top = (
                tile[0] * self.tile_size + dx - origin[0],
                tile[1] * self.tile_size + dy - origin[1],
            )
            strength = (
                CORE_ALPHA[0] + (CORE_ALPHA[1] - CORE_ALPHA[0]) * crack.reach
            )
            if self.dark is not None and self.dark[block, variant]:
                colours = ((*DARK_CORE, strength), DARK_SHADE, DARK_LIP)
            else:
                colours = ((*CORE, strength), SHADE, LIP)
            for mask, colour in zip(masks, colours, strict=True):
                rows, cols = np.nonzero(mask)
                if rows.size == 0:
                    continue
                part = np.zeros((rows.size, INSTANCE_FLOATS), dtype=np.float32)
                part[:, 0] = left + cols * pixel
                part[:, 1] = top + rows * pixel
                part[:, 2:4] = pixel
                part[:, 8:12] = colour
                part[:, 12] = Kind.SHAPE
                parts.append(part)
        if not parts:
            return np.zeros((0, INSTANCE_FLOATS), dtype=np.float32)
        return np.concatenate(parts)

    def jolted_rows(
        self,
        rows: Sequence[np.ndarray],
        origin: tuple[float, float] = (0.0, 0.0),
    ) -> np.ndarray:
        """Copy the rows drawn in jolted tiles, moved with them.

        `rows` are the instance rows drawn for the tiles in view (blocks,
        then their overlays): every row centred in a jolted tile is taken.
        The copies have `origin` taken off, in 64 bit.

        Returns:
            np.ndarray: Rows to draw over the tiles.

        """
        size = self.tile_size
        moved: list[np.ndarray] = []
        jolted = [
            (tile, self.jolt(tile))
            for tile, crack in self.cracks.items()
            if crack.jolt != (0, 0)
        ]
        if not jolted:
            return np.zeros((0, INSTANCE_FLOATS), dtype=np.float32)
        for group in rows:
            if len(group) == 0:
                continue
            left = group[:, 0].astype(np.float64)
            top = group[:, 1].astype(np.float64)
            cx = np.floor((left + group[:, 2] / 2) / size)
            cy = np.floor((top + group[:, 3] / 2) / size)
            for tile, (dx, dy) in jolted:
                inside = (cx == tile[0]) & (cy == tile[1])
                if inside.any():
                    part = group[inside].copy()
                    part[:, 0] = left[inside] + dx - origin[0]
                    part[:, 1] = top[inside] + dy - origin[1]
                    moved.append(part)
        if not moved:
            return np.zeros((0, INSTANCE_FLOATS), dtype=np.float32)
        return np.concatenate(moved)

    def draw(
        self,
        batch: SpriteBatch,
        atlas: moderngl.Texture,
        tilemap: TileMap,
        block_alpha: np.ndarray,
        drawn: Sequence[np.ndarray],
    ) -> None:
        """Queue the jolted tiles over their places, then every crack."""
        batch.extend(
            atlas, self.jolted_rows(drawn, batch.origin), relative=True
        )
        batch.extend(
            atlas,
            self.crack_rows(tilemap, block_alpha, batch.origin),
            relative=True,
        )


def _art_samples(
    pixels: np.ndarray, uvs: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Look up the atlas pixel under every art pixel of each picture.

    Returns:
        tuple: The `(n, ART, ART, 4)` atlas pixels and which of the `n`
        pictures are empty.

    """
    height, width = pixels.shape[:2]
    flat = uvs.reshape(-1, 4).astype(np.float64)
    steps = (np.arange(ART) + 0.5) / ART
    xs = flat[:, 0:1] + (flat[:, 2:3] - flat[:, 0:1]) * steps
    ys = flat[:, 1:2] + (flat[:, 3:4] - flat[:, 1:2]) * steps
    cols = np.clip((xs * width).astype(np.int64), 0, width - 1)
    rows = np.clip((ys * height).astype(np.int64), 0, height - 1)
    sampled = pixels[rows[:, :, None], cols[:, None, :]]
    empty = (flat[:, 2] <= flat[:, 0]) | (flat[:, 3] <= flat[:, 1])
    return sampled, empty


def art_alpha(pixels: np.ndarray, uvs: np.ndarray) -> np.ndarray:
    """Which art pixels of each picture in an atlas are opaque.

    Args:
        pixels: `(h, w, 4)` atlas pixels.
        uvs: `(..., 4)` texture coordinates of square pictures.

    Returns:
        np.ndarray: Booleans shaped `uvs.shape[:-1] + (ART, ART)`.

    """
    sampled, empty = _art_samples(pixels, uvs)
    alpha = sampled[..., 3] > 0
    alpha[empty] = False
    return alpha.reshape((*uvs.shape[:-1], ART, ART))


def art_dark(pixels: np.ndarray, uvs: np.ndarray) -> np.ndarray:
    """Which pictures in an atlas are too dark for a dark crack to show.

    Returns:
        np.ndarray: Booleans shaped `uvs.shape[:-1]`: whether the opaque
        pixels of the picture are on average darker than `DARK_BELOW`.

    """
    sampled, empty = _art_samples(pixels, uvs)
    opaque = sampled[..., 3] > 0
    luma = sampled[..., :3].astype(np.float64) @ np.array(LUMA) / MAX_CHANNEL
    count = np.maximum(opaque.sum(axis=(1, 2)), 1)
    dark = (luma * opaque).sum(axis=(1, 2)) / count < DARK_BELOW
    dark[empty] = False
    return dark.reshape(uvs.shape[:-1])


def _chip_uvs(
    chips: Sequence[Chip],
    walled: np.ndarray,
    block_uvs: np.ndarray,
    wall_uvs: np.ndarray | None,
    veins: VeinTable | None = None,
) -> np.ndarray:
    """Texture rectangle of the picture each chip was broken from.

    A crumb of an ore comes from the rock it sat in; its vein is drawn over
    that (see `chip_rows`).

    Returns:
        np.ndarray: `(n, 4)` texture coordinates.

    """
    ids = np.array([c.block for c in chips])
    variants = np.array([c.variant for c in chips])
    if veins is not None:
        veined = veins.is_vein[ids] & ~walled
        if veined.any():
            hosts = np.array([c.host for c in chips])
            first = veins.hosts[ids, 0]
            ids = np.where(veined, np.where(hosts > 0, hosts, first), ids)
    # A wall's id means nothing among the blocks: look up the first one.
    uv = block_uvs[
        np.where(walled, 0, ids),
        np.minimum(variants, block_uvs.shape[1] - 1),
    ].astype(np.float64)
    if wall_uvs is not None and walled.any():
        pick = np.minimum(variants[walled], wall_uvs.shape[1] - 1)
        uv[walled] = wall_uvs[ids[walled], pick]
    return uv


def chip_rows(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    chips: Sequence[Chip],
    block_uvs: np.ndarray,
    tile_size: int,
    wall_uvs: np.ndarray | None = None,
    wall_shade: float = 1.0,
    veins: VeinTable | None = None,
    origin: tuple[float, float] = (0.0, 0.0),
) -> np.ndarray:
    """Instance rows of chips, each whole art pixels of its block's picture.

    `origin` is taken off the positions in 64 bit (see `SpriteBatch.origin`).

    A chip is placed on the art pixel grid of the world and shows the same
    number of art pixels of the block's texture, so it looks like a piece
    broken off the block. A chip of a background wall takes its picture from
    `wall_uvs` and is dimmed by `wall_shade` like the wall was.

    Returns:
        np.ndarray: `(n, INSTANCE_FLOATS)` rows, in world pixels.

    """
    rows = np.zeros((len(chips), INSTANCE_FLOATS), dtype=np.float32)
    if not chips:
        return rows
    pixel = tile_size / ART
    walled = np.array([c.wall for c in chips])
    cells = np.maximum(
        np.rint(np.array([c.size for c in chips]) / pixel), 1
    ).astype(np.int64)
    room = ART - cells
    cols = np.minimum(
        np.floor(np.array([c.u for c in chips]) * ART).astype(np.int64), room
    )
    lines = np.minimum(
        np.floor(np.array([c.v for c in chips]) * ART).astype(np.int64), room
    )
    uv = _chip_uvs(chips, walled, block_uvs, wall_uvs, veins)
    du = (uv[:, 2] - uv[:, 0]) / ART
    dv = (uv[:, 3] - uv[:, 1]) / ART
    side = cells * pixel
    xs = np.array([c.x for c in chips]) - side / 2
    ys = np.array([c.y for c in chips]) - side / 2
    rows[:, 0] = np.floor(xs / pixel) * pixel - origin[0]
    rows[:, 1] = np.floor(ys / pixel) * pixel - origin[1]
    rows[:, 2] = side
    rows[:, 3] = side
    rows[:, 4] = uv[:, 0] + cols * du
    rows[:, 5] = uv[:, 1] + lines * dv
    rows[:, 6] = uv[:, 0] + (cols + cells) * du
    rows[:, 7] = uv[:, 1] + (lines + cells) * dv
    rows[:, 8:11] = np.where(walled, wall_shade, 1.0)[:, None]
    rows[:, 11] = [c.fade for c in chips]
    if veins is None:
        return rows
    return _with_veins(chips, rows, uv, walled, veins)


def _with_veins(
    chips: Sequence[Chip],
    rows: np.ndarray,
    uv: np.ndarray,
    walled: np.ndarray,
    veins: VeinTable,
) -> np.ndarray:
    """Add the vein of every crumb of an ore over its piece of rock.

    Returns:
        np.ndarray: `rows` and then one row for each crumb with a vein, the
        same part of the vein's picture over the same part of the rock's.

    """
    ids = np.array([c.block for c in chips])
    veined = veins.is_vein[ids] & ~walled
    if not veined.any():
        return rows
    variants = np.array([c.variant for c in chips])[veined]
    vein_uv = veins.uvs[
        ids[veined], np.minimum(variants, veins.uvs.shape[1] - 1)
    ]
    over = rows[veined].copy()
    # Same piece, in the vein's picture instead of the rock's.
    for column in (4, 6):
        part = (over[:, column] - uv[veined, 0]) / (
            uv[veined, 2] - uv[veined, 0]
        )
        over[:, column] = vein_uv[:, 0] + part * (
            vein_uv[:, 2] - vein_uv[:, 0]
        )
    for column in (5, 7):
        part = (over[:, column] - uv[veined, 1]) / (
            uv[veined, 3] - uv[veined, 1]
        )
        over[:, column] = vein_uv[:, 1] + part * (
            vein_uv[:, 3] - vein_uv[:, 1]
        )
    return np.concatenate([rows, over])
