# Copyright (c) 2026 Schunche
"""Saplings: where they stand, and growing them into trees."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import AIR

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.game.content import BlockDef
    from sch5n.math.vector import IntTuple2
    from sch5n.world.tilemap import TileMap

OAK = (
    " ooo ",
    " ooo ",
    "ooBoo",
    "ooBoo",
    "  L  ",
    "  L  ",
    "  L  ",
    "  L  ",
)
"""A grown oak, top row first. The sapling's tile is the bottom of the
trunk, in the middle column."""
BIRCH = (
    "  o  ",
    " ooo ",
    " oBo ",
    "ooBoo",
    " oBo ",
    "ooBoo",
    " oBo ",
    "  B  ",
    "  L  ",
    "  L  ",
    "  L  ",
    "  L  ",
    "  L  ",
    "  L  ",
)
"""A tall, slim birch with a leafy crown down its upper trunk."""
PINE = (
    "  o  ",
    "  B  ",
    " oBo ",
    " oBo ",
    "ooBoo",
    "ooBoo",
    "  L  ",
    "  L  ",
    "  L  ",
    "  L  ",
)
"""A pine with a pointed crown. The trunk runs unbroken to the tip."""
JUNGLE = (
    "  ooooo  ",
    " ooooooo ",
    "ooooBoooo",
    " oooBooo ",
    "  ooBoo  ",
    "    L    ",
    "    L    ",
    "    L    ",
    "    L    ",
    "    L    ",
    "    L    ",
    "    L    ",
    "    L    ",
    "    L    ",
    "    L    ",
)
"""A tall jungle tree with a broad crown high above a bare trunk."""
SPRUCE = (
    "   o   ",
    "   B   ",
    "  oBo  ",
    "  oBo  ",
    " ooBoo ",
    " ooBoo ",
    "oooBooo",
    "   L   ",
    "   L   ",
    "   L   ",
)
"""A tall, tiered conifer of the cold north, made of pine wood."""
ACACIA = (
    " ooooooo ",
    "ooooBoooo",
    "    L    ",
    "    L    ",
    "    L    ",
    "    L    ",
    "    L    ",
)
"""A tree with a flat, wide crown for dry lands, made of acacia wood."""
VARIANTS = {"spruce": ("pine", SPRUCE)}
"""Shapes that world generation grows from another tree's wood: the wood and
the shape. Saplings only grow the plain shapes of `TREES`."""
TREES = {
    "oak": OAK,
    "birch": BIRCH,
    "pine": PINE,
    "jungle": JUNGLE,
    "acacia": ACACIA,
}
"""Tree shapes by the wood; a sapling `<wood>_sapling` grows one."""
SKY_ROWS = 256
"""Rows above the world's top searched for the surface."""
SMOTHER_SECONDS = (20.0, 40.0)
"""Shortest and longest time grass lives under a block placed on it."""
FARMLAND_WET_SPEED = 3
"""Times faster crops grow on farmland with water close by."""
WATER_REACH = 4
"""Columns either side of farmland that water still waters it from."""
FARMLAND_SPEED = 2
"""Times faster crops grow on farmland."""
RAIN_SHELTER = 8
"""Tiles above a plant that must hold no block for rain to reach it."""
RAIN_GROWTH = 2
"""Ticks of growth a rained on plant makes in one tick."""
SPREAD_EVERY = 6
"""Ticks between tries of the grass to spread to a random column."""
SPREAD_CHANCE = 0.25
BOUNDS_REFRESH = 600
"""Ticks the width of the world is remembered for picking columns."""
RETRY_SECONDS = 5
"""How long a sapling without room waits before trying again."""


def can_stand(tilemap: TileMap, x: int, y: int, plant: BlockDef) -> bool:
    """Whether the ground under a tile can hold the plant.

    Returns:
        bool: True on one of the blocks the plant grows on.

    """
    ground = tilemap.blocks.get(tilemap.get(x, y + 1))
    return ground is not None and ground.name in plant.spec.plant_on


def tree_tiles(
    wood: str, shape: tuple[str, ...], x: int, y: int
) -> list[tuple[int, int, str]]:
    """Lay a tree shape out over tiles.

    Returns:
        list[tuple[int, int, str]]: Tile x, y and block name, with the
        bottom of the trunk at `(x, y)`.

    """
    names = {"o": f"{wood}_leaf", "B": f"{wood}_log_leaf", "L": f"{wood}_log"}
    middle, bottom = len(shape[0]) // 2, len(shape) - 1
    return [
        (x + column - middle, y + row - bottom, names[part])
        for row, line in enumerate(shape)
        for column, part in enumerate(line)
        if part != " "
    ]


