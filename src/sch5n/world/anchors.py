# Copyright (c) 2026 Schunche
"""Rock that carving cuts clear of the ground is tied back to it.

The passages that link the caverns form loops, and every cave mouth opens
onto the sky, so a stretch of rock can end up ringed by open air with
nothing holding it: a floating hill, a polygon of stone between crossing
tunnels. Terrain version 13 leaves no such mass of moderate size.

Columns are cut into fixed regions. A region looks at the rock in a window
around it and finds each mass that starts in the region and is narrower than
`WIDE` columns (wider ones count as land, and so does everything touching the
bottom of the world). A mass of fewer than `TINY` tiles is cleared. Any other
is joined to the land by filling in the fewest tiles of open cave that
bridge the gap: a plug in a passage, a pillar in a cavern. Only the region
where a mass starts decides what happens to it, so the answer is the same for
every chunk that asks, whatever order they come in; a window is wide enough
that no such mass or the way to the land from it is cut by its edge.
"""

from __future__ import annotations

import heapq
from typing import TYPE_CHECKING, NamedTuple

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Callable

REGION = 128
"""Columns of a region: the masses starting in them are looked after."""
WIDE = 192
"""Columns across from which a mass of rock counts as land."""
PAD = 48
"""Columns around a region's masses searched for a way to the land."""
TINY = 24
"""Tiles under which a mass is cleared away instead of tied back."""
REACH = 40
"""Most open tiles bridged from either side of a gap."""
THICK = 1
"""Tiles a plug grows past the line of its bridge, into the open."""
KEPT = 64
"""Regions remembered before starting over."""
SHIFTS = ((0, 1), (0, -1), (1, 0), (-1, 0))


class Region(NamedTuple):
    """What a region changes: open tiles filled and rock cleared."""

    left: int
    top: int
    plug: np.ndarray
    gone: np.ndarray


def label(solid: np.ndarray) -> tuple[np.ndarray, int]:  # ruff: ignore[too-many-locals]
    """Label the masses of rock whose tiles touch side to side.

    Returns:
        tuple[np.ndarray, int]: A label for every tile (0 for none) and the
        highest label.

    """
    height, width = solid.shape
    padded = np.zeros((height, width + 2), dtype=np.int8)
    padded[:, 1:-1] = solid
    edges = np.diff(padded, axis=1)
    run_rows, starts = np.nonzero(edges == 1)
    _, ends = np.nonzero(edges == -1)
    count = len(starts)
    parent = list(range(count))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first = np.searchsorted(run_rows, np.arange(height + 1))
    for row in range(1, height):
        a0, a1 = int(first[row - 1]), int(first[row])
        b0, b1 = a1, int(first[row + 1])
        if a0 == a1 or b0 == b1:
            continue
        low = np.searchsorted(ends[a0:a1], starts[b0:b1], side="right")
        high = np.searchsorted(starts[a0:a1], ends[b0:b1], side="left")
        for k in np.nonzero(low < high)[0].tolist():
            root = find(b0 + k)
            for j in range(a0 + int(low[k]), a0 + int(high[k])):
                other = find(j)
                if other != root:
                    parent[other] = root
    roots = np.array([find(i) for i in range(count)], dtype=np.int64)
    _, numbers = np.unique(roots, return_inverse=True)
    lengths = ends - starts
    out = np.zeros((height, width), dtype=np.int32)
    flat = np.zeros(height * width + 1, dtype=np.int32)
    if count:
        base = run_rows * width + starts
        ahead = np.repeat(np.arange(count), lengths)
        within = np.arange(len(ahead)) - np.repeat(
            np.cumsum(lengths) - lengths, lengths
        )
        flat[base[ahead] + within] = numbers[ahead] + 1
    out[:] = flat[:-1].reshape(height, width)
    return out, int(numbers.max()) + 1 if count else 0


