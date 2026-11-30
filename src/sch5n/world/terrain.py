# Copyright (c) 2026 Schunche
"""Streamed terrain: any chunk of the world, worked out on its own.

Every tile is a pure function of the seed and its position, so chunks come
out the same whatever order they are made in, and a world needs no more
than its seed to be re-created. The work is done with integer hashes and
vectorised numpy arithmetic: unlike a GPU shader, that gives the same
numbers on every machine and runs on a server with no graphics card.

The land is a sum of smooth 1D noises (rolling hills, with mountains in
some biomes) laid on a base level; biomes are stretches of columns; below
the surface come dirt, stone with dirt and stone pockets, winding caves
and ores.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from sch5n.game.content import AIR
from sch5n.game.plants import TREES, VARIANTS, grow_tree, tree_tiles
from sch5n.world.biomes import (
    BASE_ROWS,
    BIOMES,
    CLIMATE,
    CLIMATE_STEP,
    LEGACY_BIOMES,
    SNOW_LINE,
    TREE_GAP,
)
from sch5n.world.tilemap import CHUNK_SIZE, FLOOR_BLOCK, Chunk, TileMap

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.game.content import BlockRegistry
    from sch5n.world.biomes import Biome

TERRAIN_VERSION = 5
"""Bumped when the generator changes, so old worlds can keep theirs: a saved
world remembers the version it was made with (1 when it says nothing).
Version 3 adds the background walls underground. Version 4 lays real snow
under the snowy grass of the tundra and on mountain peaks, and piles drifts
of it on top. Version 5 closes the bottom of the world with a layer of
unbreakable deep basalt."""
SNOW_VERSION = 4
"""First terrain version with snow blocks and drifts."""
FLOOR_VERSION = 5
"""First terrain version with the layer of deep basalt at the bottom."""
FLOOR_ROWS = (4, 8)
"""Fewest and most rows of deep basalt at the bottom of the world; the top
edge of the layer is ragged, rising and falling between the two."""
FLOOR_WAVE = 5.0
"""Wavelength of the noise that roughens the top of the layer."""
SNOW_ROWS = (2, 4)
"""Fewest and most rows of snow blocks under the surface of snowy ground
(terrain version 4)."""
SNOW_WAVE = 14.0
"""Wavelength of the noise that varies the depth of the snow layer."""
DRIFT_WAVE = 9.0
DRIFT_LEVEL = 0.3
"""Noise level above which a snow drift lies on the ground, and the one
`DRIFT_TALL` above which it is two blocks high (terrain version 4)."""
DRIFT_TALL = 0.7
DRIFT_BIOMES = ("tundra",)
"""Biomes whose ground has drifts; mountain peaks have them too."""
WALL_DEPTH = 3
"""Rows under the surface before the background walls start (version 3)."""
STONE_WALL_DEPTH = 10
"""Rows under the surface where dirt walls give way to stone walls."""
LAVA = (170.0, 5.0, 60.0)
"""Row, swing in rows and wavelength in columns of the level below which
the caves hold lava."""
RAVINE_WAVE = 70.0
"""Columns between ravines, about."""
RAVINE_LEVEL = 0.86
"""Noise above which a column is cut open; higher means rarer, narrower."""
RAVINE_DEPTH = (18.0, 48.0)
"""Fewest and most rows a ravine cuts down."""
RAVINE_TAPER = 0.8
"""How much narrower a ravine gets towards its bottom."""
RAVINE_SPAWN = 24
"""No ravines this close to the home column."""
BUSH_CHANCE = 0.06
"""Chance per bare column of dry desert that a dead bush stands there."""
CACTUS_CHANCE = 0.05
"""Chance per column of dry desert that a cactus stands there."""
WELL_CELL = 180
"""Columns per cell; each holds at most one desert well."""
WELL_PERCENT = 65
"""Share of cells that try to hold a well."""
WELL_WIDTH = 5
HUT_CELL = 240
"""Columns per cell; each holds at most one hut."""
HUT_MARGIN = 20
HUT_PERCENT = 70
"""Share of cells that try to hold a hut."""
HUT_WIDTH = 7
HUT_BIOMES = ("plains", "forest", "swamp")
"""Biomes where huts stand."""
HUT_SLOPE = 2
"""Most rows of difference between the ground under a hut."""
VAULT_WALLS = {
    "desert": "sandstone",
    "tundra": "ice",
    "badlands": "terracotta",
}
"""What a vault is built of in a biome; stone bricks elsewhere."""
VAULT_SIZE = (7, 4)
"""Width and height of the inside of a vault."""
VAULT_CELL = (64, 40)
"""Size of the cells that hold at most one vault each."""
VAULT_PERCENT = 55
"""Share of cells that hold a vault."""
VAULT_ROWS = (40, 160)
"""Rows between which vaults are buried."""
MINE_CELL = (96, 48)
"""Size of the cells that hold at most one mineshaft each."""
MINE_PERCENT = 45
"""Share of cells that hold a mineshaft."""
MINE_ROWS = (60, 150)
"""Rows between which mineshaft corridors run."""
MINE_LENGTH = (30, 30)
"""Shortest corridor, and how many tiles longer it may be."""
MINE_BEAM_EVERY = 6
"""Tiles between the wooden beams under a corridor's ceiling."""
MINE_TORCH_EVERY = 12
"""Tiles between the torches along a corridor."""
CRYSTAL_CHANCE = 0.012
"""Chance that a cave tile touching stone holds a glowing crystal."""
MUSHROOM_CHANCE = 0.03
"""Chance that a cave floor tile holds a mushroom."""
BASE = 16
"""Tile row of the surface where the land is neither high nor low."""
AQUIFER = (110.0, 38.0, 150.0)
"""Row, swing in rows and wavelength in columns of the level below which
caves are flooded."""
BED_ROWS = 3
"""Rows of sand under and around a lake."""
WATER_LEVEL = BASE + 9
"""Tile row of the surface of lakes: land lower than this is flooded."""
EXTRAS_VERSION = 2
"""First terrain version with the lilies, ferns, rocks and fallen logs."""
MAX_STACK = 3
"""Most tiles a decoration piles up on a column of ground."""
SPAWN_ROOM = 8
"""Columns on each side of a spawn point that must be dry land too."""
SPAWN_SHORE = 4
"""How many rows above the water a spawn point's land must stand at least,
which keeps players off beaches and shoals."""
SPAWN_REACH = 400
"""How far from the home column to look for land with room and no beach
before settling for any dry ground."""
BOTTOM = 192
"""First row below the world: nothing is generated from here down."""
SKY_TOP = -80
"""Rows above this are always air."""
MIN_CY = SKY_TOP // CHUNK_SIZE
MAX_CY = BOTTOM // CHUNK_SIZE - 1
"""Chunk rows that can hold tiles."""
REGION = 90
"""Typical width of a biome."""
REGION_JITTER = 25
"""How far a boundary between biomes may move from its even spot."""
HOME_HALF = 45
"""Half the width of the plains players start in, at column 0."""
SMOOTH = 8
"""Columns either side over which a biome's roughness fades into the next."""

HILLS = ((300.0, 16.0), (72.0, 11.0), (30.0, 4.5), (12.0, 1.5))
"""Wavelength in columns and height in tiles of each hill octave."""
MOUNTAIN_WAVE = 190.0
MOUNTAIN_HEIGHT = 46.0
MOUNTAIN_FROM = -0.1
"""Mountain noise below this is flat land."""
ROUGHNESS = {
    "plains": 1.0,
    "desert": 0.55,
    "tundra": 1.15,
    "forest": 1.0,
    "jungle": 1.1,
    "swamp": 0.45,
    "mountains": 1.5,
    "badlands": 1.3,
}
MOUNTAINS = {
    "plains": 0.3,
    "desert": 0.0,
    "tundra": 1.0,
    "forest": 0.3,
    "jungle": 0.3,
    "swamp": 0.0,
    "mountains": 1.0,
    "badlands": 0.5,
}
"""How much of the mountain noise a biome shows."""
UPLIFT = {"mountains": 34.0, "badlands": 6.0, "swamp": -4.0, "forest": 1.0}
"""Rows the land of a biome is lifted (or sunk, so swamps hold pools); only
in terrain version 2."""
TERRACE = {"badlands": 3.0}
"""Rows between the flat steps of a stepped biome."""
ORE_RICH = {"mountains": 2.2, "badlands": 1.5}
"""How many more veins a biome holds than usual (terrain version 2)."""
GOLD_PAIR = 3
MOUNTAIN_ORE_REACH = 60
"""Rows above the usual top of the stone that mountain veins reach."""
GOLD_SHALLOW = {"badlands": 0.25}
"""Where gold begins, as a share of the stone, instead of `ORE_BANDS`."""
GRASS_BY_BIOME = {"forest": 0.4, "jungle": 0.5, "swamp": 0.3}
FLOWERS_BY_BIOME = {"forest": 0.1, "jungle": 0.04, "swamp": 0.03}
"""Chance of tall grass, and of a flower patch, in biomes that differ from
the plains (terrain version 2)."""
GROVE_WAVE, GROVE_LEVEL, GROVE_BIRCH = 140.0, 0.1, 0.85
"""Wavelength and noise level of birch groves in woods, and the share of
their trees that are birches (terrain version 2)."""
MEADOW_WAVE, MEADOW_LEVEL = 110.0, 0.15
"""Wavelength and noise level of flower meadows on the plains."""
MEADOW_FLOWERS, MEADOW_TREES = 0.45, 0.15
"""A meadow's chance of a flower patch, and the share of trees it keeps."""
EXTRA_TREES = {
    "tundra": (("pine", "spruce", "spruce"), 0.3),
    "badlands": (("acacia",), 0.12),
    "mountains": (("pine", "spruce"), 0.08),
}
"""Woods and tree chance that replace a biome's own in terrain version 2."""
STALACTITE_CHANCE = 0.12
"""Chance that a cave ceiling tile with room below grows a stalactite."""
LOG_CELL = 37
LOG_CHANCE = {"forest": 0.8, "plains": 0.35}
"""Columns per cell, and chance per biome that a cell has a fallen log."""
LOG_LENGTH = (3, 5)
"""Shortest and longest fallen log, in tiles."""
STONE_HEAP_CHANCE = {"forest": 0.35, "plains": 0.2}
"""Chance that a cell of a biome has a small mossy rock."""
FERN_CHANCE = 0.25
"""Chance per bare jungle column that a fern stands there."""
LILY_CHANCE = 0.3
"""Chance per swamp water column that a lily pad floats there."""
CATTAIL_CHANCE = 0.35
"""Chance per swamp column beside water that a cattail stands there."""
BOULDER_CELL = 23
BOULDER_CHANCE = 0.4
"""Columns per cell, and chance that a mountain cell holds a boulder."""
GRAND = (110.0, 0.6, 55, 2.4)
"""Terrain version 2's grand halls: wavelength, noise level, depth under
the surface and how much taller than wide the noise is stretched, which
squashes the halls into wide, low rooms."""
RIVER_WAVE = 260.0
"""Wavelength of the river noise."""
RIVER_BANK = 0.12
"""How near zero the noise must be for the land to slope towards a river
(terrain version 2); the banks are about eight columns wide."""
RIVER_DEPTH = 2
"""Rows below the water level at the middle of a river."""
RIVER_SPAWN = 40
"""No rivers this close to the home column."""
RIVER_SKIP = ("mountains", "desert")
"""Biomes rivers do not cut through."""
BEACH_ROWS = 3
"""Rows above the water level where grassy land turns to sand."""
SHRINE_CELL = 170
SHRINE_PERCENT = 60
"""Columns per cell, and share of cells that try to hold a shrine."""
SHRINES: dict[str, tuple[tuple[str, ...], str]] = {
    "tundra": (("  sss  ", " sooos ", "sTooCos", "sssssss"), "snow"),
    "jungle": (
        (
            "     s     ",
            "    sss    ",
            "   sssss   ",
            "  sssssss  ",
            "sssoTCoosss",
            "sssssssssss",
        ),
        "stone_bricks",
    ),
    "badlands": (
        ("  s  ", "  s  ", " sss ", " sCs ", " sss ", "sssss"),
        "terracotta",
    ),
    "desert": (
        (
            "     s     ",
            "    sss    ",
            "   sssss   ",
            "  sssssss  ",
            " sssoTosss ",
            "ssssoCossss",
            "sssssssssss",
        ),
        "sandstone",
    ),
    "swamp": (
        (
            "  sss  ",
            " sssss ",
            "sooToos",
            "sooCoos",
            "sssssss",
        ),
        "oak_planks",
    ),
    "mountains": (
        (
            "s s s",
            "sssss",
            "soTos",
            "sooos",
            "soCos",
            "sssss",
        ),
        "stone_bricks",
    ),
}
"""Small buried-chest buildings of a biome, top row first: `s` is wall,
`o` clears the space, `T` is a torch and `C` a treasure chest. The bottom
row is the floor, level with the highest ground under it."""
SMOOTH_V2 = 18
"""Like `SMOOTH`, for terrain version 2: wider, so mountains rise gently."""
FLAT_TOPS = ("sand", "red_sand")
"""Surfaces where dry land holds bushes and cacti."""
SOIL_TOPS = ("grass", "jungle_grass", "mud")
"""Surfaces that grow grass and flowers."""
TUNNELS_V2 = ((46.0, 0.075), (28.0, 0.05))
"""Tunnel layers of terrain version 2: a second, narrower web."""
CAVERN_V2 = (56.0, 0.66, 30)
"""Big caves of terrain version 2: roomier than `CAVERN`."""

