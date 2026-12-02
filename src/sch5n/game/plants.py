# Copyright (c) 2026 Schunche
"""Saplings: where they stand, and growing them into trees."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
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


class Form(StrEnum):
    """The outline of a kind of tree's crown."""

    ROUND = "round"
    """A rounded crown, an ellipse: broad on an oak, tall on a birch."""
    CONE = "cone"
    """A pointed crown widening downwards, the trunk running to the tip."""
    UMBRELLA = "umbrella"
    """A broad crown with a flat underside and a low dome on top."""


@dataclass(frozen=True, slots=True)
class Habit:
    """How a kind of tree grows: the ranges its shapes are drawn from.

    Sizes are in tiles. A crown is drawn as a smooth outline and filled,
    so it is full and rounded at every size; trees of a kind differ in
    their size, their height and a gentle lean.
    """

    form: Form
    trunk: tuple[int, int]
    """Fewest and most plain logs below the crown."""
    across: tuple[float, float]
    """Smallest and largest half width of the crown."""
    tall: tuple[float, float]
    """Smallest and largest half height of a round crown or the height of
    an umbrella's dome; rows of a cone."""
    lean: float = 0.0
    """Most columns the top of the crown leans to one side."""
    branch: float = 0.0
    """Chance of a side branch ending in a small round cluster."""
    stub: float = 0.0
    """Chance that the trunk goes a row into the crown with no leaves
    beside it, like a birch's."""


HABITS = {
    "oak": Habit(
        Form.ROUND, (3, 5), (2.0, 3.0), (1.5, 2.4), lean=0.8, branch=0.3
    ),
    "birch": Habit(
        Form.ROUND,
        (4, 7),
        (1.2, 1.9),
        (2.6, 3.6),
        lean=0.6,
        # A slender birch grows no side branches (`grown`): a clump of
        # leaves halfway up its trunk looks stuck on.
        branch=0.0,
        stub=0.6,
    ),
    "pine": Habit(Form.CONE, (3, 5), (1.6, 2.6), (4, 7)),
    "spruce": Habit(Form.CONE, (2, 4), (2.4, 3.4), (6, 9)),
    "jungle": Habit(
        Form.ROUND, (8, 12), (3.0, 4.0), (1.4, 2.0), lean=0.6, branch=0.6
    ),
    "acacia": Habit(Form.UMBRELLA, (4, 6), (3.2, 4.0), (1.8, 2.8), lean=0.8),
}
"""How each kind of tree grows, by the names of `TREES` and `VARIANTS`."""
OLD_BIRCH_BRANCH = 0.15
"""Chance of a side branch on a birch in terrain before version 9."""
REACH = 4
"""Most columns a tree reaches either side of its trunk: as far as a
felled crown comes down, and as far as the terrain looks for trees beside
a chunk."""

type Rng = np.random.Generator
type Parts = dict[tuple[int, int], str]
"""Parts of a tree by (column, row), rows counting up from the base of the
trunk: "o" leaves, "B" leafy log, "L" log."""
SEED_MASK = (1 << 63) - 1
ROUNDING = 0.45
"""Tiles an outline reaches past its size: enough that a crown's sides
are full, little enough that its corners are cut."""
FULLNESS = 2.6
"""Power of the superellipse of a crown: 2 is an ellipse, higher fuller."""
WOBBLE = 0.25
"""How far a crown's size strays from what the trunk's height suggests."""
STRAY_WIDTH = 2
"""Most leaves in an end row of a crown that is taken off as a stray."""
CORNERED = 4
"""Fewest leaves across a crown whose full end rows lose their corners."""
CLUSTER = ((1, 0), (2, 0), (3, 0), (1, 1), (2, 1))
"""Leaves of the round cluster at the end of a branch, from the trunk to
the right."""
BRANCH_LOWEST = 2
"""Lowest row a branch leaves the trunk at; it is also in its upper half."""
BRANCH_CLEARANCE = 2
"""Fewest rows between a branch's cluster and the crown above."""


def _chance(rng: Rng, share: float) -> bool:
    """Draw whether something with a chance of `share` happens.

    Returns:
        bool: Whether it does.

    """
    return float(rng.random()) < share


def _between(rng: Rng, low: float, high: float) -> float:
    """Draw a number in a range.

    Returns:
        float: The number.

    """
    return float(rng.uniform(low, high))


def _smoothed(leaves: Parts) -> Parts:
    """Take off the leaves that stick out alone from a crown's side.

    Returns:
        Parts: The leaves with more than one leaf next to them.

    """
    return {
        (x, y): part
        for (x, y), part in leaves.items()
        if sum(
            spot in leaves
            for spot in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
        )
        > 1
    }