def _spread(
    labels: np.ndarray, free: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Grow every mass through the open tiles, one tile a step.

    A tile is reached by the mass with the highest label among those that
    touch it in the step it is first reached.

    Returns:
        tuple[np.ndarray, np.ndarray]: Which mass reached each tile first
        and in how many steps (0 inside the mass itself).

    """
    height, width = labels.shape
    # A border of closed tiles, so no step leaves the picture.
    stride = width + 2
    reached = np.zeros((height + 2) * stride, dtype=labels.dtype)
    steps = np.zeros(reached.shape, dtype=np.int16)
    open_ = np.zeros(reached.shape, dtype=bool)
    reached.reshape(height + 2, stride)[1:-1, 1:-1] = labels
    open_.reshape(height + 2, stride)[1:-1, 1:-1] = free & (labels == 0)
    front = np.flatnonzero(reached)
    offsets = np.array([1, -1, stride, -stride])
    # A tile and its owner as one number, so sorting orders owners too.
    base = int(labels.max()) + 1
    for step in range(1, REACH + 1):
        targets = (front[None, :] + offsets[:, None]).ravel()
        owners = np.tile(reached[front], 4)
        keep = open_[targets]
        if not keep.any():
            break
        keys = targets[keep].astype(np.int64) * base + owners[keep]
        keys.sort()
        tiles = keys // base
        # The highest owner of every tile comes last among its keys.
        last = np.ones(len(keys), dtype=bool)
        last[:-1] = tiles[1:] != tiles[:-1]
        front = tiles[last]
        reached[front] = keys[last] - front * base
        steps[front] = step
        open_[front] = False
    return (
        reached.reshape(height + 2, stride)[1:-1, 1:-1].copy(),
        steps.reshape(height + 2, stride)[1:-1, 1:-1].copy(),
    )


def _gaps(
    reached: np.ndarray, steps: np.ndarray
) -> dict[tuple[int, int], tuple[int, int, int]]:
    """Find the shortest bridge between every two masses that meet.

    Returns:
        dict[tuple[int, int], tuple[int, int, int]]: For a pair of labels
        (low, high): the tiles to fill and the flat index of the tile
        reached from the low one and of the tile reached from the high one.

    """
    width = reached.shape[1]
    found: dict[tuple[int, int], tuple[int, int, int]] = {}
    for a, b, flat_a, flat_b in (
        (reached[:, :-1], reached[:, 1:], 0, 1),
        (reached[:-1], reached[1:], 0, width),
    ):
        meet = (a > 0) & (b > 0) & (a != b)
        ys, xs = np.nonzero(meet)
        for y, x in zip(ys.tolist(), xs.tolist(), strict=True):
            p = y * width + x + flat_a
            q = y * width + x + flat_b
            la, lb = int(reached.flat[p]), int(reached.flat[q])
            cost = int(steps.flat[p]) + int(steps.flat[q])
            if la > lb:
                la, lb, p, q = lb, la, q, p
            old = found.get((la, lb))
            if old is None or (cost, p) < (old[0], old[1]):
                found[la, lb] = (cost, p, q)
    return found


def _walk(
    reached: np.ndarray, steps: np.ndarray, flat: int, out: set[int]
) -> None:
    """Add the open tiles from one in a gap back to the mass it came from."""
    height, width = reached.shape
    mass = int(reached.flat[flat])
    while steps.flat[flat] > 0:
        out.add(flat)
        y, x = divmod(flat, width)
        for dy, dx in SHIFTS:
            yy, xx = y + dy, x + dx
            if (
                0 <= yy < height
                and 0 <= xx < width
                and reached[yy, xx] == mass
                and steps[yy, xx] == steps.flat[flat] - 1
            ):
                flat = yy * width + xx
                break
        else:
            return


def _extent(labels: np.ndarray, count: int) -> tuple[np.ndarray, ...]:
    """Measure the masses.

    Returns:
        tuple[np.ndarray, ...]: For each mass, in label order: its tiles,
        its leftmost and rightmost column and whether it touches the bottom.

    """
    solid = labels > 0
    sizes = np.bincount(labels.ravel(), minlength=count + 1)[1:]
    cols = np.broadcast_to(np.arange(labels.shape[1])[None, :], labels.shape)
    left = np.full(count + 1, labels.shape[1], dtype=np.int64)
    right = np.full(count + 1, -1, dtype=np.int64)
    np.minimum.at(left, labels[solid], cols[solid])
    np.maximum.at(right, labels[solid], cols[solid])
    bottom = np.zeros(count + 1, dtype=bool)
    bottom[labels[-1][labels[-1] > 0]] = True
    return sizes, left[1:], right[1:], bottom[1:]


def _routes(
    links: dict[int, list[tuple[int, int, int, int]]], land: list[int]
) -> dict[int, tuple[int, int, int]]:
    """Find the cheapest way from every mass to the land.

    Returns:
        dict[int, tuple[int, int, int]]: For each mass that is not land,
        the mass its way leads to and the tiles on either side of the gap.

    """
    best = dict.fromkeys(land, 0)
    way: dict[int, tuple[int, int, int]] = {}
    queue = [(0, i) for i in land]
    heapq.heapify(queue)
    while queue:
        cost, here = heapq.heappop(queue)
        if cost > best.get(here, cost):
            continue
        for gap, there, p, q in sorted(links.get(here, [])):
            if there not in best or cost + gap < best[there]:
                best[there] = cost + gap
                way[there] = (here, p, q)
                heapq.heappush(queue, (cost + gap, there))
    return way


def _thicken(plug: np.ndarray, open_: np.ndarray) -> np.ndarray:
    """Grow a line of filled tiles into the open tiles around it.

    Returns:
        np.ndarray: The plug, `THICK` tiles wider where there is room.

    """
    grown = plug.copy()
    for _ in range(THICK):
        more = grown.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy or dx:
                    more |= np.roll(np.roll(grown, dy, 0), dx, 1)
        grown = more & (open_ | plug)
    return grown


def _boxes(
    labels: np.ndarray, masses: np.ndarray
) -> list[tuple[int, int, int, int, int]]:
    """Find the box a lake could bear on each of some masses from.

    Returns:
        list[tuple[int, int, int, int, int]]: For each mass: its label, the
        first row and column of its box and one past the last row and column.
        The box holds one tile more above and to each side than the mass.

    """
    width = labels.shape[1]
    # The tiles of every mass looked at, grouped by mass.
    rows, columns = np.nonzero(np.isin(labels, masses))
    tiles = labels[rows, columns]
    order = np.argsort(tiles, kind="stable")
    rows, columns, tiles = rows[order], columns[order], tiles[order]
    firsts = np.searchsorted(tiles, masses, side="left").tolist()
    lasts = np.searchsorted(tiles, masses, side="right").tolist()
    boxes = []
    for mass, first, last in zip(masses.tolist(), firsts, lasts, strict=True):
        high, wide = rows[first:last], columns[first:last]
        boxes.append((
            mass,
            max(int(high.min()) - 1, 0),
            max(int(wide.min()) - 1, 0),
            int(high.max()) + 1,
            min(int(wide.max()) + 2, width),
        ))
    return boxes


def _lake_beds(
    labels: np.ndarray,
    masses: np.ndarray,
    wet: Callable[[int, int, int, int], np.ndarray],
) -> np.ndarray:
    """Find which of some masses of rock a lake lies on or against.

    Only the box round each mass is asked of `wet`: a lake is rare, and a
    window is far larger than the few small masses in it.

    Args:
        labels: Label of the mass at every tile (0 for none).
        masses: Labels of the masses to look at.
        wet: Which tiles of a box (row, column, height, width) hold liquid.

    Returns:
        np.ndarray: One flag for each of `masses`.

    """
    beds = np.zeros(len(masses), dtype=bool)
    for index, (mass, top, left, bottom, right) in enumerate(
        _boxes(labels, masses)
    ):
        box = wet(top, left, bottom - top, right - left)
        # A lake's tile above, to the left or to the right of a tile of rock.
        bears = np.zeros(box.shape, dtype=bool)
        bears[1:] |= box[:-1]
        bears[:, 1:] |= box[:, :-1]
        bears[:, :-1] |= box[:, 1:]
        beds[index] = bool(
            (bears & (labels[top:bottom, left:right] == mass)).any()
        )
    return beds


def plan(  # ruff: ignore[too-many-locals, too-many-arguments]
    solid: np.ndarray,
    open_: np.ndarray,
    zone: tuple[int, int],
    *,
    wide: int = WIDE,
    tiny: int = TINY,
    wet: np.ndarray | Callable[[int, int, int, int], np.ndarray] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Work out how the masses that start in a zone are held up.

    Args:
        solid: Tiles of rock in a window, from the sky to the bottom of the
            world; its last row is the land's bottom and holds everything
            it touches.
        open_: Tiles that may be filled in (hollow ground, not sky).
        zone: First column and one past the last where a mass has to start
            to be looked after here.
        wide: Columns across from which a mass is land.
        tiny: Tiles under which a mass is cleared instead.
        wet: Tiles of a lake, or a function giving the tiles of a box (row,
            column, height, width) of the window. A small mass of more than
            one tile that one lies on or beside is left standing: clearing
            it would leave the liquid over a hole, and it runs down.

    Returns:
        tuple[np.ndarray, np.ndarray]: The tiles to fill, and the tiles of
        rock to clear.

    """
    labels, count = label(solid)
    plug = np.zeros(solid.shape, dtype=bool)
    gone = np.zeros(solid.shape, dtype=bool)
    if count == 0:
        return plug, gone
    sizes, left, right, bottom = _extent(labels, count)
    land = bottom | (right - left + 1 > wide)
    mine = (left >= zone[0]) & (left < zone[1]) & ~land
    small = sizes < tiny
    # Only a whole mass is cleared, never one the window cuts.
    clear = mine & small & (left > 0) & (right < solid.shape[1] - 1)
    if wet is not None:
        # A single tile is left out: nothing keeps one standing
        # (`Terrain._strays` clears it).
        masses = np.nonzero(clear & (sizes > 1))[0] + 1
        lookup = (
            (
                lambda row, col, tall, across: wet[
                    row : row + tall, col : col + across
                ]
            )
            if isinstance(wet, np.ndarray)
            else wet
        )
        clear[masses - 1] &= ~_lake_beds(labels, masses, lookup)
    gone[np.isin(labels, np.nonzero(clear)[0] + 1)] = True
    # A small mass holds nothing up: it counts as open ground.
    tiny_tiles = (labels > 0) & small[np.maximum(labels, 1) - 1]
    reached, steps = _spread(
        np.where(tiny_tiles, 0, labels), open_ | tiny_tiles
    )
    links: dict[int, list[tuple[int, int, int, int]]] = {}
    for (a, b), (cost, p, q) in _gaps(reached, steps).items():
        links.setdefault(a, []).append((cost, b, p, q))
        links.setdefault(b, []).append((cost, a, q, p))
    way = _routes(links, [int(i) + 1 for i in np.nonzero(land & ~small)[0]])
    fill: set[int] = set()
    done: set[int] = set()
    for index in np.nonzero(mine & ~small)[0].tolist():
        here = index + 1
        while here in way and here not in done:
            done.add(here)
            parent, p, q = way[here]
            _walk(reached, steps, p, fill)
            _walk(reached, steps, q, fill)
            here = parent
    if fill:
        plug.flat[np.array(sorted(fill))] = True
        plug = _thicken(plug, open_)
    return plug, gone


class Anchors:
    """Ties the rock of one world back to the ground, region by region."""

    def __init__(  # ruff: ignore[too-many-arguments]
        self,
        ground: Callable[[np.ndarray], np.ndarray],
        carved: Callable[[int, int, int, int], np.ndarray],
        building: Callable[
            [int, int, int, int], tuple[np.ndarray, np.ndarray]
        ],
        top: int,
        bottom: int,
        *,
        wet: Callable[[int, int, int, int], np.ndarray] | None = None,
    ) -> None:
        """Prepare to anchor a world.

        Args:
            ground: The surface row of each of some columns.
            carved: Which tiles of a box (left, top, width, height) the
                caves open.
            building: The tiles of a box that mineshafts and vaults make
                solid, and those they leave free.
            top: First row looked at, above the highest ground.
            bottom: One past the last row of the world.
            wet: Which tiles of a box (left, top, width, height) hold the
                liquid of a cave lake, if the rock under and beside a lake
                is to stay.

        """
        self._wet = wet
        self._ground = ground
        self._carved = carved
        self._building = building
        self._top = top
        self._bottom = bottom
        self._regions: dict[int, Region] = {}

    def region(self, index: int) -> Region:
        """Work out what a region does, once.

        Returns:
            Region: The tiles it fills and clears.

        """
        known = self._regions.get(index)
        if known is not None:
            return known
        first = index * REGION
        left = first - PAD
        width = REGION + WIDE + 2 * PAD
        rows = np.arange(self._top, self._bottom)
        ground = self._ground(np.arange(left, left + width))
        land = rows[:, None] >= ground[None, :]
        # Rows above every column's ground are sky: `land` leaves them out,
        # so the caves there are never looked at.
        sky = self.sky_rows(ground)
        hollow = np.zeros(land.shape, dtype=bool)
        hollow[sky:] = self._carved(
            left, self._top + sky, width, len(rows) - sky
        )
        built, free = self._building(left, self._top, width, len(rows))
        lakes = None
        if self._wet is not None:
            lakes = self._lakes(self._wet, left, self._top, sky)
        plug, gone = plan(
            land & ((~hollow & ~free) | built),
            land & hollow & ~free & ~built,
            (first - left, first - left + REGION),
            wet=lakes,
        )
        if len(self._regions) > KEPT:
            self._regions.clear()
        self._regions[index] = found = Region(left, self._top, plug, gone)
        return found

    @staticmethod
    def _lakes(
        wet: Callable[[int, int, int, int], np.ndarray],
        left: int,
        top: int,
        sky: int,
    ) -> Callable[[int, int, int, int], np.ndarray]:
        """Make the lookup of lake tiles of a window that starts at `top`.

        Returns:
            Callable[[int, int, int, int], np.ndarray]: Gives the lake tiles
            of a box of the window (row, column, height, width); the sky rows
            hold none.

        """

        def lookup(row: int, col: int, tall: int, across: int) -> np.ndarray:
            found = np.zeros((tall, across), dtype=bool)
            first = max(row, sky)
            if first < row + tall:
                found[first - row :] = wet(
                    left + col, top + first, across, row + tall - first
                )
            return found

        return lookup

    def sky_rows(self, ground: np.ndarray) -> int:
        """Count the rows at a window's top that no column's ground reaches.

        Returns:
            int: Rows from the window's top that are sky in every column.

        """
        return min(
            max(int(ground.min()) - self._top, 0), self._bottom - self._top
        )

    def window(self, index: int) -> tuple[int, int, int, int]:
        """Find the box of tiles whose caves a region has to know.

        Returns:
            tuple[int, int, int, int]: `(left, top, width, height)`, less
            the sky rows that `region` does not look at.

        """
        left = index * REGION - PAD
        width = REGION + WIDE + 2 * PAD
        sky = self.sky_rows(self._ground(np.arange(left, left + width)))
        return left, self._top + sky, width, self._bottom - self._top - sky

    def pending(
        self, left: int, right: int
    ) -> list[tuple[int, int, int, int, int]]:
        """List the regions that columns will need which are not worked out.

        Args:
            left: First column.
            right: One past the last column.

        Returns:
            list[tuple[int, int, int, int, int]]: For each, its index and
            the box `(left, top, width, height)` of tiles it looks at.

        """
        first = (left - PAD - WIDE) // REGION
        last = (right + PAD) // REGION
        rows = self._bottom - self._top
        width = REGION + WIDE + 2 * PAD
        return [
            (index, index * REGION - PAD, self._top, width, rows)
            for index in range(first, last + 1)
            if index not in self._regions
        ]

    def apply(self, window: np.ndarray, left: int, top: int) -> np.ndarray:
        """Tie the rock back to the ground in a box of tiles.

        Returns:
            np.ndarray: The box's hollow tiles (a new array), less what is
            filled in or cleared.

        """
        height, width = window.shape
        out = window.copy()
        first = (left - PAD - WIDE) // REGION
        last = (left + width + PAD) // REGION
        cleared = np.zeros_like(out)
        filled = np.zeros_like(out)
        for index in range(first, last + 1):
            region = self.region(index)
            x0 = max(left, region.left)
            x1 = min(left + width, region.left + region.plug.shape[1])
            y0 = max(top, region.top)
            y1 = min(top + height, region.top + region.plug.shape[0])
            if x0 >= x1 or y0 >= y1:
                continue
            here = (slice(y0 - top, y1 - top), slice(x0 - left, x1 - left))
            there = (
                slice(y0 - region.top, y1 - region.top),
                slice(x0 - region.left, x1 - region.left),
            )
            filled[here] |= region.plug[there]
            cleared[here] |= region.gone[there]
        out |= cleared
        out &= ~filled
        return out
