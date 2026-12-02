# Copyright (c) 2026 Schunche
"""What lives in the caves of each biome (terrain version 24).

Before version 24 every cave grew the same things whatever the land above it:
glow vines and blue mushrooms even in a desert, a few crystals, short
stalactites. Here each biome keeps its own undergrowth, made only of blocks
that exist already: cobwebs and bones in the dry lands, dead bushes on their
sand, ferns, grass and thick vines in the jungle, cattails and lily pads in
the swamp, frozen pools in the tundra, crystals in the badlands.

Everything is worked out from one chunk's tiles and a hash of the place, so
chunks agree in any order, and only free cave air is ever used: nothing is
placed on a structure, in the open air under the sky, or where it could shut
a passage (a bone needs four free tiles above it, a cobweb hangs in a
corner). A plant stands on a floor it grows on, a vine or crystal hangs from
rock, a cobweb sits in a corner under rock.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import AIR
from sch5n.world.noise import hash2, noise2, unit

if TYPE_CHECKING:
    from collections.abc import Mapping

DEPTH = 6
"""Rows under the surface from which the caves have undergrowth."""
ROOM = 4
"""Free tiles over a floor that a bone needs."""
WATER_REACH = 5
WATER_ROWS = 6
"""Rows above and below a cattail that a lake must reach, with the columns of
`WATER_REACH`, from terrain version 26 (before, any lake in the chunk's rows
did)."""
CRYSTAL_WAVE = 12.0
"""Wavelength of the patches extra crystals grow in."""
CRYSTAL_LEVEL = 0.1
"""Noise over which a tile is in a crystal patch."""
"""Columns within which a cattail needs a lake."""


@dataclass(frozen=True, slots=True)
class Floor:
    """Something that stands on the floors of a cave."""

    block: str
    on: tuple[str, ...]
    """Blocks of the floor it grows on."""
    chance: float
    """Chance on a floor tile inside a patch."""
    wave: float = 9.0
    """Wavelength of the patches, in tiles."""
    level: float = 0.0
    """Noise over which a tile is in a patch: higher means fewer patches."""
    room: int = 2
    """Free tiles needed above the floor."""
    rare: float = 0.0
    """Chance outside the patches."""
    wet: bool = False
    """Only within `WATER_REACH` columns of a lake."""


@dataclass(frozen=True, slots=True)
class Hang:
    """Something that hangs from a ceiling, or sits in a corner of one."""

    block: str
    chance: float
    wave: float = 9.0
    level: float = 0.0
    room: int = 3
    """Free tiles needed below it."""
    corner: bool = False
    """Only where a wall rises beside it as well."""
    rare: float = 0.0


@dataclass(frozen=True, slots=True)
class Life:
    """The undergrowth of the caves under one biome."""

    bare: tuple[str, ...] = ()
    """Cave plants this biome does not grow: taken out of the plan."""
    floors: tuple[Floor, ...] = ()
    hangs: tuple[Hang, ...] = ()
    pads: float = 0.0
    """Chance of a lily pad on a tile over the water of a lake."""
    frozen: bool = False
    """The skin of a cave lake turns to ice."""
    crystals: float = 0.0
    """Chance of an extra crystal on a floor or ceiling tile in a patch."""


SAND = ("sand", "sandstone")
RED = ("red_sand", "red_sandstone", "terracotta")
SOIL = ("jungle_grass", "mud", "dirt")

LIFE: Mapping[str, Life] = {
    "desert": Life(
        bare=("glow_vine", "mushroom"),
        floors=(
            Floor("dead_bush", ("sand",), 0.14, 8.0, -0.1),
            Floor("bone_block", SAND, 0.03, 13.0, 0.35, room=ROOM),
        ),
        hangs=(Hang("cobweb", 0.3, 10.0, 0.0, corner=True),),
    ),
    "badlands": Life(
        bare=("glow_vine", "mushroom"),
        floors=(
            Floor("dead_bush", ("red_sand",), 0.12, 8.0, -0.1),
            Floor("bone_block", RED, 0.03, 13.0, 0.4, room=ROOM),
        ),
        hangs=(Hang("cobweb", 0.25, 10.0, 0.05, corner=True),),
        crystals=0.05,
    ),
    "tundra": Life(
        bare=("glow_vine", "mushroom"),
        frozen=True,
        crystals=0.03,
    ),
    "jungle": Life(
        floors=(
            Floor("fern", SOIL, 0.22, 8.0, -0.1),
            Floor("tall_grass", ("jungle_grass", "mud"), 0.16, 7.0, 0.0),
            Floor("mushroom", SOIL, 0.14, 7.0, 0.15),
        ),
        hangs=(Hang("glow_vine", 0.3, 8.0, -0.1, room=2),),
        pads=0.4,
    ),
    "swamp": Life(
        floors=(
            Floor("cattail", ("mud",), 0.4, 6.0, -0.2, wet=True),
            Floor("fern", SOIL, 0.1, 8.0, 0.0),
            Floor("mushroom", SOIL, 0.16, 7.0, 0.1),
        ),
        hangs=(Hang("cobweb", 0.1, 9.0, 0.3, corner=True),),
        pads=0.5,
    ),
    "forest": Life(
        floors=(
            Floor("fern", ("dirt",), 0.08, 8.0, 0.1),
            Floor("mushroom", ("dirt", "mossy_stone"), 0.1, 7.0, 0.25),
        ),
        hangs=(Hang("cobweb", 0.1, 10.0, 0.3, corner=True),),
    ),
    "plains": Life(
        floors=(Floor("fern", ("dirt",), 0.05, 8.0, 0.2),),
        hangs=(Hang("cobweb", 0.08, 10.0, 0.35, corner=True),),
    ),
    "mountains": Life(crystals=0.03),
}
"""Undergrowth by biome; one not listed keeps what the plan grew."""


@dataclass(frozen=True, slots=True)
class Tiles:
    """What `grow` needs to know about the tiles of a chunk."""

    blocks: np.ndarray
    """Block ids; changed in place."""
    cave: np.ndarray
    """Tiles the caves open (with or without something grown in them)."""
    depth: np.ndarray
    """Rows under the surface of each tile."""
    built: np.ndarray
    """Tiles a structure is built in or beside."""
    solid: np.ndarray
    """Per block id: whether it is solid."""
    lands: list[str]
    """Biome of each column."""
    columns: np.ndarray
    rows: np.ndarray
    ids: Mapping[str, int]
    salt: int
    surface: np.ndarray
    """Water tiles of a lake with free cave air over them, for the rows of
    the chunk with one more above and below (`CHUNK_SIZE + 2` rows)."""
    shore: np.ndarray
    """Whether a lake lies within `WATER_REACH` columns: one flag per column,
    or per tile (and within `WATER_ROWS` rows) from terrain version 26."""


def _lower(mask: np.ndarray, by: int = 1) -> np.ndarray:
    """Move a mask down by `by` rows: each tile holds what was `by` above.

    Returns:
        np.ndarray: The mask, with `False` coming in at the top.

    """
    out = np.zeros_like(mask)
    out[by:] = mask[:-by]
    return out


def _raise(mask: np.ndarray, by: int = 1) -> np.ndarray:
    """Move a mask up by `by` rows: each tile holds what was `by` below.

    Returns:
        np.ndarray: The mask, with `False` coming in at the bottom.

    """
    out = np.zeros_like(mask)
    out[:-by] = mask[by:]
    return out


def _free_below(air: np.ndarray, rows: int) -> np.ndarray:
    """Find the tiles with `rows` free tiles right under them in the chunk.

    Returns:
        np.ndarray: True where all of them are free air.

    """
    out = np.ones_like(air)
    for step in range(1, rows + 1):
        out &= _raise(air, step)
    return out


def _free_above(air: np.ndarray, rows: int) -> np.ndarray:
    """Find the tiles with `rows` free tiles right over them in the chunk.

    Returns:
        np.ndarray: True where all of them are free air.

    """
    out = np.ones_like(air)
    for step in range(1, rows + 1):
        out &= _lower(air, step)
    return out


def grow(tiles: Tiles) -> None:
    """Grow the undergrowth of each biome in the caves of a chunk."""
    for name in sorted(set(tiles.lands) & set(LIFE)):
        mine = np.array([land == name for land in tiles.lands])[None, :]
        _grow_in(tiles, LIFE[name], mine, sum(map(ord, name)) * 101)


def _grow_in(tiles: Tiles, life: Life, mine: np.ndarray, number: int) -> None:
    """Grow one biome's undergrowth in the columns `mine` marks."""
    blocks, ids = tiles.blocks, tiles.ids
    for name in life.bare:
        blocks[mine & (blocks == ids[name])] = AIR
    air = (
        (blocks == AIR)
        & tiles.cave
        & ~tiles.built
        & (tiles.depth >= DEPTH)
        & mine
    )
    solid = tiles.solid[blocks]
    roof = _lower(solid)
    taken = np.zeros_like(air)
    index = number
    for floor in life.floors:
        index += 1
        wanted = _floor_mask(tiles, floor, air & ~taken, index)
        blocks[wanted] = ids[floor.block]
        taken |= wanted
    for hang in life.hangs:
        index += 1
        free = air & ~taken
        wanted = _hang_mask(tiles, hang, free, roof, solid, index)
        # Nothing hangs right beside a neighbour of its own.
        wanted &= ~_lower(taken) & ~_raise(taken)
        blocks[wanted] = ids[hang.block]
        taken |= wanted
    if life.pads:
        _float(tiles, life.pads, air & ~taken, mine, index + 1)
    if life.frozen:
        top = tiles.surface[1:-1] & mine & (blocks == ids["water"])
        blocks[top & ~tiles.built & (tiles.depth >= DEPTH)] = ids["ice"]
    if life.crystals:
        held = roof | _raise(solid)
        _crystals(tiles, life.crystals, air & ~taken, held, index + 2)


