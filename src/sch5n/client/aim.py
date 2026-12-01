# Copyright (c) 2026 Schunche
"""The smart cursor: pick the block that suits the held item near the mouse.

Holding Ctrl, the cursor does not stay on the tile under the mouse. It looks
around it for what the held item is for, within the player's reach and in
sight (`Player.can_reach`, the very rule the server applies, so a pick is
never refused). What each kind of item looks for follows from the block data:
a tool looks for blocks whose `tool` it has, a hoe for tillable ground, a
bucket for a liquid it can scoop, and so on (see `pick`).

Holding the use button as well, a pickaxe or shovel tunnels (`tunnel_pick`):
the cursor keeps digging the next block along one of the eight directions
the mouse points in, from the player. With the mouse far off, the tunnel
starts at the player and leaves room for the whole body: a passage the
player's height sideways, a shaft the player's width up or down, and a
staircase of one block steps along a diagonal.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from operator import itemgetter
from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import TreePart
from sch5n.game.mining import (
    MOUNT_LEFT,
    MOUNT_RIGHT,
    can_place,
    can_place_wall,
    mount_variant,
    tool_power,
)
from sch5n.game.session import TILLABLE

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from sch5n.game.content import BlockDef, BlockSpec, ItemDef
    from sch5n.game.player import Player
    from sch5n.world.tilemap import TileMap

Tile = tuple[int, int]

STEPS_PER_TILE = 4
"""Samples along the aiming ray for every tile."""
RADIUS = 3
"""Tiles around the cursor the smart cursor looks for what it wants."""
TREE_WIDTH = 4
"""Tiles either side of the cursor a tree's trunk may stand."""
TREE_HEIGHT = 8
"""Tiles above and below the cursor a tree's trunk may reach."""
INTERACT_RADIUS = 2
"""Tiles around the cursor a chest, door or station is looked for."""
LIGHT_SCAN = 12
"""Tiles around a candidate where light sources count for a torch."""
MIN_HEADING = 0.5
"""Tiles the mouse must be from the player to give a tunnelling heading."""
TUNNEL_FAR = 2.5
"""Tiles the mouse must be from the player for a dig to go straight along
the heading, from the first block on. Nearer, the first block is the one
the mouse is on (`pick`), and only the blocks after it follow the heading."""
STRAY = 2.0
"""Tiles the player may get to one side of a tunnel's line before digging
starts a new tunnel from where the player is."""
STRAIGHT_SPREAD = math.radians(25)
"""Angle either side of left, right, up and down that still gives that
heading: a little more than an eighth of the circle, so a tunnel goes
straight unless the mouse is clearly on a slant."""
SLANT_SPREAD = math.pi / 4 - STRAIGHT_SPREAD
"""Angle either side of a diagonal that gives that heading."""
HOLD_SPREAD = math.radians(10)
"""Angle the mouse may stray past the edge of the heading being dug before
the tunnel turns, so a mouse wobbling on an edge keeps one heading."""
HEADINGS = (
    (1, 0),
    (1, 1),
    (0, 1),
    (-1, 1),
    (-1, 0),
    (-1, -1),
    (0, -1),
    (1, -1),
)
"""The eight directions, clockwise from right, as steps in tiles (y down)."""
TUNNEL_KINDS = frozenset({"pickaxe", "shovel"})
"""Tool kinds that dig on: with the use button held they carry on along a
heading instead of looking for the nearest thing to break."""
LEAF_TOOL = "lopper"
"""Tool kind whose blocks are leaves, which shears aim at too."""
ORE_SUFFIX = "_ore"
"""Ending of what an ore block drops."""


