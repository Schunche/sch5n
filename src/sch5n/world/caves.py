# Copyright (c) 2026 Schunche
"""The caves of terrain version 8.

Big caverns sit in a coarse grid of cells under the ground, a few to a cell
row: medium rooms near the top, wide halls further down. Each is an uneven
blob with a flatter floor than ceiling, some with natural pillars. Winding
passages link every cavern to its neighbours, sloping no steeper than a
player can climb, and a thin web of old tunnels runs between them. Cave
mouths open at the surface, a few to a biome: sloped tunnels into the
hillside, sinkholes and narrow cracks, each leading down to a cavern. The
low parts of some caverns hold a lake, water or, in the deepest, lava; what
grows in the dark is laid on afterwards by `Caves.decorate`.

Everything is a pure function of the seed and the position, so any part of
it can be worked out on its own, in any order: a chunk looks a little way
past its edges, so that what it puts near them matches its neighbours.
"""

from __future__ import annotations

import math
from itertools import pairwise
from typing import TYPE_CHECKING, NamedTuple

import numpy as np

from sch5n.world.noise import hash2, hash_int, noise1, noise2

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

CAVERN_CELL = (112, 42)
"""Columns and rows of a cell of the grid that holds the caverns."""
CAVERN_LAYERS = {1: 0.6, 2: 0.9, 3: 0.9}
"""Rows of cells that hold caverns, and the share of their cells that do:
fewer near the surface, most in the middle and the deep."""
CAVERN_JITTER = (0.3, 0.34)
"""Share of a cell's width and height its cavern's middle may wander."""
CAVERN_WIDE = (15.0, 62.0, 1.35)
"""Smallest and largest half width of a cavern, and how much rarer the wide
ones are (the power a draw is raised to)."""
SHALLOW_WIDE = 0.7
"""Caverns of the top layer are this much narrower."""
CAVERN_SQUASH = (0.36, 0.55)
"""Half height of a cavern, as a share of its half width."""
CAVERN_HIGH = (7.0, 22.0)
"""Smallest and largest half height of a cavern."""
CAVERN_TOP = 40
"""Highest row a cavern of the top layer reaches, give or take the noise."""
FLOOR_FLAT = 0.68
"""Depth of a cavern's floor under its middle, as a share of the height of
its ceiling above it."""
FLOOR_POWER = (2.0, 3.2)
CEILING_POWER = (1.35, 2.0)
"""How flat a cavern's floor and ceiling are, from pointed to flat: the
power their distance from the middle is raised to."""
TILT = 0.18
"""Most rows a cavern sinks per column, so floors and ceilings slope."""
ROUGH = ((0.32, 24.0, 1.0), (0.24, 11.0, 1.5), (0.11, 5.0, 1.3))
"""Amount, wavelength and vertical stretch of the noises that make cavern
walls uneven."""
WARP = (8.0, 4.0, 29.0)
"""Columns and rows a cavern's shape is pushed about, and over what
wavelength, so that no two are alike."""
REACH = (1.45, 1.75, 6)
"""How far a cavern's walls may lie from its middle, in half widths and
half heights plus some tiles: the box it is worked out in."""
PILLAR_FROM = 18.0
"""Half width of a cavern from which it may hold pillars."""
PILLAR_EVERY = 16.0
"""Half width of cavern per pillar it may hold beyond the first."""
PILLAR_HALF = (0.9, 1.9)
"""Smallest and largest half width of a pillar at its waist."""
PILLAR_FLARE = 2.4
"""How much wider than at its waist a pillar is where it meets the floor
and the ceiling."""
PILLAR_SWAY = (2.2, 8.0)
"""Columns a pillar sways to either side, and over how many rows."""
PILLAR_BROKEN = 3
"""One pillar in this many has a gap: a stalactite over a stalagmite."""
PILLAR_GAP = 0.14
"""Half the height of the gap in a broken pillar, in cavern half heights."""
LAKE_CHANCE = 0.5
"""Share of caverns with a lake in their lowest part."""
LAKE_DEPTH = (3, 8)
"""Fewest and most rows of water a lake would like to have."""
LAVA_LAYER = 3
"""Layer of the deepest caverns, the only ones that may hold lava."""
LAVA_CHANCE = 0.5
"""Share of the lakes of the deepest caverns that are lava."""
LAVA_FROM = 150
"""Row below which a deep cavern's middle must lie for a lava lake."""
LINK_CHANCE = 0.55
"""Chance that a cavern also has a passage down to the layer below."""
SLOPE = 0.8
"""Steepest a passage or sloped cave mouth climbs: rows per column."""
LEG_DROP = 12.0
"""Rows a switchback of a steep passage goes down before it turns."""
BEND = (6.0, 4.0)
"""Columns and rows the bend in a gentle passage may wander."""
PASSAGE_RADIUS = (1.7, 2.5)
"""Smallest and largest radius of a passage between caverns."""
WALL_WIGGLE = (0.7, 4.5)
"""Amount and wavelength of the noise on the walls of passages and mouths."""
MEANDER = (18.0, 3.5)
"""Tiles between the bends of a wandering passage, and most tiles a bend
moves to the side."""
SPACING = 5.0
"""Tiles between the points a passage's curve is cut into."""
SHAFT_STEEP = 0.5
"""Columns per row a shaft drifts at most where it has shelves."""
MOUTH_CELL = 52
"""Columns of a cell that may hold a cave mouth."""
MOUTH_MARGIN = 8
"""Columns at either side of a mouth cell where its mouth never is."""
MOUTH_CHANCE = 0.72
"""Share of mouth cells with a mouth."""
MOUTH_SPAWN = 80
"""No cave mouth opens this close to the home column."""
MOUTH_DRY = 9
"""Columns on either side of a mouth that must be dry land."""
MOUTH_KINDS = (50, 75)
"""Draw (of 100) under which a mouth is a sloped tunnel, then a sinkhole;
the rest are cracks."""
SLOPED, SINKHOLE, CRACK = range(3)
"""The kinds of cave mouth."""
MOUTH_RADIUS = ((2.8, 2.0), (6.5, 2.6), (3.6, 1.7))
"""Radius at the top and further down of each kind of mouth."""
FUNNEL_ROWS = 7
"""Rows over which the top of a mouth narrows to its shaft."""
SHELF_EVERY = 6
"""Rows between the shelves in a mouth's shaft, so a fall is never far."""
SHELF_FROM = 8
"""Rows under the surface where the first shelf of a shaft is."""
SHELF_REACH = 5
"""Columns a shelf reaches past the side of its shaft, into the wall."""
WET_ROOF = 6
"""Rows of rock a cave mouth leaves at least between itself and a lake or
the sea, so that digging one block never drains it."""
DRIFT = 4.0
"""Columns a sinkhole or crack drifts to the side every `LEG_DROP` rows."""
LEDGE_CHANCE = 0.16
"""Chance that a wall tile with room around it sticks out as a ledge."""
LEDGE_LENGTH = (2, 5)
"""Fewest and most tiles a ledge sticks out."""
LEDGE_ROOM = 3
"""Free rows a ledge needs above and below it, and two free tiles beyond
its tip, so it never closes a way through."""
LEDGE_BAND = 4
"""Ledges stick out of left walls in one band of this many rows, out of
right walls in the next, so two never meet."""
LEDGE_MARGIN = LEDGE_LENGTH[1] + LEDGE_ROOM + 2
"""Tiles around a window looked at to find the ledges inside it."""
MARGIN = 24
"""Tiles a chunk looks past its edges, for ore veins and decorations."""
DECOR_MARGIN = 10
"""Tiles around a chunk looked at to decorate it: enough for the longest
stalactite and the room it leaves."""
DECOR_DEPTH = 5
"""Rows under the surface from which caves are decorated."""
MOSS = (11.0, 0.12, 0.35)
"""Wavelength of the moss patches, the noise level over which a wall is
mossy, and how much likelier a floor is."""
DRY_BIOMES = ("desert", "badlands")
"""Biomes whose caves grow no moss."""
CAVE_COAT = {"tundra": "ice", "swamp": "mud"}
"""What coats cave walls under a biome, instead of moss."""
DRIP_CHANCE = (0.11, 0.07)
"""Chance of a stalactite on a ceiling tile, of a stalagmite on a floor."""
DRIP_ROOM = 3
"""Free rows a stalactite or stalagmite leaves between its tip and the
other side."""
VINE = (9.0, 0.25, 0.3, 20)
"""Wavelength and level of the patches glow vines hang in, the chance of a
vine on a ceiling tile in one, and the rows under the surface they start."""
SHROOM = (7.0, 0.2, 0.3, 0.015)
"""Wavelength and level of mushroom patches, the chance of a mushroom on a
floor tile in one, and outside."""
CRYSTAL = (0.012, 70)
"""Chance of a glow crystal on a floor or ceiling tile, and the row from
which they grow."""
BASINS = 5
"""Low points of a cavern's floor tried for a lake, lowest first."""
BASIN_GAP = 6
"""Fewest columns between two low points tried."""
BLOCK = 32
"""Side of the blocks of tiles whose caves are worked out, and kept, at
once: the chunks next to one another look at the same ones."""
BLOCKS_KEPT = 2048
"""Blocks kept, of open tiles and of carved ones, before starting over."""
KEEP = 512
"""Caverns, passages, mouths and lakes remembered before starting over."""