DIRT_ROWS = 5
"""Rows of dirt under the surface, give or take noise."""
CAVE_FROM = 9
"""Rows under the surface before caves may open."""
CAVE_FLOOR = 8
"""Rows above the bottom of the world that caves never reach."""
TUNNELS = ((46.0, 0.075),)
"""Wavelength and width (as noise distance from zero) of tunnel layers."""
CAVE_LINING = {"tundra": "ice", "jungle": "jungle_grass", "swamp": "mud"}
"""Block that lines the walls of big caves below each biome."""
LINING_WIDTH = 0.065
"""How far past a cavern's edge, in noise level, its wall is lined."""

CAVERN = (56.0, 0.74, 30)
"""Wavelength, noise level and depth under the surface of big caves."""
GRAVEL_DEPTH = 6
"""Rows below the surface where gravel pockets start."""
POCKET = (13.0, 0.7)
"""Wavelength and noise level of dirt and stone patches."""

ORE_PAIRS: tuple[tuple[str, str], ...] = (
    ("copper", "tin"),
    ("iron", "lead"),
    ("silver", "tungsten"),
    ("gold", "platinum"),
)
"""Each world contains exactly one ore of every pair."""
ORE_BANDS = ((0.0, 0.6), (0.2, 0.8), (0.5, 1.0), (0.7, 1.0))
"""Share of the stone, from its top, where each pair of ores lies."""
ORE_CELL = 10
ORE_CHANCE = 0.12
"""Chance per cell of tiles that a vein starts in it."""
VEIN_STEPS = (4, 10)
VEIN_REACH = 12
"""Furthest a vein wanders from the cell it starts in."""

GRASS_CHANCE = 0.25
FLOWERS = ("poppy", "dandelion", "bluebell", "daisy")
FLOWER_CELL = 4
FLOWER_CHANCE = 0.2
"""Chance that a cell of `FLOWER_CELL` columns starts a patch."""
FOREST = 70.0
"""Wavelength of woods and clearings, in tiles."""
TREE_REACH = 4
"""Furthest a tree reaches sideways from its trunk."""

_MASK = np.uint64(0xFFFFFFFF)
_SCALE = 2.0**32
_FEATURES = {
    name: index
    for index, name in enumerate((
        "hill0",
        "hill1",
        "hill2",
        "hill3",
        "mountain",
        "region",
        "biome",
        "dirt",
        "tunnel0",
        "tunnel1",
        "cavern",
        "pocket_stone",
        "pocket_dirt",
        "ore",
        "tree",
        "forest",
        "plant",
        "flower",
        "aquifer",
        "crystal",
        "lava",
        "vault",
        "cactus",
        "ravine",
        "ravine_depth",
        "hut",
        "mushroom",
        "mine",
        "well",
        "pocket_gravel",
        "decor",
        "boulder",
        "grand",
        "river",
        "shrine",
        "grove",
        "meadow",
        "stalactite",
        "snow_depth",
        "drift",
        "floor",
    ))
}


def _mix(value: np.ndarray) -> np.ndarray:
    first = value ^ (value >> np.uint64(16))
    second = (first * np.uint64(0x7FEB352D)) & _MASK
    third = second ^ (second >> np.uint64(15))
    fourth = (third * np.uint64(0x846CA68B)) & _MASK
    shaped: np.ndarray = fourth ^ (fourth >> np.uint64(16))
    return shaped


def hash2(salt: int, a: np.ndarray | int, b: np.ndarray | int) -> np.ndarray:
    """Mix two whole numbers and a salt into 32 random bits.

    Returns:
        np.ndarray: uint64 values below 2**32, shaped like the inputs.

    """
    first = np.asarray(a).astype(np.uint64)
    second = np.asarray(b).astype(np.uint64)
    with np.errstate(over="ignore"):
        mixed = _mix(
            (first * np.uint64(0x9E3779B1) + np.uint64(salt & 0xFFFFFFFF))
            & _MASK
        )
        return _mix(
            (mixed ^ ((second * np.uint64(0x85EBCA6B)) & _MASK)) & _MASK
        )


def unit(bits: np.ndarray) -> np.ndarray:
    """Turn hash bits into numbers in `[0, 1)`.

    Returns:
        np.ndarray: float64 values.

    """
    return bits.astype(np.float64) / _SCALE


def _smooth(t: np.ndarray) -> np.ndarray:
    shaped: np.ndarray = t * t * (3.0 - 2.0 * t)
    return shaped


def noise1(salt: int, x: np.ndarray, wavelength: float) -> np.ndarray:
    """Smooth noise along a line, between -1 and 1.

    Returns:
        np.ndarray: One value per position in `x`.

    """
    scaled = x.astype(np.float64) / wavelength
    cell = np.floor(scaled)
    t = _smooth(scaled - cell)
    index = cell.astype(np.int64)
    low = 2.0 * unit(hash2(salt, index, 0)) - 1.0
    high = 2.0 * unit(hash2(salt, index + 1, 0)) - 1.0
    shaped: np.ndarray = low + (high - low) * t
    return shaped


def noise2(
    salt: int, x: np.ndarray, y: np.ndarray, wavelength: float
) -> np.ndarray:
    """Smooth noise over a plane, between -1 and 1.

    Returns:
        np.ndarray: Values shaped like the broadcast of `x` and `y`.

    """
    sx = x.astype(np.float64) / wavelength
    sy = y.astype(np.float64) / wavelength
    cx, cy = np.floor(sx), np.floor(sy)
    tx, ty = _smooth(sx - cx), _smooth(sy - cy)
    ix, iy = cx.astype(np.int64), cy.astype(np.int64)

    def corner(dx: int, dy: int) -> np.ndarray:
        return 2.0 * unit(hash2(salt, ix + dx, iy + dy)) - 1.0

    top = corner(0, 0) + (corner(1, 0) - corner(0, 0)) * tx
    bottom = corner(0, 1) + (corner(1, 1) - corner(0, 1)) * tx
    shaped: np.ndarray = top + (bottom - top) * ty
    return shaped


def _shape_land(
    lift: np.ndarray, names: list[str], window: np.ndarray
) -> np.ndarray:
    """Raise, sink and terrace the land by biome (terrain version 2).

    Returns:
        np.ndarray: The lift, in rows, of the chunk's columns.

    """
    smooth = len(window) // 2
    raised = np.array([UPLIFT.get(n, 0.0) for n in names])
    lift += np.convolve(raised, window, mode="valid")
    steps = np.array([TERRACE.get(n, 0.0) for n in names])[smooth:-smooth]
    stepped = steps > 0
    lift = np.where(
        stepped,
        np.round(lift / np.where(stepped, steps, 1.0)) * steps,
        lift,
    )
    shaped: np.ndarray = np.minimum(lift, BASE - SKY_TOP - 4)
    return shaped