def _stray(width: int, widest: int) -> bool:
    """Tell whether an end row of a crown is too thin to keep.

    Returns:
        bool: Whether it is one or two leaves on a crown wider than three.

    """
    return width <= STRAY_WIDTH < widest - 1


def _trimmed(leaves: Parts, *, flat: bool = False) -> Parts:
    """Take off top and bottom rows much narrower than the rest.

    A filled outline ends in a row of one or two leaves, which reads as a
    stray tile, not the round end of a crown. A small crown may instead end
    in rows as wide as its middle, a box: those lose their corners, but
    for a `flat` underside only at the top.

    Returns:
        Parts: The leaves.

    """
    widths: dict[int, int] = {}
    for _, row in leaves:
        widths[row] = widths.get(row, 0) + 1
    widest = max(widths.values())
    rows = sorted(widths)
    while len(rows) > 1 and _stray(widths[rows[0]], widest):
        rows.pop(0)
    while len(rows) > 1 and _stray(widths[rows[-1]], widest):
        rows.pop()
    kept = {spot: part for spot, part in leaves.items() if spot[1] in rows}
    if widest >= CORNERED and len(rows) > 1:
        # Cut the corners of a crown that would end in a full row.
        for row in (rows[-1],) if flat else (rows[0], rows[-1]):
            if widths[row] == widest:
                columns = [x for x, y in kept if y == row]
                kept.pop((min(columns), row))
                kept.pop((max(columns), row))
    return kept


def _oval(
    size: tuple[float, float],
    lean: float = 0.0,
    *,
    dome: bool = False,
) -> Parts:
    """Fill a rounded outline with leaves, its middle over the trunk.

    The outline is a superellipse: fuller than an ellipse, with its corners
    cut, so a crown is full and round at every size.

    Args:
        size: Half width and half height.
        lean: Columns its top leans aside; the bottom stays over the trunk.
        dome: Keep only the top half and the middle row: a dome on a flat
            underside.

    Returns:
        Parts: The leaves, the middle row at row 0.

    """
    across, tall = (part + ROUNDING for part in size)
    leaves: Parts = {}
    for y in range(int(np.floor(-tall)), int(np.ceil(tall)) + 1):
        if dome and y < 0:
            continue
        up = y / tall
        middle = lean * max(up, 0.0) if not dome else lean * up
        reach = across * max(1.0 - abs(up) ** FULLNESS, 0.0) ** (1 / FULLNESS)
        for x in range(int(np.ceil(middle - reach)), int(middle + reach) + 1):
            if abs(x) <= REACH:
                leaves[x, y] = "o"
    return _trimmed(_smoothed(leaves), flat=dome)


def _sitting(leaves: Parts, bottom: int) -> Parts:
    """Move leaves up or down so their lowest row is `bottom`.

    Returns:
        Parts: The moved leaves.

    """
    low = min(row for _, row in leaves)
    return {(x, y - low + bottom): part for (x, y), part in leaves.items()}


def _crown(habit: Habit, rng: Rng, bottom: int, vigour: float) -> Parts:
    """Draw the crown of a tree, its lowest row at row `bottom`.

    Args:
        habit: How the tree grows.
        rng: Draws the shape.
        bottom: Row of the lowest leaves.
        vigour: How big the tree is, 0 to 1: a tall trunk carries a big
            crown, a short one a small crown.

    Returns:
        Parts: The leaves.

    """
    across = _scaled(rng, habit.across, vigour)
    lean = _between(rng, -habit.lean, habit.lean)
    if habit.form is Form.CONE:
        rows = round(_scaled(rng, habit.tall, vigour))
        leaves: Parts = {}
        for index in range(rows):
            half = round(min(across, (index + 0.5) * across / (rows - 1)))
            for x in range(-half, half + 1):
                leaves[x, bottom + rows - 1 - index] = "o"
        return leaves
    tall = _scaled(rng, habit.tall, vigour)
    dome = habit.form is Form.UMBRELLA
    return _sitting(_oval((across, tall), lean, dome=dome), bottom)


def _scaled(rng: Rng, span: tuple[float, float], vigour: float) -> float:
    """Pick a size from a range by a tree's vigour, give or take a little.

    Returns:
        float: The size.

    """
    share = float(np.clip(vigour + _between(rng, -WOBBLE, WOBBLE), 0, 1))
    return span[0] + (span[1] - span[0]) * share