class Cavern(NamedTuple):
    """A big cave: an uneven blob around its middle."""

    cell: tuple[int, int]
    x: float
    y: float
    wide: float
    """Half width, in tiles."""
    high: float
    """Half height of the ceiling above the middle, in tiles."""
    liquid: str | None
    """`water` or `lava` for a cavern with a lake, else `None`."""
    lake_rows: int
    """Rows of liquid its lake would like to have."""
    bits: int


class Trail(NamedTuple):
    """A winding way through the rock: a line of points with a radius."""

    points: np.ndarray
    """Shape (n, 2): column and row of each point."""
    radii: np.ndarray
    """Shape (n,): the radius at each point."""
    box: tuple[float, float, float, float]
    """Leftmost and topmost tile it reaches, and one past the last."""
    shelves: tuple[tuple[int, int, int], ...] = ()
    """Rows of rock left across it: row, first and last column."""


class Lake(NamedTuple):
    """The liquid of a cavern's lake, in a box of tiles."""

    left: int
    top: int
    mask: np.ndarray
    liquid: str


class Plan(NamedTuple):
    """What decorates the tiles of a chunk, worked out from around it."""

    coat: np.ndarray
    """Rock that turns mossy (or icy, or muddy)."""
    stone: np.ndarray
    """Air that becomes the stone of a long stalactite or stalagmite."""
    drip: np.ndarray
    """Tips of stalactites and stalagmites."""
    vine: np.ndarray
    shroom: np.ndarray
    crystal: np.ndarray


def _frac(bits: int, shift: int = 0) -> float:
    """Turn 16 of some hash bits into a number in `[0, 1)`.

    Returns:
        float: The number.

    """
    return ((bits >> shift) & 0xFFFF) / 65536


def _trail(  # ruff: ignore[too-many-locals]
    points: list[tuple[float, float]], radii: list[float]
) -> Trail:
    """Make a trail that runs smoothly through some points.

    The line is a Catmull-Rom curve through the points, cut into short
    straight pieces; the radius changes evenly from point to point.

    Returns:
        Trail: The trail.

    """
    given = np.array(points, dtype=np.float64)
    widths = np.array(radii, dtype=np.float64)
    ends = np.vstack([
        2 * given[0] - given[1],
        given,
        2 * given[-1] - given[-2],
    ])
    # Every step of every piece at once: the same sums as one at a time.
    stops = []
    for k in range(len(given) - 1):
        steps = max(
            1,
            math.ceil(float(np.hypot(*(ends[k + 2] - ends[k + 1]))) / SPACING),
        )
        stops.extend((step / steps, k) for step in range(steps))
    times = np.array([t for t, _ in stops])[:, None]
    cubes = np.array([t**3 for t, _ in stops])[:, None]
    piece = np.array([k for _, k in stops])
    p0, p1, p2, p3 = (ends[piece + shift] for shift in range(4))
    curve = np.vstack([
        0.5
        * (
            2 * p1
            + (p2 - p0) * times
            + (2 * p0 - 5 * p1 + 4 * p2 - p3) * times * times
            + (3 * p1 - p0 - 3 * p2 + p3) * cubes
        ),
        given[-1:],
    ])
    size = np.append(
        widths[piece] + (widths[piece + 1] - widths[piece]) * times[:, 0],
        widths[-1],
    )
    reach = float(size.max()) + WALL_WIGGLE[0] + 2.0
    box = (
        float(curve[:, 0].min()) - reach,
        float(curve[:, 1].min()) - reach,
        float(curve[:, 0].max()) + reach + 1,
        float(curve[:, 1].max()) + reach + 1,
    )
    return Trail(curve, size, box)


def _meander(
    points: list[tuple[float, float]], bits: int
) -> list[tuple[float, float]]:
    """Add bends along a line, so a long passage wanders.

    Each straight run is cut into pieces of about `MEANDER[0]` tiles,
    whose joints move up to `MEANDER[1]` tiles to either side of it.

    Returns:
        list[tuple[float, float]]: The points, with the new ones between.

    """
    step, amount = MEANDER
    out = [points[0]]
    for k, ((x0, y0), (x1, y1)) in enumerate(pairwise(points)):
        dx, dy = x1 - x0, y1 - y0
        span = math.hypot(dx, dy)
        pieces = max(1, round(span / step))
        across = (-dy / max(span, 1e-9), dx / max(span, 1e-9))
        for piece in range(1, pieces):
            t = piece / pieces
            push = amount * (2 * _frac(hash_int(bits, k * 64 + piece, 5)) - 1)
            out.append((
                x0 + dx * t + across[0] * push,
                y0 + dy * t + across[1] * push,
            ))
        out.append((x1, y1))
    return out


def _shift(mask: np.ndarray, dy: int, dx: int) -> np.ndarray:
    """Move a mask by whole tiles, filling with False.

    Returns:
        np.ndarray: `out[y, x] = mask[y - dy, x - dx]`.

    """
    out = np.zeros_like(mask)
    height, width = mask.shape
    out[max(0, dy) : height + min(0, dy), max(0, dx) : width + min(0, dx)] = (
        mask[
            max(0, -dy) : height + min(0, -dy),
            max(0, -dx) : width + min(0, -dx),
        ]
    )
    return out


def _flood(region: np.ndarray, start: tuple[int, int]) -> np.ndarray:
    """Find the tiles of a region joined to a start tile side by side.

    Returns:
        np.ndarray: The joined tiles.

    """
    found = np.zeros_like(region)
    found[start] = True
    while True:
        grown = found.copy()
        grown[1:] |= found[:-1]
        grown[:-1] |= found[1:]
        grown[:, 1:] |= found[:, :-1]
        grown[:, :-1] |= found[:, 1:]
        grown &= region
        if np.array_equal(grown, found):
            return found
        found = grown