@dataclass(frozen=True, slots=True)
class Aim:
    """What the smart cursor knows when it picks a tile."""

    tilemap: TileMap
    player: Player
    mouse: tuple[float, float]
    """World position under the mouse, in pixels."""
    tile_size: int
    held: ItemDef | None = None
    """The held item, `None` for an empty hand."""
    placing: bool = True
    """Whether the pick is for the place button (or just hovering). The use
    button only breaks, so a plain item that places has nothing to aim at
    with it."""

    @property
    def centre(self) -> tuple[float, float]:
        """The point to look around, in tiles.

        The mouse position, or the point at the player's reach towards it
        if the mouse is further out.

        Returns:
            tuple[float, float]: Tile coordinates, fractions included.

        """
        size = self.tile_size
        cx, cy = self.player.body.center
        dx, dy = self.mouse[0] - cx, self.mouse[1] - cy
        limit = self.player.tuning.reach * size
        length = math.hypot(dx, dy)
        if length > limit:
            dx, dy = dx * limit / length, dy * limit / length
        return ((cx + dx) / size, (cy + dy) / size)

    def tiles(self, across: int, down: int) -> Iterator[Tile]:
        """Walk the tiles around the cursor that the player can touch.

        Returns:
            Iterator[Tile]: The tiles within `across` and `down` tiles of
            the cursor, nearest first.

        """
        mx, my = self.centre
        found = [
            (x, y)
            for y in range(math.floor(my) - down, math.floor(my) + down + 1)
            for x in range(
                math.floor(mx) - across, math.floor(mx) + across + 1
            )
        ]
        found.sort(key=lambda t: (_distance(t, (mx, my)), t[1], t[0]))
        return iter(found)

    def block_at(self, tile: Tile) -> BlockDef | None:
        """Find the block at a tile.

        Returns:
            BlockDef | None: The block, `None` for air.

        """
        tilemap = self.tilemap
        return tilemap.blocks.get(tilemap.get(*tile))

    def reachable(self, tile: Tile) -> bool:
        """Whether the player can touch a tile from here.

        Returns:
            bool: `True` if the server would let the player.

        """
        return self.player.can_reach(tile, self.tilemap)

    def free(self, tile: Tile) -> bool:
        """Whether no body of the player stands on a tile.

        Returns:
            bool: `False` if a block put there would be refused.

        """
        size = self.tile_size
        body = self.player.body
        return not (
            body.x < (tile[0] + 1) * size
            and tile[0] * size < body.x + body.w
            and body.y < (tile[1] + 1) * size
            and tile[1] * size < body.y + body.h
        )


def _distance(tile: Tile, point: tuple[float, float]) -> float:
    """Tell how far the middle of a tile is from a point, in tiles.

    Returns:
        float: The distance.

    """
    return math.hypot(tile[0] + 0.5 - point[0], tile[1] + 0.5 - point[1])


def nearest(
    aim: Aim,
    wanted: Callable[[BlockDef, Tile], bool],
    across: int = RADIUS,
    down: int = RADIUS,
) -> Tile | None:
    """Find the block nearest the cursor that is wanted and can be touched.

    Returns:
        Tile | None: Its tile, `None` if none is in the area.

    """
    for tile in aim.tiles(across, down):
        block = aim.block_at(tile)
        if block is not None and wanted(block, tile) and aim.reachable(tile):
            return tile
    return None


def is_interactive(spec: BlockSpec) -> bool:
    """Whether using a block with a right click does something.

    Returns:
        bool: `True` for storage, beds, rally banners, doors (trapdoors and
        fence gates too), signs, crafting stations and campfires.

    """
    return (
        spec.container is not None
        or spec.bed
        or spec.rally
        or spec.door is not None
        or spec.sign
        or spec.station is not None
        or spec.cooks
    )


def interactive_pick(aim: Aim) -> Tile | None:
    """Find the interactive block nearest the cursor.

    Returns:
        Tile | None: A chest, furnace, station, bed, door, sign or
        campfire the player can reach, `None` if there is none near.

    """
    return nearest(
        aim,
        lambda block, _tile: is_interactive(block.spec),
        INTERACT_RADIUS,
        INTERACT_RADIUS,
    )