def _patch(tiles: Tiles, index: int, wave: float) -> np.ndarray:
    """Noise over the tiles of the chunk, in patches `wave` tiles across.

    Returns:
        np.ndarray: Values in `[-1, 1]`.

    """
    return noise2(
        tiles.salt + index * 7919,
        tiles.columns[None, :],
        tiles.rows[:, None],
        wave,
    )


def _luck(tiles: Tiles, index: int) -> np.ndarray:
    """Roll a number for every tile, the same whichever chunk it is in.

    Returns:
        np.ndarray: Values in `[0, 1)`.

    """
    return unit(
        hash2(
            tiles.salt + index * 104729,
            tiles.columns[None, :],
            tiles.rows[:, None],
        )
    )


def _floor_mask(
    tiles: Tiles, floor: Floor, air: np.ndarray, index: int
) -> np.ndarray:
    """Find the floor tiles that grow `floor`.

    Returns:
        np.ndarray: Free air over a floor it grows on, with room above.

    """
    kinds = np.isin(
        tiles.blocks,
        [tiles.ids[name] for name in floor.on if name in tiles.ids],
    )
    ready = air & _raise(kinds) & _free_above(air, floor.room)
    if floor.wet:
        ready &= tiles.shore if tiles.shore.ndim == 2 else tiles.shore[None, :]  # ruff: ignore[magic-value-comparison]
    inside = _patch(tiles, index, floor.wave) > floor.level
    odds = np.where(inside, floor.chance, floor.rare)
    return ready & (_luck(tiles, index) < odds)