class Terrain:
    """The land of one world, as a function of its seed."""

    def __init__(
        self,
        blocks: BlockRegistry,
        seed: int,
        *,
        decorate: bool = True,
        version: int = TERRAIN_VERSION,
    ) -> None:
        """Prepare to make chunks for `seed`, the way `version` did."""
        self.blocks = blocks
        self.seed = seed
        self.version = version
        self.decorate = decorate
        self._salts = {
            name: (seed * 0x2545F491 + index * 0x632BE5AB) & 0xFFFFFFFF
            for name, index in _FEATURES.items()
        }
        self._names = list(BIOMES if version >= 2 else LEGACY_BIOMES)  # ruff: ignore[magic-value-comparison]
        self._biome_of_region: dict[int, str] = {0: self._names[0]}
        self._huts_made: dict[int, tuple[int, int] | None] = {}
        self._wells_made: dict[int, tuple[int, int] | None] = {}
        self._shrines_made: dict[int, tuple[int, int, str] | None] = {}
        self._bounds: dict[int, int] = {}
        self._ores = self._pick_ores()
        self._ids = {block.name: block.id for block in blocks}
        self._textures = np.ones(max(self._ids.values()) + 1, dtype=np.int64)
        for block in blocks:
            self._textures[block.id] = max(1, len(block.spec.textures))
        self._walls = {wall.name: wall.id for wall in blocks.walls}
        self._clings = np.zeros(len(self._textures), dtype=np.bool_)
        for block in blocks:
            self._clings[block.id] = block.spec.clings
        self._grows = {
            block.id: frozenset(
                self._ids[name] for name in block.spec.plant_on
            )
            for block in blocks
            if block.spec.plant_on
        }
        self._shapes: dict[str, list[tuple[int, int, int]]] = {}
        self._heights: dict[tuple[int, int], np.ndarray] = {}

    # Biomes

    def _boundary(self, region: int) -> int:
        """First column of a biome region."""  # ruff: ignore[docstring-missing-returns]
        known = self._bounds.get(region)
        if known is not None:
            return known
        if region == 0:
            edge = -HOME_HALF
        elif region == 1:
            edge = HOME_HALF
        else:
            jitter = int(hash2(self._salts["region"], region, 0)) % (
                2 * REGION_JITTER + 1
            )
            edge = region * REGION - HOME_HALF + jitter - REGION_JITTER
        self._bounds[region] = edge
        return edge

    def _region_biome(self, region: int) -> str:
        """Biome of a region: plains at home, never the same twice in a row."""  # ruff: ignore[docstring-missing-returns]
        if region in self._biome_of_region:
            return self._biome_of_region[region]
        step = 1 if region > 0 else -1
        previous = self._region_biome(region - step)
        options = [name for name in self._names if name != previous]
        if self.version >= 2:  # ruff: ignore[magic-value-comparison]
            near = [
                name
                for name in options
                if abs(CLIMATE[name] - CLIMATE[previous]) <= CLIMATE_STEP
            ]
            options = near or options
        pick = int(hash2(self._salts["biome"], region, 0)) % len(options)
        self._biome_of_region[region] = options[pick]
        return options[pick]

    def biome_names(self, columns: np.ndarray) -> list[str]:
        """Find the biome of each column.

        Returns:
            list[str]: Biome names, one per column.

        """
        low, high = int(columns.min()), int(columns.max())
        first = (low + HOME_HALF) // REGION - 2
        last = (high + HOME_HALF) // REGION + 2
        regions = np.arange(first, last + 1)
        edges = np.array([self._boundary(int(r)) for r in regions])
        index = np.searchsorted(edges, columns, side="right") - 1
        return [self._region_biome(int(regions[i])) for i in index]

    # Height

    def heights(self, cx: int) -> np.ndarray:
        """Surface row of every column of chunk column `cx`.

        Returns:
            np.ndarray: int64, one per column.

        """
        cached = self._heights.get((cx, 0))
        if cached is not None:
            return cached
        left = cx * CHUNK_SIZE
        smooth = SMOOTH if self.version < 2 else SMOOTH_V2  # ruff: ignore[magic-value-comparison]
        span = np.arange(left - smooth, left + CHUNK_SIZE + smooth)
        names = self.biome_names(span)
        rough = np.array([ROUGHNESS[n] for n in names])
        peaks = np.array([MOUNTAINS[n] for n in names])
        window = np.ones(2 * smooth + 1) / (2 * smooth + 1)
        rough = np.convolve(rough, window, mode="valid")
        peaks = np.convolve(peaks, window, mode="valid")
        columns = span[smooth:-smooth]
        hills = sum(
            amount * noise1(self._salts[f"hill{i}"], columns, wavelength)
            for i, (wavelength, amount) in enumerate(HILLS)
        )
        high = np.maximum(
            0.0,
            noise1(self._salts["mountain"], columns, MOUNTAIN_WAVE)
            - MOUNTAIN_FROM,
        ) / (1.0 - MOUNTAIN_FROM)
        lift = hills * rough + high * peaks * MOUNTAIN_HEIGHT
        if self.version >= 2:  # ruff: ignore[magic-value-comparison]
            lift = _shape_land(lift, names, window)
        result: np.ndarray = (BASE - np.round(lift)).astype(np.int64)
        if self.version >= 2:  # ruff: ignore[magic-value-comparison]
            dry = np.array([n in RIVER_SKIP for n in names], dtype=np.float64)
            result = self._rivers(
                result, columns, np.convolve(dry, window, mode="valid")
            )
        if len(self._heights) > 256:  # ruff: ignore[magic-value-comparison]
            self._heights.clear()
        self._heights[cx, 0] = result
        return result

    def _rivers(
        self, heights: np.ndarray, columns: np.ndarray, dry: np.ndarray
    ) -> np.ndarray:
        """Sink winding stretches of land below the water level.

        The land slopes down into the channel over `RIVER_BANK` of noise on
        each side, so banks are beaches rather than cliffs. Rivers fade out
        towards the biomes in `RIVER_SKIP` (`dry` is their share around each
        column) and towards the home column.

        Returns:
            np.ndarray: The heights with river beds cut in.

        """
        line = np.abs(noise1(self._salts["river"], columns, RIVER_WAVE))
        near = np.clip(1.0 - line / RIVER_BANK, 0.0, 1.0)
        near = near * near * (3.0 - 2.0 * near)  # smoothstep
        home = np.clip((np.abs(columns) - RIVER_SPAWN) / RIVER_SPAWN, 0.0, 1.0)
        near *= (1.0 - dry) * home
        bed = WATER_LEVEL + RIVER_DEPTH
        sunk = np.maximum(heights, np.round(heights + near * (bed - heights)))
        shaped: np.ndarray = sunk.astype(np.int64)
        return shaped

    def surface(self, x: int) -> int:
        """Surface row of one column.

        Returns:
            int: The row of its topmost tile.

        """
        return int(self.heights(x >> 5)[x & (CHUNK_SIZE - 1)])

    # Ores

    def _pick_ores(self) -> list[str]:
        salt = self._salts["ore"]
        return [
            pair[int(hash2(salt, 7919, index)) % len(pair)]
            for index, pair in enumerate(ORE_PAIRS)
        ]

    @property
    def ores(self) -> list[str]:
        """The ore of each pair this world contains."""
        return list(self._ores)

    def _ore_veins(self, x0: int, y0: int) -> list[tuple[int, int, str]]:  # ruff: ignore[too-many-locals]
        """List ore tiles, in no biome in particular, that touch a chunk.

        Returns:
            list[tuple[int, int, str]]: Absolute tile and ore name.

        """
        found: list[tuple[int, int, str]] = []
        stone_top = BASE + DIRT_ROWS
        rows = BOTTOM - stone_top
        first_x = (x0 - VEIN_REACH) // ORE_CELL
        last_x = (x0 + CHUNK_SIZE + VEIN_REACH) // ORE_CELL
        first_y = (y0 - VEIN_REACH) // ORE_CELL
        last_y = (y0 + CHUNK_SIZE + VEIN_REACH) // ORE_CELL
        gx, gy = np.meshgrid(
            np.arange(first_x, last_x + 1), np.arange(first_y, last_y + 1)
        )
        rich: float | np.ndarray = 1.0
        if self.version >= 2:  # ruff: ignore[magic-value-comparison]
            wide = self.biome_names(gx[0] * ORE_CELL + ORE_CELL // 2)
            rich = np.array([ORE_RICH.get(n, 1.0) for n in wide])[None, :]
        for index, name in enumerate(self._ores):
            near, far = ORE_BANDS[index]
            low = stone_top + near * rows
            high = stone_top + far * rows
            salt = self._salts["ore"] + 104729 * (index + 1)
            chance = unit(hash2(salt, gx, gy))
            limit = ORE_CHANCE * rich
            for cell_x, cell_y in zip(
                gx[chance < limit].tolist(),
                gy[chance < limit].tolist(),
                strict=True,
            ):
                bits = int(hash2(salt + 1, cell_x, cell_y))
                x = cell_x * ORE_CELL + bits % ORE_CELL
                y = cell_y * ORE_CELL + (bits >> 8) % ORE_CELL
                top = low
                if self.version >= 2:  # ruff: ignore[magic-value-comparison]
                    where = self._biome_at(x).name
                    if where == "mountains":
                        top = stone_top - MOUNTAIN_ORE_REACH
                    elif index == GOLD_PAIR and where in GOLD_SHALLOW:
                        top = stone_top + GOLD_SHALLOW[where] * rows
                if not top <= y < high:
                    continue
                steps = VEIN_STEPS[0] + (bits >> 16) % (
                    VEIN_STEPS[1] - VEIN_STEPS[0] + 1
                )
                walk = int(hash2(salt + 2, cell_x, cell_y))
                for _ in range(steps):
                    found.append((x, y, name))
                    walk = int(hash2(salt + 3, walk, 1))
                    x += walk % 3 - 1
                    y += (walk >> 8) % 3 - 1
        return found

    # Trees

    def _shape(self, wood: str) -> list[tuple[int, int, int]]:
        """Offsets and block ids of a tree, from the base of its trunk."""  # ruff: ignore[docstring-missing-returns]
        if wood in VARIANTS and wood not in self._shapes:
            base, shape = VARIANTS[wood]
            self._shapes[wood] = [
                (x, y, self._ids[name])
                for x, y, name in tree_tiles(base, shape, 0, 0)
            ]
        if wood not in self._shapes:
            scratch = TileMap(self.blocks)
            scratch.set(0, 0, self._ids[f"{wood}_sapling"])
            grow_tree(scratch, 0, 0)
            self._shapes[wood] = [
                (x, y, block) for x, y, block, _ in scratch.iter_tiles()
            ]
        return self._shapes[wood]

    def _trees_near(self, left: int, right: int) -> list[tuple[int, int, str]]:
        """Find the trees whose trunks stand in `[left, right)`.

        Returns:
            list[tuple[int, int, str]]: Trunk column, surface row and wood.

        """
        trees: list[tuple[int, int, str]] = []
        salt = self._salts["tree"]
        for cell in range(left // TREE_GAP, (right - 1) // TREE_GAP + 1):
            bits = int(hash2(salt, cell, 0))
            x = cell * TREE_GAP + 1 + bits % (TREE_GAP - 2)
            if not left <= x < right:
                continue
            biome = self._biome_at(x)
            woods, tree_chance = biome.trees, biome.tree_chance
            if self.version >= 2 and biome.name in EXTRA_TREES:  # ruff: ignore[magic-value-comparison]
                woods, tree_chance = EXTRA_TREES[biome.name]
            if not woods or not self.decorate:
                continue
            # Woods and clearings: a slow wave scales the chance.
            density = float(
                np.clip(
                    0.5
                    + 1.1
                    * noise1(self._salts["forest"], np.array([x]), FOREST)[0],
                    0.0,
                    1.0,
                )
            )
            chance = min(1.0, tree_chance * (0.1 + 2.4 * density))
            if (bits >> 8 & 0xFFFF) / 65536 >= chance:
                continue
            wood = woods[(bits >> 4) % len(woods)]
            if self.version >= 2:  # ruff: ignore[magic-value-comparison]
                if (
                    "birch" in biome.trees
                    and self._patch("grove", x, GROVE_WAVE) > GROVE_LEVEL
                    and (bits >> 24 & 0xFF) / 256 < GROVE_BIRCH
                ):
                    wood = "birch"
                if (
                    biome.name == "plains"
                    and self._patch("meadow", x, MEADOW_WAVE) > MEADOW_LEVEL
                    and (bits >> 24 & 0xFF) / 256 >= MEADOW_TREES
                ):
                    continue
            ground = self.surface(x)
            near_ravine = any(self.ravine_at(x + d) for d in range(-2, 3))
            beach = self.version >= 2 and ground >= WATER_LEVEL - BEACH_ROWS  # ruff: ignore[magic-value-comparison]
            if (
                (wood in TREES or wood in VARIANTS)
                and ground < WATER_LEVEL
                and not near_ravine
                and not beach
            ):
                trees.append((x, ground, wood))
        return trees

    def _patch(self, name: str, x: int, wave: float) -> float:
        """Read a slow noise that marks groves and meadows.

        Returns:
            float: Noise from -1 to 1 at a column.

        """
        return float(noise1(self._salts[name], np.array([x]), wave)[0])

    def _biome_at(self, x: int) -> Biome:
        return BIOMES[self.biome_names(np.array([x]))[0]]

    # Chunks

    def chunk(self, cx: int, cy: int) -> Chunk | None:
        """Make the chunk at a chunk coordinate.

        Returns:
            Chunk | None: `None` when it holds nothing.

        """
        if not MIN_CY <= cy <= MAX_CY:
            return None
        x0, y0 = cx * CHUNK_SIZE, cy * CHUNK_SIZE
        heights = self.heights(cx)
        if y0 + CHUNK_SIZE <= int(heights.min()) - 1 and not self.decorate:
            return None
        columns = np.arange(x0, x0 + CHUNK_SIZE)
        rows = np.arange(y0, y0 + CHUNK_SIZE)
        names = self.biome_names(columns)
        blocks = self._ground(columns, rows, heights, names)
        self._ore_into(blocks, x0, y0)
        self._flood(blocks, rows, heights)
        self._aquifer(blocks, columns, rows)
        self._lava(blocks, columns, rows)
        self._vaults(blocks, x0, y0)
        self._mines(blocks, x0, y0)
        self._crystals(blocks, columns, rows)
        self._mushrooms(blocks, columns, rows)
        if self.version >= 2:  # ruff: ignore[magic-value-comparison]
            self._stalactites(blocks, columns, rows)
        self._freeze(blocks, rows, names)
        if self.version >= FLOOR_VERSION:
            self._lay_floor(blocks, columns, rows)
        if self.decorate:
            self._decorate(blocks, columns, heights, names, x0, y0)
            self._huts(blocks, x0, y0)
            if self.version >= 2:  # ruff: ignore[magic-value-comparison]
                self._shrines(blocks, x0, y0)
            self._wells(blocks, x0, y0)
        walls = self._backwalls(rows, heights)
        if not blocks.any() and walls is None:
            return None
        chunk = Chunk()
        chunk.blocks = blocks
        chunk.filled = int(np.count_nonzero(blocks))
        if walls is not None:
            chunk.walls = walls
            chunk.count_walls()
        chunk.variants = np.zeros_like(chunk.variants)
        self._variants(chunk, x0, y0)
        self._cling_variants(chunk)
        self._water_surface(chunk, rows)
        return chunk

    def _lay_floor(
        self, blocks: np.ndarray, columns: np.ndarray, rows: np.ndarray
    ) -> None:
        """Close the world with unbreakable deep basalt, whatever was there.

        The layer is a few rows thick and its top edge is ragged: each
        column rises its own number of rows within `FLOOR_ROWS`.
        """
        if rows[-1] < BOTTOM - FLOOR_ROWS[1]:
            return
        low, high = FLOOR_ROWS
        swing = noise1(self._salts["floor"], columns, FLOOR_WAVE)
        jitter = unit(hash2(self._salts["floor"], columns, 1))
        thick = np.round(
            low + (high - low) * (0.5 + 0.5 * swing + 0.4 * (jitter - 0.5))
        ).astype(np.int64)
        thick = np.clip(thick, low, high)
        top = BOTTOM - thick
        layer = (rows[:, None] >= top[None, :]) & (rows[:, None] < BOTTOM)
        blocks[layer] = self._ids[FLOOR_BLOCK]

    def _backwalls(
        self, rows: np.ndarray, heights: np.ndarray
    ) -> np.ndarray | None:
        """Lay dirt and stone walls behind everything underground.

        Caves then show a darker backdrop instead of sky. Only terrain
        version 3 has them.

        Returns:
            np.ndarray | None: Wall ids of the chunk's tiles, `None` when it
            has none.

        """
        if self.version < 3 or not {"dirt_backwall", "stone_backwall"} <= (  # ruff: ignore[magic-value-comparison]
            self._walls.keys()
        ):
            return None
        depth = rows[:, None] - heights[None, :]
        walled = (depth >= WALL_DEPTH) & (rows[:, None] < BOTTOM)
        if not walled.any():
            return None
        walls = np.zeros(depth.shape, dtype=np.uint8)
        walls[walled] = self._walls["stone_backwall"]
        walls[walled & (depth < STONE_WALL_DEPTH)] = self._walls[
            "dirt_backwall"
        ]
        return walls

    def _water_surface(self, chunk: Chunk, rows: np.ndarray) -> None:
        """Give the top tile of every body of water its surface texture."""
        water = chunk.blocks == self._ids["water"]
        if not water.any():
            return
        open_above = np.zeros_like(water)
        open_above[1:] = chunk.blocks[:-1] == AIR
        open_above[0] = rows[0] <= WATER_LEVEL
        chunk.variants[water] = open_above[water].astype(np.uint8)

    def _lava(
        self, blocks: np.ndarray, columns: np.ndarray, rows: np.ndarray
    ) -> None:
        """Fill the deepest caves with lava, over any water."""
        base, swing, wave = LAVA
        level = base + swing * noise1(self._salts["lava"], columns, wave)
        hot = (rows[:, None] >= np.round(level)[None, :]) & np.isin(
            blocks, (AIR, self._ids["water"])
        )
        blocks[hot] = self._ids["lava"]

    def _hut_spot(self, cell: int) -> tuple[int, int] | None:
        """Find a cell's hut, remembering it.

        Returns:
            tuple[int, int] | None: As `_hut_at`.

        """
        if cell not in self._huts_made:
            self._huts_made[cell] = self._hut_at(cell)
        return self._huts_made[cell]

    def _well_spot(self, cell: int) -> tuple[int, int] | None:
        """Find a cell's well, remembering it.

        Returns:
            tuple[int, int] | None: As `_well_at`.

        """
        if cell not in self._wells_made:
            self._wells_made[cell] = self._well_at(cell)
        return self._wells_made[cell]

    def _standing(
        self, left: int, right: int, kinds: tuple[str, ...]
    ) -> list[tuple[int, int]]:
        """Find the buildings that stand on any column of `[left, right)`.

        Buildings have an order: huts, then shrines, then wells. A newer one
        gives way to an older one that it would overlap, so each asks for the
        kinds before it, and the chunk asks for all of them.

        Returns:
            list[tuple[int, int]]: First column and one past the last, of
            each building of the kinds asked for.

        """
        spans: list[tuple[int, int]] = []
        if "hut" in kinds:
            for cell in range(
                (left - HUT_WIDTH) // HUT_CELL, right // HUT_CELL + 1
            ):
                hut = self._hut_spot(cell)
                if hut is not None:
                    spans.append((hut[0], hut[0] + HUT_WIDTH))
        if "shrine" in kinds:
            for cell in range(
                left // SHRINE_CELL - 1, right // SHRINE_CELL + 1
            ):
                shrine = self._shrine_at(cell)
                if shrine is not None:
                    width = len(SHRINES[shrine[2]][0][0])
                    spans.append((shrine[0], shrine[0] + width))
        if "well" in kinds:
            for cell in range(
                (left - WELL_WIDTH) // WELL_CELL, right // WELL_CELL + 1
            ):
                well = self._well_spot(cell)
                if well is not None:
                    spans.append((well[0], well[0] + WELL_WIDTH))
        return [span for span in spans if span[0] < right and left < span[1]]

    def _built_columns(self, x0: int) -> set[int]:
        """Find the columns of a chunk that a building stands on.

        Returns:
            set[int]: The columns, which decorations leave alone.

        """
        built: set[int] = set()
        for left, right in self._standing(
            x0, x0 + CHUNK_SIZE, ("hut", "shrine", "well")
        ):
            built.update(range(left, right))
        return built

    def _hut_at(self, cell: int) -> tuple[int, int] | None:
        """Find the left column and floor row of the hut of a cell.

        Returns:
            tuple[int, int] | None: `None` if the cell has none, or the
            ground there is wet, steep, wooded or not in the plains.

        """
        bits = int(hash2(self._salts["hut"], cell, 0))
        if bits % 100 >= HUT_PERCENT:
            return None
        left = (
            cell * HUT_CELL
            + HUT_MARGIN
            + (bits >> 8) % (HUT_CELL - 2 * HUT_MARGIN)
        )
        right = left + HUT_WIDTH
        tops = [self.surface(x) for x in range(left, right)]
        if max(tops) > WATER_LEVEL - 3 or max(tops) - min(tops) > HUT_SLOPE:
            return None
        if any(self.ravine_at(x) for x in range(left - 1, right + 1)):
            return None
        names = self.biome_names(np.arange(left, right))
        if any(name not in HUT_BIOMES for name in names):
            return None
        if self._trees_near(left - 4, right + 4):
            return None
        return left, min(tops)

    def _well_at(self, cell: int) -> tuple[int, int] | None:
        """Find the left column and rim row of the well of a cell.

        Returns:
            tuple[int, int] | None: `None` if the cell has none, or the
            ground there is wet, steep or not all desert.

        """
        bits = int(hash2(self._salts["well"], cell, 0))
        if bits % 100 >= WELL_PERCENT:
            return None
        left = (
            cell * WELL_CELL
            + HUT_MARGIN
            + (bits >> 8) % (WELL_CELL - 2 * HUT_MARGIN)
        )
        right = left + WELL_WIDTH
        tops = [self.surface(x) for x in range(left, right)]
        if max(tops) > WATER_LEVEL - 3 or max(tops) - min(tops) > HUT_SLOPE:
            return None
        if any(self.ravine_at(x) for x in range(left - 1, right + 1)):
            return None
        names = self.biome_names(np.arange(left, right))
        if any(name != "desert" for name in names):
            return None
        if self._standing(left, right, ("hut", "shrine")):
            return None
        return left, min(tops)

    def _wells(self, blocks: np.ndarray, x0: int, y0: int) -> None:
        """Dig small sandstone wells with fresh water in the desert."""
        first = (x0 - WELL_WIDTH) // WELL_CELL
        last = (x0 + CHUNK_SIZE) // WELL_CELL
        ids = self._ids
        for cell in range(first, last + 1):
            spot = self._well_spot(cell)
            if spot is None:
                continue
            left, rim = spot
            plan: dict[tuple[int, int], int] = {}
            for dx in range(WELL_WIDTH):
                column = left + dx
                for y in range(rim, self.surface(column) + 1):
                    plan[column, y] = ids["sandstone"]
                if dx in {0, WELL_WIDTH - 1}:
                    plan[column, rim - 1] = ids["sandstone"]
                    continue
                plan[column, rim] = ids["water"]
                plan[column, rim + 1] = ids["water"]
                plan[column, rim + 2] = ids["sandstone"]
            for (x, y), block in plan.items():
                lx, ly = x - x0, y - y0
                if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
                    blocks[ly, lx] = block

    def _shrine_at(self, cell: int) -> tuple[int, int, str] | None:
        """Find the left column, floor row and biome of a cell's shrine.

        Returns:
            tuple[int, int, str] | None: `None` if the cell has none, or the
            ground there is wet, steep, split by a ravine or mixed biomes.

        """
        if cell in self._shrines_made:
            return self._shrines_made[cell]
        found = None
        bits = int(hash2(self._salts["shrine"], cell, 0))
        if bits % 100 < SHRINE_PERCENT:
            left = (
                cell * SHRINE_CELL
                + HUT_MARGIN
                + (bits >> 8) % (SHRINE_CELL - 2 * HUT_MARGIN)
            )
            kind = self._biome_at(left).name
            if kind in SHRINES:
                right = left + len(SHRINES[kind][0][0])
                tops = [self.surface(x) for x in range(left, right)]
                names = self.biome_names(np.arange(left, right))
                if (
                    max(tops) <= WATER_LEVEL - BEACH_ROWS - 1
                    and max(tops) - min(tops) <= HUT_SLOPE
                    and all(n == kind for n in names)
                    and not any(
                        self.ravine_at(x) for x in range(left - 1, right + 1)
                    )
                    and not self._standing(left, right, ("hut",))
                ):
                    found = (left, min(tops), kind)
        self._shrines_made[cell] = found
        return found

    def _shrines(self, blocks: np.ndarray, x0: int, y0: int) -> None:
        """Build the small structures of the cold, wet and hot biomes."""
        first = (x0 - SHRINE_CELL // 4) // SHRINE_CELL - 1
        last = (x0 + CHUNK_SIZE) // SHRINE_CELL
        ids = self._ids
        for cell in range(first, last + 1):
            spot = self._shrine_at(cell)
            if spot is None:
                continue
            left, floor, kind = spot
            rows, wall = SHRINES[kind]
            legend = {
                "s": ids[wall],
                "o": AIR,
                "T": ids["torch"],
                "C": ids["treasure_chest"],
            }
            plan: dict[tuple[int, int], int] = {}
            for dx in range(len(rows[0])):
                column = left + dx
                for y in range(floor + 1, self.surface(column)):
                    plan[column, y] = ids[wall]
                for dy, row in enumerate(reversed(rows)):
                    if row[dx] != " ":
                        plan[column, floor - dy] = legend[row[dx]]
            for (x, y), block in plan.items():
                lx, ly = x - x0, y - y0
                if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
                    blocks[ly, lx] = block

    def nearest_well(self, column: int) -> tuple[int, int]:
        """Find the water of the desert well closest to a column.

        Returns:
            tuple[int, int]: The tile of its water.

        Raises:
            LookupError: No well is anywhere near.

        """
        home = column // WELL_CELL
        for ring in range(40):
            found = []
            for cell in {home - ring, home + ring}:
                spot = self._well_spot(cell)
                if spot is not None:
                    found.append((spot[0] + WELL_WIDTH // 2, spot[1]))
            if found:
                return min(found, key=lambda tile: abs(tile[0] - column))
        msg = "no well"
        raise LookupError(msg)

    def nearest_shrine(self, column: int) -> tuple[int, int]:
        """Find the chest of the shrine closest to a column.

        Returns:
            tuple[int, int]: The tile of its treasure chest.

        Raises:
            LookupError: No shrine is anywhere near.

        """
        home = column // SHRINE_CELL
        for ring in range(40):
            found = []
            for cell in {home - ring, home + ring}:
                spot = self._shrine_at(cell)
                if spot is None:
                    continue
                left, floor, kind = spot
                rows = SHRINES[kind][0]
                top = next(i for i, row in enumerate(rows) if "C" in row)
                found.append((
                    left + rows[top].index("C"),
                    floor - (len(rows) - 1 - top),
                ))
            if found:
                return min(found, key=lambda tile: abs(tile[0] - column))
        msg = "no shrine"
        raise LookupError(msg)

    def nearest_biome(self, column: int, name: str, reach: int = 8000) -> int:
        """Find the closest column in a biome.

        Returns:
            int: `column` if it is there, else the nearest column that is.

        Raises:
            LookupError: The biome is not within `reach` columns.

        """
        step = 16
        for offset in range(0, reach, step):
            span = np.arange(column + offset, column + offset + step)
            other = np.arange(column - offset - step + 1, column - offset + 1)
            for part in (span, other[::-1]):
                names = self.biome_names(part)
                if name in names:
                    return int(part[names.index(name)])
        msg = f"no {name}"
        raise LookupError(msg)

    def nearest_hut(self, column: int) -> tuple[int, int]:
        """Find the chest of the hut closest to a column.

        Returns:
            tuple[int, int]: The tile of its treasure chest.

        Raises:
            LookupError: No hut is anywhere near.

        """
        home = column // HUT_CELL
        for ring in range(40):
            found = []
            for cell in {home - ring, home + ring}:
                spot = self._hut_spot(cell)
                if spot is not None:
                    found.append((spot[0] + HUT_WIDTH // 2, spot[1] - 1))
            if found:
                return min(found, key=lambda tile: abs(tile[0] - column))
        msg = "no hut"
        raise LookupError(msg)

    def _huts(self, blocks: np.ndarray, x0: int, y0: int) -> None:
        """Stand ruined wooden huts, each with a treasure chest, on plains."""
        first = (x0 - HUT_WIDTH) // HUT_CELL
        last = (x0 + CHUNK_SIZE) // HUT_CELL
        ids = self._ids
        for cell in range(first, last + 1):
            spot = self._hut_spot(cell)
            if spot is None:
                continue
            left, floor = spot
            plan: dict[tuple[int, int], int] = {}
            for dx in range(HUT_WIDTH):
                column = left + dx
                for y in range(floor + 1, self.surface(column)):
                    plan[column, y] = ids["dirt"]
                plan[column, floor] = ids["oak_planks"]
                plan[column, floor - 4] = ids["oak_planks"]
                wall = dx in {0, HUT_WIDTH - 1}
                for lift in (1, 2, 3):
                    plan[column, floor - lift] = (
                        ids["oak_planks"]
                        if wall and not (dx == 0 and lift < 3)  # ruff: ignore[magic-value-comparison]
                        else AIR
                    )
            plan[left, floor - 1] = ids["wooden_door_open"]
            plan[left, floor - 2] = ids["wooden_door_open"]
            plan[left + HUT_WIDTH // 2, floor - 1] = ids["treasure_chest"]
            plan[left + 1, floor - 2] = ids["torch"]
            plan[left + HUT_WIDTH - 2, floor - 1] = ids["campfire"]
            for (x, y), block in plan.items():
                lx, ly = x - x0, y - y0
                if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
                    blocks[ly, lx] = block

    def _vault_at(self, cell_x: int, cell_y: int) -> tuple[int, int] | None:
        """Find the corner of the vault of a cell, if it has one.

        Returns:
            tuple[int, int] | None: Outer left column and top row.

        """
        wide, high = VAULT_SIZE
        bits = int(hash2(self._salts["vault"], cell_x, cell_y))
        if bits % 100 >= VAULT_PERCENT:
            return None
        left = cell_x * VAULT_CELL[0] + (bits >> 8) % (
            VAULT_CELL[0] - wide - 2
        )
        top = cell_y * VAULT_CELL[1] + (bits >> 16) % (
            VAULT_CELL[1] - high - 2
        )
        if not (VAULT_ROWS[0] <= top and top + high + 2 < VAULT_ROWS[1]):
            return None
        return left, top

    def nearest_vault(self, column: int, row: int) -> tuple[int, int]:
        """Find the chest of the vault closest to a tile.

        Returns:
            tuple[int, int]: The tile of its treasure chest.

        Raises:
            LookupError: No vault is anywhere near.

        """
        wide, high = VAULT_SIZE
        best: tuple[int, int] | None = None
        best_distance = 0
        for ring in range(1, 40):
            cx, cy = column // VAULT_CELL[0], row // VAULT_CELL[1]
            for cell_x in range(cx - ring, cx + ring + 1):
                for cell_y in range(cy - ring, cy + ring + 1):
                    spot = self._vault_at(cell_x, cell_y)
                    if spot is None:
                        continue
                    chest = (spot[0] + 1 + wide // 2, spot[1] + high)
                    distance = abs(chest[0] - column) + abs(chest[1] - row)
                    if best is None or distance < best_distance:
                        best, best_distance = chest, distance
            if best is not None and best_distance <= ring * VAULT_CELL[0]:
                return best
        msg = "no vault"
        raise LookupError(msg)

    def _vaults(self, blocks: np.ndarray, x0: int, y0: int) -> None:
        """Bury small rooms with a treasure chest, one per cell at most."""
        wide, high = VAULT_SIZE
        first_x = (x0 - wide - 2) // VAULT_CELL[0]
        last_x = (x0 + CHUNK_SIZE) // VAULT_CELL[0]
        first_y = (y0 - high - 2) // VAULT_CELL[1]
        last_y = (y0 + CHUNK_SIZE) // VAULT_CELL[1]
        ids = self._ids
        for cell_x in range(first_x, last_x + 1):
            for cell_y in range(first_y, last_y + 1):
                spot = self._vault_at(cell_x, cell_y)
                if spot is not None:
                    self._stamp_vault(blocks, x0, y0, *spot, ids)

    def _stamp_vault(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
        self,
        blocks: np.ndarray,
        x0: int,
        y0: int,
        left: int,
        top: int,
        ids: dict[str, int],
    ) -> None:
        """Draw one vault whose outer corner is at `(left, top)`."""
        wide, high = VAULT_SIZE
        plan: dict[tuple[int, int], int] = {}
        wall = ids[
            VAULT_WALLS.get(
                self._biome_at(left + wide // 2).name, "stone_bricks"
            )
        ]
        for dx in range(wide + 2):
            for dy in range(high + 2):
                edge = dx in {0, wide + 1} or dy in {0, high + 1}
                plan[left + dx, top + dy] = wall if edge else AIR
        floor = top + high
        plan[left + 1 + wide // 2, floor] = ids["treasure_chest"]
        plan[left + 1, floor] = ids["torch"]
        plan[left + wide, floor] = ids["torch"]
        for (x, y), block in plan.items():
            lx, ly = x - x0, y - y0
            if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
                blocks[ly, lx] = block

    def _mine_at(
        self, cell_x: int, cell_y: int
    ) -> tuple[int, int, int] | None:
        """Find the corridor of the mineshaft of a cell, if it has one.

        Returns:
            tuple[int, int, int] | None: Left column, floor row and length.

        """
        bits = int(hash2(self._salts["mine"], cell_x, cell_y))
        if bits % 100 >= MINE_PERCENT:
            return None
        base, extra = MINE_LENGTH
        length = base + (bits >> 16) % extra
        left = cell_x * MINE_CELL[0] + (bits >> 8) % (
            MINE_CELL[0] - length - 2
        )
        row = cell_y * MINE_CELL[1] + 4 + (bits >> 24) % (MINE_CELL[1] - 8)
        if not MINE_ROWS[0] <= row <= MINE_ROWS[1]:
            return None
        return left, row, length

    def _mines(self, blocks: np.ndarray, x0: int, y0: int) -> None:
        """Dig long timbered corridors, a chest at the end of each."""
        first = (x0 - MINE_CELL[0]) // MINE_CELL[0]
        last = (x0 + CHUNK_SIZE) // MINE_CELL[0]
        first_y = y0 // MINE_CELL[1] - 1
        last_y = (y0 + CHUNK_SIZE) // MINE_CELL[1]
        ids = self._ids
        for cell_x in range(first, last + 1):
            for cell_y in range(first_y, last_y + 1):
                spot = self._mine_at(cell_x, cell_y)
                if spot is None:
                    continue
                left, row, length = spot
                plan: dict[tuple[int, int], int] = {}
                for dx in range(length):
                    x = left + dx
                    plan[x, row + 1] = ids["oak_planks"]
                    for lift in (0, 1, 2):
                        plan[x, row - lift] = AIR
                    if dx % MINE_BEAM_EVERY == 0:
                        plan[x, row - 2] = ids["oak_planks"]
                    if dx % MINE_TORCH_EVERY == MINE_TORCH_EVERY // 2:
                        plan[x, row] = ids["torch"]
                plan[left + length - 1, row] = ids["treasure_chest"]
                for (x, y), block in plan.items():
                    lx, ly = x - x0, y - y0
                    if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
                        blocks[ly, lx] = block

    def nearest_mine(self, column: int, row: int) -> tuple[int, int]:
        """Find the chest at the end of the mineshaft closest to a tile.

        Returns:
            tuple[int, int]: The tile of its treasure chest.

        Raises:
            LookupError: No mineshaft is anywhere near.

        """
        best: tuple[int, int] | None = None
        best_distance = 0
        cx, cy = column // MINE_CELL[0], row // MINE_CELL[1]
        for ring in range(1, 40):
            for cell_x in range(cx - ring, cx + ring + 1):
                for cell_y in range(cy - ring, cy + ring + 1):
                    spot = self._mine_at(cell_x, cell_y)
                    if spot is None:
                        continue
                    chest = (spot[0] + spot[2] - 1, spot[1])
                    distance = abs(chest[0] - column) + abs(chest[1] - row)
                    if best is None or distance < best_distance:
                        best, best_distance = chest, distance
            if best is not None and best_distance <= ring * MINE_CELL[1]:
                return best
        msg = "no mineshaft"
        raise LookupError(msg)

    def _crystals(
        self, blocks: np.ndarray, columns: np.ndarray, rows: np.ndarray
    ) -> None:
        """Grow glowing crystals from the floors and ceilings of caves."""
        stone = self._ids["stone"]
        air = blocks == AIR
        held = np.zeros_like(air)
        held[1:] |= blocks[:-1] == stone
        held[:-1] |= blocks[1:] == stone
        deep = rows[:, None] >= BASE + CAVE_FROM + 2
        luck = unit(
            hash2(self._salts["crystal"], columns[None, :], rows[:, None])
        )
        blocks[air & held & deep & (luck < CRYSTAL_CHANCE)] = self._ids[
            "glow_crystal"
        ]

    def _stalactites(
        self, blocks: np.ndarray, columns: np.ndarray, rows: np.ndarray
    ) -> None:
        """Hang stone points from cave ceilings, never closing a passage."""
        air = blocks == AIR
        ceiling = np.zeros_like(air)
        ceiling[1:] = air[1:] & (blocks[:-1] == self._ids["stone"])
        room = np.zeros_like(air)  # three or more tiles of air below
        room[:-3] = air[1:-2] & air[2:-1] & air[3:]
        longer = np.zeros_like(air)  # four tiles below
        longer[:-4] = room[:-4] & air[4:]
        deep = rows[:, None] >= BASE + CAVE_FROM + 2
        luck = unit(
            hash2(self._salts["stalactite"], columns[None, :], rows[:, None])
        )
        first = ceiling & room & deep & (luck < STALACTITE_CHANCE)
        second = np.zeros_like(first)
        second[1:] = (
            first[:-1] & longer[1:] & (luck[1:] < STALACTITE_CHANCE / 2)
        )
        stone = self._ids["stone"]
        blocks[first] = stone
        blocks[second & (blocks == AIR)] = stone

    def _mushrooms(
        self, blocks: np.ndarray, columns: np.ndarray, rows: np.ndarray
    ) -> None:
        """Sprout mushrooms on cave floors, never under a crystal."""
        air = blocks == AIR
        floor = np.zeros_like(air)
        floor[:-1] = blocks[1:] == self._ids["stone"]
        deep = rows[:, None] >= BASE + CAVE_FROM + 2
        luck = unit(
            hash2(self._salts["mushroom"], columns[None, :], rows[:, None])
        )
        # A crystal may hang on the ceiling right above: leave that tile
        # free, whichever chunk the crystal is in.
        crystal = unit(
            hash2(self._salts["crystal"], columns[None, :], rows[:, None] - 1)
        )
        sprout = air & floor & deep & (luck < MUSHROOM_CHANCE)
        blocks[sprout & (crystal >= CRYSTAL_CHANCE)] = self._ids["mushroom"]

    def _freeze(
        self, blocks: np.ndarray, rows: np.ndarray, names: list[str]
    ) -> None:
        """Cover lakes in the tundra with a skin of ice."""
        if not rows[0] <= WATER_LEVEL <= rows[-1]:
            return
        cold = np.array([name == "tundra" for name in names])
        top = blocks[WATER_LEVEL - rows[0]]
        top[cold & (top == self._ids["water"])] = self._ids["ice"]

    def _aquifer(
        self, blocks: np.ndarray, columns: np.ndarray, rows: np.ndarray
    ) -> None:
        """Flood the caves under a wavy level, deep in the ground."""
        base, swing, wave = AQUIFER
        level = base + swing * noise1(self._salts["aquifer"], columns, wave)
        wet = (rows[:, None] >= np.round(level)[None, :]) & (blocks == AIR)
        wet &= (rows[:, None] >= BASE + CAVE_FROM + 4) & (
            rows[:, None] < BOTTOM
        )
        blocks[wet] = self._ids["water"]

    def _flood(
        self,
        blocks: np.ndarray,
        rows: np.ndarray,
        heights: np.ndarray,
    ) -> None:
        """Fill valleys with water over a sandy bed."""
        wet = heights > WATER_LEVEL - 1
        if not wet.any():
            return
        ids = self._ids
        depth = rows[:, None] - heights[None, :]
        bed = wet[None, :] & (depth >= 0) & (depth < BED_ROWS)
        soil = np.isin(
            blocks, (ids["dirt"], ids["grass"], ids["jungle_grass"])
        )
        blocks[bed & soil] = ids["sand"]
        lake = (
            (heights > WATER_LEVEL)[None, :]
            & (rows[:, None] >= WATER_LEVEL)
            & (depth < 0)
            & (blocks == AIR)
        )
        blocks[lake] = ids["water"]

    def is_land(self, column: int, room: int, shore: int) -> bool:
        """Tell whether a column and its neighbours are dry land.

        The column and `room` columns on each side must stand at least
        `shore` rows above the water.

        Returns:
            bool: True for dry land.

        """
        return all(
            self.surface(column + d) <= WATER_LEVEL - shore
            for d in range(-room, room + 1)
        )

    def dry_column(self, near: int, *, reach: int = 4000) -> int:
        """Find the closest column that is dry land to start on.

        Dry land with room on both sides and no beach is preferred, up to
        `SPAWN_REACH` columns away; failing that any dry column with dry
        neighbours will do.

        Returns:
            int: `near` if it is good land, else the nearest good column.

        """
        for room, shore, limit in (
            (SPAWN_ROOM, SPAWN_SHORE, SPAWN_REACH),
            (2, 1, reach),
        ):
            for step in range(limit):
                for column in (near + step, near - step):
                    if self.is_land(column, room, shore):
                        return column
        return near

    def _cling_variants(self, chunk: Chunk) -> None:
        """Turn clinging blocks (crystals) without a floor upside down."""
        clinging = self._clings[chunk.blocks]
        if not clinging.any():
            return
        floor = np.ones_like(clinging)
        floor[:-1] = self.blocks.solid[chunk.blocks[1:]]
        chunk.variants[clinging] = (~floor[clinging]).astype(np.uint8)

    def _variants(self, chunk: Chunk, x0: int, y0: int) -> None:
        """Give tiles with several textures a random one."""
        counts = self._textures
        extra = counts[chunk.blocks] > 1
        if not extra.any():
            return
        ys, xs = np.nonzero(extra)
        bits = hash2(self._salts["plant"] + 5, xs + x0, ys + y0)
        chunk.variants[ys, xs] = (
            bits % counts[chunk.blocks[ys, xs]].astype(np.uint64)
        ).astype(np.uint8)

    def _ground(
        self,
        columns: np.ndarray,
        rows: np.ndarray,
        heights: np.ndarray,
        names: list[str],
    ) -> np.ndarray:
        """Lay out dirt, stone, caves and pockets for a chunk's tiles."""  # ruff: ignore[docstring-missing-returns]
        ids = self._ids
        depth = rows[:, None] - heights[None, :]
        out = np.zeros((len(rows), len(columns)), dtype=np.uint16)
        solid = (depth >= 0) & (rows[:, None] < BOTTOM)
        dirt_rows = DIRT_ROWS + np.round(
            2.0 * noise1(self._salts["dirt"], columns, 20.0)
        ).astype(np.int64)
        grid_x = np.broadcast_to(columns[None, :], depth.shape)
        grid_y = np.broadcast_to(rows[:, None], depth.shape)
        is_dirt = depth < dirt_rows[None, :]
        stone_in_dirt = (
            noise2(self._salts["pocket_stone"], grid_x, grid_y, POCKET[0])
            > POCKET[1]
        )
        dirt_in_stone = (
            noise2(self._salts["pocket_dirt"], grid_x, grid_y, POCKET[0])
            > POCKET[1]
        ) & (depth > DIRT_ROWS + 3)
        is_dirt = (is_dirt & ~(stone_in_dirt & (depth > 2))) | dirt_in_stone  # ruff: ignore[magic-value-comparison]
        out[solid & is_dirt] = ids["dirt"]
        out[solid & ~is_dirt] = ids["stone"]
        gravel = (
            noise2(self._salts["pocket_gravel"], grid_x, grid_y, POCKET[0])
            > POCKET[1]
        ) & (depth > GRAVEL_DEPTH)
        out[gravel & (out == ids["stone"])] = ids["gravel"]
        for index, name in enumerate(names):
            biome = BIOMES[name]
            column = depth[:, index]
            if biome.depth:
                out[(column >= 0) & (column < biome.depth), index] = ids[
                    biome.body
                ]
            if biome.base is not None:
                low = biome.depth
                out[
                    solid[:, index]
                    & (column >= low)
                    & (column < low + BASE_ROWS),
                    index,
                ] = ids[biome.base]
            top = biome.top
            if (
                self.version >= 2  # ruff: ignore[magic-value-comparison]
                and top in SOIL_TOPS
                and top != "mud"
                and WATER_LEVEL - BEACH_ROWS
                <= int(heights[index])
                < WATER_LEVEL
            ):
                top = "sand"
                out[(column >= 0) & (column < 2), index] = ids["sand"]  # ruff: ignore[magic-value-comparison]
            if self._snowy_peak(name, int(heights[index])):
                top = "snow"
            out[column == 0, index] = ids[top]
        if self.version >= SNOW_VERSION:
            self._lay_snow(out, depth, columns, heights, names)
        self._carve(out, grid_x, grid_y, depth)
        if self.version >= 2:  # ruff: ignore[magic-value-comparison]
            self._line_caves(out, names, grid_x, grid_y, depth)
        return out

    def _snowy_peak(self, biome: str, height: int) -> bool:
        """Tell whether a column of a biome is a mountain top under snow.

        Returns:
            bool: True above the snow line of the mountains.

        """
        return (
            biome == "mountains"
            and self.version >= 2  # ruff: ignore[magic-value-comparison]
            and height <= BASE - SNOW_LINE
        )

    def _lay_snow(
        self,
        out: np.ndarray,
        depth: np.ndarray,
        columns: np.ndarray,
        heights: np.ndarray,
        names: list[str],
    ) -> None:
        """Put snow blocks under the surface of the tundra and snowy peaks."""
        rows = self._snow_rows(columns)
        snow = self._ids["snow"]
        for index, name in enumerate(names):
            if name == "tundra" or self._snowy_peak(name, int(heights[index])):
                column = depth[:, index]
                out[(column >= 1) & (column < rows[index]), index] = snow

    def _line_caves(
        self,
        out: np.ndarray,
        names: list[str],
        grid_x: np.ndarray,
        grid_y: np.ndarray,
        depth: np.ndarray,
    ) -> None:
        """Coat the walls of big caves: ice, moss-like grass or mud."""
        wave, level, below = CAVERN_V2
        edge = noise2(self._salts["cavern"], grid_x, grid_y, wave)
        wall = (
            (edge > level - LINING_WIDTH) & (edge <= level) & (depth > below)
        )
        stone = out == self._ids["stone"]
        for index, name in enumerate(names):
            lining = CAVE_LINING.get(name)
            if lining is not None:
                out[wall[:, index] & stone[:, index], index] = self._ids[
                    lining
                ]

    def _carve(
        self,
        out: np.ndarray,
        grid_x: np.ndarray,
        grid_y: np.ndarray,
        depth: np.ndarray,
    ) -> None:
        """Open tunnels and caverns in the ground."""
        cave = np.zeros(out.shape, dtype=bool)
        tunnels = TUNNELS if self.version < 2 else TUNNELS_V2  # ruff: ignore[magic-value-comparison]
        for index, (wavelength, width) in enumerate(tunnels):
            line = noise2(
                self._salts[f"tunnel{index}"], grid_x, grid_y, wavelength
            )
            cave |= np.abs(line) < width
        wave, level, below = CAVERN if self.version < 2 else CAVERN_V2  # ruff: ignore[magic-value-comparison]
        cave |= (
            noise2(self._salts["cavern"], grid_x, grid_y, wave) > level
        ) & (depth > below)
        if self.version >= 2:  # ruff: ignore[magic-value-comparison]
            reach, high, deep, squash = GRAND
            cave |= (
                noise2(self._salts["grand"], grid_x, grid_y * squash, reach)
                > high
            ) & (depth > deep)
        allowed = (depth >= CAVE_FROM) & (grid_y < BOTTOM - CAVE_FLOOR)
        out[cave & allowed] = AIR
        self._carve_ravines(out, grid_x, grid_y, depth)

    def _carve_ravines(
        self,
        out: np.ndarray,
        grid_x: np.ndarray,
        grid_y: np.ndarray,
        depth: np.ndarray,
    ) -> None:
        """Split the ground open where the ravine noise is high."""
        columns = grid_x[0]
        ravine_depth = self._ravine_depth(columns)
        narrow = RAVINE_LEVEL + (1.0 - RAVINE_LEVEL) * RAVINE_TAPER * (
            depth / ravine_depth[None, :]
        )
        crack = self._ravine_noise(columns)[None, :] > narrow
        surface = grid_y - depth
        crack &= (depth >= 0) & (depth < ravine_depth[None, :])
        crack &= surface <= WATER_LEVEL - 3
        crack &= (np.abs(grid_x) > RAVINE_SPAWN) & (grid_y < BOTTOM - 4)
        out[crack] = AIR

    def _ravine_noise(self, columns: np.ndarray) -> np.ndarray:
        """Find how far each column is into a ravine, 1 being the middle.

        Returns:
            np.ndarray: Float values; high ones are inside a ravine.

        """
        return noise1(self._salts["ravine"], columns, RAVINE_WAVE)

    def _ravine_depth(self, columns: np.ndarray) -> np.ndarray:
        """Find how deep the ravines cut into the ground at each column.

        Returns:
            np.ndarray: Rows, at least `RAVINE_DEPTH[0]`.

        """
        low, high = RAVINE_DEPTH
        swing = 0.5 + 0.5 * noise1(self._salts["ravine_depth"], columns, 25.0)
        return low + (high - low) * np.clip(swing, 0.0, 1.0)

    def ravine_at(self, column: int) -> bool:
        """Whether the ground is cut open by a ravine at a column.

        Returns:
            bool: True at the top of a ravine.

        """
        if abs(column) <= RAVINE_SPAWN:
            return False
        value = self._ravine_noise(np.array([column]))[0]
        return bool(
            value > RAVINE_LEVEL and self.surface(column) <= WATER_LEVEL - 3
        )

    def _ore_into(self, blocks: np.ndarray, x0: int, y0: int) -> None:
        stone = self._ids["stone"]
        for x, y, name in self._ore_veins(x0, y0):
            lx, ly = x - x0, y - y0
            if (
                0 <= lx < CHUNK_SIZE
                and 0 <= ly < CHUNK_SIZE
                and blocks[ly, lx] == stone
            ):
                blocks[ly, lx] = self._ids[name]

    def _decorate(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
        self,
        blocks: np.ndarray,
        columns: np.ndarray,
        heights: np.ndarray,
        names: list[str],
        x0: int,
        y0: int,
    ) -> None:
        """Put trees and everything that grows or lies on the surface.

        The order is fixed and every tile is claimed once: trees first, then
        one thing per column of ground (see `_candidates`). A building keeps
        its columns clear, a tree keeps its tiles and the tile above a
        plant, and what is left must rest on the ground it is made for.
        """
        built = self._built_columns(x0)
        taken = self._trees(blocks, built, x0, y0)
        spots = []
        for index, name in enumerate(names):
            ground = int(heights[index])
            wet = ground > WATER_LEVEL  # a lake: lilies float on top
            row = WATER_LEVEL if wet else ground
            if int(columns[index]) not in built and (
                y0 < row < y0 + CHUNK_SIZE + MAX_STACK
            ):
                spots.append((index, name, ground, row, wet))
        if not spots:
            self._drifts(blocks, columns, heights, names, y0)
            return
        rest = self._resting(blocks, columns, heights, names, y0)
        for index, name, ground, row, wet in spots:
            x = int(columns[index])
            below = self._ids["water"] if wet else int(rest[index])
            if self.ravine_at(x):
                continue
            for stack in self._candidates(x, ground, name, wet=wet):
                ids = [self._ids[block] for block in stack]
                if not self._rests_on(ids[0], below) or any(
                    (x, row - 1 - up) in taken for up in range(len(ids) + 1)
                ):
                    continue
                for up, block in enumerate(ids, 1):
                    ly = row - up - y0
                    if 0 <= ly < CHUNK_SIZE:
                        blocks[ly, index] = block
                break
        self._drifts(blocks, columns, heights, names, y0)

    def _trees(
        self, blocks: np.ndarray, built: set[int], x0: int, y0: int
    ) -> set[tuple[int, int]]:
        """Grow the trees whose trunks stand on a chunk or just beside it.

        Returns:
            set[tuple[int, int]]: Every tile (column, row) a tree takes up,
            in or out of the chunk, so nothing else is put there or under it.

        """
        left, right = x0 - TREE_REACH, x0 + CHUNK_SIZE + TREE_REACH
        taken: set[tuple[int, int]] = set()
        for trunk, ground, wood in self._trees_near(left, right):
            if trunk in built:
                continue
            for dx, dy, block in self._shape(wood):
                x, y = trunk + dx, ground - 1 + dy
                taken.add((x, y))
                lx, ly = x - x0, y - y0
                if (
                    0 <= lx < CHUNK_SIZE
                    and 0 <= ly < CHUNK_SIZE
                    and blocks[ly, lx] == AIR
                ):
                    blocks[ly, lx] = block
        return taken

    def _snow_rows(self, columns: np.ndarray) -> np.ndarray:
        """Find how many rows of snow lie under the surface of each column.

        Returns:
            np.ndarray: Whole numbers within `SNOW_ROWS`.

        """
        low, high = SNOW_ROWS
        swing = noise1(self._salts["snow_depth"], columns, SNOW_WAVE)
        return np.round((low + high) / 2 + (high - low) / 2 * swing).astype(
            np.int64
        )

    def _drifts(
        self,
        blocks: np.ndarray,
        columns: np.ndarray,
        heights: np.ndarray,
        names: list[str],
        y0: int,
    ) -> None:
        """Pile snow on the ground of the tundra and on snowy peaks.

        Drifts are runs of columns one or two blocks high that only fill
        free air, so trees and plants keep their place.
        """
        if self.version < SNOW_VERSION:
            return
        snow = self._ids["snow"]
        swell = noise1(self._salts["drift"], columns, DRIFT_WAVE)
        for index, name in enumerate(names):
            ground = int(heights[index])
            if name not in DRIFT_BIOMES and not (
                name == "mountains" and ground <= BASE - SNOW_LINE
            ):
                continue
            if self.ravine_at(int(columns[index])):
                continue
            height = (
                2
                if swell[index] > DRIFT_TALL
                else int(swell[index] > DRIFT_LEVEL)
            )
            for lift in range(1, height + 1):
                ly = ground - lift - y0
                if 0 <= ly < CHUNK_SIZE and blocks[ly, index] == AIR:
                    blocks[ly, index] = snow
                else:
                    break

    def _resting(
        self,
        blocks: np.ndarray,
        columns: np.ndarray,
        heights: np.ndarray,
        names: list[str],
        y0: int,
    ) -> np.ndarray:
        """Find the surface tile of each column, which decorations rest on.

        The tile may lie in the chunk below, which is not made here: it is
        worked out again from the land alone, the way the chunk would.

        Returns:
            np.ndarray: The block ids, 0 where the surface is out of reach.

        """
        ground = heights - y0
        rest = np.zeros(len(columns), dtype=np.uint16)
        inside = np.nonzero((ground >= 0) & (ground < CHUNK_SIZE))[0]
        rest[inside] = blocks[ground[inside], inside]
        beyond = np.nonzero(
            (ground >= CHUNK_SIZE) & (ground < CHUNK_SIZE + MAX_STACK)
        )[0]
        if len(beyond):
            rows = np.arange(y0 + CHUNK_SIZE, y0 + CHUNK_SIZE + MAX_STACK)
            tiles = self._ground(columns, rows, heights, names)
            self._flood(tiles, rows, heights)
            rest[beyond] = tiles[ground[beyond] - CHUNK_SIZE, beyond]
        return rest

    def _rests_on(self, block: int, below: int) -> bool:
        """Tell whether a decoration may stand on a tile.

        Returns:
            bool: True if the block grows on that ground (a plant), or the
            ground is solid (a rock or a log).

        """
        grows = self._grows.get(block)
        if grows is None:
            return bool(self.blocks.solid[below])
        return below in grows

    def _candidates(
        self, x: int, ground: int, biome: str, *, wet: bool
    ) -> Iterator[list[str]]:
        """List what a column of ground may carry, most wanted first.

        Rocks and logs come before plants and take the column, so that a
        plant is never covered and nothing is stacked on top of one.

        Yields:
            list[str]: Block names from the ground upwards.

        """
        if wet:
            if (
                self.version >= EXTRAS_VERSION
                and biome == "swamp"
                and self._luck(x) < LILY_CHANCE
            ):
                yield ["lily_pad"]
            return
        if self.version >= EXTRAS_VERSION:
            yield from self._rocks(x, ground, biome)
        yield from self._flat(x, ground, biome)
        yield from self._plants(x, biome)
        if self.version >= EXTRAS_VERSION:
            yield from self._wild(x, ground, biome)

    def _luck(self, x: int) -> float:
        """Draw the number that column `x` rolls its decoration chances on.

        Returns:
            float: A number in `[0, 1)`.

        """
        return (int(hash2(self._salts["decor"], x, 0)) & 0xFFFF) / 65536

    def _rocks(self, x: int, ground: int, biome: str) -> Iterator[list[str]]:
        """Yield the boulders, fallen logs and small rocks of a column.

        Yields:
            list[str]: Block names from the ground upwards.

        """
        if biome == "mountains":
            lift = self._heap(x, BOULDER_CHANCE, 3)
            if lift:
                yield ["stone"] * lift
        elif biome in LOG_CHANCE:
            if self._log_at(x, ground, biome):
                yield [self._log_wood(x)]
            lift = self._heap(x, STONE_HEAP_CHANCE[biome], 2)
            if lift and ground < WATER_LEVEL - BEACH_ROWS:
                yield ["cobblestone"] * lift

    def _flat(self, x: int, ground: int, biome: str) -> Iterator[list[str]]:
        """Yield the dead bush or cactus of a column of dry desert sand.

        Yields:
            list[str]: Block names from the ground upwards.

        """
        top = BIOMES[biome].top
        if top not in FLAT_TOPS or ground > WATER_LEVEL - 1:
            return
        bits = int(hash2(self._salts["cactus"], x, 0))
        if top == "sand" and (bits & 0xFFFF) < CACTUS_CHANCE * 65536:
            yield ["cactus"] * (1 + (bits >> 16) % 3)
        elif ((bits >> 16) & 0xFFFF) < BUSH_CHANCE * 65536:
            yield ["dead_bush"]

    def _plants(self, x: int, biome: str) -> Iterator[list[str]]:
        """Yield the flower or tall grass a column of soil may have.

        Yields:
            list[str]: Block names from the ground upwards.

        """
        if BIOMES[biome].top not in SOIL_TOPS:
            return
        cell, offset = divmod(x, FLOWER_CELL)
        bits = int(hash2(self._salts["flower"], cell, 0))
        chance = self._flower_chance(biome)
        if (
            self.version >= EXTRAS_VERSION
            and biome == "plains"
            and self._patch("meadow", x, MEADOW_WAVE) > MEADOW_LEVEL
        ):
            chance = MEADOW_FLOWERS
        if (
            unit(np.asarray(bits & 0xFFFF))[()] * 65536 < (chance * 65536)
            and offset <= (bits >> 16) % 3
        ):
            yield [FLOWERS[(bits >> 20) % len(FLOWERS)]]
        elif (
            int(hash2(self._salts["plant"], x, 0)) & 0xFFFF
        ) < self._grass_chance(biome) * 65536:
            yield ["tall_grass"]

    def _wild(self, x: int, ground: int, biome: str) -> Iterator[list[str]]:
        """Yield the ferns of the jungle and the cattails of the swamp.

        Yields:
            list[str]: Block names from the ground upwards.

        """
        luck = self._luck(x)
        if biome == "jungle" and luck < FERN_CHANCE and ground < WATER_LEVEL:
            yield ["fern"]
        elif (
            biome == "swamp"
            and luck < CATTAIL_CHANCE
            and ground >= WATER_LEVEL - 2
        ):
            yield ["cattail"]

    def _grass_chance(self, biome: str) -> float:
        """Chance that a bare soil column of a biome has tall grass.

        Returns:
            float: The chance, 0 to 1.

        """
        if self.version < 2:  # ruff: ignore[magic-value-comparison]
            return GRASS_CHANCE
        return GRASS_BY_BIOME.get(biome, GRASS_CHANCE)

    def _flower_chance(self, biome: str) -> float:
        """Chance that a cell of columns in a biome starts a flower patch.

        Returns:
            float: The chance, 0 to 1.

        """
        if self.version < 2:  # ruff: ignore[magic-value-comparison]
            return FLOWER_CHANCE
        return FLOWERS_BY_BIOME.get(biome, FLOWER_CHANCE)

    def _heap(self, x: int, chance: float, height: int) -> int:
        """Tell how many blocks a rock heap piles up on a column.

        Returns:
            int: 0 where there is none, else up to `height`: tall in the
            middle of the heap, 1 at its sides.

        """
        cell = x // BOULDER_CELL
        bits = int(hash2(self._salts["boulder"], cell, 0))
        if (bits & 0xFFFF) / 65536 >= chance:
            return 0
        centre = cell * BOULDER_CELL + 1 + (bits >> 16) % (BOULDER_CELL - 2)
        return max(0, height - 2 * abs(x - centre))

    def _log_wood(self, x: int) -> str:
        """Pick the wood of the fallen log at a column.

        Returns:
            str: The name of the log block.

        """
        bits = int(hash2(self._salts["decor"], x // LOG_CELL, 7))
        return "birch_log" if bits >> 28 & 1 else "oak_log"

    def _log_at(self, x: int, ground: int, biome: str) -> bool:
        """Tell whether a fallen log, on level ground, covers a column.

        Returns:
            bool: True if this column is part of one.

        """
        cell = x // LOG_CELL
        bits = int(hash2(self._salts["decor"], cell, 7))
        if (bits & 0xFFFF) / 65536 >= LOG_CHANCE[biome]:
            return False
        shortest, longest = LOG_LENGTH
        length = shortest + (bits >> 20) % (longest - shortest + 1)
        start = cell * LOG_CELL + 1 + (bits >> 16) % (LOG_CELL - length - 2)
        if (
            not start <= x < start + length
            or ground >= WATER_LEVEL - BEACH_ROWS
        ):
            return False
        heights = [self.surface(c) for c in range(start, start + length)]
        return max(heights) - min(heights) <= 1

    def spawn_column(self) -> int:  # ruff: ignore[no-self-use]
        """Column where players start: the middle of the home plains.

        Returns:
            int: Column 0.

        """
        return 0