def ray_pick(aim: Aim) -> Tile | None:
    """Find the first solid block on the way from the eye to the mouse.

    The ray starts at the player's eye, runs through the mouse and ends at
    the player's reach; the first solid tile it enters is the target, so
    nothing can be aimed at behind another block. A block the player could
    not touch from here anyway is not picked either.

    Returns:
        Tile | None: The tile, `None` if the ray hits nothing that can be
        touched.

    """
    player, size = aim.player, aim.tile_size
    origin = player.eye
    dx, dy = aim.mouse[0] - origin[0], aim.mouse[1] - origin[1]
    length = math.hypot(dx, dy)
    if length == 0:
        return None
    dx, dy = dx / length, dy / length
    steps = math.ceil(player.tuning.reach * STEPS_PER_TILE)
    for step in range(steps + 1):
        distance = step / STEPS_PER_TILE * size
        x = math.floor((origin[0] + dx * distance) / size)
        y = math.floor((origin[1] + dy * distance) / size)
        if aim.tilemap.is_solid(x, y):
            return (x, y) if aim.reachable((x, y)) else None
    return None


def _can_break(aim: Aim, block: BlockDef) -> bool:
    """Whether the held tool breaks a block at all.

    Returns:
        bool: `True` if a blow does something to it.

    """
    return tool_power(aim.held, block) > 0


def _is_ore(block: BlockDef) -> bool:
    """Whether a block is an ore: it drops a raw `..._ore`.

    Returns:
        bool: `True` if so.

    """
    return block.spec.drop is not None and block.spec.drop.endswith(ORE_SUFFIX)


def _is_leaf(block: BlockDef, kind: str = LEAF_TOOL) -> bool:
    """Whether a block is leaves, or a log still in leaves.

    Returns:
        bool: `True` if a tool of `kind` takes the leaves off it.

    """
    spec = block.spec
    if spec.trim is not None and spec.trim.tool == kind:
        return True
    return spec.tool == kind and spec.tree is not None


def _trunk(tile: Tile, aim: Aim) -> list[Tile]:
    """List the logs of the trunk a log belongs to, in a column.

    Returns:
        list[Tile]: Every log joined to `tile` above and below, top first.

    """
    x, y = tile
    top = y
    while _is_trunk(aim.block_at((x, top - 1))):
        top -= 1
    bottom = y
    while _is_trunk(aim.block_at((x, bottom + 1))):
        bottom += 1
    return [(x, row) for row in range(top, bottom + 1)]


def _is_trunk(block: BlockDef | None) -> bool:
    return block is not None and block.spec.tree is TreePart.TRUNK


def tree_pick(aim: Aim) -> Tile | None:
    """Find the lowest log the player can reach of the tree nearest the mouse.

    A tree further from the mouse is taken if none of the nearest one's logs
    can be touched.

    Returns:
        Tile | None: The log, `None` if no tree is near.

    """
    seen: set[int] = set()
    for tile in aim.tiles(TREE_WIDTH, TREE_HEIGHT):
        block = aim.block_at(tile)
        if not _is_trunk(block) or tile[0] in seen:
            continue
        seen.add(tile[0])
        within = [log for log in _trunk(tile, aim) if aim.reachable(log)]
        if within:
            return max(within, key=itemgetter(1))
    return None


def _breakable(aim: Aim, tile: Tile) -> bool:
    """Whether the player breaks a block with what is held, or by hand.

    Returns:
        bool: `True` if a blow with the held tool, or the hand that every
        item still works like, wears it down.

    """
    block = aim.block_at(tile)
    return block is not None and (
        _can_break(aim, block) or block.spec.hand_power > 0
    )


def _fells(aim: Aim) -> bool:
    """Whether the pick is for breaking, so a log means its whole tree.

    Returns:
        bool: `True` for an empty hand and tools but weapons and leaf
        tools, and for the use button with anything but a weapon.

    """
    held = aim.held
    if held is None:
        return True
    if held.is_weapon or LEAF_TOOL in held.spec.tool_power:
        return False
    return held.is_tool or not aim.placing


