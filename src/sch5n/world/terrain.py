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
from sch5n.game.mining import MOUNT_FLOOR, MOUNT_LEFT, MOUNT_RIGHT
from sch5n.game.plants import ACACIA, TREES, VARIANTS, grown, tree_tiles
from sch5n.world import cavelife, strata
from sch5n.world.anchors import Anchors
from sch5n.world.biomes import (
    BASE_ROWS,
    BIOMES,
    CLIMATE,
    CLIMATE_STEP,
    LEGACY_BIOMES,
    SNOW_LINE,
    TREE_GAP,
)
from sch5n.world.caves import CAVE_COAT, DRY_BIOMES, MARGIN, Caves
from sch5n.world.noise import (
    hash2,
    hash_int,
    noise1,
    noise1_at,
    noise2,
    unit,
)
from sch5n.world.tilemap import CHUNK_SIZE, FLOOR_BLOCK, Chunk
from sch5n.world.vaults import Dice, VaultDesign, design_vault, walls_around

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.game.content import BlockRegistry
    from sch5n.world.biomes import Biome

TERRAIN_VERSION = 31
"""Bumped when the generator changes, so old worlds can keep theirs: a saved
world remembers the version it was made with (1 when it says nothing).
Version 3 adds the background walls underground. Version 4 lays real snow
under the snowy grass of the tundra and on mountain peaks, and piles drifts
of it on top. Version 5 closes the bottom of the world with a layer of
unbreakable deep basalt. Version 6 shapes the badlands into uneven mesas,
blends the ground of neighbouring biomes into each other and makes buried
vaults rarer, darker and more varied. Version 7 erodes the mesas: scree
slopes at the foot of their cliffs, worn rims and tops that rise and fall a
little; and the layers under the surface vary in thickness and thicken under
the edge of high ground, so they never meet the stone in a straight line;
lakes in the badlands lie in shelving basins instead of boxes; woods and
plains no longer carry stray pillars of cobblestone; and every tree grows a
shape of its own (`SHAPED_TREES_VERSION`). Version 8 digs new caves
(`sch5n.world.caves`): big caverns with pillars and ledges, linked by
passages and reached from cave mouths at the surface, with lakes, moss,
stalactites, mushrooms and glow vines, and ore along their walls. Version 11
keeps each biome's own rock far below the surface (`sch5n.world.strata`).
Version 12 stops stray tiles: no tree is left without its trunk beside a
building, and no block floats alone in a cave or at the lip of a cave mouth.
Version 13 ties rock the caves cut off back to the ground
(`sch5n.world.anchors`). Version 14 gives the deep caves a backdrop of the
biome's own walls. Version 15 leaves no sand or gravel hanging over a cave
mouth. Version 16 tidies what is built and where water lies: huts hang their
torch on a wall, every generated torch leans on what holds it, the tundra
shrine is whole, no mineshaft runs through a vault, no single tile of water
lies alone in a dip, and the spawn point is on level ground. Version 25 hangs
a background wall behind the rooms of huts and shrines. Version 26 keeps
the cattails of swamp caves within a few rows of their lake. Version 27
lets the spawn point stand on uneven ground when no level ground has a tree
in reach (the land itself is unchanged). Version 28 walls the tile of a cave
under a thin roof that the top rows without a wall had left bare
(`SEALED_VERSION`). Version 29 sets a hut level with the ground outside its
door (`DOORSTEP_VERSION`) and hangs no cave vine or stalactite from a lone
tile of rock that was cleared (`LONE_ROCK_VERSION`). Version 30 keeps the
small mass of rock that a cave lake lies on (`LAKEBED_VERSION`). Version 31
makes the layers under the surface uneven: each boundary wanders on its own,
and lenses of dirt, stone, sand and sandstone cross them (`LAYERS_VERSION`)."""
POLISH_VERSION = 6
"""First terrain version with uneven mesas, blended biome borders and the
new vaults."""
ERODE_VERSION = 7
"""First terrain version with eroded mesas and uneven layers underground."""
BARE_GRASS_VERSION = 7
"""First terrain version without heaps of cobblestone on woods and plains:
cobblestone is what a pickaxe makes of stone, and lying on the grass it
looked like a stray pillar."""
ACACIA_VERSION = 3
"""First terrain version with acacia wood: before, the flat crowns of the
dry lands were made of oak."""
SNOW_VERSION = 4
"""First terrain version with snow blocks and drifts."""
SHAPED_TREES_VERSION = 7
"""First terrain version whose trees each have a shape of their own."""
CAVES_VERSION = 8
"""First terrain version with caverns, cave mouths, cave lakes, decorated
caves and ore along cave walls, instead of the noise caves, the flooded
depths and the layer of lava."""
TIDY_TREES_VERSION = 9
"""First terrain version whose birches grow no side branches and whose
fallen logs and plants keep a column clear of a tree's base."""
BEAMS_VERSION = 10
"""First terrain version whose mineshaft beams are only set where solid
ground is above them, so none hangs in a cave."""
DEEP_VERSION = 11
"""First terrain version whose biomes keep their own rock deep underground:
sandstone and sand under the deserts, banded rock under the badlands, ice in
the tundra, mud in the swamp and the jungle, and pockets of gravel and moss
in the woods; with the caves' floors and rock to match."""
TIDIER_VERSION = 12
"""First terrain version that grows no tree crown without its trunk beside a
building, and clears single blocks that touch nothing (a lone block of turf
at the lip of a cave mouth, an island of stone in a cave)."""
ANCHOR_VERSION = 13
"""First terrain version that leaves no mass of rock cut clear of the ground
by caves: small ones are cleared and others are joined to the land by a plug
or a pillar."""
WALLS_VERSION = 14
"""First terrain version with patches of each biome's own wall deep down,
where the stone wall was the same under every land."""
SETTLED_VERSION = 15
"""First terrain version whose sand and gravel never hang over a cave: near
the surface the loose tile over open air turns into the rock beside it."""
MOUNTS_KEPT = 4096
"""Torches of buildings remembered before starting over."""
STRUCTURES_VERSION = 16
"""First terrain version whose huts hang their torch on a wall, whose torches
all lean on what holds them (they were given a random picture), whose tundra
shrine is one piece, whose mineshafts leave the vaults alone, with no single
tile of water alone in a dip and a spawn point on level ground."""
SHORES_VERSION = 17
"""First terrain version whose cattails stand only within `CATTAIL_REACH`
columns of water: they were put on any swamp mud near the water level, also
well away from the nearest pond."""
CLUSTER_VERSION = 18
"""First terrain version whose plants, flowers, bushes, cacti, ferns, cattails
and fallen logs come in clusters with bare stretches between them
(`Terrain.lush`), where every column rolled the same chance, so the
decoration lay evenly spread; and whose flower patches share a species
across a stretch of land."""
MOUTHS_VERSION = 19
"""First terrain version with no background wall in the open air of a cave
mouth or a ravine: the wall began 3 rows under the unbroken ground line, so
where a mouth or ravine cut through that line the wall stood in the sky, a
flat topped patch (or a stair of them along a cliff) stuck onto a hillside.
A wall now begins where the column is closed over again."""
VARIETY_VERSION = 20
"""First terrain version with small rocks in every biome (of the biome's own
stone, mossy where it is damp), heaps of different widths, heights and
peaks, fallen logs of the biome's own wood, in different lengths and
sometimes piled, and dead bushes and ferns in patches of one to three,
where only the mountains had boulders of one shape, only plains and forest
logs of two woods and every bush stood alone."""
WHOLE_VERSION = 21
"""First terrain version whose rock heaps and fallen logs are whole: a heap
belongs to one biome (the one at its cell's centre, so the two sides of a
border no longer each roll a heap of their own) and it is left out where a
tree's crown, and not only its trunk, would take a column of it. Before, a
column that lost out left a single stone standing alone."""
RAGGED_VERSION = 22
"""First terrain version whose background walls end raggedly: where the wall
of a roofed column meets a column that is open (a cliff face, a cave mouth, a
step in the ground), the wall's top steps down over a few columns, each by
a different amount, instead of ending in one straight vertical edge."""
SEALED_VERSION = 28
"""First terrain version that gives a wall back to a lone tile of cave air
under the roof of a cave mouth's first rows: walls start `WALL_DEPTH` rows
under the ground, so a cave cut into that band, with a roof of one or two
rows, showed the backdrop in a single tile that every neighbour had a wall
behind (a hole in the wall at the lip of a mouth)."""
DOORSTEP_VERSION = 29
"""First terrain version whose huts stand level with the ground outside their
door: the floor took the highest ground under the hut only, so where the
ground rose by a tile or more at the door the doorway opened into earth (one
hut in ten), and the hut's wall above the door, a tile higher, kept a player
out who stood on that ground."""
LONE_ROCK_VERSION = 29
"""First terrain version that decorates a cave without counting the lone tiles
of rock that the ground clears (`Terrain._strays`): a vine, a stalactite or a
crystal planned on such a tile hung in the air."""
LAKEBED_VERSION = 30
"""First terrain version that leaves standing the small mass of rock (under
24 tiles, which `Anchors` clears) that a cave lake lies on or against: where a
passage cut the floor of a lake down to such a slab, the slab went and the
lake hung over a hole, running down on the first tick."""
LAYERS_VERSION = 31
"""First terrain version whose layers under the surface (the top material,
the dirt or the biome's `base` under it, the stone and the deep rock) no
longer lie as even stripes that follow the surface: each boundary swings on
its own with a slow and a quick noise, and flat lenses of one layer reach
into the next (dirt pockets in stone, stone patches reaching up, sand lenses
in sandstone)."""
RAGGED_REACH = 7
"""Columns on each side of a column that the stagger of the walls reaches."""
RAGGED_SLOPES = (2, 5)
"""Fewest and most rows a wall's top drops from one column to the next
towards a column that is open."""
RAGGED_HEIGHT = 18
"""Most rows lower than the unbroken ground line's usual start a wall's
top may be raised to by an open column beside it."""
WOOD_VERSION = 23
"""First terrain version whose spawn point has a tree within `SPAWN_WOOD`
columns: with a lake at the home column the spawn was found a long way off
(in a desert or at the end of a clearing, with no tree in reach for the
first minutes)."""
UNDERGROWTH_VERSION = 24
"""First terrain version whose caves grow what suits their biome (`cavelife`):
cobwebs, bones and dead bushes in the dry lands, ferns and thick vines in the
jungle, cattails and lily pads in the swamp, frozen pools in the tundra."""
ROOMS_VERSION = 25
"""First terrain version whose huts and shrines have a background wall behind
their rooms (planks for huts, the shrine's own material for shrines), so the
sky no longer shows through a roofed room."""
ROOM_WALLS = {
    "snow": "ice_backwall",
    "stone_bricks": "stone_brick_backwall",
    "terracotta": "terracotta_backwall",
    "sandstone": "sandstone_backwall",
    "oak_planks": "plank_backwall",
}
"""Background wall behind the room of a shrine, by what its walls are of."""
DAMP_VERSION = 26
"""First terrain version whose cave cattails stand within `WATER_ROWS` rows
of a lake as well as within `WATER_REACH` columns: any lake in the rows of
their chunk used to do, so some stood twenty rows from the water."""
HILL_WOOD_VERSION = 27
"""First terrain version whose spawn point may stand on uneven ground when
that is the only ground with a tree within `SPAWN_WOOD` columns. Before, about
one world in two hundred started on level ground with no wood in reach (the
trees of a wide plain or tundra stand far apart), and the first minutes had
nothing to chop."""
SPAWN_WOOD = 30
"""Columns on each side of a spawn point that must hold a tree's trunk."""
LUSH_WAVES = (48.0, 14.0)
"""Wavelengths of the coarse and the fine noise a stretch's lushness is made
of."""
LUSH_SWING = 2.0
"""How far the lushness swings from 1 (before it is cut at 0): the share
of a kind of decoration in a stretch goes from nothing to three
times the base chance."""
LUSH_MOST = 3.0
"""Highest multiplier of the chances of a lush stretch."""
FLOWER_REGION = 26
"""Columns of a stretch of land whose flower patches mostly share a species."""
FLOWER_ALIKE = 3
"""Out of four patches in a stretch, how many take the stretch's species."""
ORE_TRIES = 4
"""Other places in its cell a vein may start at, from terrain version 8:
the first one on the wall of a cave wins."""
DEEP_FROM = 8
"""Rows under the surface where the deep rock may start."""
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
VAULT_CELL_V5 = (96, 56)
"""Cell size for vaults from terrain version 5, which are rarer."""
VAULT_PERCENT_V5 = 35
"""Share of cells that hold a vault from terrain version 5. With the larger
cells that is about 7 or 8 vaults per 1000 columns, a third of the 26 or so
that terrain versions before 5 bury."""
VAULT_BOX = (17, 10)
"""Widest and highest outer box any vault shape fits in."""
VAULT_DRAWS = 32
"""Dice a vault design may draw, at most; its cell is hashed with them."""
VAULT_KEEP = 512
"""Most vault designs to keep at hand before starting over."""
VAULT_LIGHT_PERCENT = 12
"""Share of vaults with a dim crystal; it is never beside the chest."""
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
_LUSH_CACHE = 20000
CACHE_KEPT = 4096
"""Most answers a small cache of the land (huts, wells, shrines, region
edges, `is_land`, `dry_column`) keeps; it is emptied past that, and the
answers are worked out again from the seed when asked, the same."""
"""Answers of `Terrain.lush` kept before the cache starts over."""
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
MESA_STEPS = (2, 3, 3, 4, 4, 5, 6, 8)
"""Heights, in rows, a layer of the badland mesas may have (terrain version
5); each layer's height is picked from these by hash, so they vary."""
MESA_LAYERS = 48
"""How many layers of rock are worked out, from the lowest up."""
MESA_FLOOR = -24.0
"""Lift, in rows, where the lowest layer starts."""
MESA_DRIFT = (1.6, 150.0)
"""Rows and wavelength by which the layers rise and sink along the land."""
MESA_EDGE = ((2.2, 27.0), (1.0, 8.0), (0.5, 3.0))
"""Rows and wavelength of the noises that roughen the edge of a step: the
slow one makes some steps wide and some narrow."""
GULLY_WAVE, GULLY_LEVEL, GULLY_DEPTH = 19.0, 0.72, 7.0
"""Wavelength and noise level of erosion gullies, and the most rows a gully
cuts into a mesa."""
GULLY_SHARE = 0.6
"""Share of badlands around a column above which gullies cut into it."""
GULLY_FROM = 2.0
"""Lowest lift, in rows, where a gully may cut."""
TALUS_WIDTH = (0.12, 0.45)
"""Narrowest and widest share of a mesa layer, measured in the height of the
land under it, over which scree piles up at the foot of the cliff above
(terrain version 7). The land climbs slowly in some places and fast in
others, so the slopes differ in width too."""
TALUS_SHARE = (0.25, 0.7)
"""Least and most of a cliff's height that its scree slope covers; the rest
stays a sheer face. Low steps get less of it, so they stay steps."""
TALUS_FROM = (2.0, 6.0)
"""Heights of a step, in rows, from which scree starts to pile up, and at
which it piles up fully."""
TALUS_WAVE = 37.0
"""Wavelength of the noises that vary the scree slopes."""
RIM = (0.12, 1.4)
"""Share of a layer, and most rows, by which the rim of a cliff is worn
down."""
MESA_TOP = ((1.2, 29.0), (0.5, 7.0))
"""Rows and wavelength of the noises that make the tops of mesas rise and
fall a little instead of lying dead flat."""
STRATA = (0.35, 13.0, 0.6, 4.0)
"""Share of a biome's top layer by which its thickness swings, the
wavelength of that swing, and the rows and wavelength of a finer jitter
(terrain version 7)."""
BASE_SWING = (2.0, 17.0)
"""Rows and wavelength by which the layer of a biome's `base` thickens and
thins."""
DIRT_FINE = (1.0, 5.0)
"""Rows and wavelength of a finer noise on the depth of the dirt."""
LAYER_BODY = ((1.4, 57.0), (1.8, 6.0))
"""Share of a biome's top layer, and rows, and the wavelengths by which its
thickness also swings from terrain version 31: a slow noise and a quick one."""
LAYER_DIRT = ((6.0, 53.0), (2.4, 9.0))
"""Rows and wavelength of the slow and the quick noise that vary the depth of
the dirt from terrain version 31."""
LAYER_BASE = ((6.0, 47.0), (2.2, 8.0))
"""The same for the layer of a biome's `base` (sandstone under desert sand)."""
LAYER_DEEP = ((9.0, 61.0), (4.0, 17.0), (2.0, 5.0))
"""Rows and wavelength of the three noises that raise and lower the deep rock
of a biome (`strata.layer`) from terrain version 31."""
BASE_MOST = 12
"""Most rows the layer of a biome's `base` may have from version 31."""
DIRT_LEAST = 2
"""Fewest rows of dirt under the surface from version 31."""
LENS_STONE = (31.0, 3.0, 0.45)
"""Wavelength, vertical squash and noise level of the stone patches that reach
up into the dirt from terrain version 31."""
LENS_DIRT = (37.0, 3.0, 0.5)
"""The same for the pockets of dirt in the stone."""
LENS_BODY = (27.0, 2.5, 0.4)
"""The same for the lenses of a biome's `body` in its `base` (sand in
sandstone), and of the base in the stone below (negative noise)."""
LENS_BASE = (29.0, 2.5, 0.4)
"""The same for the lenses of the `base` that reach up into the `body`."""
LENS_TOP = 2
"""Fewest rows under the surface where a lens reaches up."""
LENS_REACH = 5
"""Rows under the `base` that a lens of it may sink into the stone."""
LENS_DEPTH = 0.012
"""How much the noise level of a dirt pocket rises with each row of depth, so
they thin out down in the stone."""
DRAPE = 5
"""Columns on each side whose ground is averaged to find how deep the
layers under a column reach: under the edge of high ground they sink with
the land beside it, so they drape over cliffs instead of stopping at a
straight line."""
MIX = ((6.0, 11.0), (5.0, 2.0))
"""Columns and wavelength of the two noises that shift where a biome's ground
is taken from, so that borders are ragged and blended (version 5)."""
ALCOVE_PERCENT = 45
"""Share of tall badland cliffs with a hollow under the rim."""
LEDGE_PERCENT = 40
"""Share of tall badland cliffs with a ledge sticking out."""
CLIFF_MIN = 5
"""Fewest rows of drop that a cliff needs to carry an alcove or ledge."""
LEDGE_TOP = 2
"""Rows under a cliff's rim where a ledge may start."""
LEDGE_CLEAR = 5
"""Rows of free space a ledge keeps above the ground beneath it, which is
more than anything that grows there is tall."""
CLIFF_REACH = 5
"""Furthest from a chunk the cliffs that reach into it stand."""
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
LOGS = {
    "forest": (0.8, ("oak_log", "birch_log"), (3, 6)),
    "plains": (0.35, ("oak_log", "birch_log"), (2, 5)),
    "jungle": (0.5, ("jungle_log",), (3, 6)),
    "swamp": (0.4, ("oak_log",), (2, 5)),
    "tundra": (0.3, ("pine_log",), (2, 4)),
}
"""Chance that a cell of `LOG_CELL` columns has a fallen log, the woods it
may be of, and its shortest and longest length, by biome (version 20)."""
LOG_PILE = 0.25
"""Share of the fallen logs that have another log on their middle (those
that lie on level ground, at least three long)."""
ROCK_CELL = 17
"""Columns per cell; each holds at most one small rock heap (version 20)."""
ROCKS = {
    "plains": (0.3, ("stone", "mossy_stone"), 3, 2),
    "forest": (0.5, ("stone", "mossy_stone"), 4, 2),
    "jungle": (0.4, ("stone", "mossy_stone"), 4, 2),
    "swamp": (0.35, ("stone", "mossy_stone"), 3, 2),
    "tundra": (0.3, ("stone", "cobblestone"), 4, 2),
    "mountains": (0.75, ("stone", "cobblestone"), 6, 3),
    "desert": (0.3, ("sandstone", "sandstone"), 4, 2),
    "badlands": (0.5, ("terracotta", "red_sandstone"), 5, 3),
}
"""Chance that a cell has a rock heap, the base and the top block it is made
of (moss only where it is damp) and its widest and tallest, by biome."""
ROCK_SLOPE = 2
"""Most rows the ground may rise and fall under a rock heap."""
BUSH_CELL = 9
"""Columns per cell of dead bushes and ferns (version 20)."""
BUSH_PATCH = 0.3
"""Chance per cell of dry sand that a patch of dead bushes starts in it."""
FERNS = {"forest": 0.14, "plains": 0.05, "swamp": 0.1}
"""Chance per cell that a patch of ferns grows in the biome (version 20)."""
BUSH_WIDTH = 3
"""Most columns in a patch of dead bushes or ferns."""
LOG_PILE_FROM = 4
"""Shortest log that may have another on its middle."""
LOG_PILE_TOP = 2
"""Most logs of the top row of a pile."""
STONE_HEAP_CHANCE = {"forest": 0.35, "plains": 0.2}
"""Chance that a cell of a biome has a small mossy rock (before terrain
version 7)."""
FERN_CHANCE = 0.25
"""Chance per bare jungle column that a fern stands there."""
LILY_CHANCE = 0.3
"""Chance per swamp water column that a lily pad floats there."""
CATTAIL_REACH = 3
"""Columns from the nearest water that a cattail may stand."""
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
SHRINES_TIDY: dict[str, tuple[tuple[str, ...], str]] = {
    "tundra": ((" sssss ", "ssoooss", "sTooCos", "sssssss"), "snow"),
    "swamp": (
        ("  sss  ", "sssssss", "sooToos", "sooCoos", "sssssss"),
        "oak_planks",
    ),
}
"""Shrines of terrain version 16 that replace those of `SHRINES`: the tundra
and swamp ones had a dome whose tiles touched the walls only at the corners,
so the top of each hung from nothing."""
SPAWN_LEVEL = (12, 6)
"""Columns on each side of the spawn point, and most rows the ground may rise
or fall over them, from terrain version 16."""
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
CAVE_ORE_SHARE = 0.8
"""Share of `ORE_CHANCE` from terrain version 8: its veins bend away from
caves instead of running into them and being lost, so fewer are needed for
about as much ore."""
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
        "mesa",
        "mesa_shift",
        "mesa_slope",
        "mesa_edge",
        "mesa_grain",
        "gully",
        "mix",
        "mix_fine",
        "cliff",
        "vault_shape",
        "talus",
        "talus_share",
        "mesa_top",
        "mesa_top_fine",
        "strata",
        "strata_fine",
        "strata_base",
        "dirt_fine",
        "cave_cell",
        "cave_warp_x",
        "cave_warp_y",
        "cave_rough",
        "cave_rough_fine",
        "cave_pillar",
        "cave_link",
        "cave_mouth",
        "cave_wall",
        "cave_ledge",
        "cave_drip",
        "cave_vine",
        "cave_shroom",
        "cave_moss",
        "cave_bulge",
        "deep",
        "lush_grass",
        "lush_flower",
        "lush_bush",
        "lush_wild",
        "lush_log",
        "lush_fine",
        "lush_rock",
        "rock",
        "bush",
        "cave_life",
        "layer_body",
        "layer_dirt",
        "layer_base",
        "layer_deep",
        "lens_dirt",
        "lens_stone",
        "lens_body",
        "lens_base",
    ))
}