@dataclass(frozen=True, slots=True)
class Habit:
    """How a kind of tree grows: the ranges its shapes are drawn from.

    Rows count up from the base of the trunk. Half widths count the leaves
    on one side of the trunk's column.
    """

    trunk: tuple[int, int]
    """Fewest and most plain logs below the crown."""
    crown: tuple[int, int]
    """Fewest and most rows of crown."""
    widths: tuple[int, ...]
    """Half width of the crown at each of its rows, from the top; the last
    one repeats for rows beyond. The crown is drawn one narrower or wider
    on either side at random."""
    conical: bool = False
    """The trunk runs up to the tip, and the crown keeps its widths, only
    ragged: a pine stays a cone."""
    spread: int = 1
    """Most a row may be wider or narrower on one side than `widths`."""
    lean: float = 0.0
    """Chance that the crown leans a column to one side."""
    branch: float = 0.0
    """Chance of a side branch with a tuft of leaves below the crown."""
    gaps: float = 0.0
    """Chance of a gap in the crown's edge."""
    fork: float = 0.0
    """Chance that the top of the crown splits into two."""
    stub: float = 0.0
    """Chance that the trunk goes a row into the crown with no leaves
    beside it, like a birch's."""


HABITS = {
    "oak": Habit(
        (3, 5),
        (3, 5),
        (1, 2, 2, 2, 1),
        lean=0.3,
        branch=0.35,
        gaps=0.4,
        fork=0.25,
    ),
    "birch": Habit(
        (4, 7),
        (5, 8),
        (0, 1, 1, 2, 1, 2, 1),
        spread=1,
        lean=0.25,
        branch=0.3,
        gaps=0.3,
        stub=0.7,
    ),
    "pine": Habit((3, 5), (4, 6), (0, 1, 1, 2, 2, 2), conical=True, gaps=0.3),
    "spruce": Habit(
        (2, 4), (5, 8), (0, 1, 1, 2, 2, 3, 3, 3), conical=True, gaps=0.3
    ),
    "jungle": Habit(
        (8, 12),
        (3, 5),
        (2, 3, 4, 3, 2),
        lean=0.3,
        branch=0.6,
        gaps=0.4,
        fork=0.2,
    ),
    "acacia": Habit((4, 6), (2, 2), (3, 4), lean=0.6, gaps=0.3, fork=0.3),
}
"""How each kind of tree grows, by the names of `TREES` and `VARIANTS`."""
REACH = 4
"""Most columns a tree reaches either side of its trunk: as far as a
felled crown comes down, and as far as the terrain looks for trees beside
a chunk."""


type Rng = np.random.Generator
type Parts = dict[tuple[int, int], str]
"""Parts of a tree by (column, row), rows counting up from the base of the
trunk: "o" leaves, "B" leafy log, "L" log."""
SEED_MASK = (1 << 63) - 1
CLEFT_ROWS = 3
"""Fewest rows of crown, and leaves in its top row, for the top to split."""
SWELL_CHANCE = 0.4
"""Chance per row and side that a crown grows or shrinks by a leaf."""
TUFT_CHANCE = 0.6
"""Chance of each further leaf of a branch's tuft."""


def _chance(rng: Rng, share: float) -> bool:
    """Draw whether something with a chance of `share` happens.

    Returns:
        bool: Whether it does.

    """
    return float(rng.random()) < share


def _extent(
    habit: Habit, rng: Rng, half: int, swell: list[int]
) -> tuple[int, int]:
    """Draw how far a row of crown reaches left and right of its middle.

    Args:
        habit: How the tree grows.
        rng: Draws the shape.
        half: Half width of the row in `habit`.
        swell: How much wider than that the row above was on the left and
            on the right. Each side may grow or shrink by one from row to
            row, within `habit.spread`, so the outline is lopsided but not
            jagged. Updated for the next row.

    Returns:
        tuple[int, int]: Leaves on the left and on the right.

    """
    if not habit.conical:
        for side in range(2):
            if _chance(rng, SWELL_CHANCE):
                step = int(rng.choice((-1, 1)))
                swell[side] = int(
                    np.clip(swell[side] + step, -habit.spread, habit.spread)
                )
        return max(half + swell[0], 0), max(half + swell[1], 0)
    if half and _chance(rng, habit.gaps):
        return (half - 1, half) if _chance(rng, 0.5) else (half, half - 1)
    return half, half