def log_pick(aim: Aim) -> Tile | None:
    """Find the lowest log of the trunk the mouse is on.

    Breaking a trunk log fells the tree above it, so aiming anywhere on a
    trunk chops it from the bottom. If the bottom log cannot be broken or
    touched from here, the lowest one that can is taken.

    There is no telling a grown trunk from logs put up by hand: the log
    item places the very block a tree grows. Any upright column of logs
    counts, and breaking one fells the logs above it all the same.

    Returns:
        Tile | None: The log, `None` if the mouse is not on a log or no log
        of its trunk can be broken from here.

    """
    size = aim.tile_size
    tile = (math.floor(aim.mouse[0] / size), math.floor(aim.mouse[1] / size))
    if not _is_trunk(aim.block_at(tile)):
        return None
    within = [
        log
        for log in _trunk(tile, aim)
        if _breakable(aim, log) and aim.reachable(log)
    ]
    return max(within, key=itemgetter(1)) if within else None


def _ground(aim: Aim) -> Tile | None:
    """Find the terrain nearest the mouse that the held tool digs.

    Ore comes first, then the rest of what it breaks that is not scenery.

    Returns:
        Tile | None: The tile, if any.

    """
    held = aim.held
    kinds = held.spec.tool_power if held is not None else {}
    if "pickaxe" in kinds:
        ore = nearest(aim, lambda b, _t: _is_ore(b) and _can_break(aim, b))
        if ore is not None:
            return ore
    return nearest(
        aim,
        lambda b, _t: (
            _can_break(aim, b) and b.spec.tree is None and b.spec.trim is None
        ),
    )


def break_pick(aim: Aim) -> Tile | None:
    """Find what the held tool should break near the mouse.

    An axe goes for a tree's lowest log, a lopper for leaves, anything else
    for the block it digs best: ore before stone for a pickaxe.

    Returns:
        Tile | None: The tile, `None` if nothing it breaks is near.

    """
    held = aim.held
    if held is None:
        return None
    kinds = held.spec.tool_power
    if "axe" in kinds:
        return tree_pick(aim) or _ground(aim)
    if LEAF_TOOL in kinds:
        return nearest(aim, lambda b, _t: _is_leaf(b))
    return _ground(aim)


def _lit(aim: Aim, tile: Tile) -> float:
    """Tell how much light reaches a tile from the blocks that shine.

    Returns:
        float: How many tiles inside the reach of the best light the tile
        lies; zero or less in the dark.

    """
    tilemap = aim.tilemap
    x, y = tile
    ids = tilemap.region(
        x - LIGHT_SCAN, y - LIGHT_SCAN, x + LIGHT_SCAN + 1, y + LIGHT_SCAN + 1
    )
    radii = tilemap.blocks.light[ids].astype(np.float64)
    rows, cols = np.nonzero(radii)
    if not rows.size:
        return 0.0
    away = np.hypot(rows - LIGHT_SCAN, cols - LIGHT_SCAN)
    return float(np.max(radii[rows, cols] - away))


def torch_pick(aim: Aim, block: BlockDef) -> Tile | None:
    """Find a dark spot to hang a torch on a wall.

    Spots beside a wall come first, and of those the nearest to the mouse
    that no light reaches; if every spot is lit, the darkest.

    Returns:
        Tile | None: The tile, `None` if nothing can hold a torch near.

    """
    spots = [t for t in aim.tiles(RADIUS, RADIUS) if _placeable(aim, t, block)]
    walled = [
        t
        for t in spots
        if mount_variant(aim.tilemap, *t) in {MOUNT_LEFT, MOUNT_RIGHT}
    ]
    pool = walled or spots
    if not pool:
        return None
    levels = {tile: _lit(aim, tile) for tile in pool}
    dark = [tile for tile in pool if levels[tile] <= 0]
    if dark:
        return dark[0]  # `tiles` goes nearest first
    return min(pool, key=lambda tile: levels[tile])


def _placeable(aim: Aim, tile: Tile, block: BlockDef) -> bool:
    """Whether the player can put a block on a tile from here.

    Returns:
        bool: `True` if the server would build it.

    """
    return (
        aim.free(tile)
        and can_place(aim.tilemap, *tile, block)
        and aim.reachable(tile)
    )