def hut_room(left: int, floor: int) -> Iterator[tuple[int, int]]:
    """Name the tiles inside a hut: its three rows of air and the doorway.

    Yields:
        tuple[int, int]: Column and row.

    """
    for dx in range(HUT_WIDTH - 1):
        for lift in (1, 2, 3):
            # The left column is a wall with a door in its two low tiles.
            if dx or lift < 3:  # ruff: ignore[magic-value-comparison]
                yield left + dx, floor - lift


def shrine_room(
    rows: tuple[str, ...], left: int, floor: int
) -> Iterator[tuple[int, int]]:
    """Name the tiles inside a shrine: its air, torches and chest.

    Yields:
        tuple[int, int]: Column and row.

    """
    for dy, row in enumerate(reversed(rows)):
        for dx, tile in enumerate(row):
            if tile in "oTC":
                yield left + dx, floor - dy


def _make_room[K, V](cache: dict[K, V]) -> None:
    """Empty a small cache of the land that has filled up (`CACHE_KEPT`)."""
    if len(cache) >= CACHE_KEPT:
        cache.clear()


def _share(
    names: list[str], window: np.ndarray, wanted: tuple[str, ...]
) -> np.ndarray:
    """Find how much of the neighbourhood of each column is in some biomes.

    Returns:
        np.ndarray: From 0 to 1, one per column of the chunk (the names
        reach a window's half width beyond it on each side).

    """
    flags = np.array([n in wanted for n in names], dtype=np.float64)
    shares: np.ndarray = np.convolve(flags, window, mode="valid")
    return shares


def _fade(share: np.ndarray) -> np.ndarray:
    """Fade the mesas in over the inner half of the border of the badlands.

    Returns:
        np.ndarray: 0 where the badlands do not reach, 1 well inside them.

    """
    inside = np.clip((share - 0.5) * 2.0, 0.0, 1.0)
    shaped: np.ndarray = inside * inside * (3.0 - 2.0 * inside)
    return shaped


class _Window:
    """The caves around a chunk, looked up by tile."""

    __slots__ = ("_left", "_open", "_top")

    def __init__(self, hollow: np.ndarray, x0: int, y0: int) -> None:
        """Wrap the hollow tiles around the chunk at `(x0, y0)`."""
        self._open = hollow
        self._left = x0 - MARGIN
        self._top = y0 - MARGIN

    def hollow(self, x: int, y: int) -> bool:
        """Tell whether a tile is open; tiles outside count as rock.

        Returns:
            bool: True for an open tile.

        """
        lx, ly = x - self._left, y - self._top
        height, width = self._open.shape
        return (
            0 <= lx < width and 0 <= ly < height and bool(self._open[ly, lx])
        )