def _branch(rng: Rng, height: int, tree: Parts) -> None:
    """Put a side branch on the trunk, ending in a small round cluster.

    It leaves the trunk at a leafy log, so felling takes it with the tree,
    and keeps clear of the crown.
    """
    crown = min(row for (x, row), part in tree.items() if part == "o")
    high = min(height - 1, crown - BRANCH_CLEARANCE - 1)
    low = max(BRANCH_LOWEST, height // 2)
    if high < low:
        return
    row = int(rng.integers(low, high + 1))
    side = int(rng.choice((-1, 1)))
    tree[0, row] = "B"
    for x, y in CLUSTER:
        tree.setdefault((x * side, y + row), "o")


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


def grown(
    kind: str, seed: int, *, old_birch: bool = False
) -> tuple[str, tuple[str, ...]]:
    """Draw the shape of one tree of a kind, the same for the same seed.

    Trees of a kind keep its character (a pine is a cone, a jungle tree
    tall with a broad crown high up, a birch slender, an oak broad, an
    acacia an umbrella), with full, rounded crowns; they differ in the
    height of the trunk, the size of the crown and a gentle lean, and some
    have a side branch ending in a small cluster of leaves. The trunk
    stays in one column, and every leaf is joined to it within `REACH`, so
    a felled tree comes down whole.

    Args:
        kind: A name of `TREES` or `VARIANTS`.
        seed: Picks the shape, e.g. from the world's seed and the place.
        old_birch: Give a birch its side branch as terrain before
            `TIDY_TREES_VERSION` did, so old worlds keep their trees.

    Returns:
        tuple[str, tuple[str, ...]]: The wood, and the shape as in `TREES`.

    """
    wood = VARIANTS[kind][0] if kind in VARIANTS else kind
    habit = HABITS.get(kind, HABITS["oak"])
    rng = np.random.default_rng(seed & SEED_MASK)
    vigour = float(rng.random())
    height = round(_scaled(rng, habit.trunk, vigour))
    tree: Parts = {(0, row): "L" for row in range(height)}
    bottom = height + int(_chance(rng, habit.stub))
    leaves = _crown(habit, rng, bottom, vigour)
    crown_top = max(row for _, row in leaves)
    # The trunk goes up through the crown: all of a cone, most of the rest.
    reach = crown_top if habit.form is Form.CONE else crown_top - 1
    for row in range(height, max(reach, bottom) + 1):
        tree[0, row] = "B"
    for spot, part in leaves.items():
        tree.setdefault(spot, part)
    if habit.form is Form.CONE:
        tree[0, crown_top + 1] = "o"
    # Old worlds' birches kept a branch at this chance.
    branch = (
        OLD_BIRCH_BRANCH if old_birch and kind == "birch" else habit.branch
    )
    if _chance(rng, branch):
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


def _tree_here(tilemap: TileMap, x: int, y: int) -> list[tuple[int, int, str]]:
    """Lay out the tree the sapling at a tile would grow into.

    Returns:
        list[tuple[int, int, str]]: Tile x, y and block name of every tile.

    """
    sapling = tilemap.blocks.get(tilemap.get(x, y))
    wood = sapling.name.removesuffix("_sapling") if sapling else "oak"
    if wood not in TREES:
        wood = "oak"
    wood, shape = grown(wood, tree_seed(tilemap, x, y))
    return tree_tiles(wood, shape, x, y)


def has_room(tilemap: TileMap, x: int, y: int) -> bool:
    """Whether the sapling at a tile has the room to grow up.

    Returns:
        bool: True if every other tile of its tree is empty.

    """
    return _clear(tilemap, x, y, _tree_here(tilemap, x, y))


def _clear(
    tilemap: TileMap, x: int, y: int, tree: list[tuple[int, int, str]]
) -> bool:
    return all(
        (tx, ty) == (x, y) or tilemap.get(tx, ty) == AIR for tx, ty, _ in tree
    )


def grow_tree(tilemap: TileMap, x: int, y: int) -> bool:
    """Turn the sapling at a tile into a grown tree, if there is room.

    Every other tile of the tree must be empty. The tree's shape is drawn
    from the world's seed and its place (`grown`).

    Returns:
        bool: Whether it grew.

    """
    tree = _tree_here(tilemap, x, y)
    if not _clear(tilemap, x, y, tree):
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
        block = self.tilemap.blocks.get(self.tilemap.get(x, y))
        # A sapling with no room to grow keeps the fertilizer.
        if (
            block is not None
            and block.spec.grows_into is None
            and not has_room(self.tilemap, x, y)
        ):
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
                # The next stage keeps the picture its plant was put with.
                self.tilemap.set(
                    x,
                    y,
                    self.tilemap.blocks.id_of(block.spec.grows_into),
                    self.tilemap.get_variant(x, y),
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