def place_pick(aim: Aim, item: ItemDef) -> Tile | None:
    """Find where the held item's block may go, next to the mouse.

    A plant needs ground it grows on, a torch a dark spot on a wall,
    anything else any empty tile that something holds up.

    Returns:
        Tile | None: The tile, `None` if there is no such place.

    """
    spec = item.spec
    if spec.places_wall is not None:
        return next(
            (
                t
                for t in aim.tiles(RADIUS, RADIUS)
                if can_place_wall(aim.tilemap, *t) and aim.reachable(t)
            ),
            None,
        )
    if spec.places is None:
        return None
    block = aim.tilemap.blocks.by_name(spec.places)
    if block.spec.mounts:
        return torch_pick(aim, block)
    return next(
        (t for t in aim.tiles(RADIUS, RADIUS) if _placeable(aim, t, block)),
        None,
    )


def use_pick(aim: Aim, item: ItemDef) -> Tile | None:
    """Find what a plain held item works on: liquid, ground or leaves.

    Returns:
        Tile | None: The tile, `None` if the item works on none of those or
        none is near.

    """
    spec = item.spec
    scooped = dict(spec.scoops_into)
    if spec.scoops is not None and spec.becomes is not None:
        scooped[spec.scoops] = spec.becomes
    if scooped:
        return nearest(aim, lambda b, _t: b.name in scooped)
    if spec.tills:
        return nearest(
            aim,
            lambda b, t: (
                b.name in TILLABLE and not aim.tilemap.is_solid(t[0], t[1] - 1)
            ),
        )
    if spec.shears:
        return nearest(aim, lambda b, _t: _is_leaf(b))
    return None


def pick(aim: Aim) -> Tile | None:
    """Choose the tile that suits the held item, near the mouse.

    With the mouse on a log, breaking goes for the lowest log of its trunk
    (`log_pick`). Otherwise a tool breaks (`break_pick`); with the place
    button, a hoe tills
    ground, a bucket or bottle takes a liquid, shears take leaves, seeds
    and saplings go on ground they grow on, a torch on a dark wall and any
    other block next to the mouse. Where the item has nothing to look for
    the first solid block towards the mouse is picked (`ray_pick`).

    Returns:
        Tile | None: The tile, `None` if there is nothing to pick.

    """
    held = aim.held
    chosen = log_pick(aim) if _fells(aim) else None
    if chosen is not None:
        return chosen
    if held is not None:
        if held.is_tool and not held.is_weapon:
            chosen = break_pick(aim)
        elif aim.placing:
            chosen = place_pick(aim, held) or use_pick(aim, held)
    return chosen or ray_pick(aim)


def _footprint(aim: Aim) -> tuple[Tile, ...]:
    """List the tiles the player's body covers, standing.

    The columns it overlaps, and as many rows as it is tall up from the
    row of its feet, so a jump does not make it taller.

    Returns:
        tuple[Tile, ...]: The tiles, top row first.

    """
    size = aim.tile_size
    body = aim.player.body
    feet = math.ceil((body.y + body.h) / size) - 1
    rows = math.ceil(body.h / size)
    return tuple(
        (x, y)
        for y in range(feet - rows + 1, feet + 1)
        for x in range(
            math.floor(body.x / size), math.ceil((body.x + body.w) / size)
        )
    )


def _spread(way: tuple[int, int]) -> float:
    """Tell how far either side of a heading the mouse gives it.

    Returns:
        float: The angle, in radians.

    """
    return SLANT_SPREAD if way[0] and way[1] else STRAIGHT_SPREAD


def _off(angle: float, way: tuple[int, int]) -> float:
    """Tell how far an angle is from a heading, either way round.

    Returns:
        float: The angle between them, in radians, up to half a turn.

    """
    turn = 2 * math.pi
    gap = (angle - math.atan2(way[1], way[0])) % turn
    return min(gap, turn - gap)