class Caves:
    """The caves of one world: where they are and what is in them."""

    def __init__(  # ruff: ignore[too-many-arguments]
        self,
        salts: dict[str, int],
        ground: Callable[[np.ndarray], np.ndarray],
        ravines: Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray],
        structures: Callable[[int, int, int, int], np.ndarray],
        *,
        cave_from: int,
        lowest: int,
        dry: int,
    ) -> None:
        """Prepare the caves of a world.

        Args:
            salts: Hash salts by feature name.
            ground: The surface row of each of some columns.
            ravines: Which tiles of a grid the ravines cut open, from its
                columns, rows and depths under the surface.
            structures: Which tiles of a box (left, top, width, height)
                mineshafts and vaults are built on.
            cave_from: Rows under the surface before caverns, passages and
                tunnels may open.
            lowest: Row from which nothing is hollow.
            dry: Lowest surface row that is dry land around a cave mouth.

        """
        self._salts = salts
        self._ground = ground
        self._ravines = ravines
        self._structures = structures
        self._cave_from = cave_from
        self._lowest = lowest
        self._dry = dry
        self._caverns: dict[tuple[int, int], Cavern | None] = {}
        self._links: dict[int, list[Trail]] = {}
        self._mouths: dict[int, Trail | None] = {}
        self._lakes: dict[tuple[int, int], Lake | None] = {}
        self._open: dict[tuple[int, int], np.ndarray] = {}
        self._carved: dict[tuple[int, int], np.ndarray] = {}
        self._slabs: dict[tuple[int, int], tuple] = {}

    # Caverns

    def cavern(self, i: int, j: int) -> Cavern | None:  # ruff: ignore[too-many-locals]
        """Find the cavern of a cell, if it has one.

        Returns:
            Cavern | None: Its shape, the same every time.

        """
        key = (i, j)
        if key in self._caverns:
            return self._caverns[key]
        found = None
        chance = CAVERN_LAYERS.get(j)
        salt = self._salts["cave_cell"]
        bits = hash_int(salt, i, j)
        if chance is not None and _frac(bits) < chance:
            more = hash_int(salt + 1, i, j)
            width, height = CAVERN_CELL
            jitter_x, jitter_y = CAVERN_JITTER
            x = (i + 0.5 + jitter_x * (2 * _frac(bits, 16) - 1)) * width
            y = (j + 0.5 + jitter_y * (2 * _frac(more) - 1)) * height
            low, high, skew = CAVERN_WIDE
            wide = low + (high - low) * _frac(more, 16) ** skew
            if j == min(CAVERN_LAYERS):
                wide *= SHALLOW_WIDE
            squash = CAVERN_SQUASH[0] + (
                CAVERN_SQUASH[1] - CAVERN_SQUASH[0]
            ) * _frac(bits, 8)
            tall = float(np.clip(wide * squash, *CAVERN_HIGH))
            if j == min(CAVERN_LAYERS):
                tall = max(CAVERN_HIGH[0], min(tall, (y - CAVERN_TOP) / 1.35))
            last = hash_int(salt + 2, i, j)
            liquid = None
            if _frac(last) < LAKE_CHANCE:
                liquid = "water"
                if (
                    j == LAVA_LAYER
                    and y >= LAVA_FROM
                    and _frac(last, 16) < LAVA_CHANCE
                ):
                    liquid = "lava"
            rows = LAKE_DEPTH[0] + (last >> 8) % (
                LAKE_DEPTH[1] - LAKE_DEPTH[0] + 1
            )
            found = Cavern(key, x, y, wide, tall, liquid, rows, last)
        if len(self._caverns) > KEEP:
            self._caverns.clear()
        self._caverns[key] = found
        return found

    def _caverns_near(
        self, left: float, top: float, right: float, bottom: float
    ) -> Iterator[Cavern]:
        """Yield the caverns whose box reaches into a box of tiles."""  # ruff: ignore[docstring-missing-yields]
        width, height = CAVERN_CELL
        across, down, extra = REACH
        far_x = CAVERN_WIDE[1] * across + extra + width
        far_y = (
            CAVERN_HIGH[1] * down
            + TILT * CAVERN_WIDE[1] * across
            + extra
            + height
        )
        for i in range(
            math.floor((left - far_x) / width),
            math.floor((right + far_x) / width) + 1,
        ):
            for j in range(
                max(min(CAVERN_LAYERS), math.floor((top - far_y) / height)),
                min(max(CAVERN_LAYERS), math.floor((bottom + far_y) / height))
                + 1,
            ):
                cave = self.cavern(i, j)
                if cave is None:
                    continue
                x0, y0, x1, y1 = self._box(cave)
                if x0 < right and left < x1 and y0 < bottom and top < y1:
                    yield cave

    @staticmethod
    def _box(cave: Cavern) -> tuple[int, int, int, int]:
        """Find the box of tiles a cavern lies in.

        Returns:
            tuple[int, int, int, int]: Left, top, one past right and bottom.

        """
        across, down, extra = REACH
        sink = cave.high * down + TILT * cave.wide * across + extra
        return (
            math.floor(cave.x - cave.wide * across - extra),
            math.floor(cave.y - sink),
            math.ceil(cave.x + cave.wide * across + extra) + 1,
            math.ceil(cave.y + sink) + 1,
        )

    def _fields(self, gx: np.ndarray, gy: np.ndarray) -> list[np.ndarray]:
        """Work out the noise every cavern's shape is bent and roughened by.

        Returns:
            list[np.ndarray]: The two warps, then each roughness, over the
            grid.

        """
        salts = self._salts
        wave = WARP[2]
        fields = [
            noise2(salts["cave_warp_x"], gx, gy, wave),
            noise2(salts["cave_warp_y"], gx, gy, wave),
        ]
        fields.extend(
            noise2(salts[name], gx, gy * stretch, length)
            for name, (_, length, stretch) in zip(
                ("cave_bulge", "cave_rough", "cave_rough_fine"),
                ROUGH,
                strict=True,
            )
        )
        return fields

    def _shape(
        self,
        cave: Cavern,
        gx: np.ndarray,
        gy: np.ndarray,
        fields: list[np.ndarray] | None = None,
    ) -> np.ndarray:
        """Work out which tiles of a grid a cavern hollows out.

        Args:
            cave: The cavern.
            gx: Columns of the grid.
            gy: Rows of the grid.
            fields: The grid's `_fields`, if they are known already.

        Returns:
            np.ndarray: True inside the cavern, pillars left standing.

        """
        if fields is None:
            fields = self._fields(gx, gy)
        push_x, push_y, _ = WARP
        wx = gx + push_x * fields[0]
        wy = gy + push_y * fields[1]
        across = (wx - cave.x) / cave.wide
        tilt = TILT * (2 * _frac(cave.bits, 10) - 1)
        dy = wy - cave.y - tilt * (wx - cave.x)
        up = dy < 0
        down = np.abs(dy) / np.where(up, cave.high, cave.high * FLOOR_FLAT)
        flat = FLOOR_POWER[0] + (FLOOR_POWER[1] - FLOOR_POWER[0]) * _frac(
            cave.bits, 4
        )
        dome = CEILING_POWER[0] + (
            CEILING_POWER[1] - CEILING_POWER[0]
        ) * _frac(cave.bits, 14)
        level = across * across + np.where(up, down**dome, down**flat)
        for (amount, _, _), field in zip(ROUGH, fields[2:], strict=True):
            level += amount * field
        inside = level < 1.0
        if cave.wide >= PILLAR_FROM:
            inside &= ~self._pillars(cave, gx, gy)
        return inside

    def _pillars(  # ruff: ignore[too-many-locals]
        self, cave: Cavern, gx: np.ndarray, gy: np.ndarray
    ) -> np.ndarray:
        """Work out where the pillars of a wide cavern stand.

        Returns:
            np.ndarray: True for the rock of a pillar.

        """
        salt = self._salts["cave_pillar"]
        count = (cave.bits >> 20) % (
            2 + int((cave.wide - PILLAR_FROM) // PILLAR_EVERY)
        )
        rock = np.zeros(np.broadcast_shapes(gx.shape, gy.shape), dtype=bool)
        t = np.clip((gy - cave.y) / cave.high, -1.0, 1.0)
        i, j = cave.cell
        for k in range(count):
            bits = hash_int(salt, i * 8 + k, j)
            share = (k + 0.2 + 0.6 * _frac(bits)) / count
            middle = cave.x + cave.wide * (0.9 * share - 0.45)
            low, high = PILLAR_HALF
            half = low + (high - low) * _frac(bits, 16)
            sway = PILLAR_SWAY[0] * noise1(salt + k + 1, gy, PILLAR_SWAY[1])
            width = half * (0.7 + PILLAR_FLARE * t * t)
            column = np.abs(gx - middle - sway) < width
            if (bits >> 8) % PILLAR_BROKEN == 0:
                gap = 0.5 * _frac(bits, 12) - 0.1
                column &= np.abs(t - gap) > PILLAR_GAP
            rock |= column
        return rock

    # Passages and mouths

    def _wind(  # ruff: ignore[no-self-use]
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        bits: int,
    ) -> list[tuple[float, float]]:
        """Lay out a way from one point to another that is never too steep.

        A gentle way bends once; a steep one swings from side to side in
        wide curves, so it never climbs faster than `SLOPE`.

        Returns:
            list[tuple[float, float]]: Points it passes, `start` to `end`.

        """
        (x0, y0), (x1, y1) = start, end
        dx, dy = x1 - x0, y1 - y0
        if abs(dy) <= SLOPE * abs(dx):
            bend_x, bend_y = BEND
            room = SLOPE * abs(dx) - abs(dy)
            middle = (
                (x0 + x1) / 2 + bend_x * (2 * _frac(bits) - 1),
                (y0 + y1) / 2
                + min(bend_y, room / 2) * (2 * _frac(bits, 16) - 1),
            )
            return [start, middle, end]
        legs = max(2, math.ceil(abs(dy) / LEG_DROP))
        half = abs(dy) / legs / SLOPE
        side = 1 if bits & 1 else -1
        points = [start]
        for leg in range(1, legs):
            share = leg / legs
            points.append((x0 + dx * share + side * half, y0 + dy * share))
            side = -side
        points.append(end)
        return points

    def _links_from(self, i: int) -> list[Trail]:  # ruff: ignore[complex-structure]
        """Find the passages that start at the caverns of a cell column.

        Each cavern leads to the nearest of its neighbours to the right
        and, often, slants down to one in the layer below.

        Returns:
            list[Trail]: The passages.

        """
        known = self._links.get(i)
        if known is not None:
            return known
        salt = self._salts["cave_link"]
        found = []
        for j in CAVERN_LAYERS:
            here = self.cavern(i, j)
            if here is None:
                continue
            ends = []
            for step, layer in ((1, j), (1, j - 1), (1, j + 1), (2, j)):
                there = self.cavern(i + step, layer)
                if there is not None:
                    ends.append(there)
                    break
            bits = hash_int(salt, i, j)
            if _frac(bits) < LINK_CHANCE:
                for step in (1, -1, 0):
                    below = self.cavern(i + step, j + 1)
                    if below is not None and below not in ends:
                        ends.append(below)
                        break
            for index, there in enumerate(ends):
                more = hash_int(salt + 1 + index, i, j)
                points = _meander(
                    self._wind((here.x, here.y), (there.x, there.y), more),
                    more,
                )
                low, high = PASSAGE_RADIUS
                radii = [
                    low + (high - low) * _frac(hash_int(salt + 9, more, n))
                    for n in range(len(points))
                ]
                found.append(_trail(points, radii))
        if len(self._links) > KEEP:
            self._links.clear()
        self._links[i] = found
        return found

    def mouth(self, cell: int) -> Trail | None:
        """Find the cave mouth of a cell of columns, if it has one.

        Returns:
            Trail | None: The way from the surface down to a cavern.

        """
        if cell in self._mouths:
            return self._mouths[cell]
        found = self._plan_mouth(cell)
        if len(self._mouths) > KEEP:
            self._mouths.clear()
        self._mouths[cell] = found
        return found

    def _plan_mouth(self, cell: int) -> Trail | None:  # ruff: ignore[too-many-locals, too-many-return-statements]
        """Lay out the cave mouth of a cell of columns, if it has one.

        Returns:
            Trail | None: The way down, `None` where the cell has no mouth,
            it would be near home or in the wet, or no cavern is near.

        """
        salt = self._salts["cave_mouth"]
        bits = hash_int(salt, cell, 0)
        if _frac(bits) >= MOUTH_CHANCE:
            return None
        x = (
            cell * MOUTH_CELL
            + MOUTH_MARGIN
            + (bits >> 16) % (MOUTH_CELL - 2 * MOUTH_MARGIN)
        )
        if abs(x) < MOUTH_SPAWN:
            return None
        tops = self._ground(np.arange(x - MOUTH_DRY, x + MOUTH_DRY + 1))
        if int(tops.max()) > self._dry:
            return None
        top = int(tops[MOUTH_DRY])
        more = hash_int(salt + 1, cell, 0)
        kind = SLOPED
        if more % 100 >= MOUTH_KINDS[0]:
            kind = SINKHOLE if more % 100 < MOUTH_KINDS[1] else CRACK
        if kind == SLOPED:
            rise = int(tops[0]) - int(tops[-1])
            side = (1 if rise > 0 else -1) if rise else (1 if more & 2 else -1)
            sloped = self._slope(x, top, side, more)
            if sloped is not None and self._stays_dry(sloped):
                return sloped
            kind = SINKHOLE
        target = self._target(x)
        if target is None:
            return None
        aim = (
            min(
                max(x, target.x - 0.25 * target.wide),
                target.x + 0.25 * target.wide,
            ),
            target.y,
        )
        points = self._drop((x, top), aim, more)
        wide, narrow = MOUTH_RADIUS[kind]
        radii = [wide, narrow + 0.3 * (wide - narrow)]
        radii += [narrow] * (len(points) - 2)
        trail = _trail(points, radii)
        if not self._stays_dry(trail):
            return None
        return trail._replace(shelves=self._shelves(trail, top, narrow))

    def _stays_dry(self, trail: Trail) -> bool:
        """Tell whether a cave mouth keeps clear of the water above it.

        Where it runs under land that is under water, it must stay
        `WET_ROOF` rows below the bottom.

        Returns:
            bool: False if it would come too close to a lake or the sea.

        """
        reach = float(trail.radii.max()) + WALL_WIGGLE[0] + 1
        x0, _, x1, _ = trail.box
        first = math.floor(x0)
        ground = self._ground(np.arange(first, math.ceil(x1) + 1))
        # The highest wet ground within reach of each point, all at once.
        x, y = trail.points[:, 0], trail.points[:, 1]
        low = np.maximum(0, np.floor(x - reach).astype(np.int64) - first)
        high = np.ceil(x + reach).astype(np.int64) - first + 1
        spots = low[:, None] + np.arange(max(1, int((high - low).max())))
        wet = np.where(ground > self._dry, ground, -(1 << 40))
        inside = (spots < high[:, None]) & (spots < len(ground))
        highest = np.where(
            inside, wet[np.minimum(spots, len(ground) - 1)], -(1 << 40)
        ).max(axis=1)
        return not bool(
            (y - trail.radii - WALL_WIGGLE[0] < highest + WET_ROOF).any()
        )

    def _slope(self, x: int, top: int, side: int, bits: int) -> Trail | None:
        """Lay out a tunnel that slopes from a hillside down to a cavern.

        It heads into the hill, towards `side`, and down to the nearest
        cavern that way it can reach without climbing faster than `SLOPE`.

        Returns:
            Trail | None: The tunnel, `None` if no cavern is in reach.

        """
        width = CAVERN_CELL[0]
        home = math.floor(x / width)
        best = None
        for layer in sorted(CAVERN_LAYERS)[:2]:
            for i in range(home - 2, home + 3):
                cave = self.cavern(i, layer)
                if cave is None:
                    continue
                end_x = cave.x - side * 0.3 * cave.wide
                ahead = (end_x - x) * side
                drop = cave.y - top
                if ahead * SLOPE * 0.9 < drop or ahead > 2 * width:
                    continue
                if best is None or ahead < best[0]:
                    best = (ahead, end_x, cave.y)
            if best is not None:
                break
        if best is None:
            return None
        ahead, end_x, end_y = best
        drop = end_y - top
        sway = BEND[1] * (2 * _frac(bits, 8) - 1)
        points = [
            (x - 2.0 * side, top - 2.0),
            (x + 5.0 * side, top + 3.0),
            (x + side * 0.5 * ahead, top + 0.55 * drop + sway),
            (end_x, end_y),
        ]
        wide, narrow = MOUTH_RADIUS[SLOPED]
        points = points[:2] + _meander(points[1:], bits)[1:]
        radii = [wide, wide] + [narrow] * (len(points) - 2)
        return _trail(points, radii)

    def _drop(
        self, top: tuple[int, int], aim: tuple[float, float], bits: int
    ) -> list[tuple[float, float]]:
        """Lay out a shaft that drops from the surface towards a point.

        Returns:
            list[tuple[float, float]]: Points it passes, from above the
            ground.

        """
        x, row = top
        points = [(float(x), row - 3.0), (float(x), row + float(FUNNEL_ROWS))]
        here_x, here_y = points[-1]
        step = 0
        while aim[1] - here_y > LEG_DROP * 1.5:
            step += 1
            drift = DRIFT * (2 * _frac(hash_int(bits, step, 3)) - 1)
            pull = min(max(aim[0] - here_x, -DRIFT), DRIFT) * 0.5
            here_x += drift + pull
            here_y += LEG_DROP
            points.append((here_x, here_y))
        points.extend(self._wind((here_x, here_y), aim, bits >> 4)[1:])
        return points

    @staticmethod
    def _shelves(
        trail: Trail, top: int, radius: float
    ) -> tuple[tuple[int, int, int], ...]:
        """Lay rock shelves across the steep part of a shaft, side by side.

        A shelf covers its side of the shaft and a little past the middle,
        so whatever drops down the shaft lands on one within
        `SHELF_EVERY` rows.

        Returns:
            tuple[tuple[int, int, int], ...]: Row, first and last column.

        """
        shelves = []
        side = 1
        points = trail.points
        for row in range(top + SHELF_FROM, int(points[-1, 1]), SHELF_EVERY):
            below = np.nonzero(points[:, 1] > row)[0]
            if not len(below) or below[0] == 0:
                continue
            k = int(below[0])
            (x0, y0), (x1, y1) = points[k - 1], points[k]
            if abs(x1 - x0) > SHAFT_STEEP * (y1 - y0):
                break
            middle = x0 + (x1 - x0) * (row - y0) / (y1 - y0)
            if side > 0:
                span = (middle + 0.5, middle + radius + SHELF_REACH)
            else:
                span = (middle - radius - SHELF_REACH, middle - 0.5)
            shelves.append((row, math.floor(span[0]), math.ceil(span[1])))
            side = -side
        return tuple(shelves)

    def _target(self, x: int) -> Cavern | None:
        """Find the cavern a shaft from a column leads down to.

        Returns:
            Cavern | None: The nearest one of the top two layers.

        """
        width = CAVERN_CELL[0]
        home = math.floor(x / width)
        for layer in sorted(CAVERN_LAYERS)[:2]:
            near = [
                cave
                for i in (home - 1, home, home + 1)
                if (cave := self.cavern(i, layer)) is not None
                and abs(cave.x - x) < width
            ]
            if near:
                return min(near, key=lambda cave: abs(cave.x - x))
        return None

    def _trails_near(
        self, left: float, top: float, right: float, bottom: float
    ) -> tuple[list[Trail], list[Trail]]:
        """Find the passages and the mouths that reach into a box.

        Returns:
            tuple[list[Trail], list[Trail]]: Passages, then mouths.

        """
        width = CAVERN_CELL[0]
        passages = [
            trail
            for i in range(
                math.floor(left / width) - 3, math.floor(right / width) + 2
            )
            for trail in self._links_from(i)
            if self._meets(trail, left, top, right, bottom)
        ]
        reach = 2 * width + MOUTH_CELL
        mouths = []
        for cell in range(
            math.floor((left - reach) / MOUTH_CELL),
            math.floor((right + reach) / MOUTH_CELL) + 1,
        ):
            trail = self.mouth(cell)
            if trail is not None and self._meets(
                trail, left, top, right, bottom
            ):
                mouths.append(trail)
        return passages, mouths

    @staticmethod
    def _meets(
        trail: Trail, left: float, top: float, right: float, bottom: float
    ) -> bool:
        """Tell whether a trail reaches into a box.

        Returns:
            bool: True if their boxes overlap.

        """
        x0, y0, x1, y1 = trail.box
        return x0 < right and left < x1 and y0 < bottom and top < y1

    def _paint(  # ruff: ignore[too-many-locals]
        self, trail: Trail, out: np.ndarray, left: int, top: int
    ) -> None:
        """Hollow out what a trail cuts through a box of tiles.

        A tile is cut within the trail's radius of its line, give or take
        the noise on its walls; its shelves stay rock.
        """
        height, width = out.shape
        x0, y0, x1, y1 = trail.box
        bx0, by0 = max(left, math.floor(x0)), max(top, math.floor(y0))
        bx1 = min(left + width, math.ceil(x1))
        by1 = min(top + height, math.ceil(y1))
        if bx0 >= bx1 or by0 >= by1:
            return
        amount, length = WALL_WIGGLE
        points, radii = trail.points, trail.radii
        reach = float(radii.max()) + amount + 1
        # Each straight piece of the line looks at the tiles within reach
        # of it, all pieces together in one go.
        starts, ends = points[:-1], points[1:]
        x_low = np.maximum(
            bx0, np.floor(np.minimum(starts[:, 0], ends[:, 0]) - reach)
        ).astype(np.int64)
        x_high = np.minimum(
            bx1, np.ceil(np.maximum(starts[:, 0], ends[:, 0]) + reach) + 1
        ).astype(np.int64)
        y_low = np.maximum(
            by0, np.floor(np.minimum(starts[:, 1], ends[:, 1]) - reach)
        ).astype(np.int64)
        y_high = np.minimum(
            by1, np.ceil(np.maximum(starts[:, 1], ends[:, 1]) + reach) + 1
        ).astype(np.int64)
        wide, tall = x_high - x_low, y_high - y_low
        n = np.nonzero((wide > 0) & (tall > 0))[0]
        if not len(n):
            return
        # The wall noise, only over the box of the tiles looked at.
        wx0, wx1 = int(x_low[n].min()), int(x_high[n].max())
        wy0, wy1 = int(y_low[n].min()), int(y_high[n].max())
        wiggle = amount * noise2(
            self._salts["cave_wall"],
            np.arange(wx0, wx1, dtype=np.float64)[None, :],
            np.arange(wy0, wy1, dtype=np.float64)[:, None],
            length,
        )
        cut = np.zeros((by1 - by0, bx1 - bx0), dtype=bool)
        wide, tall = wide[n], tall[n]
        sizes = wide * tall
        first_tile = np.cumsum(sizes) - sizes
        within = np.arange(int(sizes.sum())) - np.repeat(first_tile, sizes)
        across = np.repeat(wide, sizes)
        ys = np.repeat(y_low[n], sizes) + within // across
        xs = np.repeat(x_low[n], sizes) + within % across
        gx, gy = xs.astype(np.float64), ys.astype(np.float64)
        px = np.repeat(starts[n, 0], sizes)
        py = np.repeat(starts[n, 1], sizes)
        vx = np.repeat(ends[n, 0] - starts[n, 0], sizes)
        vy = np.repeat(ends[n, 1] - starts[n, 1], sizes)
        length2 = np.maximum(vx * vx + vy * vy, 1e-9)
        t = np.clip(((gx - px) * vx + (gy - py) * vy) / length2, 0.0, 1.0)
        away = np.hypot(gx - px - t * vx, gy - py - t * vy)
        r0 = np.repeat(radii[n], sizes)
        r1 = np.repeat(radii[n + 1], sizes)
        hit = away < r0 + (r1 - r0) * t + wiggle[ys - wy0, xs - wx0]
        cut[ys[hit] - by0, xs[hit] - bx0] = True
        for row, first, last in trail.shelves:
            if by0 <= row < by1:
                cut[
                    row - by0, max(0, first - bx0) : max(0, last + 1 - bx0)
                ] = False
        out[by0 - top : by1 - top, bx0 - left : bx1 - left] |= cut

    def _touches(  # ruff: ignore[too-many-locals]
        self, trail: Trail, gx: np.ndarray, gy: np.ndarray
    ) -> np.ndarray:
        """Tell which of some tiles a trail cuts through.

        Returns:
            np.ndarray: One flag per tile.

        """
        amount, length = WALL_WIGGLE
        wiggle = amount * noise2(self._salts["cave_wall"], gx, gy, length)
        hit = np.zeros(gx.shape, dtype=bool)
        if not gx.size:
            return hit
        points, radii = trail.points, trail.radii
        # The pieces of the line within reach of any of the tiles, all at
        # once, a few at a time to keep the arrays small.
        reach = float(radii.max()) + amount + 1
        starts, ends = points[:-1], points[1:]
        near = np.nonzero(
            (np.minimum(starts[:, 0], ends[:, 0]) - reach <= gx.max())
            & (np.maximum(starts[:, 0], ends[:, 0]) + reach >= gx.min())
            & (np.minimum(starts[:, 1], ends[:, 1]) - reach <= gy.max())
            & (np.maximum(starts[:, 1], ends[:, 1]) + reach >= gy.min())
        )[0]
        lift = (slice(None), *(None,) * hit.ndim)
        batch = max(1, 100_000 // hit.size)
        for first in range(0, len(near), batch):
            n = near[first : first + batch]
            px, py = starts[n, 0][lift], starts[n, 1][lift]
            vx, vy = ends[n, 0][lift] - px, ends[n, 1][lift] - py
            length2 = np.maximum(vx * vx + vy * vy, 1e-9)
            t = np.clip(((gx - px) * vx + (gy - py) * vy) / length2, 0.0, 1.0)
            away = np.hypot(gx - px - t * vx, gy - py - t * vy)
            r0, r1 = radii[n][lift], radii[n + 1][lift]
            hit |= (away < r0 + (r1 - r0) * t + wiggle).any(axis=0)
        for row, first, last in trail.shelves:
            hit &= ~((gy == row) & (gx >= first) & (gx <= last))
        return hit

    # Hollows

    def hollow(
        self, left: int, top: int, width: int, height: int
    ) -> np.ndarray:
        """Work out which tiles of a box are open, ledges aside.

        Returns:
            np.ndarray: Shape (height, width), True where hollow.

        """
        return self._assemble(self._open_block, left, top, width, height)

    def _assemble(  # ruff: ignore[no-self-use]
        self,
        block: Callable[[int, int], np.ndarray],
        left: int,
        top: int,
        width: int,
        height: int,
    ) -> np.ndarray:
        """Put a box of tiles together from the blocks that cover it.

        Returns:
            np.ndarray: Shape (height, width).

        """
        out = np.zeros((height, width), dtype=bool)
        first_x, first_y = left // BLOCK, top // BLOCK
        for bx in range(first_x, (left + width - 1) // BLOCK + 1):
            for by in range(first_y, (top + height - 1) // BLOCK + 1):
                x0, y0 = bx * BLOCK, by * BLOCK
                lx0, ly0 = max(left, x0), max(top, y0)
                lx1 = min(left + width, x0 + BLOCK)
                ly1 = min(top + height, y0 + BLOCK)
                out[ly0 - top : ly1 - top, lx0 - left : lx1 - left] = block(
                    bx, by
                )[ly0 - y0 : ly1 - y0, lx0 - x0 : lx1 - x0]
        return out

    def _open_block(self, bx: int, by: int) -> np.ndarray:
        """Work out, once, which tiles of a block are open, ledges aside.

        Returns:
            np.ndarray: Shape (`BLOCK`, `BLOCK`).

        """
        key = (bx, by)
        known = self._open.get(key)
        if known is None:
            if len(self._open) > BLOCKS_KEPT:
                self._open.clear()
            known = self._open[key] = self._hollow(
                bx * BLOCK, by * BLOCK, BLOCK, BLOCK
            )
        return known

    def _carved_block(self, bx: int, by: int) -> np.ndarray:
        """Work out, once, which tiles of a block are open, with ledges.

        Returns:
            np.ndarray: Shape (`BLOCK`, `BLOCK`).

        """
        key = (bx, by)
        known = self._carved.get(key)
        if known is None:
            if len(self._carved) > BLOCKS_KEPT:
                self._carved.clear()
            m = LEDGE_MARGIN
            left, top = bx * BLOCK - m, by * BLOCK - m
            open_ = self.hollow(left, top, BLOCK + 2 * m, BLOCK + 2 * m)
            ledges = self._ledges(open_, left, top)
            known = self._carved[key] = (open_ & ~ledges)[m:-m, m:-m]
        return known

    def _slab(
        self, left: int, width: int
    ) -> tuple[
        np.ndarray,
        np.ndarray,
        list[tuple[Cavern, tuple[int, int, int, int]]],
        list[Trail],
        list[Trail],
    ]:
        """Find what reaches into a stretch of columns, at any depth.

        The blocks stacked in a column of blocks all ask for the same
        columns, ground, caverns and trails, so they are found once.

        Returns:
            tuple: The columns, their surface rows, the caverns with their
            boxes, the passages and the mouths.

        """
        key = (left, width)
        known = self._slabs.get(key)
        if known is None:
            if len(self._slabs) > KEEP:
                self._slabs.clear()
            columns = np.arange(left, left + width)
            far = 1 << 30
            caverns = [
                (cave, self._box(cave))
                for cave in self._caverns_near(left, -far, left + width, far)
            ]
            passages, mouths = self._trails_near(left, -far, left + width, far)
            known = self._slabs[key] = (
                columns,
                self._ground(columns),
                caverns,
                passages,
                mouths,
            )
        return known

    def _hollow(  # ruff: ignore[too-many-locals]
        self, left: int, top: int, width: int, height: int
    ) -> np.ndarray:
        """Work out which tiles of a box are open, ledges aside.

        Caverns and passages stay `cave_from` rows under the surface; cave
        mouths and ravines open it.

        Returns:
            np.ndarray: Shape (height, width), True where hollow.

        """
        columns, ground, caverns, trails, passes = self._slab(left, width)
        rows = np.arange(top, top + height)
        depth = rows[:, None] - ground[None, :]
        deep = np.zeros(depth.shape, dtype=bool)
        bottom = top + height
        if bottom > int(ground.min()) + self._cave_from:
            hits = []
            for cave, (x0, y0, x1, y1) in caverns:
                if not (y0 < bottom and top < y1):
                    continue
                cols = slice(max(0, x0 - left), max(0, min(width, x1 - left)))
                part = slice(max(0, y0 - top), max(0, min(height, y1 - top)))
                if cols.stop > cols.start and part.stop > part.start:
                    hits.append((cave, cols, part))
            if hits:
                # The noise is worked out once for all of the caverns here.
                c0 = min(cols.start for _, cols, _ in hits)
                c1 = max(cols.stop for _, cols, _ in hits)
                r0 = min(part.start for _, _, part in hits)
                r1 = max(part.stop for _, _, part in hits)
                gx = columns[c0:c1].astype(np.float64)[None, :]
                gy = rows[r0:r1].astype(np.float64)[:, None]
                fields = self._fields(gx, gy)
                for cave, cols, part in hits:
                    across = slice(cols.start - c0, cols.stop - c0)
                    down = slice(part.start - r0, part.stop - r0)
                    deep[part, cols] |= self._shape(
                        cave,
                        gx[:, across],
                        gy[down],
                        [f[down, across] for f in fields],
                    )
        passages = [t for t in trails if t.box[1] < bottom and top < t.box[3]]
        mouths = [t for t in passes if t.box[1] < bottom and top < t.box[3]]
        for trail in passages:
            self._paint(trail, deep, left, top)
        deep &= (depth >= self._cave_from) & (rows[:, None] < self._lowest)
        grid_x = np.broadcast_to(columns[None, :], depth.shape)
        grid_y = np.broadcast_to(rows[:, None], depth.shape)
        out = deep | self._ravines(grid_x, grid_y, depth)
        opened = np.zeros_like(out)
        for trail in mouths:
            self._paint(trail, opened, left, top)
        out |= opened & (rows[:, None] < self._lowest)
        return out

    def carved(
        self, left: int, top: int, width: int, height: int
    ) -> np.ndarray:
        """Work out which tiles of a box are open, with ledges in place.

        Returns:
            np.ndarray: Shape (height, width), True where hollow.

        """
        return self._assemble(self._carved_block, left, top, width, height)

    def warm(self, left: int, top: int, width: int, height: int) -> bool:
        """Work out one block of a box that `carved` would have to make.

        Lets a game make the caves ahead of a player a block at a time
        instead of all at once when they are first needed. The result is
        kept, exactly as `carved` keeps it.

        Returns:
            bool: `True` if a block was made, `False` if the whole box was
            already made.

        """
        for bx in range(left // BLOCK, (left + width - 1) // BLOCK + 1):
            for by in range(top // BLOCK, (top + height - 1) // BLOCK + 1):
                if (bx, by) not in self._carved:
                    self._carved_block(bx, by)
                    return True
        return False

    def _ledges(  # ruff: ignore[too-many-locals]
        self, open_: np.ndarray, left: int, top: int
    ) -> np.ndarray:
        """Find the ledges that stick out of the walls of the open tiles.

        A ledge sticks out of a wall, one row thick, where there is room
        above and below it and past its tip; ledges out of left and right
        walls take turns in bands of rows, so they never meet.

        Returns:
            np.ndarray: True for the rock of a ledge.

        """
        height, width = open_.shape
        room = open_.copy()
        for lift in range(1, LEDGE_ROOM + 1):
            room[:lift] = False
            room[lift:] &= open_[:-lift]
            room[-lift:] = False
            room[:-lift] &= open_[lift:]
        rows = np.arange(top, top + height)
        columns = np.arange(left, left + width)
        spots = np.arange(width)[None, :]
        # Free tiles in a row from beside each tile, towards each side.
        ahead = np.minimum.accumulate(
            np.where(room, width, spots)[:, ::-1], axis=1
        )[:, ::-1]
        free_right = (
            np.concatenate([ahead[:, 1:], np.full((height, 1), width)], axis=1)
            - spots
            - 1
        )
        behind = np.maximum.accumulate(np.where(room, -1, spots), axis=1)
        free_left = (
            spots
            - 1
            - np.concatenate(
                [np.full((height, 1), -1), behind[:, :-1]], axis=1
            )
        )
        ledges = np.zeros_like(open_)
        band = (rows // LEDGE_BAND) % 2
        for side, free in ((1, free_right), (-1, free_left)):
            # Only tiles with room for the shortest ledge are rolled for.
            wall = (
                ~open_
                & (free >= LEDGE_LENGTH[0] + 2)
                & (band == (side > 0))[:, None]
            )
            ys, xs = np.nonzero(wall)
            if not len(ys):
                continue
            luck = hash2(self._salts["cave_ledge"], columns[xs], rows[ys])
            chance = (luck & np.uint64(0xFFFF)).astype(np.float64) / 65536
            length = LEDGE_LENGTH[0] + (luck >> np.uint64(16)).astype(
                np.int64
            ) % (LEDGE_LENGTH[1] - LEDGE_LENGTH[0] + 1)
            lucky = (free[ys, xs] >= length + 2) & (chance < LEDGE_CHANCE)
            ys, xs, length = ys[lucky], xs[lucky], length[lucky]
            for step in range(1, LEDGE_LENGTH[1] + 1):
                tips = xs + side * step
                keep = (length >= step) & (tips >= 0) & (tips < width)
                ledges[ys[keep], tips[keep]] = True
        return ledges

    # Lakes

    def lake(self, cave: Cavern) -> Lake | None:
        """Work out the lake of a cavern, if it has one.

        The liquid fills the lowest part of the cavern to a flat top, and
        only tiles that rock closes in on every side and below: a lake
        that would spill, out of its cavern or into a mineshaft, is made
        shallower or left out.

        Returns:
            Lake | None: Its liquid in a box of tiles.

        """
        if cave.cell in self._lakes:
            return self._lakes[cave.cell]
        found = None
        if cave.liquid is not None:
            found = self._fill(cave)
        if len(self._lakes) > KEEP:
            self._lakes.clear()
        self._lakes[cave.cell] = found
        return found

    def _fill(self, cave: Cavern) -> Lake | None:
        """Fill the low part of a cavern with its liquid.

        Returns:
            Lake | None: The lake, `None` if no basin holds one.

        """
        assert cave.liquid is not None  # ruff: ignore[assert]
        x0, y0, x1, y1 = self._box(cave)
        open_ = self.hollow(x0, y0, x1 - x0, y1 - y0)
        gx = np.arange(x0, x1, dtype=np.float64)[None, :]
        gy = np.arange(y0, y1, dtype=np.float64)[:, None]
        own = self._shape(cave, gx, gy) & open_
        if not own.any():
            return None
        built = self._structures(x0 - 1, y0 - 1, x1 - x0 + 2, y1 - y0 + 2)
        for start in self._basins(own, open_):
            for depth in range(cave.lake_rows, 0, -1):
                level = start[0] - depth + 1
                if level <= 0:
                    continue
                water = np.zeros_like(open_)
                water[level:] = _flood(
                    open_[level:], (start[0] - level, start[1])
                )
                if water[-1].any() or water[:, 0].any() or water[:, -1].any():
                    continue
                near = water | _shift(water, 1, 0) | _shift(water, -1, 0)
                near |= _shift(near, 0, 1) | _shift(near, 0, -1)
                if (near & built[1:-1, 1:-1]).any():
                    return None
                return Lake(x0, y0, water, cave.liquid)
        return None

    @staticmethod
    def _basins(own: np.ndarray, open_: np.ndarray) -> list[tuple[int, int]]:
        """Find the low points of a cavern's floor, lowest first.

        Returns:
            list[tuple[int, int]]: Row and column of a few floor tiles far
            enough apart, in a box's tiles.

        """
        floor = own & ~_shift(open_, -1, 0)
        rows, columns = np.nonzero(floor)
        order = np.lexsort((columns, -rows))
        picked: list[tuple[int, int]] = []
        for index in order:
            row, column = int(rows[index]), int(columns[index])
            if all(abs(column - c) >= BASIN_GAP for _, c in picked):
                picked.append((row, column))
                if len(picked) == BASINS:
                    break
        return picked

    def liquids(
        self, left: int, top: int, width: int, height: int
    ) -> dict[str, np.ndarray]:
        """Find the lake liquids in a box of tiles.

        Returns:
            dict[str, np.ndarray]: For each liquid present, where it is.

        """
        found: dict[str, np.ndarray] = {}
        for cave in self._caverns_near(left, top, left + width, top + height):
            lake = self.lake(cave)
            if lake is None:
                continue
            tall, wide = lake.mask.shape
            x0, y0 = max(left, lake.left), max(top, lake.top)
            x1 = min(left + width, lake.left + wide)
            y1 = min(top + height, lake.top + tall)
            if x0 >= x1 or y0 >= y1:
                continue
            into = found.setdefault(
                lake.liquid, np.zeros((height, width), dtype=bool)
            )
            into[y0 - top : y1 - top, x0 - left : x1 - left] |= lake.mask[
                y0 - lake.top : y1 - lake.top, x0 - lake.left : x1 - lake.left
            ]
        return found

    def wet(self, left: int, top: int, width: int, height: int) -> np.ndarray:
        """Find the tiles of a box that hold the liquid of any lake.

        Returns:
            np.ndarray: Shape (height, width), True where a lake is.

        """
        out = np.zeros((height, width), dtype=bool)
        for mask in self.liquids(left, top, width, height).values():
            out |= mask
        return out

    # Openings

    def openings(self, columns: np.ndarray, rows: np.ndarray) -> np.ndarray:
        """Tell which of some tiles a cave mouth opens.

        Returns:
            np.ndarray: One flag per tile.

        """
        gx = columns.astype(np.float64)
        gy = rows.astype(np.float64)
        left, right = float(gx.min()), float(gx.max()) + 1
        top, bottom = float(gy.min()), float(gy.max()) + 1
        _, mouths = self._trails_near(left, top, right, bottom)
        out = np.zeros(gx.shape, dtype=bool)
        for trail in mouths:
            out |= self._touches(trail, gx, gy)
        return out

    # Decoration

    def plan(  # ruff: ignore[too-many-locals, too-many-statements]
        self,
        carved: np.ndarray,
        left: int,
        top: int,
    ) -> Plan:
        """Work out what grows on the walls of the caves of a chunk.

        `carved` covers the chunk and `MARGIN` tiles around it, so what
        reaches over an edge is the same in the chunks on both sides.

        Returns:
            Plan: Masks over the chunk's tiles.

        """
        cut = MARGIN - DECOR_MARGIN
        carved = carved[cut:-cut, cut:-cut]
        left, top = left + cut, top + cut
        height, width = carved.shape
        size = height - 2 * DECOR_MARGIN
        columns = np.arange(left, left + width)
        rows = np.arange(top, top + height)
        depth = rows[:, None] - self._ground(columns)[None, :]
        wet = self.wet(left, top, width, height)
        built = self._structures(left, top, width, height)
        built |= _shift(built, 1, 0) | _shift(built, -1, 0)
        air = carved & ~wet & ~built & (depth >= DECOR_DEPTH)
        rock = ~carved & ~built
        above = _shift(rock, 1, 0)  # rock right above a tile
        below = _shift(rock, -1, 0)  # rock right under a tile
        clear_down = air.copy()
        clear_up = air.copy()
        runs_down = [air]
        runs_up = [air]
        for lift in range(1, 2 * DRIP_ROOM + 2):
            clear_down &= _shift(air, -lift, 0)
            clear_up &= _shift(air, lift, 0)
            runs_down.append(clear_down)
            runs_up.append(clear_up)
        gx = columns[None, :]
        gy = rows[:, None]

        def luck(name: str, extra: int = 0) -> tuple[np.ndarray, np.ndarray]:
            bits = hash2(self._salts[name] + extra, gx, gy)
            low = (bits & np.uint64(0xFFFF)).astype(np.float64) / 65536
            high = (bits >> np.uint64(16)).astype(np.float64) / 65536
            return low, high

        def patch(name: str, wave: float) -> np.ndarray:
            return noise2(
                self._salts[name],
                gx.astype(np.float64),
                gy.astype(np.float64),
                wave,
            )

        # Stalactites hang from ceilings, one to three tiles long.
        ceiling = air & above
        hang_luck, hang_size = luck("cave_drip")
        stand_luck, stand_size = luck("cave_drip", 1)
        grow_luck, shroom_luck = luck("cave_vine")
        length = 1 + (hang_size * 3).astype(np.int64)
        tips = ceiling & (hang_luck < DRIP_CHANCE[0])
        stone = np.zeros_like(air)
        drip = np.zeros_like(air)
        for reach in (1, 2, 3):
            hangs = tips & (length == reach) & runs_down[reach + DRIP_ROOM]
            for step in range(reach - 1):
                stone |= _shift(hangs, step, 0)
            drip |= _shift(hangs, reach - 1, 0)
        taken = stone | drip
        free = air & ~taken
        # Stalagmites stand on floors, under room left by the stalactites.
        floor = free & below
        clear = free.copy()
        rising = [free]
        for lift in range(1, 2 * DRIP_ROOM + 2):
            clear &= _shift(free, lift, 0)
            rising.append(clear)
        grows = floor & (stand_luck < DRIP_CHANCE[1])
        tall = 1 + (stand_size * 2).astype(np.int64)
        for reach in (1, 2):
            stands = grows & (tall == reach) & rising[reach + DRIP_ROOM]
            for step in range(reach - 1):
                stone |= _shift(stands, -step, 0)
            drip |= _shift(stands, -(reach - 1), 0)
        taken = stone | drip
        free = air & ~taken
        # Glow vines hang in patches, mushrooms grow in others.
        wave, level, chance, start = VINE
        vine = (
            free
            & above
            & _shift(free, -1, 0)
            & (patch("cave_vine", wave) > level)
            & (grow_luck < chance)
            & (depth >= start)
        )
        wave, level, chance, rare = SHROOM
        shrooms = np.where(patch("cave_shroom", wave) > level, chance, rare)
        shroom = free & below & (shroom_luck < shrooms) & ~vine
        crystal_chance, crystal_row = CRYSTAL
        crystal = (
            free
            & (above | below)
            & ~vine
            & ~shroom
            & (luck("crystal", 7)[0] < crystal_chance)
            & (gy >= crystal_row)
        )
        # Moss on the rock around open air, likelier on floors; air that a
        # long stalactite or stalagmite fills, or a structure is built in,
        # does not count.
        left_open = carved & ~stone & ~built
        exposed = rock & (
            _shift(left_open, 1, 0)
            | _shift(left_open, -1, 0)
            | _shift(left_open, 0, 1)
            | _shift(left_open, 0, -1)
        )
        moss_wave, moss_level, floor_bonus = MOSS
        mossy = patch("cave_moss", moss_wave) + floor_bonus * _shift(
            carved, 1, 0
        )
        coat = exposed & (mossy > moss_level) & (depth >= DECOR_DEPTH + 1)
        inner = (
            slice(DECOR_MARGIN, DECOR_MARGIN + size),
            slice(DECOR_MARGIN, DECOR_MARGIN + size),
        )
        return Plan(
            coat[inner],
            stone[inner],
            drip[inner],
            vine[inner],
            shroom[inner],
            crystal[inner],
        )