def _hang_mask(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    tiles: Tiles,
    hang: Hang,
    air: np.ndarray,
    roof: np.ndarray,
    solid: np.ndarray,
    index: int,
) -> np.ndarray:
    """Find the ceiling tiles that hold a `hang`.

    Returns:
        np.ndarray: Free air under rock (and beside it, for a corner).

    """
    ready = air & roof & _free_below(air, hang.room)
    if hang.corner:
        beside = np.zeros_like(solid)
        beside[:, 1:] |= solid[:, :-1]
        beside[:, :-1] |= solid[:, 1:]
        ready &= beside
    inside = _patch(tiles, index, hang.wave) > hang.level
    odds = np.where(inside, hang.chance, hang.rare)
    return ready & (_luck(tiles, index) < odds)


def _float(
    tiles: Tiles,
    chance: float,
    air: np.ndarray,
    mine: np.ndarray,
    index: int,
) -> None:
    """Float lily pads on the water of a lake: on the tile over its surface."""
    # The tile over a surface tile of the row below.
    over = tiles.surface[2:]
    wanted = air & over & mine & (_luck(tiles, index) < chance)
    # A pad is never right beside another.
    wanted[:, 1:] &= ~wanted[:, :-1]
    tiles.blocks[wanted] = tiles.ids["lily_pad"]


def _crystals(
    tiles: Tiles,
    chance: float,
    air: np.ndarray,
    held: np.ndarray,
    index: int,
) -> None:
    """Add crystals to the walls and floors of caves, in patches."""
    inside = _patch(tiles, index, CRYSTAL_WAVE) > CRYSTAL_LEVEL
    wanted = air & held & inside & (_luck(tiles, index + 1) < chance)
    tiles.blocks[wanted] = tiles.ids["glow_crystal"]