def heading(
    aim: Aim, held: tuple[int, int] | None = None
) -> tuple[int, int] | None:
    """Tell which of the eight directions the mouse is in, from the player.

    The straight headings take `STRAIGHT_SPREAD` either side, the diagonals
    the rest. A heading already `held` is kept until the mouse is
    `HOLD_SPREAD` past its edge.

    Returns:
        tuple[int, int] | None: A step like `(1, -1)`, up and right (y
        grows down); `None` with the mouse right on the player.

    """
    cx, cy = aim.player.body.center
    dx, dy = aim.mouse[0] - cx, aim.mouse[1] - cy
    if math.hypot(dx, dy) < MIN_HEADING * aim.tile_size:
        return None
    angle = math.atan2(dy, dx)
    if held is not None and _off(angle, held) <= _spread(held) + HOLD_SPREAD:
        return held
    return min(HEADINGS, key=lambda way: _off(angle, way) - _spread(way))


def far_off(aim: Aim) -> bool:
    """Whether the mouse is far enough from the player to tunnel at once.

    Returns:
        bool: `True` if it is `TUNNEL_FAR` tiles or more from the body.

    """
    cx, cy = aim.player.body.center
    dx, dy = aim.mouse[0] - cx, aim.mouse[1] - cy
    return math.hypot(dx, dy) >= TUNNEL_FAR * aim.tile_size


@dataclass(frozen=True, slots=True)
class Tunnel:
    """The line a tunnel follows: a heading, from where the body stood.

    Step `n` is the body's outline moved `n` tiles along the heading; along
    a diagonal also the outline moved `n` sideways but one less up or down,
    so each column of the tunnel is a block higher (or lower) than the last
    and one taller than the body: a staircase that can be walked down and
    jumped up.
    """

    way: tuple[int, int]
    start: tuple[Tile, ...]
    """The tiles of the standing body where the tunnel began."""

    @classmethod
    def at(cls, aim: Aim, way: tuple[int, int]) -> Tunnel:
        """Start a tunnel from where the player stands now.

        Returns:
            Tunnel: The tunnel.

        """
        return cls(way, _footprint(aim))

    @property
    def middle(self) -> tuple[float, float]:
        """The middle of the starting outline, in tiles."""
        count = len(self.start)
        return (
            sum(x for x, _ in self.start) / count + 0.5,
            sum(y for _, y in self.start) / count + 0.5,
        )

    def step(self, n: int) -> set[Tile]:
        """List the tiles the body needs clear for step `n`.

        Returns:
            set[Tile]: The tiles.

        """
        dx, dy = self.way
        rises = {dy * n, dy * (n - 1)} if dx and dy else {dy * n}
        return {(x + dx * n, y + r) for x, y in self.start for r in rises}

    def place(self, aim: Aim) -> tuple[float, float]:
        """Tell where the player is, seen from the tunnel.

        Returns:
            tuple[float, float]: How many steps along it the body's middle
            is, and how many tiles it is off the line to one side.

        """
        mx, my = self.middle
        cx, cy = aim.player.body.center
        ox, oy = cx / aim.tile_size - mx, cy / aim.tile_size - my
        dx, dy = self.way
        along = (ox * dx + oy * dy) / (dx * dx + dy * dy)
        aside = abs(ox * dy - oy * dx) / math.hypot(dx, dy)
        return along, aside

    def next(self, aim: Aim) -> tuple[Tile | None, bool]:
        """Find the next block of the tunnel, and whether one is in the way.

        The steps are gone through in order from the start; in each, the
        block nearest the eye comes first. Only steps up to the player's
        reach past where the player has got to are looked at.

        Returns:
            tuple[Tile | None, bool]: The tile to dig (`None` if there is
            none the player can touch), and `True` if a solid block blocks
            the way, touchable or not.

        """
        size = aim.tile_size
        eye = (aim.player.eye[0] / size, aim.player.eye[1] / size)
        along = max(0, math.floor(self.place(aim)[0]))
        for n in range(1, along + math.ceil(aim.player.tuning.reach) + 1):
            for tile in sorted(self.step(n), key=lambda t: _distance(t, eye)):
                if aim.tilemap.is_solid(*tile):
                    return (tile if aim.reachable(tile) else None), True
        return None, False