def _shape_land(
    lift: np.ndarray,
    names: list[str],
    window: np.ndarray,
    *,
    terrace: bool = True,
) -> np.ndarray:
    """Raise, sink and terrace the land by biome (terrain version 2).

    From terrain version 5 the terraces are left to `Terrain._mesas`.

    Returns:
        np.ndarray: The lift, in rows, of the chunk's columns.

    """
    smooth = len(window) // 2
    raised = np.array([UPLIFT.get(n, 0.0) for n in names])
    lift += np.convolve(raised, window, mode="valid")
    steps = np.array([TERRACE.get(n, 0.0) for n in names])[smooth:-smooth]
    stepped = (steps > 0) & terrace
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
        self._mounts: dict[tuple[int, int], int] = {}
        """Picture of every torch of a building, by tile (version 16)."""
        self._designs: dict[tuple[int, int], VaultDesign] = {}
        self._bounds: dict[int, int] = {}
        self._land: dict[tuple[int, int, int], bool] = {}
        """Answers of `is_land`, which asks the same thing every tick."""
        self._dry: dict[tuple[int, int], int] = {}
        """Answers of `dry_column`."""
        self._lushness: dict[tuple[str, int], float] = {}
        self._biome_cache: dict[int, Biome] = {}
        self._ravines_known: dict[int, bool] = {}
        self._ravine_columns: dict[bytes, tuple[np.ndarray, bool]] = {}
        self._biome_columns: dict[int, str] = {}
        """Answers of `lush`."""
        self._ores = self._pick_ores()
        self._ids = {block.name: block.id for block in blocks}
        self._deep_salts = strata.salts(self._salts["deep"])
        self._hosts = np.array([
            self._ids[name] for name in strata.HOSTS if name in self._ids
        ])
        self._falls = np.array([
            block.id for block in blocks if block.spec.falls
        ])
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
        self._shut: dict[int, np.ndarray] = {}
        """Where each column of a chunk column stops being open air from the
        sky (version 19)."""
        self._open: dict[int, np.ndarray] = {}
        """Columns of a chunk column that a cave mouth opens (version 8)."""
        self._caves: Caves | None = None
        self._anchors: Anchors | None = None
        if version >= CAVES_VERSION:
            self._caves = Caves(
                self._salts,
                self._surface_rows,
                self._ravine_mask,
                self._structure_mask,
                cave_from=CAVE_FROM,
                lowest=BOTTOM - CAVE_FLOOR,
                dry=WATER_LEVEL - 3,
            )
            if version >= ANCHOR_VERSION:
                self._anchors = Anchors(
                    self._surface_rows,
                    self._caves.carved,
                    self._building,
                    MIN_CY * CHUNK_SIZE,
                    BOTTOM,
                    wet=self._caves.wet
                    if version >= LAKEBED_VERSION
                    else None,
                )

    def _carved(
        self, left: int, top: int, width: int, height: int
    ) -> np.ndarray:
        """Work out which tiles of a box the caves open (version 8 on).

        From version 13 rock the caves cut off from the ground is tied back.

        Returns:
            np.ndarray: Shape (height, width), True where hollow.

        """
        assert self._caves is not None  # ruff: ignore[assert]
        window = self._caves.carved(left, top, width, height)
        if self._anchors is None:
            return window
        return self._anchors.apply(window, left, top)

    def prefetch(self, column: int, reach: int) -> bool:
        """Do one small piece of the work the land near a column will need.

        Chunks of a stretch of land not seen before are slow to make, mostly
        because the caves and the rock tied back to the ground
        (`Anchors.region`) are worked out for the whole stretch at once. A
        game calls this when it has nothing else to make, and the next
        chunks find it all done. Nothing but caches changes, so the land is
        the same.

        Args:
            column: The tile column to look around.
            reach: Columns each side that will soon be made.

        Returns:
            bool: `True` if there was something to do.

        """
        if self._anchors is None or self._caves is None:
            return False
        wanted = self._anchors.pending(
            column - reach - MARGIN, column + reach + MARGIN
        )
        if not wanted:
            return False
        # The region nearest the column first.
        index, left, _, width, _ = min(
            wanted, key=lambda box: abs(box[1] + box[3] // 2 - column)
        )
        # Only what the region will look at: the sky above is left out.
        _, top, _, height = self._anchors.window(index)
        if not self._caves.warm(left, top, width, height):
            self._anchors.region(index)
        return True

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
            jitter = hash_int(self._salts["region"], region, 0) % (
                2 * REGION_JITTER + 1
            )
            edge = region * REGION - HOME_HALF + jitter - REGION_JITTER
        _make_room(self._bounds)
        self._bounds[region] = edge
        return edge

    def _region_biome(self, region: int) -> str:
        """Biome of a region: plains at home, never the same twice in a row."""  # ruff: ignore[docstring-missing-returns]
        known = self._biome_of_region.get(region)
        if known is not None:
            return known
        # Each region follows the one nearer home, so walk out from the
        # nearest known one (a loop: a recursion hit the limit at about a
        # thousand regions, 90 000 columns from home).
        step = 1 if region > 0 else -1
        edge = region
        while edge not in self._biome_of_region:
            edge -= step
        for here in range(edge + step, region + step, step):
            self._biome_of_region[here] = self._next_biome(
                here, self._biome_of_region[here - step]
            )
        return self._biome_of_region[region]

    def _next_biome(self, region: int, previous: str) -> str:
        """Pick the biome of a region from the one before it (towards home).

        Returns:
            str: A biome name, not `previous`.

        """
        options = [name for name in self._names if name != previous]
        if self.version >= 2:  # ruff: ignore[magic-value-comparison]
            near = [
                name
                for name in options
                if abs(CLIMATE[name] - CLIMATE[previous]) <= CLIMATE_STEP
            ]
            options = near or options
        pick = hash_int(self._salts["biome"], region, 0) % len(options)
        return options[pick]

    def biome_names(self, columns: np.ndarray) -> list[str]:
        """Find the biome of each column.

        Returns:
            list[str]: Biome names, one per column.

        """
        # The same columns come up again and again, from the surface to the
        # ore and the trees.
        known = self._biome_columns
        listed = columns.tolist()
        try:
            return [known[c] for c in listed]
        except KeyError:
            pass
        names = self._biome_names(columns)
        if len(known) > _LUSH_CACHE:
            known.clear()
        known.update(zip(listed, names, strict=True))
        return names

    def _biome_names(self, columns: np.ndarray) -> list[str]:
        """Work out the biome of each column.

        Returns:
            list[str]: Biome names, one per column.

        """
        probe = columns
        if self.version >= POLISH_VERSION:
            probe = columns + self._mixing(columns)
        low, high = int(probe.min()), int(probe.max())
        first = (low + HOME_HALF) // REGION - 2
        last = (high + HOME_HALF) // REGION + 2
        regions = np.arange(first, last + 1)
        edges = np.array([self._boundary(int(r)) for r in regions])
        index = np.searchsorted(edges, probe, side="right") - 1
        return [self._region_biome(int(regions[i])) for i in index]

    def _mixing(self, columns: np.ndarray) -> np.ndarray:
        """Shift columns by a ragged few, to blend neighbouring biomes.

        A column takes its ground from the biome of the shifted column, so
        near a border the two biomes' ground is mixed in patches instead of
        meeting at a straight seam (terrain version 5).

        Returns:
            np.ndarray: Whole column offsets, mostly well under ten.

        """
        (wide, wide_wave), (fine, fine_wave) = MIX
        shift = wide * noise1(
            self._salts["mix"], columns, wide_wave
        ) + fine * noise1(self._salts["mix_fine"], columns, fine_wave)
        shifted: np.ndarray = np.round(shift).astype(np.int64)
        return shifted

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
            lift = _shape_land(
                lift, names, window, terrace=self.version < POLISH_VERSION
            )
        share = _share(names, window, ("badlands",))
        if self.version >= POLISH_VERSION:
            lift = self._mesas(lift, columns, share)
        result: np.ndarray = (BASE - np.round(lift)).astype(np.int64)
        if self.version >= 2:  # ruff: ignore[magic-value-comparison]
            dryness = _share(names, window, RIVER_SKIP)
            result = self._rivers(result, columns, dryness)
            if self.version >= POLISH_VERSION:
                result = self._canyons(result, columns, dryness, share)
        if len(self._heights) > 256:  # ruff: ignore[magic-value-comparison]
            self._heights.clear()
        self._heights[cx, 0] = result
        return result

    def _layers(self) -> np.ndarray:
        """Work out where each layer of the mesa rock starts, from the lowest.

        The layers differ in height, and the order is the world's own.

        Returns:
            np.ndarray: Ascending lifts, in rows, one per layer.

        """
        bits = hash2(self._salts["mesa"], np.arange(MESA_LAYERS), 0)
        steps = np.array(MESA_STEPS, dtype=np.float64)[
            (bits % np.uint64(len(MESA_STEPS))).astype(np.int64)
        ]
        layers: np.ndarray = MESA_FLOOR + np.concatenate((
            [0.0],
            steps.cumsum(),
        ))
        return layers

    def _snap(self, lift: np.ndarray, columns: np.ndarray) -> np.ndarray:
        """Snap a lift to the layers of the mesa rock.

        The layers drift up and down along the land and the edge of each
        step is roughened by noise, so steps differ in width and height.

        Returns:
            np.ndarray: The lift of the layer each column rests on.

        """
        wave = MESA_DRIFT[1]
        drift = MESA_DRIFT[0] * noise1(
            self._salts["mesa_shift"], columns, wave
        )
        rough = sum(
            amount * noise1(self._salts[name], columns, wavelength)
            for name, (amount, wavelength) in zip(
                ("mesa_slope", "mesa_edge", "mesa_grain"),
                MESA_EDGE,
                strict=True,
            )
        )
        layers = self._layers()
        level = lift + rough - drift
        found = np.searchsorted(layers, level, side="right") - 1
        if self.version < ERODE_VERSION:
            snapped: np.ndarray = (
                layers[np.clip(found, 0, len(layers) - 1)] + drift
            )
            return snapped
        found = np.clip(found, 0, len(layers) - 2)
        low, high = layers[found], layers[found + 1]
        eroded: np.ndarray = (
            low + drift + self._erode(level, low, high, columns)
        )
        return eroded

    def _erode(
        self,
        level: np.ndarray,
        low: np.ndarray,
        high: np.ndarray,
        columns: np.ndarray,
    ) -> np.ndarray:
        """Wear down the cliffs between the layers of the mesa rock.

        `level` is the height of the land, and each column rests on the
        layer from `low` to `high` that holds it. Where the land nearly
        reaches the next layer up, the column stands at the foot of that
        layer's cliff: scree piles up there, steepest against the cliff.
        Where it barely reaches its own layer, the column is on the rim,
        which is worn down a little.

        Returns:
            np.ndarray: Rows to add to the layer each column rests on.

        """
        step = high - low
        t = np.clip((level - low) / step, 0.0, 1.0)

        def between(name: str, bounds: tuple[float, float]) -> np.ndarray:
            swing = 0.5 + 0.5 * noise1(self._salts[name], columns, TALUS_WAVE)
            shaped: np.ndarray = bounds[0] + (bounds[1] - bounds[0]) * swing
            return shaped

        width = between("talus", TALUS_WIDTH)
        rise = np.clip((t - (1.0 - width)) / width, 0.0, 1.0)
        low_step, tall_step = TALUS_FROM
        tall = np.clip((step - low_step) / (tall_step - low_step), 0.0, 1.0)
        scree = rise * rise * tall * between("talus_share", TALUS_SHARE) * step
        share, most = RIM
        worn = np.clip(1.0 - t / share, 0.0, 1.0) * np.minimum(
            most, 0.25 * step
        )
        shaped: np.ndarray = scree - worn
        return shaped

    def _mesas(
        self, lift: np.ndarray, columns: np.ndarray, share: np.ndarray
    ) -> np.ndarray:
        """Cut the land of the badlands into uneven mesas.

        The land is snapped to layers of different heights, and narrow
        gullies are eroded into it. `share` is how much of the surroundings
        of each column is badlands: the effect fades in over the biome's
        border, so there is no wall where it meets the desert.

        Returns:
            np.ndarray: The lift, in rows, of the columns.

        """
        weight = _fade(share)
        out = lift + weight * (self._snap(lift, columns) - lift)
        if self.version >= ERODE_VERSION:
            out += weight * sum(
                amount * noise1(self._salts[name], columns, wavelength)
                for name, (amount, wavelength) in zip(
                    ("mesa_top", "mesa_top_fine"), MESA_TOP, strict=True
                )
            )
        gully = np.clip(
            (noise1(self._salts["gully"], columns, GULLY_WAVE) - GULLY_LEVEL)
            / (1.0 - GULLY_LEVEL),
            0.0,
            1.0,
        )
        cut = (
            np.round(gully * GULLY_DEPTH)
            * (share > GULLY_SHARE)
            * (out >= GULLY_FROM)
        )
        shaped: np.ndarray = out - cut
        return shaped

    def _canyons(
        self,
        heights: np.ndarray,
        columns: np.ndarray,
        dry: np.ndarray,
        share: np.ndarray,
    ) -> np.ndarray:
        """Step the banks of rivers that cut through the badlands.

        Rivers slope down to their bed; in the badlands that slope is
        broken into the layers of the rock, which are never snapped above
        the bank they replace, so the water level stays right.

        Returns:
            np.ndarray: The heights with the banks stepped.

        """
        bank = self._river_near(columns, dry) > 0
        lift = (BASE - heights).astype(np.float64)
        stepped = np.minimum(self._snap(lift, columns), lift)
        weight = _fade(share) * bank
        shaped: np.ndarray = (
            BASE - np.round(lift + weight * (stepped - lift))
        ).astype(np.int64)
        return shaped

    def _river_near(self, columns: np.ndarray, dry: np.ndarray) -> np.ndarray:
        """Find how far each column is sunk into a river, from 0 to 1.

        Returns:
            np.ndarray: 0 away from rivers, 1 at the middle of one.

        """
        line = np.abs(noise1(self._salts["river"], columns, RIVER_WAVE))
        near = np.clip(1.0 - line / RIVER_BANK, 0.0, 1.0)
        near = near * near * (3.0 - 2.0 * near)  # smoothstep
        home = np.clip((np.abs(columns) - RIVER_SPAWN) / RIVER_SPAWN, 0.0, 1.0)
        shaped: np.ndarray = near * (1.0 - dry) * home
        return shaped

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
        near = self._river_near(columns, dry)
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

    def _surface_rows(self, columns: np.ndarray) -> np.ndarray:
        """Find the surface row of each of a run of columns.

        Returns:
            np.ndarray: int64, one per column.

        """
        first, last = int(columns.min()), int(columns.max())
        rows = np.concatenate([
            self.heights(cx) for cx in range(first >> 5, (last >> 5) + 1)
        ])
        found: np.ndarray = rows[columns - (first >> 5) * CHUNK_SIZE]
        return found

    # Ores

    def _pick_ores(self) -> list[str]:
        salt = self._salts["ore"]
        return [
            pair[hash_int(salt, 7919, index) % len(pair)]
            for index, pair in enumerate(ORE_PAIRS)
        ]

    @property
    def ores(self) -> list[str]:
        """The ore of each pair this world contains."""
        return list(self._ores)

    def _ore_veins(  # ruff: ignore[complex-structure, too-many-branches, too-many-locals, too-many-statements]
        self, x0: int, y0: int, window: np.ndarray | None = None
    ) -> list[tuple[int, int, str]]:
        """List ore tiles, in no biome in particular, that touch a chunk.

        From terrain version 8 `window` holds the caves around the chunk:
        a vein starts on a cave wall if a place in its cell is on one, and
        wanders along the wall instead of into the open.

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
        cave = None if window is None else _Window(window, x0, y0)
        for index, name in enumerate(self._ores):
            near, far = ORE_BANDS[index]
            low = stone_top + near * rows
            high = stone_top + far * rows
            salt = self._salts["ore"] + 104729 * (index + 1)
            chance = unit(hash2(salt, gx, gy))
            limit = ORE_CHANCE * rich
            if self.version >= CAVES_VERSION:
                limit *= CAVE_ORE_SHARE
            picked = chance < limit
            cells_x, cells_y = gx[picked], gy[picked]
            if not len(cells_x):
                continue
            all_bits = hash2(salt + 1, cells_x, cells_y).astype(np.int64)
            starts = cells_x * ORE_CELL + all_bits % ORE_CELL
            places = (
                self.biome_names(starts)
                if self.version >= 2  # ruff: ignore[magic-value-comparison]
                else []
            )
            for vein, (cell_x, cell_y) in enumerate(
                zip(cells_x.tolist(), cells_y.tolist(), strict=True)
            ):
                bits = int(all_bits[vein])
                x = cell_x * ORE_CELL + bits % ORE_CELL
                y = cell_y * ORE_CELL + (bits >> 8) % ORE_CELL
                top = low
                if self.version >= 2:  # ruff: ignore[magic-value-comparison]
                    where = places[vein]
                    if where == "mountains":
                        top = stone_top - MOUNTAIN_ORE_REACH
                    elif index == GOLD_PAIR and where in GOLD_SHALLOW:
                        top = stone_top + GOLD_SHALLOW[where] * rows
                if not top <= y < high:
                    continue
                if cave is not None:
                    x, y = self._wall_start(
                        cave,
                        (salt, cell_x, cell_y),
                        (x, y),
                        (top, high),
                    )
                steps = VEIN_STEPS[0] + (bits >> 16) % (
                    VEIN_STEPS[1] - VEIN_STEPS[0] + 1
                )
                walk = hash_int(salt + 2, cell_x, cell_y)
                for _ in range(steps):
                    found.append((x, y, name))
                    walk = hash_int(salt + 3, walk, 1)
                    dx, dy = walk % 3 - 1, (walk >> 8) % 3 - 1
                    if cave is not None and cave.hollow(x + dx, y + dy):
                        dx, dy = -dx, -dy
                        if cave.hollow(x + dx, y + dy):
                            dx = dy = 0
                    x += dx
                    y += dy
        return found

    @staticmethod
    def _wall_start(
        window: _Window,
        cell: tuple[int, int, int],
        start: tuple[int, int],
        band: tuple[float, float],
    ) -> tuple[int, int]:
        """Pick the place in its cell where an ore vein starts.

        Returns:
            tuple[int, int]: `start` if it lies on a cave wall or no other
            place does, else the first of `ORE_TRIES` others that does.

        """
        salt, cell_x, cell_y = cell
        places = [start]
        for k in range(ORE_TRIES):
            bits = hash_int(salt + 4, cell_x * 8 + k, cell_y)
            places.append((
                cell_x * ORE_CELL + bits % ORE_CELL,
                cell_y * ORE_CELL + (bits >> 8) % ORE_CELL,
            ))
        for x, y in places:
            if (
                band[0] <= y < band[1]
                and not window.hollow(x, y)
                and any(
                    window.hollow(x + dx, y + dy)
                    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0))
                )
            ):
                return x, y
        return start

    # Trees

    def _shape(self, wood: str, x: int) -> list[tuple[int, int, int]]:
        """Offsets and block ids of a tree, from the base of its trunk."""  # ruff: ignore[docstring-missing-returns]
        if self.version >= SHAPED_TREES_VERSION:
            seed = hash_int(self._salts["tree"], x, 1)
            base, shape = grown(
                wood, seed, old_birch=self.version < TIDY_TREES_VERSION
            )
            return [
                (dx, dy, self._ids[name])
                for dx, dy, name in tree_tiles(base, shape, 0, 0)
            ]
        if wood == "acacia" and self.version < ACACIA_VERSION:
            # The flat crown of oak wood, before acacia had a wood of its own.
            self._shapes.setdefault(
                wood,
                [
                    (x, y, self._ids[name])
                    for x, y, name in tree_tiles("oak", ACACIA, 0, 0)
                ],
            )
        if wood in VARIANTS and wood not in self._shapes:
            base, shape = VARIANTS[wood]
            self._shapes[wood] = [
                (x, y, self._ids[name])
                for x, y, name in tree_tiles(base, shape, 0, 0)
            ]
        if wood not in self._shapes:
            self._shapes[wood] = [
                (dx, dy, self._ids[name])
                for dx, dy, name in tree_tiles(wood, TREES[wood], 0, 0)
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
            bits = hash_int(salt, cell, 0)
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
            density = min(
                max(
                    0.5 + 1.1 * noise1_at(self._salts["forest"], x, FOREST),
                    0.0,
                ),
                1.0,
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
            near_ravine = any(self.opening_at(x + d) for d in range(-2, 3))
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
        return noise1_at(self._salts[name], x, wave)

    def _biome_at(self, x: int) -> Biome:
        # Decoration asks about the same few columns again and again, once
        # for every column of a rock cell and of a tree's neighbourhood.
        found = self._biome_cache.get(x)
        if found is None:
            found = BIOMES[self.biome_names(np.array([x]))[0]]
            if len(self._biome_cache) > _LUSH_CACHE:
                self._biome_cache.clear()
            self._biome_cache[x] = found
        return found

    # Chunks

    def _trim_mounts(self) -> None:
        """Start the notes of torches over when there are too many.

        Only between chunks: a chunk being made needs the torches its
        buildings noted, and clearing them in the middle would lose some.
        """
        if len(self._mounts) > MOUNTS_KEPT:
            self._mounts.clear()

    def chunk(self, cx: int, cy: int) -> Chunk | None:
        """Make the chunk at a chunk coordinate.

        Returns:
            Chunk | None: `None` when it holds nothing.

        """
        if not MIN_CY <= cy <= MAX_CY:
            return None
        x0, y0 = cx * CHUNK_SIZE, cy * CHUNK_SIZE
        self._trim_mounts()
        heights = self.heights(cx)
        if y0 + CHUNK_SIZE <= int(heights.min()) - 1 and not self.decorate:
            return None
        columns = np.arange(x0, x0 + CHUNK_SIZE)
        rows = np.arange(y0, y0 + CHUNK_SIZE)
        names = self.biome_names(columns)
        if self._caves is not None:
            blocks = self._cave_chunk(columns, rows, heights, names)
        else:
            blocks = self._ground(columns, rows, heights, names)
            self._alcoves(blocks, x0, y0)
            self._ore_into(blocks, x0, y0)
            self._flood(blocks, columns, rows, heights)
            self._aquifer(blocks, columns, rows)
            self._lava(blocks, columns, rows)
            self._vaults(blocks, x0, y0)
            self._mines(blocks, x0, y0)
            self._crystals(blocks, columns, rows)
            self._mushrooms(blocks, columns, rows)
            if self.version >= 2:  # ruff: ignore[magic-value-comparison]
                self._stalactites(blocks, columns, rows)
        self._freeze(blocks, columns, rows, names)
        if self.version >= FLOOR_VERSION:
            self._lay_floor(blocks, columns, rows)
        if self.decorate:
            self._decorate(blocks, columns, heights, names, x0, y0)
            self._huts(blocks, x0, y0)
            if self.version >= 2:  # ruff: ignore[magic-value-comparison]
                self._shrines(blocks, x0, y0)
            self._wells(blocks, x0, y0)
            self._ledges(blocks, x0, y0)
        walls = self._backwalls(columns, rows, heights, blocks)
        walls = self._rooms_if_any(walls, x0, y0)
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
        self._mount_variants(chunk, x0, y0)
        self._water_surface(chunk, rows)
        return chunk

    def _cave_chunk(
        self,
        columns: np.ndarray,
        rows: np.ndarray,
        heights: np.ndarray,
        names: list[str],
    ) -> np.ndarray:
        """Lay out the tiles of a chunk the way terrain version 8 does.

        The caves are worked out a little way past the chunk's edges, so
        ore veins and what grows on cave walls run on across them.

        Returns:
            np.ndarray: The block ids of the chunk's tiles.

        """
        assert self._caves is not None  # ruff: ignore[assert]
        x0, y0 = int(columns[0]), int(rows[0])
        size = CHUNK_SIZE + 2 * MARGIN
        window = None
        if y0 + CHUNK_SIZE > int(heights.min()) - 4:
            window = self._carved(x0 - MARGIN, y0 - MARGIN, size, size)
        inner = (
            None if window is None else window[MARGIN:-MARGIN, MARGIN:-MARGIN]
        )
        rim = (
            None
            if window is None
            else window[MARGIN - 2 : -MARGIN + 2, MARGIN - 1 : 1 - MARGIN]
        )
        blocks = self._ground(
            columns, rows, heights, names, hollow=inner, rim=rim
        )
        self._alcoves(blocks, x0, y0)
        self._ore_into(blocks, x0, y0, window)
        self._flood(blocks, columns, rows, heights)
        if window is None:
            return blocks
        for liquid, mask in self._caves.liquids(
            x0, y0, CHUNK_SIZE, CHUNK_SIZE
        ).items():
            blocks[mask & (blocks == AIR)] = self._ids[liquid]
        self._vaults(blocks, x0, y0)
        self._mines(blocks, x0, y0)
        if self.version >= LONE_ROCK_VERSION:
            # Tiles of rock the ground clears do not hold a vine up.
            window = self._without_lone_rock(window)
        self._cave_decor(blocks, window, x0, y0, names)
        if self.version >= UNDERGROWTH_VERSION:
            self._undergrowth(blocks, window, columns, rows, heights, names)
        return blocks

    @staticmethod
    def _without_lone_rock(window: np.ndarray) -> np.ndarray:
        """Open the tiles of rock that touch no other rock, even at a corner.

        `_strays` clears them from the ground, so nothing may hang from one.
        The ring of tiles round the window is left as it is.

        Returns:
            np.ndarray: A copy of `window` with those tiles hollow.

        """
        open_ = window.copy()
        inner = window[1:-1, 1:-1]
        lone = ~inner
        for dy in (0, 1, 2):
            for dx in (0, 1, 2):
                if dy != 1 or dx != 1:
                    lone &= window[
                        dy : dy + inner.shape[0], dx : dx + inner.shape[1]
                    ]
        open_[1:-1, 1:-1] |= lone
        return open_

    def _cave_decor(
        self,
        blocks: np.ndarray,
        window: np.ndarray,
        x0: int,
        y0: int,
        names: list[str],
    ) -> None:
        """Coat cave walls and grow what grows in caves (version 8).

        Moss covers patches of the bare stone around caves (ice under the
        tundra, mud under the swamp, nothing under the dry lands);
        stalactites and stalagmites, glow vines, mushrooms and crystals
        only go into free air, where they have their rock to hold on to.
        """
        assert self._caves is not None  # ruff: ignore[assert]
        plan = self._caves.plan(window, x0 - MARGIN, y0 - MARGIN)
        ids = self._ids
        stone = blocks == ids["stone"]
        coats = np.array([
            ids[CAVE_COAT.get(name, "mossy_stone")]
            if name not in DRY_BIOMES
            else ids["stone"]
            for name in names
        ])
        coat = plan.coat & stone
        blocks[coat] = np.broadcast_to(coats[None, :], blocks.shape)[coat]
        free = blocks == AIR
        if self.version >= DEEP_VERSION:
            rocks = np.array([
                ids[strata.ROCK.get(name, "stone")] for name in names
            ])
            rock = np.broadcast_to(rocks[None, :], blocks.shape)
            blocks[plan.stone & free] = rock[plan.stone & free]
        else:
            blocks[plan.stone & free] = ids["stone"]
        for mask, name in (
            (plan.drip, "dripstone"),
            (plan.vine, "glow_vine"),
            (plan.shroom, "mushroom"),
            (plan.crystal, "glow_crystal"),
        ):
            blocks[mask & free] = ids[name]

    def _undergrowth(  # ruff: ignore[too-many-arguments, too-many-positional-arguments, too-many-locals]
        self,
        blocks: np.ndarray,
        window: np.ndarray,
        columns: np.ndarray,
        rows: np.ndarray,
        heights: np.ndarray,
        names: list[str],
    ) -> None:
        """Grow what each biome's caves hold (version 24, `cavelife`).

        The lakes are looked at a row above and below the chunk, and a few
        columns to the sides, so a pool's skin of ice or a lily pad on the
        edge of a chunk is the same in both chunks.
        """
        assert self._caves is not None  # ruff: ignore[assert]
        x0, y0, size = int(columns[0]), int(rows[0]), len(columns)
        inner = (slice(MARGIN, MARGIN + size),) * 2
        cave = window[inner]
        wide = self._structure_mask(x0 - 1, y0, size + 2, size)
        built = wide[:, 1:-1] | wide[:, :-2] | wide[:, 2:]
        reach = cavelife.WATER_REACH
        # Rows looked at above and below the chunk.
        rise = cavelife.WATER_ROWS if self.version >= DAMP_VERSION else 1
        lakes = self._caves.liquids(
            x0 - reach, y0 - rise, size + 2 * reach, size + 2 * rise
        )
        lake = lakes.get("water")
        surface = np.zeros((size + 2, size), dtype=bool)
        near = np.zeros(size, dtype=bool)
        if lake is not None:
            carved = window[
                MARGIN - rise : MARGIN + size + rise,
                MARGIN - reach : MARGIN + size + reach,
            ]
            wet = lake & carved
            middle = wet[:, reach : reach + size]
            free = carved[:, reach : reach + size] & ~middle
            # One row above and below the chunk is what `surface` holds.
            skip = rise - 1
            rim = slice(skip, skip + size + 2)
            surface[1:] = middle[rim][1:] & free[rim][:-1]
            if self.version >= DAMP_VERSION:
                near = self._lake_within(wet, rise, reach)
            else:
                around = wet[1:-1].any(axis=0)
                for shift in range(2 * reach + 1):
                    near |= around[shift : shift + size]
        tiles = cavelife.Tiles(
            blocks=blocks,
            cave=cave,
            depth=rows[:, None] - heights[None, :],
            built=built,
            solid=self.blocks.solid,
            lands=names,
            columns=columns,
            rows=rows,
            ids=self._ids,
            salt=self._salts["cave_life"],
            surface=surface,
            shore=near,
        )
        cavelife.grow(tiles)

    @staticmethod
    def _lake_within(wet: np.ndarray, rows: int, columns: int) -> np.ndarray:
        """Tell which tiles of a chunk have water close by.

        Args:
            wet: Water tiles, `rows` rows above and below the chunk and
                `columns` columns to each side of it.
            rows: Rows each way a tile looks.
            columns: Columns each way a tile looks.

        Returns:
            np.ndarray: Shape (chunk rows, chunk columns), True where water
            lies within the box.

        """
        size = wet.shape[1] - 2 * columns
        total = np.zeros((wet.shape[0] + 1, wet.shape[1] + 1), dtype=np.int32)
        total[1:, 1:] = wet.cumsum(axis=0).cumsum(axis=1)
        tall, wide = 2 * rows + 1, 2 * columns + 1
        count = (
            total[tall : tall + size, wide : wide + size]
            - total[:size, wide : wide + size]
            - total[tall : tall + size, :size]
            + total[:size, :size]
        )
        return count > 0

    def _structure_mask(
        self, left: int, top: int, width: int, height: int
    ) -> np.ndarray:
        """Find the tiles of a box that mineshafts and vaults are built on.

        Returns:
            np.ndarray: Shape (height, width), True on such a tile.

        """
        out = np.zeros((height, width), dtype=bool)

        def mark(x0: int, y0: int, x1: int, y1: int) -> None:
            out[
                max(0, y0 - top) : max(0, min(height, y1 - top)),
                max(0, x0 - left) : max(0, min(width, x1 - left)),
            ] = True

        right, bottom = left + width, top + height
        for cell_x in range(
            (left - MINE_CELL[0]) // MINE_CELL[0], right // MINE_CELL[0] + 1
        ):
            for cell_y in range(
                top // MINE_CELL[1] - 1, bottom // MINE_CELL[1] + 1
            ):
                spot = self._mine_at(cell_x, cell_y)
                if spot is not None:
                    x, row, length = spot
                    mark(x, row - 2, x + length, row + 2)
        wide, high = VAULT_BOX
        cell = VAULT_CELL_V5
        for cell_x in range((left - wide) // cell[0], right // cell[0] + 1):
            for cell_y in range(
                (top - high) // cell[1], bottom // cell[1] + 1
            ):
                corner = self._vault_at(cell_x, cell_y)
                if corner is not None:
                    mark(*corner, corner[0] + wide, corner[1] + high)
        return out

    def _building(
        self, left: int, top: int, width: int, height: int
    ) -> tuple[np.ndarray, np.ndarray]:
        """Find what mineshafts and vaults make solid and hollow in a box.

        A corridor is three free rows over a floor of planks, a vault a
        shell of wall around free rooms; the anchoring of rock needs to
        know, since both are laid over whatever the caves left.

        Returns:
            tuple[np.ndarray, np.ndarray]: Tiles built solid and tiles left
            free, each of shape (height, width).

        """
        solid = np.zeros((height, width), dtype=bool)
        free = np.zeros((height, width), dtype=bool)

        def mark(out: np.ndarray, tiles: Iterator[tuple[int, int]]) -> None:
            for x, y in tiles:
                lx, ly = x - left, y - top
                if 0 <= lx < width and 0 <= ly < height:
                    out[ly, lx] = True

        right, bottom = left + width, top + height
        for cell_x in range(
            (left - MINE_CELL[0]) // MINE_CELL[0], right // MINE_CELL[0] + 1
        ):
            for cell_y in range(
                top // MINE_CELL[1] - 1, bottom // MINE_CELL[1] + 1
            ):
                spot = self._mine_at(cell_x, cell_y)
                if spot is None:
                    continue
                x, row, length = spot
                mark(
                    free,
                    (
                        (x + dx, row - lift)
                        for dx in range(length)
                        for lift in range(3)
                    ),
                )
                mark(solid, ((x + dx, row + 1) for dx in range(length)))
        wide, high = VAULT_BOX
        cell = VAULT_CELL_V5
        for cell_x in range((left - wide) // cell[0], right // cell[0] + 1):
            for cell_y in range(
                (top - high) // cell[1], bottom // cell[1] + 1
            ):
                corner = self._vault_at(cell_x, cell_y)
                if corner is None:
                    continue
                design = self._vault_design(cell_x, cell_y)
                mark(
                    free,
                    (
                        (corner[0] + dx, corner[1] + dy)
                        for dx, dy in design.air
                    ),
                )
                mark(
                    solid,
                    (
                        (corner[0] + dx, corner[1] + dy)
                        for dx, dy in walls_around(design)
                    ),
                )
        return solid, free

    def _cliffs(self, x0: int) -> list[tuple[int, int, int, int]]:
        """Find the tall cliffs of the badlands that reach into a chunk.

        Returns:
            list[tuple[int, int, int, int]]: For each, its column, the side
            it faces (-1 left, 1 right), its drop in rows and its random
            bits, from the left.

        """
        cx = x0 >> 5
        first = x0 - CLIFF_REACH
        columns = np.arange(first, x0 + CHUNK_SIZE + CLIFF_REACH)
        names = self.biome_names(columns)
        if "badlands" not in names:
            return []
        tops = np.concatenate([
            self.heights(cx - 1),
            self.heights(cx),
            self.heights(cx + 1),
        ])
        base = (cx - 1) * CHUNK_SIZE
        found = []
        for index, name in enumerate(names):
            x = first + index
            if name != "badlands":
                continue
            here = int(tops[x - base])
            for side in (-1, 1):
                drop = int(tops[x + side - base]) - here
                if drop >= CLIFF_MIN:
                    bits = hash_int(self._salts["cliff"], x, side + 1)
                    found.append((x, side, drop, bits))
        return found

    def _alcoves(self, blocks: np.ndarray, x0: int, y0: int) -> None:
        """Hollow out the rock under the rim of tall badland cliffs.

        The rim keeps a layer of terracotta under its red sand, so the
        overhang holds; the hollow opens onto the cliff face. Only terrain
        versions from 6 have them. From version 7 a hollow narrows as it
        goes in, instead of being a box, and none opens at or below the
        water level, where a lake would pour into it.
        """
        if self.version < POLISH_VERSION:
            return
        for x, side, drop, bits in self._cliffs(x0):
            if (bits >> 8) % 100 >= ALCOVE_PERCENT:
                continue
            thick = min(2, drop - CLIFF_MIN + 1)
            for column, row, rows in self._hollow(
                x, side, thick, 2 + (bits >> 16) % 3
            ):
                lx = column - x0
                if not 0 <= lx < CHUNK_SIZE:
                    continue
                for ly in range(row - y0, row - y0 + rows):
                    if 0 <= ly < CHUNK_SIZE:
                        blocks[ly, lx] = AIR

    def _hollow(
        self, x: int, side: int, thick: int, reach: int
    ) -> list[tuple[int, int, int]]:
        """Lay out the hollow under the rim of the cliff at column `x`.

        Returns:
            list[tuple[int, int, int]]: For each column it reaches into, the
            column, its first hollow row and how many rows are hollow.

        """
        here = self.surface(x)
        found = []
        for step in range(reach):
            column = x - side * step
            ground = self.surface(column)
            if abs(ground - here) > 1:
                break
            if self.version < ERODE_VERSION:
                found.append((
                    column,
                    ground + 1 + BIOMES["badlands"].depth,
                    thick,
                ))
                continue
            row = ground + 1 + self.body_rows(column)
            rows = max(1, thick - step // 2)
            if row + rows > WATER_LEVEL:
                break
            found.append((column, row, rows))
        return found

    def _ledges(self, blocks: np.ndarray, x0: int, y0: int) -> None:
        """Stick narrow terracotta ledges out of tall badland cliffs.

        A ledge only fills free air, and stays clear of anything that grows
        on the ground below. Only terrain version 6 has them.
        """
        if self.version < POLISH_VERSION:
            return
        terracotta = self._ids["terracotta"]
        for x, side, drop, bits in self._cliffs(x0):
            if (
                not ALCOVE_PERCENT
                <= (bits >> 8) % 100
                < (ALCOVE_PERCENT + LEDGE_PERCENT)
            ):
                continue
            room = drop - LEDGE_CLEAR - LEDGE_TOP + 1
            if room <= 0:
                continue
            row = self.surface(x) + LEDGE_TOP + (bits >> 20) % room
            for reach in range(1, 2 + (bits >> 16) % 3):
                column = x + side * reach
                if self.surface(column) < row + LEDGE_CLEAR:
                    break
                lx, ly = column - x0, row - y0
                if not 0 <= lx < CHUNK_SIZE:
                    continue
                if 0 <= ly < CHUNK_SIZE and blocks[ly, lx] == AIR:
                    blocks[ly, lx] = terracotta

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
        self,
        columns: np.ndarray,
        rows: np.ndarray,
        heights: np.ndarray,
        blocks: np.ndarray,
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
        if self.version >= MOUTHS_VERSION and self._caves is not None:
            walled &= rows[:, None] >= self._closed_from(int(columns[0]) >> 5)
        if self.version >= RAGGED_VERSION:
            whole = walled
            walled = whole & (
                rows[:, None] >= self._ragged(int(columns[0]) >> 5)
            )
            if self.version >= SEALED_VERSION and self._caves is not None:
                # Cave air under the roof of the unwalled top rows is bare
                # too; if it is shut in, it takes the wall its neighbours
                # have.
                roofed = (blocks == AIR) & (
                    rows[:, None]
                    >= self._closed_from(int(columns[0]) >> 5)[None, :]
                )
                whole |= roofed & (rows[:, None] < BOTTOM)
            self._mend_pockets(walled, whole, blocks)
        walls = np.zeros(depth.shape, dtype=np.uint8)
        walls[walled] = self._walls["stone_backwall"]
        walls[walled & (depth < STONE_WALL_DEPTH)] = self._walls[
            "dirt_backwall"
        ]
        if self.version >= DEEP_VERSION:
            own = strata.walls(
                self._lands(columns, rows),
                depth,
                np.broadcast_to(columns[None, :], depth.shape),
                np.broadcast_to(rows[:, None], depth.shape),
                self._deep_salts,
                self._walls,
                deep=self.version >= WALLS_VERSION,
            )
            walls[walled & (own > 0)] = own[walled & (own > 0)]
        return walls

    @staticmethod
    def _mend_pockets(
        walled: np.ndarray, whole: np.ndarray, blocks: np.ndarray
    ) -> None:
        """Give a wall back to bare air that the ragged ends shut in.

        Air that lost its wall to the staggered ends must stay open to the
        rest of the bare air (or to the chunk's edge, where the next chunk
        takes over): a pocket of bare sky inside a wall is walled again.
        """
        lost = whole & ~walled & (blocks == AIR)
        if not lost.any():
            return
        bare = (blocks == AIR) & ~walled
        seen = np.zeros_like(bare)
        last = bare.shape[0] - 1
        for y, x in zip(*np.nonzero(lost), strict=True):
            if seen[y, x]:
                continue
            found = [(int(y), int(x))]
            seen[y, x] = True
            index = 0
            while index < len(found):
                fy, fx = found[index]
                index += 1
                for ny, nx in (
                    (fy - 1, fx),
                    (fy + 1, fx),
                    (fy, fx - 1),
                    (fy, fx + 1),
                ):
                    if (
                        0 <= ny <= last
                        and 0 <= nx <= last
                        and bare[ny, nx]
                        and not seen[ny, nx]
                    ):
                        seen[ny, nx] = True
                        found.append((ny, nx))
            # A tile on the chunk's border is open to the next chunk.
            if not any(fy in {0, last} or fx in {0, last} for fy, fx in found):
                for fy, fx in found:
                    walled[fy, fx] = whole[fy, fx]

    def _ragged(self, cx: int) -> np.ndarray:
        """Find the row each column's wall starts at once its ends are ragged.

        A column's wall starts `WALL_DEPTH` under the ground (or where a
        cave mouth closes over again), so where the ground steps, the walls
        end in a vertical edge. Each column that starts a wall lower than
        its neighbours' pushes their starts down in a staircase: the start
        of a column `k` columns away, less `k` steps of a random 2 to 5
        rows (whole numbers, fixed per column). A tile that loses its wall
        this way always touches one that has already lost its own (the
        column towards the open one), so no pocket of bare sky is left
        inside a wall.

        Returns:
            np.ndarray: First row with a wall, per column of chunk column
            `cx` (never above where the wall would start without it).

        """
        reach = RAGGED_REACH
        span = np.arange((cx - 1) * CHUNK_SIZE, (cx + 2) * CHUNK_SIZE)
        ground = np.concatenate([
            self.heights(c) for c in (cx - 1, cx, cx + 1)
        ])
        plain = ground + WALL_DEPTH
        start = plain
        if self._caves is not None and self.version >= MOUTHS_VERSION:
            start = np.maximum(
                plain,
                np.concatenate([
                    self._closed_from(c) for c in (cx - 1, cx, cx + 1)
                ]),
            )
        # An open column all the way down would lift its neighbours' walls
        # for good: cap what a column can push.
        source = np.minimum(start, plain + RAGGED_HEIGHT)
        low, high = RAGGED_SLOPES
        step = low + (
            hash2(self._salts["decor"], span, 11) % (high - low + 1)
        ).astype(np.int64)
        total = np.cumsum(step)
        found = start.copy()
        count = len(span)
        for far in range(1, reach + 1):
            # From the column `far` to the right: its start less the steps
            # between, and the same from the left.
            right = source[far:] - (total[far:] - total[:-far])
            found[: count - far] = np.maximum(found[: count - far], right)
            left = source[:-far] - (total[far:] - total[:-far])
            found[far:] = np.maximum(found[far:], left)
        return found[CHUNK_SIZE : 2 * CHUNK_SIZE]

    def _closed_from(self, cx: int) -> np.ndarray:
        """Find where each column of a chunk column is roofed or filled.

        A column that a cave mouth or ravine opens is air from the unbroken
        ground line down to some row; walls are only drawn from there on,
        since above it the tile is open to the sky.

        Returns:
            np.ndarray: First row under the ground that is not open air, per
            column (the ground row itself for a column that is not opened).

        """
        known = self._shut.get(cx)
        if known is not None:
            return known
        assert self._caves is not None  # ruff: ignore[assert]
        x0 = cx * CHUNK_SIZE
        ground = self.heights(cx)
        found = ground.copy()
        pending = np.ones(CHUNK_SIZE, dtype=bool)
        size = CHUNK_SIZE + 2 * MARGIN
        top = int(ground.min())
        while pending.any() and top < BOTTOM:
            window = self._carved(x0 - MARGIN, top - MARGIN, size, size)
            band = window[MARGIN:-MARGIN, MARGIN:-MARGIN]
            rows = np.arange(top, top + CHUNK_SIZE)[:, None]
            # Air over the ground line is open too, whatever the caves say.
            shut = ~(band | (rows < ground[None, :]))
            has = shut.any(axis=0) & pending
            found[has] = top + shut.argmax(axis=0)[has]
            pending &= ~has
            top += CHUNK_SIZE
        found[pending] = BOTTOM
        if len(self._shut) > 256:  # ruff: ignore[magic-value-comparison]
            self._shut.clear()
        self._shut[cx] = found
        return found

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
            found = self._hut_at(cell)
            _make_room(self._huts_made)
            self._huts_made[cell] = found
        return self._huts_made[cell]

    def _well_spot(self, cell: int) -> tuple[int, int] | None:
        """Find a cell's well, remembering it.

        Returns:
            tuple[int, int] | None: As `_well_at`.

        """
        if cell not in self._wells_made:
            found = self._well_at(cell)
            _make_room(self._wells_made)
            self._wells_made[cell] = found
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

    def is_built(self, column: int) -> bool:
        """Tell whether a hut, shrine or well stands on a column.

        Returns:
            bool: True for one; always false before terrain version 16,
            whose spawn point keeps clear of them.

        """
        return self.version >= STRUCTURES_VERSION and bool(
            self._standing(column, column + 1, ("hut", "shrine", "well"))
        )

    def _built_columns(self, x0: int, reach: int = 0) -> set[int]:
        """Find the columns a building stands on, in a chunk and `reach` more.

        Returns:
            set[int]: The columns, which decorations leave alone.

        """
        built: set[int] = set()
        for left, right in self._standing(
            x0 - reach, x0 + CHUNK_SIZE + reach, ("hut", "shrine", "well")
        ):
            built.update(range(left, right))
        return built

    def _hut_at(self, cell: int) -> tuple[int, int] | None:
        """Find the left column and floor row of the hut of a cell.

        Returns:
            tuple[int, int] | None: `None` if the cell has none, or the
            ground there is wet, steep, wooded or not in the plains.

        """
        bits = hash_int(self._salts["hut"], cell, 0)
        if bits % 100 >= HUT_PERCENT:
            return None
        left = (
            cell * HUT_CELL
            + HUT_MARGIN
            + (bits >> 8) % (HUT_CELL - 2 * HUT_MARGIN)
        )
        right = left + HUT_WIDTH
        # From `DOORSTEP_VERSION` the ground outside the door counts too, so
        # the door never opens into it.
        first = left - 1 if self.version >= DOORSTEP_VERSION else left
        tops = [self.surface(x) for x in range(first, right)]
        if max(tops) > WATER_LEVEL - 3 or max(tops) - min(tops) > HUT_SLOPE:
            return None
        if any(self.opening_at(x) for x in range(left - 1, right + 1)):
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
        bits = hash_int(self._salts["well"], cell, 0)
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
        if any(self.opening_at(x) for x in range(left - 1, right + 1)):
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
        bits = hash_int(self._salts["shrine"], cell, 0)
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
                        self.opening_at(x) for x in range(left - 1, right + 1)
                    )
                    and not self._standing(left, right, ("hut",))
                ):
                    found = (left, min(tops), kind)
        _make_room(self._shrines_made)
        self._shrines_made[cell] = found
        return found

    def _shrine_design(self, kind: str) -> tuple[tuple[str, ...], str]:
        """Pick the picture of the shrine of a biome.

        Returns:
            tuple[tuple[str, ...], str]: Its rows and wall block.

        """
        if self.version >= STRUCTURES_VERSION and kind in SHRINES_TIDY:
            return SHRINES_TIDY[kind]
        return SHRINES[kind]

    def _mount_torches(self, plan: dict[tuple[int, int], int]) -> None:
        """Note the picture of each torch of a building, by what holds it.

        A torch in the world gets its picture when it is put there, by
        `mount_variant`; the buildings did not, and showed it at random.
        """
        if self.version < STRUCTURES_VERSION:
            return
        torch = self._ids["torch"]
        solid = self.blocks.solid
        for (x, y), block in plan.items():
            if block != torch:
                continue
            held = [
                solid[plan.get(tile, AIR)]
                for tile in ((x, y + 1), (x, y - 1), (x - 1, y), (x + 1, y))
            ]
            if held[0] or held[1]:
                self._mounts[x, y] = MOUNT_FLOOR
            elif held[2]:
                self._mounts[x, y] = MOUNT_LEFT
            else:
                self._mounts[x, y] = MOUNT_RIGHT if held[3] else MOUNT_FLOOR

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
            rows, wall = self._shrine_design(kind)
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
            self._mount_torches(plan)
            for (x, y), block in plan.items():
                lx, ly = x - x0, y - y0
                if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
                    blocks[ly, lx] = block

    def _rooms_if_any(
        self, walls: np.ndarray | None, x0: int, y0: int
    ) -> np.ndarray | None:
        """Add the walls of huts and shrines, from `ROOMS_VERSION` on.

        Returns:
            np.ndarray | None: As `_room_walls`.

        """
        if self.decorate and self.version >= ROOMS_VERSION:
            return self._room_walls(walls, x0, y0)
        return walls

    def _room_walls(
        self, walls: np.ndarray | None, x0: int, y0: int
    ) -> np.ndarray | None:
        """Hang a background wall behind the room of each hut and shrine.

        Only the tiles inside the roof and side walls get one (the doorway
        of a hut too), never the air around the building.

        Returns:
            np.ndarray | None: `walls` with the rooms added; a new array if
            it was `None` and a room lies in the chunk, else as it was.

        """
        known = self._walls
        if not {"plank_backwall", *ROOM_WALLS.values()} <= known.keys():
            return walls
        found: list[tuple[int, int, int]] = []
        for cell in range(
            (x0 - HUT_WIDTH) // HUT_CELL, (x0 + CHUNK_SIZE) // HUT_CELL + 1
        ):
            hut = self._hut_spot(cell)
            if hut is None:
                continue
            found.extend(
                (x, y, known["plank_backwall"])
                for x, y in hut_room(hut[0], hut[1])
            )
        first = (x0 - SHRINE_CELL // 4) // SHRINE_CELL - 1
        for cell in range(first, (x0 + CHUNK_SIZE) // SHRINE_CELL + 1):
            shrine = self._shrine_at(cell)
            if shrine is None:
                continue
            left, floor, kind = shrine
            rows, block = self._shrine_design(kind)
            found.extend(
                (x, y, known[ROOM_WALLS[block]])
                for x, y in shrine_room(rows, left, floor)
            )
        for x, y, wall in found:
            lx, ly = x - x0, y - y0
            if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
                if walls is None:
                    walls = np.zeros((CHUNK_SIZE, CHUNK_SIZE), dtype=np.uint8)
                walls[ly, lx] = wall
        return walls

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
            # Beside the open door the torch hung in the air.
            hung = 3 if self.version >= STRUCTURES_VERSION else 2
            plan[left + 1, floor - hung] = ids["torch"]
            plan[left + HUT_WIDTH - 2, floor - 1] = ids["campfire"]
            self._mount_torches(plan)
            for (x, y), block in plan.items():
                lx, ly = x - x0, y - y0
                if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
                    blocks[ly, lx] = block

    def _vault_at(self, cell_x: int, cell_y: int) -> tuple[int, int] | None:
        """Find the corner of the vault of a cell, if it has one.

        Returns:
            tuple[int, int] | None: Outer left column and top row.

        """
        if self.version >= POLISH_VERSION:
            wide, high = VAULT_BOX
            cell, percent = VAULT_CELL_V5, VAULT_PERCENT_V5
        else:
            wide, high = (size + 2 for size in VAULT_SIZE)
            cell, percent = VAULT_CELL, VAULT_PERCENT
        bits = hash_int(self._salts["vault"], cell_x, cell_y)
        if bits % 100 >= percent:
            return None
        left = cell_x * cell[0] + (bits >> 8) % (cell[0] - wide)
        top = cell_y * cell[1] + (bits >> 16) % (cell[1] - high)
        if not (VAULT_ROWS[0] <= top and top + high < VAULT_ROWS[1]):
            return None
        return left, top

    def _vault_design(self, cell_x: int, cell_y: int) -> VaultDesign:
        """Work out the shape of the vault of a cell (terrain version 5).

        Returns:
            VaultDesign: Its rooms, chest and, rarely, a dim crystal.

        """
        key = (cell_x, cell_y)
        known = self._designs.get(key)
        if known is not None:
            return known
        salt = self._salts["vault_shape"]
        dice = Dice(
            lambda draw: hash_int(salt, cell_x * VAULT_DRAWS + draw, cell_y)
        )
        luck = hash_int(self._salts["vault"], cell_x, cell_y) >> 24
        lit = luck % 100 < VAULT_LIGHT_PERCENT
        design = design_vault(dice, lit=lit)
        if len(self._designs) > VAULT_KEEP:
            self._designs.clear()
        self._designs[key] = design
        return design

    def nearest_vault(self, column: int, row: int) -> tuple[int, int]:
        """Find the chest of the vault closest to a tile.

        Returns:
            tuple[int, int]: The tile of its treasure chest.

        Raises:
            LookupError: No vault is anywhere near.

        """
        modern = self.version >= POLISH_VERSION
        cell = VAULT_CELL_V5 if modern else VAULT_CELL
        best: tuple[int, int] | None = None
        best_distance = 0
        for ring in range(1, 40):
            cx, cy = column // cell[0], row // cell[1]
            for cell_x in range(cx - ring, cx + ring + 1):
                for cell_y in range(cy - ring, cy + ring + 1):
                    spot = self._vault_at(cell_x, cell_y)
                    if spot is None:
                        continue
                    if modern:
                        inside = self._vault_design(cell_x, cell_y).chest
                        chest = (spot[0] + inside[0], spot[1] + inside[1])
                    else:
                        wide, high = VAULT_SIZE
                        chest = (spot[0] + 1 + wide // 2, spot[1] + high)
                    distance = abs(chest[0] - column) + abs(chest[1] - row)
                    if best is None or distance < best_distance:
                        best, best_distance = chest, distance
            if best is not None and best_distance <= ring * cell[0]:
                return best
        msg = "no vault"
        raise LookupError(msg)

    def _vaults(self, blocks: np.ndarray, x0: int, y0: int) -> None:
        """Bury small rooms with a treasure chest, one per cell at most."""
        modern = self.version >= POLISH_VERSION
        if modern:
            wide, high = VAULT_BOX
            cell = VAULT_CELL_V5
        else:
            wide, high = (size + 2 for size in VAULT_SIZE)
            cell = VAULT_CELL
        first_x = (x0 - wide) // cell[0]
        last_x = (x0 + CHUNK_SIZE) // cell[0]
        first_y = (y0 - high) // cell[1]
        last_y = (y0 + CHUNK_SIZE) // cell[1]
        ids = self._ids
        for cell_x in range(first_x, last_x + 1):
            for cell_y in range(first_y, last_y + 1):
                spot = self._vault_at(cell_x, cell_y)
                if spot is None:
                    continue
                if modern:
                    self._stamp_design(blocks, x0, y0, spot, (cell_x, cell_y))
                else:
                    self._stamp_vault(blocks, x0, y0, *spot, ids)

    def _stamp_design(
        self,
        blocks: np.ndarray,
        x0: int,
        y0: int,
        corner: tuple[int, int],
        cell: tuple[int, int],
    ) -> None:
        """Draw the designed vault of a cell.

        It is lit by nothing but, rarely, a dim crystal far from its chest.
        """
        design = self._vault_design(*cell)
        left, top = corner
        ids = self._ids
        wall = ids[
            VAULT_WALLS.get(
                self._biome_at(left + design.chest[0]).name, "stone_bricks"
            )
        ]
        plan: dict[tuple[int, int], int] = dict.fromkeys(design.air, AIR)
        plan.update(dict.fromkeys(walls_around(design), wall))
        plan[design.chest] = ids["treasure_chest"]
        if design.light is not None:
            plan[design.light] = ids["glow_crystal"]
        for (dx, dy), block in plan.items():
            lx, ly = left + dx - x0, top + dy - y0
            if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
                blocks[ly, lx] = block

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
        bits = hash_int(self._salts["mine"], cell_x, cell_y)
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
        if self.version >= STRUCTURES_VERSION and self._vault_near(
            left, row - 3, left + length, row + 2
        ):
            return None
        return left, row, length

    def _vault_near(
        self, left: int, top: int, right: int, bottom: int
    ) -> bool:
        """Tell whether a vault, with a tile around it, touches a box.

        Returns:
            bool: True if one does.

        """
        wide, high = VAULT_BOX
        cell = VAULT_CELL_V5
        for cell_x in range(
            (left - wide - 1) // cell[0], (right + 1) // cell[0] + 1
        ):
            for cell_y in range(
                (top - high - 1) // cell[1], (bottom + 1) // cell[1] + 1
            ):
                corner = self._vault_at(cell_x, cell_y)
                if (
                    corner is not None
                    and corner[0] - 1 < right
                    and left < corner[0] + wide + 1
                    and corner[1] - 1 < bottom
                    and top < corner[1] + high + 1
                ):
                    return True
        return False

    def _mines(  # ruff: ignore[complex-structure]
        self, blocks: np.ndarray, x0: int, y0: int
    ) -> None:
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
                open_above = None
                if self._caves is not None and self.version >= BEAMS_VERSION:
                    # A beam needs solid ground above it, not a cave's air.
                    open_above = self._carved(left, row - 3, length, 1)[0]
                for dx in range(length):
                    x = left + dx
                    plan[x, row + 1] = ids["oak_planks"]
                    for lift in (0, 1, 2):
                        plan[x, row - lift] = AIR
                    if dx % MINE_BEAM_EVERY == 0 and not (
                        open_above is not None and open_above[dx]
                    ):
                        plan[x, row - 2] = ids["oak_planks"]
                    if dx % MINE_TORCH_EVERY == MINE_TORCH_EVERY // 2:
                        plan[x, row] = ids["torch"]
                plan[left + length - 1, row] = ids["treasure_chest"]
                self._mount_torches(plan)
                if self.version >= DEEP_VERSION:
                    self._unhang(blocks, x0, y0, (left, row - 3, length))
                for (x, y), block in plan.items():
                    lx, ly = x - x0, y - y0
                    if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
                        blocks[ly, lx] = block

    def _unhang(
        self,
        blocks: np.ndarray,
        x0: int,
        y0: int,
        span: tuple[int, int, int],
    ) -> None:
        """Turn sand and gravel into stone along a row of tiles.

        Used above a corridor, where loose blocks would hang over it.
        """
        left, row, length = span
        y = row - y0
        if not 0 <= y < CHUNK_SIZE:
            return
        for x in range(max(left, x0), min(left + length, x0 + CHUNK_SIZE)):
            if blocks[y, x - x0] in self._falls:
                blocks[y, x - x0] = self._ids["stone"]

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
        self,
        blocks: np.ndarray,
        columns: np.ndarray,
        rows: np.ndarray,
        names: list[str],
    ) -> None:
        """Cover lakes in the tundra with a skin of ice.

        From terrain version 16 a single column of the tundra among other
        ground leaves its water open: a lone tile of ice held by nothing.
        """
        if not rows[0] <= WATER_LEVEL <= rows[-1]:
            return
        cold = np.array([name == "tundra" for name in names])
        if self.version >= STRUCTURES_VERSION and cold.any():
            around = self.biome_names(
                np.arange(int(columns[0]) - 1, int(columns[-1]) + 2)
            )
            wide = np.array([name == "tundra" for name in around])
            cold &= wide[:-2] | wide[2:]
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

    def _shore(self, columns: np.ndarray) -> np.ndarray:
        """Find the columns within `CATTAIL_REACH` columns of a lake or river.

        Returns:
            np.ndarray: True where there is water close enough (always, in
            terrain before version 17).

        """
        if self.version < SHORES_VERSION:
            return np.ones(len(columns), dtype=np.bool_)
        reach = CATTAIL_REACH
        left = int(columns[0]) - reach - 1
        right = int(columns[-1]) + reach + 2
        rows = self._surface_rows(np.arange(left, right))
        low = rows > WATER_LEVEL
        # A one tile dip between dry columns stays dry (see `_puddles`).
        wet = low[1:-1] & ((rows[1:-1] > WATER_LEVEL + 1) | low[:-2] | low[2:])
        # `wet[i]` is column `left + 1 + i`; look `reach` columns each way.
        near = np.zeros(len(columns), dtype=np.bool_)
        for shift in range(-reach, reach + 1):
            first = reach + 1 + shift - 1
            near |= wet[first : first + len(columns)]
        return near

    def _puddles(self, columns: np.ndarray, heights: np.ndarray) -> np.ndarray:
        """Find the columns of a dip with a single tile of water in it.

        Returns:
            np.ndarray: True for a column deep enough for one tile of
            water, with dry land on both sides (terrain version 16 leaves
            it dry).

        """
        if self.version < STRUCTURES_VERSION:
            return np.zeros(len(columns), dtype=np.bool_)
        wet = np.concatenate((
            [self.surface(int(columns[0]) - 1)],
            heights,
            [self.surface(int(columns[-1]) + 1)],
        ))
        lone = (wet > WATER_LEVEL)[1:-1]
        lone &= wet[:-2] <= WATER_LEVEL
        lone &= wet[2:] <= WATER_LEVEL
        return lone & (heights == WATER_LEVEL + 1)

    def _flood(
        self,
        blocks: np.ndarray,
        columns: np.ndarray,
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
            ((heights > WATER_LEVEL) & ~self._puddles(columns, heights))[
                None, :
            ]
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
        key = (column, room, shore)
        known = self._land.get(key)
        if known is None:
            known = all(
                self.surface(column + d) <= WATER_LEVEL - shore
                and (self._caves is None or not self.opening_at(column + d))
                for d in range(-room, room + 1)
            )
            _make_room(self._land)
            self._land[key] = known
        return known

    def dry_column(self, near: int, *, reach: int = 4000) -> int:
        """Find the closest column that is dry land to start on.

        Dry land with room on both sides and no beach is preferred, up to
        `SPAWN_REACH` columns away; failing that any dry column with dry
        neighbours will do.

        Returns:
            int: `near` if it is good land, else the nearest good column.

        """
        known = self._dry.get((near, reach))
        if known is None:
            known = self._find_dry(near, reach)
            _make_room(self._dry)
            self._dry[near, reach] = known
        return known

    def _find_dry(self, near: int, reach: int) -> int:
        # What each pass asks for besides dry land: level ground, and a tree
        # close by.
        passes = [
            (SPAWN_ROOM, SPAWN_SHORE, SPAWN_REACH, False, False),
            (2, 1, reach, False, False),
        ]
        if self.version >= STRUCTURES_VERSION:
            # Dry land first on level ground: a lake at the home column
            # sent the spawn point up a cliff or a peak.
            passes.insert(
                0, (SPAWN_ROOM, SPAWN_SHORE, SPAWN_REACH, True, False)
            )
        if self.version >= HILL_WOOD_VERSION:
            # Where no level ground has a tree in reach (a plain of
            # meadows, say), uneven ground with one is better than level
            # ground without.
            passes.insert(
                0, (SPAWN_ROOM, SPAWN_SHORE, SPAWN_REACH, False, True)
            )
        if self.version >= WOOD_VERSION:
            passes.insert(
                0, (SPAWN_ROOM, SPAWN_SHORE, SPAWN_REACH, True, True)
            )
        for room, shore, limit, level, wood in passes:
            for step in range(limit):
                for column in (near + step, near - step):
                    if (
                        self.is_land(column, room, shore)
                        and (not level or self._is_level(column))
                        and (not wood or self._has_wood(column))
                    ):
                        return column
        return near

    def _has_wood(self, column: int) -> bool:
        """Tell whether a tree's trunk stands within `SPAWN_WOOD` columns.

        Returns:
            bool: True if the first minutes of a game can find wood.

        """
        # A building takes the trunk of a tree on its columns.
        return any(
            not self.is_built(trunk)
            for trunk, _, _ in self._trees_near(
                column - SPAWN_WOOD, column + SPAWN_WOOD + 1
            )
        )

    def _is_level(self, column: int) -> bool:
        """Tell whether the ground around a column rises and falls little.

        Returns:
            bool: True if the surface within `SPAWN_LEVEL` columns spans no
            more than `SPAWN_LEVEL` rows.

        """
        reach, rows = SPAWN_LEVEL
        tops = [self.surface(column + d) for d in range(-reach, reach + 1)]
        return max(tops) - min(tops) <= rows

    def _mount_variants(self, chunk: Chunk, x0: int, y0: int) -> None:
        """Give the torches of buildings the picture `_mount_torches` noted."""
        if self.version < STRUCTURES_VERSION:
            return
        torches = np.nonzero(chunk.blocks == self._ids["torch"])
        for y, x in zip(*(a.tolist() for a in torches), strict=True):
            chunk.variants[y, x] = self._mounts.get((x0 + x, y0 + y), 0)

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

    def _ground(  # ruff: ignore[too-many-locals, complex-structure, too-many-arguments]
        self,
        columns: np.ndarray,
        rows: np.ndarray,
        heights: np.ndarray,
        names: list[str],
        *,
        hollow: np.ndarray | None = None,
        rim: np.ndarray | None = None,
    ) -> np.ndarray:
        """Lay out dirt, stone, caves and pockets for a chunk's tiles.

        From terrain version 8 the caves are `hollow`, or worked out here
        when it is not given. `rim` is the caves of the chunk with two more
        rows above and below and a column on each side, which terrain
        versions 11 and 12 need to tell cave floors and stray tiles.
        """  # ruff: ignore[docstring-missing-returns]
        ids = self._ids
        depth = rows[:, None] - heights[None, :]
        out = np.zeros((len(rows), len(columns)), dtype=np.uint16)
        solid = (depth >= 0) & (rows[:, None] < BOTTOM)
        is_dirt, in_body, in_base = self._layering(
            columns, rows, heights, names
        )
        grid_x = np.broadcast_to(columns[None, :], depth.shape)
        grid_y = np.broadcast_to(rows[:, None], depth.shape)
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
            out[in_body[:, index], index] = ids[biome.body]
            if biome.base is not None:
                out[solid[:, index] & in_base[:, index], index] = ids[
                    biome.base
                ]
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
                # Before there was a soft snow block, a peak had the tile
                # that is now `snowy_grass`.
                top = "snow" if self.version >= SNOW_VERSION else "snowy_grass"
            out[column == 0, index] = ids[top]
        if self.version >= SNOW_VERSION:
            self._lay_snow(out, depth, columns, heights, names)
        lands = None
        if self.version >= DEEP_VERSION and int(depth.max()) >= DEEP_FROM:
            lands = self._deepen(out, depth, columns, rows)
        if self._caves is not None:
            if hollow is None:
                hollow = self._carved(
                    int(columns[0]), int(rows[0]), len(columns), len(rows)
                )
            out[hollow] = AIR
            if lands is not None and rim is not None:
                self._floors(out, depth, lands, rim[:, 1:-1], columns, rows)
            if self.version >= SETTLED_VERSION and rim is not None:
                self._settle(out, rim[:, 1:-1])
            if self.version >= TIDIER_VERSION and rim is not None:
                self._strays(out, rim, columns, rows, heights)
            return out
        self._carve(out, grid_x, grid_y, depth)
        if self.version >= 2:  # ruff: ignore[magic-value-comparison]
            self._line_caves(out, names, grid_x, grid_y, depth)
        return out

    def _lands(self, columns: np.ndarray, rows: np.ndarray) -> np.ndarray:
        """Find the biome each tile of a block of tiles takes its rock from.

        Returns:
            np.ndarray: A biome name for every tile, indexed `[row, column]`.

        """
        first = int(columns[0]) - strata.REACH
        wide = np.array(
            self.biome_names(
                np.arange(first, int(columns[-1]) + strata.REACH + 1)
            )
        )
        grid_x = np.broadcast_to(columns[None, :], (len(rows), len(columns)))
        grid_y = np.broadcast_to(rows[:, None], grid_x.shape)
        found: np.ndarray = wide[
            strata.kinds(first, grid_x, grid_y, self._deep_salts)
        ]
        return found

    def _deepen(
        self,
        out: np.ndarray,
        depth: np.ndarray,
        columns: np.ndarray,
        rows: np.ndarray,
    ) -> np.ndarray:
        """Turn the stone of a chunk into each biome's own deep rock.

        Returns:
            np.ndarray: The biome name each tile took its rock from.

        """
        lands = self._lands(columns, rows)
        grid_x = np.broadcast_to(columns[None, :], depth.shape)
        grid_y = np.broadcast_to(rows[:, None], depth.shape)
        stone = out == self._ids["stone"]
        rock_depth = depth
        if self.version >= LAYERS_VERSION:
            # The deep rock lies at a depth of its own, not at a fixed one
            # under the surface.
            rock_depth = (
                depth
                + np.round(
                    self._wander("layer_deep", columns, LAYER_DEEP)
                ).astype(np.int64)[None, :]
            )
        for name in np.unique(lands):
            if name not in strata.STEPS:
                continue
            block, hit = strata.layer(
                str(name),
                rock_depth,
                grid_x,
                grid_y,
                self._deep_salts,
                self._ids,
            )
            mask = stone & hit & (lands == name)
            out[mask] = block[mask]
        return lands

    def _settle(self, out: np.ndarray, rim: np.ndarray) -> None:
        """Turn loose sand and gravel over a cave's air into firm rock.

        Sand hung in the roof of a cave mouth in the desert, or gravel in a
        shallow cave, would fall the moment the ground under it was touched.
        """
        ids = self._ids
        firm = {
            ids["sand"]: ids["sandstone"],
            ids["red_sand"]: ids["red_sandstone"],
        }
        height = out.shape[0]
        hanging = np.isin(out, self._falls) & rim[3 : height + 3]
        for block in np.unique(out[hanging]):
            out[hanging & (out == block)] = firm.get(int(block), ids["stone"])

    def _strays(
        self,
        out: np.ndarray,
        rim: np.ndarray,
        columns: np.ndarray,
        rows: np.ndarray,
        heights: np.ndarray,
    ) -> None:
        """Clear the blocks that touch no other block, even corner to corner.

        What carving leaves behind, such as the turf at the lip of a cave
        mouth with the ground under it dug away, would float. The tiles
        around the chunk are worked out from the land and the caves.
        """
        height = len(rows)
        edge = np.array([
            self.surface(int(columns[0]) - 1),
            *heights.tolist(),
            self.surface(int(columns[-1]) + 1),
        ])
        around = np.arange(int(rows[0]) - 2, int(rows[-1]) + 3)
        solid = (around[:, None] >= edge[None, :]) & (around[:, None] < BOTTOM)
        solid &= ~rim
        near = np.zeros(out.shape, dtype=bool)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy or dx:
                    near |= solid[
                        2 + dy : height + 2 + dy,
                        1 + dx : len(columns) + 1 + dx,
                    ]
        out[(out != AIR) & ~near] = AIR

    def _floors(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
        self,
        out: np.ndarray,
        depth: np.ndarray,
        lands: np.ndarray,
        rim: np.ndarray,
        columns: np.ndarray,
        rows: np.ndarray,
    ) -> None:
        """Cover cave floors with their biome's ground, and drop no sand.

        Sand in the desert, snow in the tundra and so on; and no sand or
        gravel is left hanging over a cave.
        """
        ids = self._ids
        height = out.shape[0]
        above, above2 = rim[1 : height + 1], rim[0:height]
        below = rim[3 : height + 3]
        solid = ~rim[2 : height + 2]
        host = np.isin(out, self._hosts)
        # Sand and gravel over air would fall: it becomes the rock around it.
        loose = (
            np.isin(out, self._falls) & below & (depth >= strata.FLOOR_FROM)
        )
        out[loose] = np.where(
            lands[loose] == "desert", ids["sandstone"], ids["stone"]
        )
        thick = (
            noise2(
                self._deep_salts["floor"],
                np.broadcast_to(columns[None, :], out.shape),
                np.broadcast_to(rows[:, None], out.shape),
                strata.FLOOR_WAVE,
            )
            > strata.FLOOR_DEEP
        )
        deep = depth >= strata.FLOOR_FROM
        for name, block in strata.FLOORS.items():
            mine = (lands == name) & deep & solid & host
            top = mine & above & ~below
            out[top] = ids[block]
            # A second tile under it where the floor is thick.
            second = np.zeros_like(top)
            second[1:] = top[:-1] & thick[:-1]
            out[second & mine & ~above & above2 & ~below] = ids[block]

    def _layering(
        self,
        columns: np.ndarray,
        rows: np.ndarray,
        heights: np.ndarray,
        names: list[str],
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Work out which tiles of a chunk lie in which layer under the ground.

        From terrain version 7 the layers vary in thickness, and the dirt
        and the biome's `base` are measured from `_drape`.

        Returns:
            tuple[np.ndarray, np.ndarray, np.ndarray]: Masks shaped like the
            tiles: within the dirt, the biome's `body` and its `base`.

        """
        depth = rows[:, None] - heights[None, :]
        layered = depth
        swing = 2.0 * noise1(self._salts["dirt"], columns, 20.0)
        body_rows = np.array([BIOMES[name].depth for name in names])
        base_rows = np.full(len(columns), BASE_ROWS)
        if self.version >= ERODE_VERSION:
            amount, wave = DIRT_FINE
            swing += amount * noise1(self._salts["dirt_fine"], columns, wave)
            layered = rows[:, None] - self._drape(columns, heights)[None, :]
            body_rows, base_rows = self._strata(columns, body_rows)
        if self.version >= LAYERS_VERSION:
            swing += self._wander("layer_dirt", columns, LAYER_DIRT)
        dirt_rows = DIRT_ROWS + np.round(swing).astype(np.int64)
        if self.version >= LAYERS_VERSION:
            dirt_rows = np.maximum(dirt_rows, DIRT_LEAST)
        in_dirt = layered < dirt_rows[None, :]
        in_body = (depth >= 0) & (depth < body_rows[None, :])
        in_base = (depth >= body_rows[None, :]) & (
            layered < (body_rows + base_rows)[None, :]
        )
        if self.version >= LAYERS_VERSION:
            return self._lenses(
                columns,
                rows,
                (in_dirt, in_body, in_base),
                (depth, body_rows, base_rows),
                names,
            )
        return in_dirt, in_body, in_base

    def _wander(
        self,
        name: str,
        columns: np.ndarray,
        terms: tuple[tuple[float, float], ...],
    ) -> np.ndarray:
        """Sum noises along the land, each with its own salt, in rows.

        `terms` are the rows and the wavelength of every noise; the first is
        slow and the others quicker, so a boundary rises and falls over long
        stretches and is also a little ragged (terrain version 31).

        Returns:
            np.ndarray: One value per column.

        """
        total = np.zeros(len(columns))
        for index, (amount, wave) in enumerate(terms):
            salt = (self._salts[name] + index * 0x9E3779B1) & 0xFFFFFFFF
            total += amount * noise1(salt, columns, wave)
        return total

    def _lenses(  # ruff: ignore[too-many-locals]
        self,
        columns: np.ndarray,
        rows: np.ndarray,
        masks: tuple[np.ndarray, np.ndarray, np.ndarray],
        sizes: tuple[np.ndarray, np.ndarray, np.ndarray],
        names: list[str],
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Cross the layers with flat lenses of their neighbours.

        Stone patches reach up into the dirt, pockets of dirt lie in the
        stone, and, where a biome has a `base`, its `body` (sand) drops in
        lenses into the base (sandstone) while the base reaches up into the
        body and down into the stone; the noises are flat, so a lens is a
        few rows thick and many columns wide (terrain version 31).

        Returns:
            tuple[np.ndarray, np.ndarray, np.ndarray]: The masks given, with
            the lenses worked in, so that no tile is in both of the last two.

        """
        in_dirt, in_body, in_base = masks
        depth, body_rows, base_rows = sizes

        def lens(name: str, shape: tuple[float, float, float]) -> np.ndarray:
            found: np.ndarray = noise2(
                self._salts[name],
                columns[None, :],
                rows[:, None] * shape[1],
                shape[0],
            )
            return found

        soil = np.array([
            BIOMES[name].base is None and BIOMES[name].top != "stone"
            for name in names
        ])[None, :]
        stone = (lens("lens_stone", LENS_STONE) > LENS_STONE[2]) & soil
        in_dirt &= ~(stone & (depth >= LENS_TOP))
        pocket = lens("lens_dirt", LENS_DIRT) > (
            LENS_DIRT[2] + LENS_DEPTH * np.maximum(depth, 0)
        )
        in_dirt |= pocket & soil & (depth > DIRT_ROWS)
        banded = np.array([BIOMES[name].base is not None for name in names])
        if not banded.any():
            return in_dirt, in_body, in_base
        sand = lens("lens_body", LENS_BODY)
        rock = lens("lens_base", LENS_BASE)
        reach = (depth >= 0) & (
            depth < (body_rows + base_rows)[None, :] + LENS_REACH
        )
        drops = (sand > LENS_BODY[2]) & in_base
        thin = (sand < -LENS_BODY[2]) & in_base & (depth > body_rows[None, :])
        rises = (rock > LENS_BASE[2]) & in_body & (depth >= LENS_TOP)
        sinks = (rock < -LENS_BASE[2]) & reach & ~in_body & ~in_base
        base = (in_base | rises | sinks) & ~drops & ~thin
        body = (in_body | drops) & ~rises
        return (
            in_dirt,
            np.where(banded[None, :], body, in_body),
            np.where(banded[None, :], base, in_base),
        )

    def _drape(self, columns: np.ndarray, heights: np.ndarray) -> np.ndarray:
        """Find the row each column's layers are measured from.

        That is its own surface, or lower where the ground beside it is
        lower on average: under the edge of high ground the layers sink
        towards the land below, so they drape over the cliff (terrain
        version 7).

        Returns:
            np.ndarray: One row per column, never above its surface.

        """
        first = int(columns[0]) - DRAPE
        last = int(columns[-1]) + DRAPE
        around = np.concatenate([
            self.heights(cx) for cx in range(first >> 5, (last >> 5) + 1)
        ])
        start = first - (first >> 5) * CHUNK_SIZE
        around = around[start : start + len(columns) + 2 * DRAPE]
        window = np.ones(2 * DRAPE + 1) / (2 * DRAPE + 1)
        mean = np.convolve(around, window, mode="valid")
        draped: np.ndarray = np.maximum(heights, np.round(mean)).astype(
            np.int64
        )
        return draped

    def _strata(
        self, columns: np.ndarray, body_rows: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """Vary the thickness of the layers under each column.

        A biome's top layer swings by a share of its usual thickness, and
        never vanishes; the layer of its `base` swings by a few rows
        (terrain version 7).

        Returns:
            tuple[np.ndarray, np.ndarray]: Rows of the biome's `body`, and
            of its `base`, one per column.

        """
        share, wave, fine, fine_wave = STRATA
        swing = share * body_rows * noise1(
            self._salts["strata"], columns, wave
        ) + fine * noise1(self._salts["strata_fine"], columns, fine_wave)
        if self.version >= LAYERS_VERSION:
            (share_slow, wave_slow), (fine_rows, wave_fine) = LAYER_BODY
            swing += share_slow * body_rows * noise1(
                self._salts["layer_body"], columns, wave_slow
            ) + fine_rows * noise1(
                self._salts["layer_body"] + 1, columns, wave_fine
            )
        body = np.where(
            body_rows > 0,
            np.maximum(1, np.round(body_rows + swing)),
            0,
        ).astype(np.int64)
        amount, base_wave = BASE_SWING
        wander = amount * noise1(
            self._salts["strata_base"], columns, base_wave
        )
        if self.version >= LAYERS_VERSION:
            wander += self._wander("layer_base", columns, LAYER_BASE)
        base = np.round(BASE_ROWS + wander).astype(np.int64)
        if self.version >= LAYERS_VERSION:
            base = np.clip(base, 0, BASE_MOST)
        return body, base

    def body_rows(self, column: int) -> int:
        """Rows of a column's biome `body` under its surface.

        Returns:
            int: As thick as `_ground` lays it.

        """
        names = self.biome_names(np.array([column]))
        rows = np.array([BIOMES[names[0]].depth])
        if self.version < ERODE_VERSION:
            return int(rows[0])
        return int(self._strata(np.array([column]), rows)[0][0])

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
        out[self._ravine_mask(grid_x, grid_y, depth)] = AIR

    def _ravine_mask(
        self, grid_x: np.ndarray, grid_y: np.ndarray, depth: np.ndarray
    ) -> np.ndarray:
        """Find the tiles of a grid that ravines cut open.

        Returns:
            np.ndarray: True where the ground is split open.

        """
        columns = grid_x[0]
        # Blocks stacked in a column of blocks ask about the same columns.
        key = columns.tobytes()
        known = self._ravine_columns.get(key)
        if known is None:
            inside = self._ravine_noise(columns)
            if len(self._ravine_columns) > _LUSH_CACHE:
                self._ravine_columns.clear()
            known = self._ravine_columns[key] = (
                inside,
                bool((inside > RAVINE_LEVEL).any()),
            )
        inside, any_inside = known
        if not any_inside:
            # The crack only narrows with depth, so no column has one.
            return np.zeros(depth.shape, dtype=bool)
        ravine_depth = self._ravine_depth(columns)
        narrow = RAVINE_LEVEL + (1.0 - RAVINE_LEVEL) * RAVINE_TAPER * (
            depth / ravine_depth[None, :]
        )
        crack = inside[None, :] > narrow
        surface = grid_y - depth
        crack &= (depth >= 0) & (depth < ravine_depth[None, :])
        crack &= surface <= WATER_LEVEL - 3
        crack &= (np.abs(grid_x) > RAVINE_SPAWN) & (grid_y < BOTTOM - 4)
        return crack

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
        # Trees, rocks and buildings ask about the same columns over and over.
        known = self._ravines_known.get(column)
        if known is None:
            value = self._ravine_noise(np.array([column]))[0]
            known = bool(
                value > RAVINE_LEVEL
                and self.surface(column) <= WATER_LEVEL - 3
            )
            if len(self._ravines_known) > _LUSH_CACHE:
                self._ravines_known.clear()
            self._ravines_known[column] = known
        return known

    def opening_at(self, column: int) -> bool:
        """Whether a ravine or a cave mouth opens the ground at a column.

        Returns:
            bool: True where the surface tile is cut away.

        """
        if self.ravine_at(column):
            return True
        if self._caves is None:
            return False
        cx = column >> 5
        known = self._open.get(cx)
        if known is None:
            if len(self._open) > 256:  # ruff: ignore[magic-value-comparison]
                self._open.clear()
            known = self._open[cx] = self._caves.openings(
                np.arange(cx * CHUNK_SIZE, (cx + 1) * CHUNK_SIZE),
                self.heights(cx),
            )
        return bool(known[column & (CHUNK_SIZE - 1)])

    def _ore_into(
        self,
        blocks: np.ndarray,
        x0: int,
        y0: int,
        window: np.ndarray | None = None,
    ) -> None:
        stone = self._ids["stone"]
        hosts = self._hosts if self.version >= DEEP_VERSION else [stone]
        for x, y, name in self._ore_veins(x0, y0, window):
            lx, ly = x - x0, y - y0
            if (
                0 <= lx < CHUNK_SIZE
                and 0 <= ly < CHUNK_SIZE
                and blocks[ly, lx] in hosts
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
        # A building takes the trunk of a tree beside the chunk too, whose
        # crown would reach in and hang there alone.
        wide = (
            self._built_columns(x0, TREE_REACH)
            if self.version >= TIDIER_VERSION
            else built
        )
        taken = self._trees(blocks, wide, x0, y0)
        puddles = self._puddles(columns, heights)
        shore = self._shore(columns)
        spots = []
        for index, name in enumerate(names):
            ground = int(heights[index])
            wet = (
                ground > WATER_LEVEL and not puddles[index]
            )  # a lake: lilies float on top
            row = WATER_LEVEL if wet else ground
            if int(columns[index]) not in built and (
                y0 < row < y0 + CHUNK_SIZE + MAX_STACK
            ):
                spots.append((index, name, ground, row, wet))
        if not spots:
            self._drifts(blocks, columns, heights, names, y0)
            return
        rest = self._resting(blocks, columns, heights, names, y0)
        sides = (-1, 0, 1) if self.version >= TIDY_TREES_VERSION else (0,)
        for index, name, ground, row, wet in spots:
            x = int(columns[index])
            below = self._ids["water"] if wet else int(rest[index])
            if self.opening_at(x):
                continue
            for stack in self._candidates(
                x, ground, name, wet=wet, shore=bool(shore[index])
            ):
                ids = [self._ids[block] for block in stack]
                # From version 9 a tree's base beside it counts too: a fallen
                # log next to a trunk reads as a wide trunk.
                if not self._rests_on(ids[0], below) or any(
                    (x + side, row - 1 - up) in taken
                    for up in range(len(ids) + 1)
                    for side in sides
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
            for dx, dy, block in self._shape(wood, trunk):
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
        rest = None
        for index, name in enumerate(names):
            ground = int(heights[index])
            if name not in DRIFT_BIOMES and not (
                name == "mountains" and ground <= BASE - SNOW_LINE
            ):
                continue
            if self.opening_at(int(columns[index])):
                continue
            height = (
                2
                if swell[index] > DRIFT_TALL
                else int(swell[index] > DRIFT_LEVEL)
            )
            if height and self.version >= STRUCTURES_VERSION:
                # The ground under a drift may be gone: caves cut off a
                # peak, and the rock the anchoring cleared, leave air there.
                if rest is None:
                    rest = self._resting(blocks, columns, heights, names, y0)
                if not self.blocks.solid[rest[index]]:
                    continue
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
            hollow = rim = None
            if self._caves is not None and self.version >= TIDIER_VERSION:
                # Work out the caves the way the chunk below does, so a tile
                # it clears is not rested on.
                rim = self._carved(
                    int(columns[0]) - 1,
                    int(rows[0]) - 2,
                    len(columns) + 2,
                    len(rows) + 4,
                )
                hollow = rim[2:-2, 1:-1]
            tiles = self._ground(
                columns, rows, heights, names, hollow=hollow, rim=rim
            )
            self._flood(tiles, columns, rows, heights)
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
        self,
        x: int,
        ground: int,
        biome: str,
        *,
        wet: bool,
        shore: bool = True,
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
            yield from self._wild(x, ground, biome, shore=shore)

    def _luck(self, x: int) -> float:
        """Draw the number that column `x` rolls its decoration chances on.

        Returns:
            float: A number in `[0, 1)`.

        """
        return (hash_int(self._salts["decor"], x, 0) & 0xFFFF) / 65536

    def lush(self, kind: str, x: int) -> float:
        """Tell how thickly a kind of decoration grows around a column.

        Plants clump: a stretch of land is thick with one kind and bare of
        it a little further on, and kinds clump apart from each other, so
        the decoration is not an even sprinkle. Before `CLUSTER_VERSION`
        every column rolled the same chance.

        Returns:
            float: A multiplier for the kind's chance, 1 where the version
            sprinkles evenly.

        """
        if self.version < CLUSTER_VERSION:
            return 1.0
        key = (kind, x)
        found = self._lushness.get(key)
        if found is None:
            coarse, fine = LUSH_WAVES
            swing = 0.75 * noise1_at(
                self._salts[f"lush_{kind}"], x, coarse
            ) + 0.25 * noise1_at(
                self._salts["lush_fine"] ^ self._salts[f"lush_{kind}"],
                x,
                fine,
            )
            found = min(max(1.0 + LUSH_SWING * swing, 0.0), LUSH_MOST)
            if len(self._lushness) > _LUSH_CACHE:
                self._lushness.clear()
            self._lushness[key] = found
        return found

    def _rocks(self, x: int, ground: int, biome: str) -> Iterator[list[str]]:
        """Yield the boulders, fallen logs and small rocks of a column.

        Yields:
            list[str]: Block names from the ground upwards.

        """
        if self.version >= VARIETY_VERSION:
            yield from self._heaps(x, ground, biome)
            yield from self._fallen(x, ground, biome)
            return
        if biome == "mountains":
            lift = self._heap(x, BOULDER_CHANCE, 3)
            if lift:
                yield ["stone"] * lift
        elif biome in LOG_CHANCE:
            if self._log_at(x, ground, biome):
                yield [self._log_wood(x)]
            if self.version >= BARE_GRASS_VERSION:
                return
            lift = self._heap(x, STONE_HEAP_CHANCE[biome], 2)
            if lift and ground < WATER_LEVEL - BEACH_ROWS:
                yield ["cobblestone"] * lift

    def _heaps(self, x: int, ground: int, biome: str) -> Iterator[list[str]]:
        """Yield the small rock heap that covers a column, if one does.

        A cell of columns holds at most one heap, whose width, tallest
        point and place along the cell all differ; it only stands on
        ground that is nearly level, so it never reaches over a drop
        (version 20).

        Yields:
            list[str]: Block names from the ground upwards.

        """
        cell = x // ROCK_CELL
        if self.version >= WHOLE_VERSION:
            # The cell's own biome decides, whatever lies at this column.
            biome = self._biome_at(cell * ROCK_CELL + ROCK_CELL // 2).name
        spec = ROCKS.get(biome)
        if spec is None or (
            self.version < WHOLE_VERSION and ground >= WATER_LEVEL - 1
        ):
            return
        chance, (base, cap), widest, tallest = spec
        bits = hash_int(self._salts["rock"], cell, 0)
        chance *= self.lush("rock", cell * ROCK_CELL + ROCK_CELL // 2)
        if (bits & 0xFFFF) / 65536 >= chance:
            return
        width = 2 + (bits >> 16) % (widest - 1)
        start = cell * ROCK_CELL + 1 + (bits >> 20) % (ROCK_CELL - width - 1)
        if not start <= x < start + width:
            return
        grounds = [self.surface(c) for c in range(start, start + width)]
        if (
            max(grounds) - min(grounds) > ROCK_SLOPE
            or max(grounds) >= WATER_LEVEL - 1
        ):
            return
        if self._crowded(
            start,
            width,
            tallest,
            biome if self.version >= WHOLE_VERSION else None,
        ):
            return
        peak = (bits >> 24) % width
        high = min(tallest, 1 + width // 2)
        lift = max(1, high - abs(x - start - peak))
        yield [base] * (lift - 1) + [cap]

    def _fallen(self, x: int, ground: int, biome: str) -> Iterator[list[str]]:
        """Yield the fallen log that covers a column, if one does.

        Each biome has the wood of its own trees, and the lengths differ;
        some logs have another log lying on their middle (version 20).

        Yields:
            list[str]: Block names from the ground upwards.

        """
        spec = LOGS.get(biome)
        if spec is None or ground >= WATER_LEVEL - BEACH_ROWS:
            return
        chance, woods, (shortest, longest) = spec
        cell = x // LOG_CELL
        bits = hash_int(self._salts["decor"], cell, 7)
        chance *= self.lush("log", cell * LOG_CELL + LOG_CELL // 2)
        if (bits & 0xFFFF) / 65536 >= chance:
            return
        length = shortest + (bits >> 20) % (longest - shortest + 1)
        start = cell * LOG_CELL + 1 + (bits >> 16) % (LOG_CELL - length - 2)
        if not start <= x < start + length:
            return
        grounds = [self.surface(c) for c in range(start, start + length)]
        if max(grounds) - min(grounds) > 1 or max(grounds) >= (
            WATER_LEVEL - BEACH_ROWS
        ):
            return
        if self._crowded(start, length, 2, biome):
            return
        wood = woods[(bits >> 28) % len(woods)]
        piled = (
            length >= LOG_PILE_FROM
            and max(grounds) == min(grounds)
            and ((bits >> 36) & 0xFF) / 256 < LOG_PILE
            and start < x < min(start + length - 1, start + LOG_PILE_TOP + 1)
        )
        yield [wood, wood] if piled else [wood]

    def _crowded(
        self,
        start: int,
        width: int,
        tall: int = 0,
        biome: str | None = None,
    ) -> bool:
        """Tell whether something would take a column of a heap or a log.

        A trunk beside it, a building or the mouth of a cave would leave a
        pillar of what is left (version 20). From version 21 a crown over
        the run counts too, as does a stretch of another biome than the
        heap's, when `biome` is given (`tall` is the most tiles a column of
        the run may stack).

        Returns:
            bool: True if the run of columns should stay bare.

        """
        columns = range(start - 1, start + width + 1)
        if self._trees_near(start - 1, start + width + 1) or any(
            self.opening_at(c) or self.is_built(c) for c in columns
        ):
            return True
        if self.version < WHOLE_VERSION:
            return False
        if biome is not None and any(
            name != biome for name in self.biome_names(np.array(columns[1:-1]))
        ):
            return True
        left, right = start - 1 - TREE_REACH, start + width + 1 + TREE_REACH
        taken = {
            (trunk + dx, ground - 1 + dy)
            for trunk, ground, wood in self._trees_near(left, right)
            for dx, dy, _ in self._shape(wood, trunk)
        }
        return any(
            (c + side, self.surface(c) - 1 - up) in taken
            for c in columns[1:-1]
            for up in range(tall + 1)
            for side in (-1, 0, 1)
        )

    def _in_patch(self, x: int, chance: float, salt: str) -> bool:
        """Tell whether a column is in a patch of one to three bushes.

        A cell of columns starts at most one patch, of its own width and
        place, so bushes stand in little groups (version 20).

        Returns:
            bool: True if the column is one of the patch's.

        """
        cell = x // BUSH_CELL
        bits = hash_int(self._salts[salt], cell, 0)
        if (bits & 0xFFFF) / 65536 >= chance:
            return False
        width = 1 + (bits >> 16) % BUSH_WIDTH
        start = cell * BUSH_CELL + (bits >> 20) % (BUSH_CELL - width + 1)
        return start <= x < start + width

    def _flat(self, x: int, ground: int, biome: str) -> Iterator[list[str]]:
        """Yield the dead bush or cactus of a column of dry desert sand.

        Yields:
            list[str]: Block names from the ground upwards.

        """
        top = BIOMES[biome].top
        if top not in FLAT_TOPS or ground > WATER_LEVEL - 1:
            return
        bits = hash_int(self._salts["cactus"], x, 0)
        lush = self.lush("bush", x)
        if top == "sand" and (bits & 0xFFFF) < CACTUS_CHANCE * lush * 65536:
            yield ["cactus"] * (1 + (bits >> 16) % 3)
        elif self.version >= VARIETY_VERSION:
            cell = x // BUSH_CELL
            if self._in_patch(
                x,
                BUSH_PATCH * self.lush("bush", cell * BUSH_CELL),
                "bush",
            ):
                yield ["dead_bush"]
        elif ((bits >> 16) & 0xFFFF) < BUSH_CHANCE * lush * 65536:
            yield ["dead_bush"]

    def _plants(self, x: int, biome: str) -> Iterator[list[str]]:
        """Yield the flower or tall grass a column of soil may have.

        Yields:
            list[str]: Block names from the ground upwards.

        """
        if BIOMES[biome].top not in SOIL_TOPS:
            return
        cell, offset = divmod(x, FLOWER_CELL)
        bits = hash_int(self._salts["flower"], cell, 0)
        chance = self._flower_chance(biome)
        if (
            self.version >= EXTRAS_VERSION
            and biome == "plains"
            and self._patch("meadow", x, MEADOW_WAVE) > MEADOW_LEVEL
        ):
            chance = MEADOW_FLOWERS
        chance *= self.lush("flower", cell * FLOWER_CELL)
        if (
            unit(np.asarray(bits & 0xFFFF))[()] * 65536 < (chance * 65536)
            and offset <= (bits >> 16) % 3
        ):
            species = (bits >> 20) % len(FLOWERS)
            if (
                self.version >= CLUSTER_VERSION
                and (bits >> 24) % 4 < FLOWER_ALIKE
            ):
                # Most patches of a stretch are one kind of flower.
                species = int(
                    hash2(
                        self._salts["lush_flower"],
                        x // FLOWER_REGION,
                        3,
                    )
                ) % len(FLOWERS)
            yield [FLOWERS[species]]
        elif (
            hash_int(self._salts["plant"], x, 0) & 0xFFFF
        ) < self._grass_chance(biome) * self.lush("grass", x) * 65536:
            yield ["tall_grass"]

    def _wild(
        self, x: int, ground: int, biome: str, *, shore: bool = True
    ) -> Iterator[list[str]]:
        """Yield the ferns of the jungle and the cattails of the swamp.

        A cattail needs water in reach (`shore`) from terrain version 17.

        Yields:
            list[str]: Block names from the ground upwards.

        """
        luck = self._luck(x)
        lush = self.lush("wild", x)
        if (
            self.version >= VARIETY_VERSION
            and biome in FERNS
            and ground < WATER_LEVEL - 1
            and self._in_patch(
                x,
                FERNS[biome] * self.lush("wild", x // BUSH_CELL * BUSH_CELL),
                "rock",
            )
        ):
            yield ["fern"]
            return
        if (
            biome == "jungle"
            and luck < FERN_CHANCE * lush
            and ground < WATER_LEVEL
        ):
            yield ["fern"]
        elif (
            biome == "swamp"
            and luck < CATTAIL_CHANCE * lush
            and ground >= WATER_LEVEL - 2
            and shore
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
        bits = hash_int(self._salts["boulder"], cell, 0)
        if (bits & 0xFFFF) / 65536 >= chance:
            return 0
        centre = cell * BOULDER_CELL + 1 + (bits >> 16) % (BOULDER_CELL - 2)
        return max(0, height - 2 * abs(x - centre))

    def _log_wood(self, x: int) -> str:
        """Pick the wood of the fallen log at a column.

        Returns:
            str: The name of the log block.

        """
        bits = hash_int(self._salts["decor"], x // LOG_CELL, 7)
        return "birch_log" if bits >> 28 & 1 else "oak_log"

    def _log_at(self, x: int, ground: int, biome: str) -> bool:
        """Tell whether a fallen log, on level ground, covers a column.

        Returns:
            bool: True if this column is part of one.

        """
        cell = x // LOG_CELL
        bits = hash_int(self._salts["decor"], cell, 7)
        chance = LOG_CHANCE[biome] * self.lush(
            "log", cell * LOG_CELL + LOG_CELL // 2
        )
        if (bits & 0xFFFF) / 65536 >= chance:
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