def _ragged(rng: Rng, leaves: Parts) -> None:
    """Take a leaf or two off the edge of a crown, beside the trunk."""
    edge = [
        spot
        for spot in leaves
        if spot[0] != 0
        and (
            (spot[0] - 1, spot[1]) not in leaves
            or (spot[0] + 1, spot[1]) not in leaves
        )
    ]
    for _ in range(int(rng.integers(1, 3))):
        if edge:
            leaves.pop(edge.pop(int(rng.integers(len(edge)))), None)


def _crown(habit: Habit, rng: Rng, top: int) -> Parts:
    """Draw the crown of a tree, its lowest row at row `top` and up.

    Returns:
        Parts: The leaves.

    """
    rows = int(rng.integers(habit.crown[0], habit.crown[1] + 1))
    lean = 0
    if _chance(rng, habit.lean):
        lean = int(rng.choice((-1, 1)))
    leaves: Parts = {}
    swell = [0, 0]
    for index in range(rows):
        row = top + rows - 1 - index
        half = habit.widths[min(index, len(habit.widths) - 1)]
        left, right = _extent(habit, rng, half, swell)
        # All but the lowest row lean, so the crown sits on the trunk.
        shift = lean if index < rows - 1 and not habit.conical else 0
        for column in range(shift - left, shift + right + 1):
            if abs(column) <= REACH:
                leaves[column, row] = "o"
    crest = sorted(column for column, row in leaves if row == top + rows - 1)
    if (
        not habit.conical
        and rows >= CLEFT_ROWS
        and len(crest) >= CLEFT_ROWS
        and _chance(rng, habit.fork)
    ):
        # A cleft splits the top row into two tufts.
        leaves.pop((crest[len(crest) // 2], top + rows - 1))
    if _chance(rng, habit.gaps):
        _ragged(rng, leaves)
    return leaves


def _branch(rng: Rng, height: int, tree: Parts) -> None:
    """Put a side branch with a tuft of leaves on the trunk.

    It leaves the trunk at a leafy log, so felling takes it with the tree.
    """
    row = int(rng.integers(2, max(2, height - 2) + 1))
    side = int(rng.choice((-1, 1)))
    if tree.get((0, row)) != "L" or (side, row + 1) in tree:
        return
    tree[0, row] = "B"
    tree[side, row] = "o"
    for spot in ((2 * side, row), (side, row + 1)):
        if _chance(rng, TUFT_CHANCE):
            tree[spot] = "o"


def _connected(tree: Parts) -> Parts:
    """Keep only the parts joined to the trunk, side by side or end to end.

    Returns:
        Parts: The parts that are.

    """
    seen = {(0, 0)}
    todo = [(0, 0)]
    while todo:
        column, row = todo.pop()
        for spot in (
            (column + 1, row),
            (column - 1, row),
            (column, row + 1),
            (column, row - 1),
        ):
            if spot in tree and spot not in seen:
                seen.add(spot)
                todo.append(spot)
    return {spot: part for spot, part in tree.items() if spot in seen}


def _drawn(tree: Parts) -> tuple[str, ...]:
    """Write parts out as a shape, the trunk in the middle column.

    Returns:
        tuple[str, ...]: Rows, top row first, as in `TREES`.

    """
    half = max(abs(column) for column, _ in tree)
    rows = max(row for _, row in tree)
    return tuple(
        "".join(
            tree.get((column, row), " ") for column in range(-half, half + 1)
        )
        for row in range(rows, -1, -1)
    )


def grown(kind: str, seed: int) -> tuple[str, tuple[str, ...]]:
    """Draw the shape of one tree of a kind, the same for the same seed.

    Trees of a kind keep its character (a pine is a cone, a jungle tree
    tall with a crown high up, a birch slender, an oak broad, an acacia
    flat), but their trunks are of different heights and their crowns of
    different widths, lopsided, leaning, ragged or cleft at the top, and
    some have a side branch with a tuft of leaves. The trunk stays in one
    column, and every leaf is joined to it within `REACH`, so a felled tree
    comes down whole.

    Args:
        kind: A name of `TREES` or `VARIANTS`.
        seed: Picks the shape, e.g. from the world's seed and the place.

    Returns:
        tuple[str, tuple[str, ...]]: The wood, and the shape as in `TREES`.

    """
    wood = VARIANTS[kind][0] if kind in VARIANTS else kind
    habit = HABITS.get(kind, HABITS["oak"])
    rng = np.random.default_rng(seed & SEED_MASK)
    height = int(rng.integers(habit.trunk[0], habit.trunk[1] + 1))
    tree: Parts = {(0, row): "L" for row in range(height)}
    top = height + int(_chance(rng, habit.stub))
    leaves = _crown(habit, rng, top)
    crown_top = max(row for _, row in leaves)
    # The trunk goes up through the crown: all of a cone, most of the rest.
    reach = crown_top if habit.conical else crown_top - 1
    for row in range(height, max(reach, top) + 1):
        tree[0, row] = "B"
    for spot, part in leaves.items():
        tree.setdefault(spot, part)
    if habit.conical:
        tree[0, crown_top + 1] = "o"
    if _chance(rng, habit.branch):
        _branch(rng, height, tree)
    return wood, _drawn(_connected(tree))


def tree_seed(tilemap: TileMap, x: int, y: int) -> int:
    """Seed for the shape of a tree growing at a tile.

    Returns:
        int: A number from the world's seed, if it has one, and the place.

    """
    terrain = tilemap.terrain
    world = terrain.seed if terrain is not None else 0
    return (x * 73856093) ^ (y * 19349663) ^ (world * 83492791)


def grow_tree(tilemap: TileMap, x: int, y: int) -> bool:
    """Turn the sapling at a tile into a grown tree, if there is room.

    Every other tile of the tree must be empty. The tree's shape is drawn
    from the world's seed and its place (`grown`).

    Returns:
        bool: Whether it grew.

    """
    sapling = tilemap.blocks.get(tilemap.get(x, y))
    wood = sapling.name.removesuffix("_sapling") if sapling else "oak"
    if wood not in TREES:
        wood = "oak"
    wood, shape = grown(wood, tree_seed(tilemap, x, y))
    tree = tree_tiles(wood, shape, x, y)
    if any(
        (tx, ty) != (x, y) and tilemap.get(tx, ty) != AIR for tx, ty, _ in tree
    ):
        return False
    for tx, ty, block in tree:
        tilemap.set(tx, ty, tilemap.blocks.id_of(block))
    return True


class Garden:
    """The growing plants of a world.

    How far along a plant is lasts only as long as the session: plants in
    a loaded world start over.
    """

    def __init__(
        self, tilemap: TileMap, rng: np.random.Generator, tick_rate: int
    ) -> None:
        """Find the plants already in the world."""
        self.tilemap = tilemap
        self.rng = rng
        self.tick_rate = tick_rate
        self.farmland = tilemap.blocks.by_name("farmland")
        self.waiting: dict[IntTuple2, int] = {}
        """Ticks until each plant grows, by tile."""
        self.smothering: dict[IntTuple2, int] = {}
        """Ticks until grass dies under a block on top, by grass tile."""
        self.ticks = 0
        self._columns: tuple[int, int, int] | None = None
        """Left, right and bottom of the world as of the last refresh."""
        plants = {b.id for b in tilemap.blocks if b.spec.grows_after}
        for x, y, _, _ in tilemap.iter_tiles(only=plants):
            self.plant(x, y)

    def plant(self, x: int, y: int) -> None:
        """Start the clock of what was placed at a tile.

        A plant starts to grow. A solid block over grass starts to smother
        the grass under it.
        """
        block = self.tilemap.blocks.get(self.tilemap.get(x, y))
        if block is not None and block.spec.solid:
            under = self.tilemap.blocks.get(self.tilemap.get(x, y + 1))
            if under is not None and under.spec.spreads_onto:
                low, high = SMOTHER_SECONDS
                seconds = float(self.rng.uniform(low, high))
                self.smothering[x, y + 1] = round(seconds * self.tick_rate)
            return
        if block is None or block.spec.grows_after is None:
            return
        low, high = block.spec.grows_after
        seconds = float(self.rng.uniform(low, high))
        if (
            self.tilemap.blocks.get(self.tilemap.get(x, y + 1))
            == self.farmland
        ):
            wet = self._irrigated(x, y + 1)
            seconds /= FARMLAND_WET_SPEED if wet else FARMLAND_SPEED
        self.waiting[x, y] = round(seconds * self.tick_rate)

    def _irrigated(self, x: int, y: int) -> bool:
        """Whether water lies close to the farmland at a tile.

        Returns:
            bool: `True` if water is within `WATER_REACH` columns, level
            with the soil or just above it.

        """
        water = self.tilemap.blocks.id_of("water")
        return any(
            self.tilemap.get(wx, wy) == water
            for wx in range(x - WATER_REACH, x + WATER_REACH + 1)
            for wy in (y, y - 1)
        )

    def fertilize(self, x: int, y: int) -> bool:
        """Make the plant at a tile grow on the next tick.

        Returns:
            bool: Whether a plant there was still growing.

        """
        if (x, y) not in self.waiting:
            return False
        self.waiting[x, y] = 1
        return True

    def tick(
        self,
        uproot: Callable[[BlockDef, IntTuple2], None],
        *,
        raining: bool = False,
    ) -> None:
        """Grow plants whose time has come.

        Args:
            uproot: Called with every plant that lost its ground, after it
                is removed.
            raining: Plants with open sky above grow twice as fast.

        """
        self.ticks += 1
        if self.ticks % SPREAD_EVERY == 0:
            self._spread_grass()
        self._tick_smothering()
        for (x, y), left in list(self.waiting.items()):
            block = self.tilemap.blocks.get(self.tilemap.get(x, y))
            if block is None or block.spec.grows_after is None:
                del self.waiting[x, y]
            elif not can_stand(self.tilemap, x, y, block):
                del self.waiting[x, y]
                self.tilemap.set(x, y, AIR)
                uproot(block, (x, y))
            elif left > 1:
                wet = raining and not self.tilemap.any_solid(
                    x, y - RAIN_SHELTER, x + 1, y
                )
                self.waiting[x, y] = max(1, left - (RAIN_GROWTH if wet else 1))
            elif block.spec.grows_into is not None:
                del self.waiting[x, y]
                self.tilemap.set(
                    x, y, self.tilemap.blocks.id_of(block.spec.grows_into)
                )
                self.plant(x, y)
            elif grow_tree(self.tilemap, x, y):
                del self.waiting[x, y]
            else:
                self.waiting[x, y] = RETRY_SECONDS * self.tick_rate

    def _tick_smothering(self) -> None:
        for (x, y), left in list(self.smothering.items()):
            grass = self.tilemap.blocks.get(self.tilemap.get(x, y))
            if (
                grass is None
                or not grass.spec.spreads_onto
                or not self.tilemap.is_solid(x, y - 1)
            ):
                del self.smothering[x, y]
            elif left > 1:
                self.smothering[x, y] = left - 1
            else:
                del self.smothering[x, y]
                self.tilemap.set(
                    x, y, self.tilemap.blocks.id_of(grass.spec.spreads_onto[0])
                )

    def _world_columns(self) -> tuple[int, int, int] | None:
        if self._columns is None or self.ticks % BOUNDS_REFRESH == 0:
            bounds = self.tilemap.bounds()
            self._columns = (
                None if bounds is None else (bounds[0], bounds[2], bounds[3])
            )
        return self._columns

    def _spread_grass(self) -> None:
        """Let grass cover the dirt next to it, in a random column.

        Only the topmost solid tile of the column counts, and it needs
        open air above it, so caves and buried dirt stay as they are.
        """
        columns = self._world_columns()
        if columns is None:
            return
        left, right, bottom = columns
        blocks = self.tilemap.blocks
        x = int(self.rng.integers(left, right))
        y = self.tilemap.surface_y(x, -SKY_ROWS, bottom)
        if y is None or self.rng.random() >= SPREAD_CHANCE:
            return
        self._smother(x, y + 1)
        ground = blocks.get(self.tilemap.get(x, y))
        if ground is None or self.tilemap.get(x, y - 1) != AIR:
            return
        for grass in blocks:
            if ground.name not in grass.spec.spreads_onto:
                continue
            near = ((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
            if any(
                self.tilemap.get(nx, ny) == grass.id
                for nx, ny in near
                if (nx, ny) != (x, y)
            ):
                self.tilemap.set(x, y, grass.id)
                return

    def _smother(self, x: int, y: int) -> None:
        """Turn grass that has a solid block on top back into dirt."""
        cover = self.tilemap.blocks.get(self.tilemap.get(x, y))
        if cover is not None and cover.spec.spreads_onto:
            self.tilemap.set(
                x, y, self.tilemap.blocks.id_of(cover.spec.spreads_onto[0])
            )