def tunnel_pick(aim: Aim) -> Tile | None:
    """Find the next block to dig to walk along a heading.

    The player's own outline is moved a tile at a time in the heading the
    mouse points in (`heading`); the first solid block it runs into is the
    one to dig, so what is dug always leaves room for the whole body to
    follow: as tall as the body sideways, as wide as it up and down, and a
    staircase along a diagonal (see `Tunnel`).

    Returns:
        Tile | None: The tile, `None` if nothing solid is within reach
        that way, or it cannot be touched.

    """
    way = heading(aim)
    if way is None:
        return None
    return Tunnel.at(aim, way).next(aim)[0]


@dataclass(slots=True)
class SmartAim:
    """The smart cursor over time: it keeps at a block until it is gone.

    Without the use button held, every tick picks afresh (`pick`). Holding
    it with a pickaxe or shovel, the block being dug stays the target until
    it breaks, however the mouse moves; then the cursor carries on along the
    heading of the mouse (`tunnel_pick`), so a tunnel goes on in any of the
    eight directions. With the mouse far off (`far_off`) the tunnel is laid
    out from where the player stood (`Tunnel`), and once it has met rock
    nothing off it is dug: where the next block is out of reach, it waits
    for the player to follow. The heading holds while the mouse wobbles
    (see `heading`); turning the mouse clearly to another one, or straying
    off the line, starts a new tunnel from the player. The line stays where
    it began, so the player bobbing up and down does not move it.
    """

    _dug: Tile | None = field(default=None, init=False)
    """The block being dug, with the id it had."""
    _id: int = field(default=0, init=False)
    _way: tuple[int, int] | None = field(default=None, init=False)
    """The heading being dug along, kept while the mouse wobbles."""
    _tunnel: Tunnel | None = field(default=None, init=False)
    """The tunnel being dug with the mouse far off."""
    _tunnelling: bool = field(default=False, init=False)
    """Whether this hold of the use button has met rock along the heading:
    from then on only the tunnel is dug."""

    def reset(self) -> None:
        """Let go of the block being dug."""
        self._dug = None
        self._way = None
        self._tunnel = None
        self._tunnelling = False

    def target(self, aim: Aim, *, digging: bool) -> Tile | None:
        """Pick the tile to work on this tick.

        Args:
            aim: Where the mouse and player are, and what is held.
            digging: Whether the use button is held.

        Returns:
            Tile | None: The tile, `None` if there is nothing to aim at.

        """
        held = aim.held
        tunnels = (
            digging
            and held is not None
            and not held.is_weapon
            and not TUNNEL_KINDS.isdisjoint(held.spec.tool_power)
        )
        if not tunnels:
            self.reset()
            return pick(aim)
        dug = self._dug
        if (
            dug is not None
            and aim.tilemap.get(*dug) == self._id
            and aim.reachable(dug)
        ):
            return dug
        way = heading(aim, self._way)
        self._way = way or self._way
        if way is not None and far_off(aim):
            tunnel = self._tunnel
            if (
                tunnel is None
                or tunnel.way != way
                or tunnel.place(aim)[1] > STRAY
            ):
                tunnel = self._tunnel = Tunnel.at(aim, way)
            chosen, blocked = tunnel.next(aim)
            self._tunnelling = self._tunnelling or blocked
            if not self._tunnelling:
                chosen = pick(aim)
        else:
            self._tunnel = None
            if dug is None:
                chosen = pick(aim)
            elif way is None:
                chosen = None
            else:
                chosen = Tunnel.at(aim, way).next(aim)[0]
        self._dug = chosen
        if chosen is not None:
            self._id = aim.tilemap.get(*chosen)
        return chosen


def smart_target(
    tilemap: TileMap,
    player: Player,
    mouse: tuple[float, float],
    tile_size: int,
    held: ItemDef | None = None,
) -> Tile | None:
    """Pick the tile the smart cursor aims at, for one look.

    Args:
        tilemap: The world.
        player: Who aims.
        mouse: World position under the mouse.
        tile_size: Pixels per tile.
        held: The held item; with none (or one nothing is looked for with)
            the first solid block towards the mouse is picked.

    Returns:
        Tile | None: The tile, `None` if there is nothing to aim at that can
        be touched.

    """
    return pick(Aim(tilemap, player, mouse, tile_size, held))
