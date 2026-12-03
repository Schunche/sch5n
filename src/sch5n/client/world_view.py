# Copyright (c) 2026 Schunche
"""Draws the world: tiles, entities, particles and clouds."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Protocol

import numpy as np

from sch5n.client.animation import Animator, fidget_clip
from sch5n.client.breaking import Breaking, chip_rows
from sch5n.client.camera import FLASH_SCALE
from sch5n.client.chest_lid import ChestLid
from sch5n.client.death_fx import Deaths, Fall
from sch5n.client.door_swing import DoorSwings
from sch5n.client.liquid_tint import sunk_rows
from sch5n.client.mob_bar import MobBars, draw_mob_bars, draw_pet_marks
from sch5n.client.mob_look import WALK_SPEED, Look, MobLooks
from sch5n.client.render.batch import (
    INSTANCE_FLOATS,
    WHITE,
    Transform,
    sprite_instances,
)
from sch5n.client.render.biome_sky import (
    BiomeSky,
    biome_weights,
    dryness,
    plant_tint,
    tint_sky,
    wood_share,
)
from sch5n.client.render.connect import (
    chunk_overlays,
    crown_masks,
    wall_overlays,
)
from sch5n.client.render.daynight import (
    MOON_CELL,
    MOON_SIZE,
    darkness,
    draw_stars_and_moon,
    moon_phase_of,
    moon_spot,
    moonlit,
    sky_at,
)
from sch5n.client.render.lightmap import (
    CAVE_SHADE,
    FLICKER_STEP,
    MAX_LIGHT,
    LightMap,
    Memo,
    Surroundings,
    night_pixels,
    sky_light,
    torch_light,
)
from sch5n.client.render.lying import ENDS, lying
from sch5n.client.render.rain import (
    Floor,
    draw_cloud_gloom,
    draw_flash,
    draw_fog,
    draw_rain,
    draw_snow,
)
from sch5n.client.render.scenery import SceneryView, pit_depth, surface_fade
from sch5n.client.render.sky import horizon_on_screen
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.render.veins import REACH, host_ids
from sch5n.client.render.weeds import draw_weeds
from sch5n.game.config import ShakeLevel
from sch5n.game.content import TreePart
from sch5n.game.daylight import daylight, phase
from sch5n.game.death import PLAYER
from sch5n.game.effects import NIGHT_VISION_DIM, EffectKind
from sch5n.game.grapple import hand_of
from sch5n.game.jelly import PUDDLE_FADE
from sch5n.game.mobs import (
    ACT_CAST,
    ACT_PUFF,
    ACT_SPLIT,
    ACT_WOBBLE,
    KINDS,
)
from sch5n.game.player import CONSUME_STYLE, Action
from sch5n.game.swordplay import STYLES
from sch5n.game.weather import lightning, weather_at
from sch5n.world.io import DEFAULT_MAP, load_tilemap, map_file
from sch5n.world.tilemap import CHUNK_SHIFT, CHUNK_SIZE

HALFWAY = 0.5
"""Keyframe blend at which discrete parts, like the arm pose, switch."""
STREAK_THICKNESS = 2
STREAK_OPACITY = 0.55
STREAK_WOBBLE = 3.0
"""Pixels a wind streak moves up and down."""
STREAK_WOBBLE_SPEED = 0.12
NUMBER_SHADOW_ALPHA = 0.6
"""Opacity of the shadow under a floating damage number."""

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from pathlib import Path

    from sch5n.client.app import App
    from sch5n.client.assets import ClientAssets
    from sch5n.client.camera import Camera
    from sch5n.client.render.atlas import Region
    from sch5n.client.render.batch import RGBA, SpriteBatch
    from sch5n.game.ambient import Ambience, Cloud
    from sch5n.game.config import (
        Rig,
        ScissorTool,
        SkyConfig,
        SwingKey,
        ToolUseConfig,
    )
    from sch5n.game.content import Content, ItemDef
    from sch5n.game.death import Death
    from sch5n.game.floating_item import FloatingItem
    from sch5n.game.jelly import Puddle
    from sch5n.game.mobs import Mob
    from sch5n.game.player import Player, Swing
    from sch5n.game.projectiles import Projectile
    from sch5n.math.rect import Rect
    from sch5n.math.vector import IntTuple2
    from sch5n.world.tilemap import Chunk, TileMap


WALL_HASH_X = 73856093
WALL_HASH_Y = 19349663
WALL_HASH_MASK = 0x7FFFFFFF
"""Mix a wall tile's position into which of its variants it shows."""
WALL_SHADE = 0.6
"""Brightness of the background walls next to the blocks in front of them."""
PLAYER_LIGHT = 4
"""Radius of the faint light around the own player, so a dark cave still shows
where you stand."""
SKY_REACH = 16
"""Tiles beyond the screen the sun's light is worked out for, so light
seeping in from the sides is seen."""
LYING_HEIGHT = 22
"""Pixels from the bed's floor tile bottom up to the middle of a sleeper."""
CLIMB_MOVING = 0.5
"""Upward speed (pixels per tick) from which the climb animation plays; slower
and the player hangs still on the ladder."""


@dataclass(slots=True)
class ChunkDraw:
    """What is drawn for one chunk, kept until the chunk changes."""

    revision: int
    blocks: np.ndarray
    """Instance rows of the blocks."""
    plants: np.ndarray
    """Which of the blocks are plants."""
    walls: np.ndarray
    """Instance rows of the background walls, already dimmed."""
    wall_edges: np.ndarray = field(
        default_factory=lambda: np.zeros(
            (0, INSTANCE_FLOATS), dtype=np.float32
        )
    )
    """Instance rows of the rims along the walls, dimmed like them."""
    veins: np.ndarray = field(
        default_factory=lambda: np.zeros(
            (0, INSTANCE_FLOATS), dtype=np.float32
        )
    )
    """Instance rows of the ore veins, drawn over their host rock."""
    placed: np.ndarray | None = None
    """`blocks` with the root and top textures of trunks put in, which look
    at the tiles above and below; `None` until the edges were made."""
    stamp: tuple[int, ...] = ()
    """Revisions of the chunk and its eight neighbours the edges were made
    for: an edge depends on the tiles across the chunk border."""
    edges: np.ndarray = field(
        default_factory=lambda: np.zeros(
            (0, INSTANCE_FLOATS), dtype=np.float32
        )
    )
    """Instance rows of the edge overlays, see `render.connect`."""
    caps: np.ndarray = field(
        default_factory=lambda: np.zeros(0, dtype=np.bool_)
    )
    """Which of the edge rows are caps of grass, which biomes tint."""
    used: int = 0
    """Count of the last draw that showed the chunk, to drop the longest
    unseen ones."""


CACHED_CHUNKS = 128
"""Chunks whose rows are kept for drawing. A screen shows a few dozen even
zoomed out; a walked world has thousands of chunks, and every one kept would
be hundreds of kilobytes of rows."""


class TileRenderer:
    """Draws tiles, caching the instance data of each chunk."""

    def __init__(self, assets: ClientAssets, tile_size: int) -> None:
        """Create a renderer for one atlas and tile size."""
        self.assets = assets
        self.tile_size = tile_size
        self._cache: dict[IntTuple2, ChunkDraw] = {}
        self._clock = 0
        """Counts the draws, to tell which chunks were shown last."""
        self._generation = assets.generation
        self.breaking = Breaking(tile_size)
        """Cracks and jolts of the tiles being mined."""
        self.doors = DoorSwings(
            assets.door_partner, assets.door_opened, tile_size
        )
        """Doors that are swinging open or shut."""
        self.lid = ChestLid(assets.chest_lids, tile_size)
        """The lid of the chest the own player has open."""
        local = np.arange(CHUNK_SIZE)
        self._local_y, self._local_x = np.meshgrid(local, local, indexing="ij")

    def _rects(self, key: IntTuple2, mask: np.ndarray) -> np.ndarray:
        size = self.tile_size
        xs = (self._local_x[mask] + (key[0] << CHUNK_SHIFT)) * size
        ys = (self._local_y[mask] + (key[1] << CHUNK_SHIFT)) * size
        return np.stack(
            [xs, ys, np.full_like(xs, size), np.full_like(xs, size)], axis=1
        )

    def _variants(
        self, key: IntTuple2, chunk: Chunk, mask: np.ndarray
    ) -> np.ndarray:
        """Pick the texture variant of the tiles in `mask`.

        Leaves show the texture of their place, two across by two down, so
        crowns join up; a `scatter` block (lava) one picked from its
        position; every other block shows the variant it was placed with.

        Returns:
            np.ndarray: A variant per tile.

        """
        variants = np.minimum(
            chunk.variants[mask], self.assets.block_uvs.shape[1] - 1
        )
        across, down = self._local_x[mask], self._local_y[mask]
        counts = self.assets.scatter_counts[chunk.blocks[mask]]
        if counts.any():
            tiles_x = across + (key[0] << CHUNK_SHIFT)
            tiles_y = down + (key[1] << CHUNK_SHIFT)
            hashed = (tiles_x * WALL_HASH_X) ^ (tiles_y * WALL_HASH_Y)
            variants = np.where(
                counts > 0,
                (hashed & WALL_HASH_MASK) % np.maximum(counts, 1),
                variants,
            )
        leafy = self.assets.connect.leafy[chunk.blocks[mask]]
        if not leafy.any():
            return variants
        return np.where(leafy, (across & 1) | ((down & 1) << 1), variants)

    def _chunk_instances(self, key: IntTuple2, chunk: Chunk) -> ChunkDraw:
        """Make the instance rows of a chunk, cached by its revision.

        Returns:
            ChunkDraw: Rows of the blocks, which of those are plants, and
            rows of the background walls, already dimmed.

        """
        if self._generation != self.assets.generation:
            # Other textures were loaded: the atlas coordinates changed.
            self._cache.clear()
            self._generation = self.assets.generation
        cached = self._cache.get(key)
        if cached is not None and cached.revision == chunk.revision:
            cached.used = self._clock
            return cached

        mask = chunk.blocks != 0
        uvs = self.assets.block_uvs[
            chunk.blocks[mask], self._variants(key, chunk, mask)
        ]
        instances = sprite_instances(self._rects(key, mask), uvs)
        plants = self.assets.plants[chunk.blocks[mask]]
        behind = chunk.walls != 0
        wall_ids = chunk.walls[behind]
        tiles_x = self._local_x[behind] + (key[0] << CHUNK_SHIFT)
        tiles_y = self._local_y[behind] + (key[1] << CHUNK_SHIFT)
        scatter = (tiles_x * WALL_HASH_X) ^ (tiles_y * WALL_HASH_Y)
        picks = (scatter & WALL_HASH_MASK) % self.assets.wall_counts[wall_ids]
        walls = sprite_instances(
            self._rects(key, behind),
            self.assets.wall_uvs[wall_ids, picks],
            (WALL_SHADE, WALL_SHADE, WALL_SHADE, 1.0),
        )
        drawn = ChunkDraw(chunk.revision, instances, plants, walls)
        drawn.used = self._clock
        self._cache[key] = drawn
        return drawn

    def _chunk_edges(
        self, key: IntTuple2, chunk: Chunk, tilemap: TileMap
    ) -> ChunkDraw:
        """Make the chunk's rows, with edge overlays that are up to date.

        Edges look at the tiles around the chunk too, so they are made
        again when any chunk next to it changes.

        Returns:
            ChunkDraw: The chunk's rows.

        """
        drawn = self._chunk_instances(key, chunk)
        stamp = tuple(
            -1
            if (near := tilemap.chunks.get((key[0] + dx, key[1] + dy))) is None
            else near.revision
            for dy in (-1, 0, 1)
            for dx in (-1, 0, 1)
        )
        if drawn.stamp != stamp:
            x0, y0 = key[0] << CHUNK_SHIFT, key[1] << CHUNK_SHIFT
            # Three tiles around: an ore's host is read from two tiles
            # around it, and the edges look at the ores one tile outside.
            wide = tilemap.region(
                x0 - REACH - 1,
                y0 - REACH - 1,
                x0 + CHUNK_SIZE + REACH + 1,
                y0 + CHUNK_SIZE + REACH + 1,
            )
            ids = wide[REACH:-REACH, REACH:-REACH]
            # Ores join the rock they are drawn over, not stone.
            rock = host_ids(self.assets.veins, wide)
            drawn.edges, drawn.caps = chunk_overlays(
                self.assets.connect,
                rock[REACH:-REACH, REACH:-REACH],
                (x0, y0),
                self.tile_size,
            )
            drawn.placed = self._with_ends(
                drawn.blocks,
                chunk,
                ids,
                rock[REACH + 1 : -REACH - 1, REACH + 1 : -REACH - 1],
            )
            drawn.veins = self._veins(key, chunk)
            walls = tilemap.wall_region(
                x0 - 1, y0 - 1, x0 + CHUNK_SIZE + 1, y0 + CHUNK_SIZE + 1
            )
            drawn.wall_edges = wall_overlays(
                self.assets.connect, walls, ids, (x0, y0), self.tile_size
            )
            drawn.wall_edges[:, 8:11] *= WALL_SHADE
            drawn.stamp = stamp
        return drawn

    def _veins(self, key: IntTuple2, chunk: Chunk) -> np.ndarray:
        """Make the rows of the ores' veins, which go over their host.

        Returns:
            np.ndarray: Instance rows, in the order of the tiles.

        """
        vein = self.assets.veins.is_vein[chunk.blocks]
        variants = np.minimum(
            chunk.variants, self.assets.veins.uvs.shape[1] - 1
        )
        return sprite_instances(
            self._rects(key, vein),
            self.assets.veins.uvs[chunk.blocks[vein], variants[vein]],
        )

    def _put_rock(
        self,
        placed: np.ndarray,
        order: np.ndarray,
        chunk: Chunk,
        rock: np.ndarray,
        veined: np.ndarray,
    ) -> None:
        """Show the rock of every ore tile (`veined`) in `placed`."""
        shown = np.minimum(chunk.variants, self.assets.block_uvs.shape[1] - 1)
        placed[order[veined], 4:8] = self.assets.block_uvs[
            rock[veined], shown[veined]
        ]

    def _with_ends(
        self,
        blocks: np.ndarray,
        chunk: Chunk,
        ids: np.ndarray,
        rock: np.ndarray,
    ) -> np.ndarray:
        """Put the textures that look at the tiles around into the rows.

        These are the root and top of trunks, trunks lying on their side,
        the cut edges of leaves, and the rock under the veins of ores (`rock`
        holds the ids of the chunk with every vein turned into its host).

        Returns:
            np.ndarray: `blocks`, or a copy of it where something changed.

        """
        centre = ids[1:-1, 1:-1]
        ends = self.assets.has_ends[centre]
        masks = crown_masks(self.assets.connect, ids)
        veined = self.assets.veins.is_vein[centre]
        if not ends.any() and not masks.any() and not veined.any():
            return blocks
        above, below = ids[:-2, 1:-1], ids[2:, 1:-1]
        order = (np.cumsum(chunk.blocks != 0) - 1).reshape(centre.shape)
        placed = blocks.copy()
        self._put_rock(placed, order, chunk, rock, veined)
        for which, ending in (
            (0, ends & (above == centre) & (below != centre)),
            (1, ends & (below == centre) & (above != centre)),
        ):
            placed[order[ending], 4:8] = self.assets.end_uvs[
                centre[ending], which
            ]
        alone = (
            self.assets.has_alone[centre]
            & (above != centre)
            & (below != centre)
        )
        placed[order[alone], 4:8] = self.assets.alone_uvs[centre[alone]]
        flat = np.where(
            ends & self.assets.lies[centre],
            lying(centre, (above, ids[1:-1, 2:], below, ids[1:-1, :-2])),
            -1,
        )
        middle = flat == len(ENDS)
        variants = np.minimum(
            chunk.variants, self.assets.lying_uvs.shape[1] - 1
        )
        placed[order[middle], 4:8] = self.assets.lying_uvs[
            centre[middle], variants[middle]
        ]
        cut = (flat >= 0) & ~middle
        placed[order[cut], 4:8] = self.assets.cut_uvs[centre[cut], flat[cut]]
        shaped = masks != 0
        variant = (self._local_x & 1) | ((self._local_y & 1) << 1)
        placed[order[shaped], 4:8] = self.assets.connect.shape_uv[
            centre[shaped], variant[shaped], masks[shaped]
        ]
        return placed

    def _queue_moving(
        self, batch: SpriteBatch, tilemap: TileMap, color: RGBA
    ) -> None:
        """Queue the doors in the middle of a swing and the open chest."""
        block_uvs = self.assets.block_uvs
        rows = np.concatenate([
            self.doors.rows_for(block_uvs, color, batch.origin),
            self.lid.rows_for(tilemap, block_uvs, color, batch.origin),
        ])
        if len(rows):
            batch.extend(self.assets.atlas, rows, relative=True)

    def draw(  # ruff: ignore[too-many-arguments]
        self,
        batch: SpriteBatch,
        tilemap: TileMap,
        view: Rect,
        *,
        breakage: bool = True,
        color: RGBA = WHITE,
        plant_tint: tuple[float, float, float] = (1.0, 1.0, 1.0),
    ) -> None:
        """Queue every tile overlapping `view`, tinting grass and leaves.

        Background walls go first, dimmed, so the blocks cover them. The
        shaded edges where blocks meet air or other materials go over the
        blocks.
        """
        span = self.tile_size * CHUNK_SIZE
        self._clock += 1
        cx0, cy0 = math.floor(view.left / span), math.floor(view.top / span)
        cx1, cy1 = (
            math.floor(view.right / span),
            math.floor(view.bottom / span),
        )

        parts = [
            self._chunk_edges((cx, cy), chunk, tilemap)
            for cy in range(cy0, cy1 + 1)
            for cx in range(cx0, cx1 + 1)
            if (chunk := tilemap.chunks.get((cx, cy))) is not None
        ]
        if parts:
            wall_edges = np.concatenate([p.wall_edges for p in parts])
            walls = np.concatenate([p.walls for p in parts])
            if color != WHITE:
                walls = walls.copy()
                walls[:, 8:11] *= color[:3]
                wall_edges = wall_edges.copy()
                wall_edges[:, 8:11] *= color[:3]
                wall_edges[:, 11] *= color[3]
            # The rims go over every wall, so one chunk's walls never cover
            # the rim of the next.
            batch.extend(
                self.assets.atlas, np.concatenate([walls, wall_edges])
            )
            instances = np.concatenate([
                p.blocks if p.placed is None else p.placed for p in parts
            ])
            edges = np.concatenate([p.edges for p in parts])
            if color != WHITE:
                instances = instances.copy()
                instances[:, 8:12] = color
                edges = edges.copy()
                edges[:, 8:11] *= color[:3]
                edges[:, 11] *= color[3]
            elif plant_tint != (1.0, 1.0, 1.0):
                plants = np.concatenate([p.plants for p in parts])
                instances = instances.copy()
                instances[plants, 8:11] = plant_tint
                caps = np.concatenate([p.caps for p in parts])
                edges = edges.copy()
                edges[caps, 8:11] *= plant_tint
            veins = np.concatenate([p.veins for p in parts])
            if color != WHITE:
                veins[:, 8:12] = color
            # Rows of the concatenation, not the cached ones.
            instances = self.lid.hide(self.doors.hide(instances))
            batch.extend(self.assets.atlas, instances)
            if len(veins):
                batch.extend(self.assets.atlas, veins)
            batch.extend(self.assets.atlas, edges)
            self._queue_moving(batch, tilemap, color)
            if breakage:
                # Looked up now: new textures replace the arrays.
                self.breaking.dark = self.assets.block_dark
                self.breaking.draw(
                    batch,
                    self.assets.atlas,
                    tilemap,
                    self.assets.block_alpha,
                    (instances, edges),
                )

        self._trim(tilemap, len(parts))

    def _trim(self, tilemap: TileMap, shown: int) -> None:
        """Forget the rows of chunks that are gone or long out of sight.

        Without it a long walk would keep every chunk it passed.
        """
        if len(self._cache) > len(tilemap.chunks):
            for key in self._cache.keys() - tilemap.chunks.keys():
                del self._cache[key]
        # Never less than a few screens, however much the view takes in.
        extra = len(self._cache) - max(CACHED_CHUNKS, 3 * shown)
        if extra > 0:
            oldest = sorted(self._cache, key=lambda k: self._cache[k].used)
            for key in oldest[:extra]:
                del self._cache[key]


type Placed = tuple[tuple[float, float, float, float], Transform]
"""Rect and transform of a sprite."""


@dataclass(frozen=True, slots=True)
class ScissorPose:
    """The two halves of a scissor tool, like the lopper, on their hinge."""

    front: Placed
    """Half held by the front hand."""
    back: Placed
    """Half held by the other hand, behind the body."""
    hinge: tuple[float, float]
    """Where the halves cross, relative to the body sprite's top left."""


@dataclass(frozen=True, slots=True)
class HeldItemPose:
    """Where the swinging arm and item go, relative to the sprite's corner."""

    arm: int
    """Index of the arm pose."""
    arm_offset: tuple[float, float]
    """Top left of the arm image."""
    item_rect: tuple[float, float, float, float]
    item_transform: Transform
    behind: bool = False
    """Draw the arm and item behind the body."""
    off_arm: int | None = None
    """Index of the arm pose of the other hand, drawn behind the body."""
    scissors: ScissorPose | None = None
    """Halves drawn instead of the item, for scissor tools."""


def _eased(progress: float) -> float:
    """Ease a swing: fast at first, slowing down at the end.

    Returns:
        float: Eased progress in [0, 1].

    """
    return 1 - (1 - min(max(progress, 0.0), 1.0)) ** 2


def swing_direction(tool_use: ToolUseConfig, progress: float) -> float:
    """Direction of the swinging arm.

    Returns:
        float: Degrees clockwise from straight forward.

    """
    start, end = tool_use.swing
    return start + (end - start) * _eased(progress)


def item_direction(tool_use: ToolUseConfig, progress: float) -> float:
    """Direction the swung item points, from the grip to its head.

    The item is held across the fist, at the wrist angle to the arm.

    Returns:
        float: Degrees clockwise from straight forward.

    """
    start, end = tool_use.wrist
    wrist = start + (end - start) * _eased(progress)
    return swing_direction(tool_use, progress) + wrist


@dataclass(frozen=True, slots=True)
class SwingMoment:
    """One moment of a swing, as seen on one body frame."""

    progress: float
    """How far the swing is, 0 to 1."""
    shoulder: tuple[float, float]
    """Front shoulder in the body frame."""
    frame_width: float
    item_size: tuple[float, float]
    """Width and height of the item image, as drawn."""
    facing_left: bool


@dataclass(frozen=True, slots=True)
class SwingFrame:
    """A moment of a keyframed swing, between two of its keyframes."""

    arm: str
    item: float
    scale: float
    behind: bool
    body: str | None
    off_arm: str | None = None


def swing_frame(keys: Sequence[SwingKey], progress: float) -> SwingFrame:
    """Interpolate a keyframed swing.

    The item's direction and size blend between keyframes; the arm pose,
    the side of the body and the body pose switch halfway.

    Returns:
        SwingFrame: The swing at `progress`.

    """
    progress = min(max(progress, 0.0), 1.0)
    index = next(
        (i for i in range(1, len(keys)) if progress <= keys[i].at),
        len(keys) - 1,
    )
    start, end = keys[index - 1], keys[index]
    span = end.at - start.at
    f = (progress - start.at) / span if span > 0 else 1.0
    near = start if f < HALFWAY else end
    return SwingFrame(
        arm=near.arm,
        item=start.item + (end.item - start.item) * f,
        scale=start.scale + (end.scale - start.scale) * f,
        behind=near.behind,
        body=near.body,
        off_arm=near.off_arm,
    )


def tool_kind(item: ItemDef) -> str | None:
    """Tell the kind of tool an item is, like `axe`, for its swing.

    Returns:
        str | None: The first tool kind it has power for, if any.

    """
    return next(iter(item.spec.tool_power), None)


def swing_kind(swing: Swing) -> str:
    """Tell what a swing does, which picks its keyframes.

    Returns:
        str: The tool kind (`axe`, `hammer`, ...); `eat` or `drink` for a
        bite or sip; `hoe`, `shears`, `cast` (a fishing rod), `shoot` (a
        bow or sling), `throw` (a snowball) or `place` (building, or
        dipping a bucket) for the other things an item does; empty for the
        rest.

    """
    item = swing.item
    if item is None or swing.punch:
        return ""
    spec = item.spec
    if swing.style == CONSUME_STYLE:
        return "drink" if spec.effect is not None else "eat"
    if kind := tool_kind(item):
        return kind
    for kind, used in (
        ("hoe", spec.tills),
        ("shears", spec.shears),
        ("cast", spec.fishes),
        ("shoot", spec.ammo is not None and spec.ammo != item.name),
        ("throw", spec.ammo == item.name),
        # Dipping a bucket or milking is held out like pouring one.
        (
            "place",
            spec.places is not None
            or spec.places_wall is not None
            or spec.scoops is not None
            or bool(spec.scoops_into)
            or spec.milks is not None,
        ),
    ):
        if used:
            return kind
    return ""


def overhead_arms(rig: Rig, tool_use: ToolUseConfig) -> list[int]:
    """Arm poses the overhead swing chooses from.

    Returns:
        list[int]: Indices of the poses.

    """
    if not rig.arm.names:
        return list(range(len(rig.arm.angles)))
    return [
        i
        for i, name in enumerate(rig.arm.names)
        if name in tool_use.overhead_arms
    ]


def held_item_pose(
    rig: Rig, tool_use: ToolUseConfig, moment: SwingMoment
) -> HeldItemPose:
    """Place the arm and the item for a moment of an overhead swing.

    Returns:
        HeldItemPose: Positions relative to the body sprite's top left.

    """
    angle = swing_direction(tool_use, moment.progress)
    arm = min(
        overhead_arms(rig, tool_use),
        key=lambda i: abs(rig.arm.angles[i] - angle),
    )
    return place_item(
        rig,
        tool_use,
        moment,
        Hold(arm, item_direction(tool_use, moment.progress)),
    )


def keyframe_pose(
    rig: Rig,
    tool_use: ToolUseConfig,
    moment: SwingMoment,
    frame: SwingFrame,
    *,
    mirrored: bool = False,
) -> HeldItemPose:
    """Place the arm and the item for a moment of a keyframed swing.

    A `mirrored` item is flipped across its handle, for swings that turn
    the other way round than overhead ones, so the blade leads.

    Returns:
        HeldItemPose: Positions relative to the body sprite's top left.

    """
    arm = rig.arm.names.index(frame.arm)
    hold = Hold(arm, frame.item, frame.scale, mirrored=mirrored)
    pose = place_item(rig, tool_use, moment, hold)
    off_arm = None
    if frame.off_arm is not None:
        off_arm = rig.arm.names.index(frame.off_arm)
    return replace(pose, behind=frame.behind, off_arm=off_arm)


def scissor_pose(
    rig: Rig,
    moment: SwingMoment,
    frame: SwingFrame,
    tool: ScissorTool,
    image_size: tuple[float, float],
) -> ScissorPose:
    """Place the two halves of a scissor tool, one handle in each hand.

    The hinge sits `tool.reach` ahead of the point between the hands, in
    the frame's item direction. Each half's handle points from the hinge
    to its hand and its blade the other way, so the blades open as the
    hands part and close as they meet. Without a second hand, both hands
    are the front one and the tool stays shut.

    Returns:
        ScissorPose: Positions relative to the body sprite's top left.

    """
    dx = moment.shoulder[0] - rig.arm.shoulder[0]
    dy = moment.shoulder[1] - rig.arm.shoulder[1]
    front_hand, back_hand = (
        (x + dx, y + dy)
        for x, y in (
            rig.arm.hands[rig.arm.names.index(name)]
            for name in (frame.arm, frame.off_arm or frame.arm)
        )
    )
    # Worked out facing right, then mirrored.
    direction = math.radians(frame.item)
    hinge = (
        (front_hand[0] + back_hand[0]) / 2 + tool.reach * math.cos(direction),
        (front_hand[1] + back_hand[1]) / 2 + tool.reach * math.sin(direction),
    )
    width, height = image_size
    hinge_x, hinge_y = tool.hinge
    drawn = hinge
    if moment.facing_left:
        drawn = (moment.frame_width - hinge[0], hinge[1])
        hinge_x = width - hinge_x

    def half(hand: tuple[float, float]) -> Placed:
        # The blade points away from the hand, through the hinge.
        blade = math.atan2(hinge[1] - hand[1], hinge[0] - hand[0])
        if moment.facing_left:
            blade = -blade
        return (
            (drawn[0] - hinge_x, drawn[1] - hinge_y, width, height),
            Transform(
                flip_x=moment.facing_left,
                rotation=blade,
                pivot=(hinge_x / width, hinge_y / height),
            ),
        )

    return ScissorPose(
        front=half(front_hand), back=half(back_hand), hinge=drawn
    )


@dataclass(frozen=True, slots=True)
class Hold:
    """How the arm holds the item at a moment."""

    arm: int
    """Index of the arm pose."""
    direction: float
    """Where the item points, degrees clockwise from straight forward."""
    scale: float = 1.0
    """Item size factor, around the grip."""
    mirrored: bool = False
    """Item mirrored across its handle, so its blade is on the other side."""


def place_item(
    rig: Rig, tool_use: ToolUseConfig, moment: SwingMoment, hold: Hold
) -> HeldItemPose:
    """Put the arm pose on the shoulder and the item in its hand.

    Returns:
        HeldItemPose: Positions relative to the body sprite's top left.

    """
    dx = moment.shoulder[0] - rig.arm.shoulder[0]
    dy = moment.shoulder[1] - rig.arm.shoulder[1]
    hand_x, hand_y = rig.arm.hands[hold.arm]
    grip_x, grip_y = tool_use.grip
    # Item images point up and forward (-45 degrees) from the grip.
    rotation = math.radians(hold.direction + 45)
    flip = False
    if hold.mirrored:
        # Mirroring across the handle is flipping (now pointing at -135
        # degrees) and turning a quarter more.
        flip = True
        grip_x = 1 - grip_x
        rotation += math.pi / 2
    if moment.facing_left:
        # Everything is mirrored around the sprite's middle.
        dx = -dx
        hand_x = moment.frame_width - hand_x
        grip_x = 1 - grip_x
        rotation = -rotation
        flip = not flip
    width = moment.item_size[0] * hold.scale
    height = moment.item_size[1] * hold.scale
    return HeldItemPose(
        arm=hold.arm,
        arm_offset=(dx, dy),
        item_rect=(
            dx + hand_x - grip_x * width,
            dy + hand_y - grip_y * height,
            width,
            height,
        ),
        item_transform=Transform(
            flip_x=flip,
            rotation=rotation,
            pivot=(grip_x, grip_y),
        ),
    )


def hurt_tint(
    cooldown: int, flash: int = 0, level: ShakeLevel = ShakeLevel.NORMAL
) -> RGBA:
    """Colour for a player with `cooldown` ticks of protection left.

    A hit (`flash` ticks of it left, see `Flashes`) tints the player red;
    while the protection lasts it blinks. At a low "Shake and flashes"
    `level` it blinks slower and fainter, and when off it stays faded
    instead of blinking.

    Returns:
        RGBA: White when nothing is wrong.

    """
    if flash > 0:
        return HURT_TINT
    if cooldown <= 0:
        return WHITE
    if level is ShakeLevel.OFF:
        return STEADY_BLINK_TINT
    soft = level is ShakeLevel.LOW
    if cooldown // (BLINK_TICKS * (SLOW_BLINK if soft else 1)) % 2:
        return SOFT_BLINK_TINT if soft else BLINK_TINT
    return WHITE


class Flashes:
    """Notices the players who lost health, so their sprite flashes red.

    The red used to be told from the protection after a touch of a creature,
    which showed nothing for an arrow, a fall or lava, and a red flash in the
    middle of the longer protection after a respawn. Losing health is what
    every hurt has in common, and is mirrored for every player.
    """

    def __init__(self) -> None:
        """Start with nobody flashing."""
        self._health: dict[int, int] = {}
        self._left: dict[int, int] = {}

    def tick(self, players: Mapping[int, Player]) -> None:
        """Start a flash for each player whose health dropped, and age them."""
        for player_id in self._health.keys() - players.keys():
            del self._health[player_id]
            self._left.pop(player_id, None)
        for player_id, left in list(self._left.items()):
            if left > 1:
                self._left[player_id] = left - 1
            else:
                del self._left[player_id]
        for player_id, player in players.items():
            health = player.vitals.health
            if health < self._health.get(player_id, health):
                self._left[player_id] = HURT_FLASH_TICKS
            self._health[player_id] = health

    def left(self, player_id: int) -> int:
        """Tell how many ticks of red a player has left.

        Returns:
            int: Zero when not flashing.

        """
        return self._left.get(player_id, 0)


SWIM_STYLE = "swim"
"""Swing style (in `ToolUseConfig.styles`) of a swimmer: a stroke and a jab."""
PUNCH_STYLE = "punch"
"""Swing style of a punch: a quick jab of the fist."""


SWIM_DROP = 2
"""Pixels a swimmer is drawn below the middle of its hitbox."""
FLAME_TIP = (0.47, 0.12)
"""Where a flame burns on the picture of a held item, as shares of its width
and height: the tip of a torch."""


def place_on_pose(
    placed: Placed, point: tuple[float, float]
) -> tuple[float, float]:
    """Find where a point of an item's picture lands once it is posed.

    The picture is mirrored (when it is) and turned clockwise about its
    pivot, as `SpriteBatch.sprite` does.

    Returns:
        tuple[float, float]: Relative to the same corner as `placed`.

    """
    (x, y, w, h), transform = placed
    u = 1 - point[0] if transform.flip_x else point[0]
    pivot_x = x + transform.pivot[0] * w
    pivot_y = y + transform.pivot[1] * h
    dx, dy = x + u * w - pivot_x, y + point[1] * h - pivot_y
    sin, cos = math.sin(transform.rotation), math.cos(transform.rotation)
    return pivot_x + dx * cos - dy * sin, pivot_y + dx * sin + dy * cos


class PlayerRenderer:
    """Draws the player, including items it swings."""

    def __init__(
        self, assets: ClientAssets, tool_use: ToolUseConfig | None
    ) -> None:
        """Create a renderer. Without `tool_use` swings are not shown."""
        self.assets = assets
        self.tool_use = tool_use if "player" in assets.rigs else None
        self._tint: RGBA = WHITE
        """Colour the player being drawn is tinted with."""

    def draw(
        self,
        batch: SpriteBatch,
        player: Player,
        animator: Animator,
        flash: int = 0,
        level: ShakeLevel = ShakeLevel.NORMAL,
    ) -> None:
        """Queue the player, standing on the bottom of the hitbox.

        Frames are drawn at their own size, centered on the hitbox, so
        they may be wider than the body for swinging arms and legs. `flash`
        is the ticks of red left after a hit; `level` the "Shake and flashes"
        setting, for the blink of the protection after it.
        """
        frame = animator.frame
        self._tint = hurt_tint(player.hurt_cooldown, flash, level)
        if player.sleeping:
            # A sleeper has its own pose, eyes shut, hands on the belt.
            sleep = self.assets.mobs.get(("player", "sleep"))
            self._draw_lying(
                batch, player, frame if sleep is None else sleep.frame(0)
            )
            return
        corner = self.frame_corner(player, frame)
        if player.swing is not None and self.tool_use is not None:
            self._draw_swinging(batch, player, animator, corner)
            return
        batch.sprite(
            self.assets.atlas,
            (*corner, frame.width, frame.height),
            frame,
            self._tint,
            transform=Transform(flip_x=player.facing_left),
        )

    @staticmethod
    def frame_corner(player: Player, frame: Region) -> tuple[int, int]:
        """Top left of a frame.

        Frames stand on the bottom of the hitbox; a swimmer lying in the
        water is drawn around the middle of it. Sideways the middle of the
        frame is on the whole pixel nearest the middle of the hitbox, which
        the camera counts on (`Camera.track`).

        Returns:
            tuple[int, int]: World position.

        """
        body = player.body
        x = round(body.center[0]) - frame.width // 2
        if player.action is Action.SWIM:
            return x, round(body.center[1] - frame.height / 2 + SWIM_DROP)
        return x, round(body.y + body.h - frame.height)

    def _draw_lying(
        self, batch: SpriteBatch, player: Player, frame: Region
    ) -> None:
        """Queue a sleeper on its back across the bed.

        The head lies at the head of the bed.
        """
        body = player.body
        cx = body.center[0]
        cy = body.y + body.h - LYING_HEIGHT
        batch.sprite(
            self.assets.atlas,
            (cx - frame.width / 2, cy - frame.height / 2, *frame.size),
            frame,
            transform=Transform(
                flip_x=not player.facing_left,
                rotation=-math.pi / 2 if player.facing_left else math.pi / 2,
            ),
        )

    def held_point(
        self,
        player: Player,
        animator: Animator,
        point: tuple[float, float] = FLAME_TIP,
    ) -> tuple[float, float] | None:
        """Find where a spot of the item a player swings is, in the world.

        Returns:
            tuple[float, float] | None: `point`, as shares of the item's
            picture, as drawn this tick; `None` when no item is swung.

        """
        swing = player.swing
        if (
            swing is None
            or swing.item is None
            or self.tool_use is None
            or player.sleeping
        ):
            return None
        _, pose = self._swing_pose(player, animator, swing)
        corner = self.frame_corner(player, animator.frame)
        x, y = place_on_pose((pose.item_rect, pose.item_transform), point)
        return corner[0] + x, corner[1] + y

    def swing_keys(
        self, kind: str, swing: Swing, *, swimming: bool
    ) -> tuple[SwingKey, ...] | None:
        """Find the keyframes of a swing: its tool's, or its combo style's.

        A swimmer's swing, tool or fist, is the underwater `SWIM_STYLE`
        stroke, and a punch is the `PUNCH_STYLE` jab, when the pack has them.

        Returns:
            tuple[SwingKey, ...] | None: The keyframes; `None` for the plain
            overhead swing.

        """
        styles = self.tool_use.styles if self.tool_use is not None else {}
        if swing.style == CONSUME_STYLE and kind in styles:
            return styles[kind]
        if swimming and SWIM_STYLE in styles:
            return styles[SWIM_STYLE]
        if swing.punch and PUNCH_STYLE in styles:
            return styles[PUNCH_STYLE]
        keys = styles.get(kind)
        if kind == "sword":
            # Later swings of a combo have their own keyframes; the first
            # is the plain overhead swing.
            name = f"sword_{STYLES[swing.style % len(STYLES)]}"
            keys = styles.get(name, keys)
        return keys

    def _swing_pose(
        self, player: Player, animator: Animator, swing: Swing
    ) -> tuple[Region, HeldItemPose]:
        """Armless body frame and arm and item placement for this tick.

        Returns:
            tuple[Region, HeldItemPose]: Body frame and pose.

        Raises:
            RuntimeError: Swings are not configured.

        """
        if self.tool_use is None:
            msg = "No tool use configured for the player"
            raise RuntimeError(msg)
        rig = self.assets.rigs["player"]
        item = swing.item
        kind = swing_kind(swing)
        keys = self.swing_keys(
            kind, swing, swimming=player.action is Action.SWIM
        )
        frame = None if keys is None else swing_frame(keys, swing.progress)
        # A fidget has no armless body: the swing starts from the action.
        clip = animator.action if animator.fidgeting else animator.clip
        index = None
        if frame is not None and frame.body and player.action is Action.IDLE:
            # Standing still, the whole body joins in, like stepping on a
            # shovel; on the move the legs keep running.
            clip, index = frame.body, 0
        # Both arms are drawn on their own when the tool takes two hands.
        one_handed = frame is None or frame.off_arm is None
        animation = (self.assets.armless if one_handed else self.assets.bare)[
            "player", clip
        ]
        if index is None:
            index = animation.frame_index(animator.age)
        body = animation.frames[index]
        moment = SwingMoment(
            progress=swing.progress,
            shoulder=rig.shoulders[clip][index],
            frame_width=body.width,
            item_size=(0, 0)
            if item is None
            else self.assets.items[item.name].size,
            facing_left=player.facing_left,
        )
        if frame is None:
            return body, held_item_pose(rig, self.tool_use, moment)
        pose = keyframe_pose(
            rig,
            self.tool_use,
            moment,
            frame,
            mirrored=kind in self.tool_use.mirrored,
        )
        return body, self._with_scissors(pose, moment, frame, item)

    def _with_scissors(
        self,
        pose: HeldItemPose,
        moment: SwingMoment,
        frame: SwingFrame,
        item: ItemDef | None,
    ) -> HeldItemPose:
        """Add the two halves of a scissor tool to a pose, if it is one.

        Returns:
            HeldItemPose: The pose, with `scissors` set for the lopper.

        """
        if self.tool_use is None or item is None:
            return pose
        tool = self.tool_use.scissors.get(item.name)
        halves = self.assets.scissors.get(item.name)
        if tool is None or halves is None:
            return pose
        rig = self.assets.rigs["player"]
        size = (halves[0].width, halves[0].height)
        return replace(
            pose, scissors=scissor_pose(rig, moment, frame, tool, size)
        )

    def _draw_swinging(
        self,
        batch: SpriteBatch,
        player: Player,
        animator: Animator,
        corner: tuple[int, int],
    ) -> None:
        """Body without the drawn arms, then the item, then the front arm.

        When they are behind the body, the item and arm come first.
        """
        swing = player.swing
        if swing is None:
            return
        body, pose = self._swing_pose(player, animator, swing)
        x, y = corner
        mirror = Transform(flip_x=player.facing_left)
        item = swing.item
        halves = None if item is None else self.assets.scissors.get(item.name)
        front: Placed = (pose.item_rect, pose.item_transform)
        image = None if item is None else self.assets.items[item.name]
        if pose.off_arm is not None:
            # The other hand, on the far side of the body.
            self._draw_arm(batch, pose, pose.off_arm, corner, mirror)
        if pose.scissors is not None and halves is not None:
            # The half in the other hand, behind the body like that hand.
            self._draw_tool(batch, halves[1], pose.scissors.back, corner)
            front, image = pose.scissors.front, halves[0]
        if not pose.behind:
            batch.sprite(
                self.assets.atlas,
                (x, y, body.width, body.height),
                body,
                self._tint,
                transform=mirror,
            )
        if image is not None:
            self._draw_tool(batch, image, front, corner)
        self._draw_arm(batch, pose, pose.arm, corner, mirror)
        if pose.behind:
            batch.sprite(
                self.assets.atlas,
                (x, y, body.width, body.height),
                body,
                self._tint,
                transform=mirror,
            )

    def _draw_arm(
        self,
        batch: SpriteBatch,
        pose: HeldItemPose,
        index: int,
        corner: tuple[int, int],
        mirror: Transform,
    ) -> None:
        """Draw an arm in the arm pose `index`, at the shoulder."""
        arm = self.assets.arms["player"][index]
        (x, y), (ax, ay) = corner, pose.arm_offset
        batch.sprite(
            self.assets.atlas,
            (x + ax, y + ay, arm.width, arm.height),
            arm,
            self._tint,
            transform=mirror,
        )

    def _draw_tool(
        self,
        batch: SpriteBatch,
        image: Region,
        placed: Placed,
        corner: tuple[int, int],
    ) -> None:
        """Draw the held item, or one half of it."""
        (x, y, w, h), transform = placed
        batch.sprite(
            self.assets.atlas,
            (corner[0] + x, corner[1] + y, w, h),
            image,
            self._tint,
            transform=transform,
        )


def draw_floating_items(
    batch: SpriteBatch, assets: ClientAssets, items: Sequence[FloatingItem]
) -> None:
    """Queue dropped items."""
    for floating in items:
        r = floating.sprite_rect
        body = floating.body
        region = assets.ground_items[floating.stack.item.name]
        w, h = region.width, region.height
        # At their own size, images are centered and rest on the bottom of
        # the collision box, which is the ground they lie on; the sprite's
        # own bottom lies a quarter of its size below that, in the block.
        batch.sprite(
            assets.atlas,
            (r.x + (r.w - w) / 2, body.y + body.h - h, w, h),
            region,
        )


PUDDLE_TINT = 0.55
"""Opacity of a puddle that is about to dry up, which grows to one."""


def draw_puddles(
    batch: SpriteBatch, assets: ClientAssets, puddles: Sequence[Puddle]
) -> None:
    """Queue puddles of sticky jelly, fading as they dry up."""
    region = assets.particles["puddle"].frame(0)
    w, h = region.width, region.height
    for puddle in puddles:
        dry = min(1.0, puddle.ticks / PUDDLE_FADE)
        batch.sprite(
            assets.atlas,
            (round(puddle.x - w / 2), round(puddle.y - h), w, h),
            region,
            (1.0, 1.0, 1.0, PUDDLE_TINT + (1 - PUDDLE_TINT) * dry),
            Transform(),
        )


def draw_projectiles(
    batch: SpriteBatch, assets: ClientAssets, arrows: Mapping[int, Projectile]
) -> None:
    """Queue arrows in flight, turned the way they fly."""
    for arrow in arrows.values():
        region = assets.shots.get(arrow.item) or assets.items[arrow.item]
        w, h = region.width, region.height
        batch.sprite(
            assets.atlas,
            (arrow.x - w / 2, arrow.y - h / 2, w, h),
            region,
            WHITE,
            Transform(rotation=arrow.angle),
        )


ROPE_COLORS = ((0.78, 0.66, 0.44, 1.0), (0.58, 0.46, 0.28, 1.0))
"""Two shades of rope, alternating along the line."""
ROPE_STEP = 4.0
"""Pixels between two bits of rope."""
ROPE_SIZE = 3.0
"""Pixels one bit of rope is wide."""
HOOK_SHOT = "grappling_hook"
"""Item whose `projectile` picture is the hook head."""


def rope_points(
    start: tuple[float, float],
    end: tuple[float, float],
    step: float = ROPE_STEP,
) -> list[tuple[float, float]]:
    """Find the points a line is drawn at, from `start` to `end`.

    Returns:
        list[tuple[float, float]]: Evenly spaced points, both ends included.

    """
    dx, dy = end[0] - start[0], end[1] - start[1]
    count = max(1, math.ceil(math.hypot(dx, dy) / step))
    return [
        (start[0] + dx * i / count, start[1] + dy * i / count)
        for i in range(count + 1)
    ]


def draw_hooks(
    batch: SpriteBatch, assets: ClientAssets, players: Mapping[int, Player]
) -> None:
    """Queue the rope and head of every grappling hook that is out."""
    head = assets.shots.get(HOOK_SHOT)
    for player in players.values():
        hook = player.hook
        if hook is None:
            continue
        hand = hand_of(player.body, facing_left=player.facing_left)
        for index, (x, y) in enumerate(rope_points(hand, (hook.x, hook.y))):
            batch.shape(
                (
                    x - ROPE_SIZE / 2,
                    y - ROPE_SIZE / 2,
                    ROPE_SIZE,
                    ROPE_SIZE,
                ),
                ROPE_COLORS[index % len(ROPE_COLORS)],
                pixel=0,
            )
        if head is not None:
            w, h = head.width, head.height
            batch.sprite(
                assets.atlas,
                (hook.x - w / 2, hook.y - h / 2, w, h),
                head,
                WHITE,
                Transform(rotation=hook.angle),
            )


HURT_TINT = (1.0, 0.45, 0.45, 1.0)
HURT_FLASH_TICKS = 8
"""Ticks a player stays red after a hit."""
BLINK_TICKS = 4
"""Ticks a protected player is faded, and then shown, in turn."""
BLINK_TINT = (1.0, 1.0, 1.0, 0.45)
SOFT_BLINK_TINT = (1.0, 1.0, 1.0, 0.65)
"""Faded tint of a blink at a low "Shake and flashes": the blink is also
three times as slow (under 3 a second)."""
SLOW_BLINK = 3
"""How many times longer each beat of a blink lasts at a low setting."""
STEADY_BLINK_TINT = (1.0, 1.0, 1.0, 0.75)
"""Tint held for the whole protection when the setting is off."""
NUMBER_SIZE = 16
NUMBER_COLOR = (1.0, 0.92, 0.55)
PLAYER_NUMBER_COLOR = (1.0, 0.4, 0.38)
"""Colour of the figure of damage a player took: red, not the yellow of a
blow that landed on a creature."""
NUMBER_SHADOW = (0.0, 0.0, 0.0)
LOVE_TINT = (1.0, 0.55, 0.75, 1.0)
"""Colour of the sparks over a creature in the mood to breed."""
LOVE_SPARK = 8
"""Size in pixels of one spark; two float over each creature in love."""
"""Color multiplied onto a creature that was just hit."""
GLOW_TINT = (0.85, 1.0, 0.45)
"""Colour of the light of a glowing creature."""
GLOW_HALO = ((18.0, 0.18), (8.0, 0.35))
"""Reach in pixels and opacity, in full dark, of the rings of a glow."""
GLOW_RATE = 0.06
GLOW_PULSE = 0.55
"""How fast a glow pulses, and the share of its light it keeps at its
dimmest."""


AIR_SPEED = 0.5
"""Vertical pixels per tick above which a creature is jumping or falling."""


WARNINGS = {ACT_WOBBLE: "wobble", ACT_PUFF: "puff", ACT_SPLIT: "wobble"}
"""Animation a boss plays while it warns of what it does next."""


RUN_RATE = (0.5, 1.5)
"""Slowest and fastest a player's run cycle plays, as a share of its pace."""


def _stride_rate(player: Player) -> float:
    """Tell how fast a player's legs go, from how fast the player moves.

    Returns:
        float: 1 at the usual top speed, less while speeding up or in a
        slowing effect, more while sprinting; always 1 off the ground.

    """
    if player.action is not Action.RUN:
        return 1.0
    low, high = RUN_RATE
    return min(
        high, max(low, abs(player.body.vx) / max(player.tuning.max_speed, 0.1))
    )


def mob_action(mob: Mob) -> str:  # ruff: ignore[too-many-return-statements]
    """Choose the animation a creature plays from how it moves.

    Returns:
        str: `fly`, `hang`, `jump`, `fall`, `walk`, `idle`, or `wobble` or
        `puff` for a boss that warns of a move, or `cast` for one that fires
        or calls helpers.

    """
    vx, vy = mob.body.vx, mob.body.vy
    if mob.act == ACT_CAST:
        return "cast"
    match mob.kind.name:
        case "bat":
            return "hang" if mob.roosting else "fly"
        case "bird" | "butterfly" | "firefly" | "abyss_wyrm":
            return "fly"
        case (
            "slime" | "slime_baron" | "slime_baronet" | "frog" | "arctic_hare"
        ):
            if mob.act in WARNINGS:
                return WARNINGS[mob.act]
            if vy < -AIR_SPEED:
                return "jump"
            return "fall" if vy > AIR_SPEED else "idle"
        case _:
            return "walk" if abs(vx) > WALK_SPEED else "idle"


BUSY_ACTIONS = frozenset({"cast", "wobble", "puff", "hang"})
"""Actions that a flinch or a reach never replaces."""


def mob_clip_name(
    assets: ClientAssets, mob: Mob, look: Look | None
) -> tuple[str, str]:
    """Choose the clip a creature plays: its kind's name and the action.

    A creature that is hurt flinches and one reaching for a player lifts its
    arms, where its kind has such a clip; a standing or flying one plays its
    own manner of it (`idle_2`) if its kind has more than one.

    Returns:
        tuple[str, str]: Kind (or variant) name, and action.

    """
    name = mob.kind.name if look is None else look.kind
    action = mob_action(mob)
    if action in BUSY_ACTIONS:
        return name, action
    if mob.hurt and (name, "hurt") in assets.mobs:
        return name, "hurt"
    if look is None:
        return name, action
    if look.reach and (name, "reach") in assets.mobs:
        return name, "reach"
    if look.style and action in {"idle", "fly"}:
        styled = f"{action}_{look.style}"
        if (name, styled) in assets.mobs:
            return name, styled
    return name, action


def mob_frame(
    assets: ClientAssets, mob: Mob, look: Look | None = None
) -> Region:
    """Pick the picture of a creature: its animation frame, else its image.

    Args:
        assets: The pictures.
        mob: The creature.
        look: Its colouring and timing, if it has any of its own.

    Returns:
        Region: What to draw.

    """
    name, action = mob_clip_name(assets, mob, look)
    clip = assets.mobs.get((name, action))
    if clip is None:
        return assets.mob_sprites[mob.kind.name]
    if look is None:
        return clip.frame(mob.age)
    # A walker's legs go by the ground it covered, not by the clock.
    age = look.gait if action == "walk" and look.gait is not None else mob.age
    return clip.frame(age + look.phase)


def fall_of(
    assets: ClientAssets, death: Death, look: Look | None = None
) -> Fall:
    """Set up the showing of a death, in the picture it died in.

    A creature is drawn as it was last seen, or else standing still; a
    player standing still.

    Returns:
        Fall: The death, ready to be shown.

    """
    # A variant (a black cow) bursts into its own colours.
    colors = assets.palettes.get(
        death.kind if look is None else look.kind
    ) or assets.palettes.get(death.kind, ())
    if death.kind == PLAYER:
        idle = assets.mobs.get((PLAYER, "idle"))
        if idle is None:
            return Fall(death, None, (0, 0), colors)
        region = idle.frame(0)
        return Fall(death, region, region.size, colors)
    if death.seen is not None:
        region = mob_frame(assets, death.seen, look)
    else:
        idle = assets.mobs.get((
            death.kind if look is None else look.kind,
            "idle",
        ))
        region = (
            assets.mob_sprites[death.kind] if idle is None else idle.frame(0)
        )
    scale = KINDS[death.kind].art_scale
    width, height = region.width * scale, region.height * scale
    if death.baby:
        width, height = width // 2, height // 2
    return Fall(death, region, (width, height), colors)


def _draw_love(batch: SpriteBatch, assets: ClientAssets, mob: Mob) -> None:
    """Queue two pink sparks that bob over a creature in the mood."""
    body = mob.body
    spark = assets.particles["ember"].frame(mob.age // 4)
    for index in (0, 1):
        bob = math.sin((mob.age + index * 15) * 0.15) * 3
        batch.sprite(
            assets.atlas,
            (
                round(body.x + body.w * (0.3 + 0.4 * index) - LOVE_SPARK / 2),
                round(body.y - LOVE_SPARK * 2 + bob),
                LOVE_SPARK,
                LOVE_SPARK,
            ),
            spark,
            LOVE_TINT,
            Transform(),
        )


@dataclass(slots=True)
class Vanishing:
    """A creature that went away without dying, fading out where it stood."""

    mob_id: int
    mob: Mob
    age: int = 0
    """Ticks since it was last seen."""

    @property
    def opacity(self) -> float:
        """How much of it still shows, from 1 down to 0."""
        return max(0.0, 1.0 - self.age / VANISH_TICKS)


VANISH_TICKS = 16
"""Ticks a creature that went away (daybreak, a boss withdrawing) takes to
fade out, instead of vanishing between two frames."""
ARRIVE_TICKS = 16
"""Ticks a creature that appeared in plain view (a fish, a hatched chick, a
summoned boss) takes to fade in."""
MAX_VANISHING = 24
"""Most fading creatures kept; a world change drops a crowd at once."""


class Crowd:
    """Notices creatures that come or go in plain view, and fades them.

    Creatures leave when day breaks, when a boss withdraws or when they stray
    out of the range the host sends, and are born, hatched or called up
    anywhere; the host sends every creature, so one first met inside the
    view appeared there. Deaths are shown by `Deaths`.
    """

    def __init__(self) -> None:
        """Start with no creature seen."""
        self.fading: list[Vanishing] = []
        """Creatures that left, fading out."""
        self.arriving: dict[int, int] = {}
        """Ticks since each creature that appeared in view."""
        self._seen: dict[int, Mob] | None = None
        """The creatures of the last tick; `None` before the first."""

    def opacity(self, mob_id: int) -> float:
        """Tell how much of a creature shows, from 0 to 1.

        Returns:
            float: Less than 1 while it fades in.

        """
        age = self.arriving.get(mob_id)
        return 1.0 if age is None else min(1.0, (age + 1) / ARRIVE_TICKS)

    def tick(
        self,
        mobs: Mapping[int, Mob],
        died: set[int | None],
        view: Rect | None = None,
    ) -> None:
        """Move on a tick: age the fading, and note who came and who left."""
        seen = self._seen
        # Back in range already: not a new creature.
        returned = {gone.mob_id for gone in self.fading if gone.mob_id in mobs}
        for gone in self.fading:
            gone.age += 1
        self.fading = [
            gone
            for gone in self.fading
            if gone.opacity > 0 and gone.mob_id not in mobs
        ]
        self.arriving = {
            mob_id: age + 1
            for mob_id, age in self.arriving.items()
            if mob_id in mobs and age + 1 < ARRIVE_TICKS
        }
        if seen is not None:
            self.fading.extend(
                Vanishing(mob_id, mob)
                for mob_id, mob in seen.items()
                if mob_id not in mobs and mob_id not in died
            )
            if view is not None:
                self.arriving.update(
                    (mob_id, 0)
                    for mob_id, mob in mobs.items()
                    if mob_id not in seen
                    and mob_id not in returned
                    and _centre_in(mob, view)
                )
        del self.fading[:-MAX_VANISHING]
        self._seen = dict(mobs)


def _centre_in(mob: Mob, view: Rect) -> bool:
    """Tell whether the middle of a creature is inside a rectangle.

    Returns:
        bool: True if it is.

    """
    x, y = mob.body.center
    return view.left <= x <= view.right and view.top <= y <= view.bottom


def draw_mob(
    batch: SpriteBatch,
    assets: ClientAssets,
    mob: Mob,
    look: Look | None,
    opacity: float = 1.0,
) -> None:
    """Queue one creature, red while hurt, in its own colouring."""
    body = mob.body
    region = mob_frame(assets, mob, look)
    scale = mob.kind.art_scale
    width, height = region.width * scale, region.height * scale
    if mob.baby:
        width, height = width // 2, height // 2
    if mob.sitting:
        height = height * 3 // 4
    r, g, b, a = HURT_TINT if mob.hurt else WHITE
    batch.sprite(
        assets.atlas,
        (
            round(body.x + (body.w - width) / 2),
            round(body.y + body.h - height),
            width,
            height,
        ),
        region,
        (r, g, b, a * opacity),
        Transform(flip_x=mob.facing_left),
    )
    if mob.love:
        _draw_love(batch, assets, mob)


def draw_mobs(
    batch: SpriteBatch,
    assets: ClientAssets,
    mobs: Mapping[int, Mob],
    look_of: Callable[[int, Mob], Look | None],
    crowd: Crowd | None = None,
) -> None:
    """Queue creatures, red while hurt, each in its own colouring.

    Those that just arrived in view fade in, those that just left (in
    `crowd`) fade out.
    """
    for mob_id, mob in mobs.items():
        opacity = 1.0 if crowd is None else crowd.opacity(mob_id)
        draw_mob(batch, assets, mob, look_of(mob_id, mob), opacity)
    if crowd is not None:
        for gone in crowd.fading:
            draw_mob(
                batch,
                assets,
                gone.mob,
                look_of(gone.mob_id, gone.mob),
                gone.opacity,
            )


def draw_glows(
    batch: SpriteBatch,
    assets: ClientAssets,
    glowing: Iterable[tuple[Mob, float, Look]],
) -> None:
    """Queue the faint, pulsing light of glowing creatures, over the dark.

    The creature is drawn again on top of the dark, so it shows lit, with
    a soft halo that grows stronger the darker it is there (0 to 1).
    """
    for mob, dark, look in glowing:
        body = mob.body
        pulse = GLOW_PULSE + (1.0 - GLOW_PULSE) * math.sin(mob.age * GLOW_RATE)
        cx, cy = body.center
        for reach, alpha in GLOW_HALO:
            batch.shape(
                (cx - reach, cy - reach, reach * 2, reach * 2),
                (*GLOW_TINT, alpha * dark * pulse),
                reach,
                pixel=0,
            )
        region = mob_frame(assets, mob, look)
        scale = mob.kind.art_scale
        width, height = region.width * scale, region.height * scale
        batch.sprite(
            assets.atlas,
            (
                round(body.x + (body.w - width) / 2),
                round(body.y + body.h - height),
                width,
                height,
            ),
            region,
            (1.0, 1.0, 1.0, min(1.0, dark * 2)),
            Transform(flip_x=mob.facing_left),
        )


def draw_particles(
    batch: SpriteBatch,
    assets: ClientAssets,
    ambience: Ambience,
    tile_size: int,
) -> None:
    """Queue particles and block crumbs, centered on their position."""
    draw_chips(batch, assets, ambience, tile_size)
    if not ambience.particles:
        return
    frames = assets.particles
    drawn = []
    for particle in ambience.particles:
        region = frames[particle.kind].frame(particle.age)
        width, height = region.width, region.height
        drawn.append((
            particle.x - width / 2,
            particle.y - height / 2,
            width,
            height,
            region.u0,
            region.v0,
            region.u1,
            region.v1,
        ))
    rows = np.zeros((len(drawn), INSTANCE_FLOATS), dtype=np.float32)
    rows[:, 0:8] = drawn
    # Taken off in 64 bit: far from the origin a 32 bit position is coarse.
    rows[:, 0] = np.array([d[0] for d in drawn]) - batch.origin[0]
    rows[:, 1] = np.array([d[1] for d in drawn]) - batch.origin[1]
    rows[:, 8:12] = WHITE
    batch.extend(assets.atlas, rows, relative=True)


def draw_chips(
    batch: SpriteBatch,
    assets: ClientAssets,
    ambience: Ambience,
    tile_size: int,
) -> None:
    """Queue block crumbs, each a few art pixels of the block's picture."""
    if ambience.chips:
        batch.extend(
            assets.atlas,
            chip_rows(
                ambience.chips,
                assets.block_uvs,
                tile_size,
                assets.wall_uvs,
                WALL_SHADE,
                assets.veins,
                batch.origin,
            ),
            relative=True,
        )


CLOUD_SCALE = 2
"""Screen pixels per art pixel of a cloud, as everywhere in the world.
Distance shows in which picture a cloud uses (near ones the big ones), its
opacity and its parallax, not in the size of its pixels."""


def cloud_image(regions: Sequence[Region], cloud: Cloud) -> Region:
    """Pick the image for a cloud: small images for small clouds.

    Returns:
        Region: One of `regions`, which are ordered smallest first.

    """
    return regions[round(cloud.size * (len(regions) - 1))]


def place_cloud(
    cloud: Cloud,
    image: Region,
    camera_center: tuple[float, float],
    horizon: float,
    screen: tuple[float, float],
) -> tuple[tuple[float, float, float, float], float] | None:
    """Where a cloud appears on screen, and how opaque it is.

    Clouds float above the horizon with parallax: distant ones move less
    with the camera, sit lower, look smaller and fade into the sky.
    Horizontally they wrap around the screen.

    Returns:
        tuple[tuple[float, float, float, float], float] | None: Screen
        rectangle and opacity, or `None` when off screen.

    """
    width, height = screen
    scale = CLOUD_SCALE
    w, h = image.width * scale, image.height * scale
    x = (cloud.x - camera_center[0] * cloud.parallax) % (width + w) - w
    horizon_on_screen = (
        height / 2 + (horizon - camera_center[1]) * cloud.parallax
    )
    lift = cloud.altitude * (0.4 + 0.6 * cloud.depth)
    y = horizon_on_screen - lift - h
    if y > height or y + h < 0:
        return None
    opacity = 0.35 + 0.65 * cloud.depth
    # Fade over the screen edge, where it wraps, so a sliver of a cloud
    # never shows up as a stray dot.
    seen = min(x + w, width - x, w)
    opacity *= max(0.0, min(1.0, seen / max(w * 0.5, 1.0)))
    if opacity <= 0.0:
        return None
    return (round(x), round(y), w, h), opacity


def draw_clouds(
    batch: SpriteBatch,
    assets: ClientAssets,
    world: WorldView,
    camera_center: tuple[float, float],
    screen: tuple[float, float],
) -> None:
    """Queue clouds in screen space, far ones first."""
    if not assets.clouds:
        return
    for cloud in world.ambience.clouds:
        image = cloud_image(assets.clouds, cloud)
        placed = place_cloud(
            cloud, image, camera_center, world.horizon, screen
        )
        if placed is not None:
            rect, opacity = placed
            batch.sprite(assets.atlas, rect, image, (1.0, 1.0, 1.0, opacity))


def draw_wind_streaks(batch: SpriteBatch, ambience: Ambience) -> None:
    """Queue faint, wobbling lines where the wind blows. World space."""
    for streak in ambience.streaks:
        wobble = math.sin(streak.age * STREAK_WOBBLE_SPEED + streak.phase)
        batch.shape(
            (
                streak.x - streak.length / 2,
                streak.y + wobble * STREAK_WOBBLE,
                streak.length,
                STREAK_THICKNESS,
            ),
            (1.0, 1.0, 1.0, STREAK_OPACITY * streak.alpha),
            radius=STREAK_THICKNESS / 2,
            pixel=0,
        )


class WorldView(Protocol):
    """What drawing needs of a world: a `Game`, or a client's mirror.

    Read only, so either may keep its own, narrower types.
    """

    @property
    def tilemap(self) -> TileMap:
        """The tiles."""
        ...

    @property
    def ambience(self) -> Ambience:
        """Wind, clouds and particles."""
        ...

    @property
    def clock(self) -> int:
        """Ticks that tell the time of day."""
        ...

    @property
    def weather(self) -> str:
        """Kind of weather the host set, empty when it is natural."""
        ...

    @property
    def horizon(self) -> float:
        """World y where the sky begins."""
        ...

    @property
    def surface(self) -> float:
        """World y of the ground, below which the sky darkens."""
        ...

    @property
    def floating_items(self) -> Sequence[FloatingItem]:
        """Dropped items."""
        ...

    @property
    def projectiles(self) -> Mapping[int, Projectile]:
        """Arrows in flight."""
        ...

    @property
    def puddles(self) -> Sequence[Puddle]:
        """Puddles of sticky jelly."""
        ...

    @property
    def mobs(self) -> Mapping[int, Mob]:
        """Hostile creatures by id."""
        ...

    @property
    def players(self) -> Mapping[int, Player]:
        """Players by id."""
        ...


LAND_DEPTHS = (24, 32, 40)
"""Rows under the surface, one of which must be solid for a column to be
land: several, as a cave hall may run along any one of them."""
MIN_LAND_COLUMNS = 3
TRUNK_HEIGHT = 2
"""Tiles of trunk on the ground that make a standing tree."""
SKY_SAMPLES = (-0.4, -0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3, 0.4)
"""Where across the view, as shares of its width, the ground is read."""
"""Sampled columns, of six, that must be land for the biome backdrop."""
ROOF_SEARCH = 24
"""Rows above the top of the world searched for a roof over the camera."""
MIN_FALL = 0.01
"""Least rain or snow worth working out where the ground stops it."""
SNOW_DEPTH = 40
"""Rows below the camera searched for the ground, to tell if it is snow."""
STORM_BEND = 2.5
"""How much more a storm's wind slants the rain."""
STORM_DENSITY = 1.6
"""How many more streaks a storm has than a shower."""
RAIN_COVER_SPEED = 0.08
"""Share of the way rain fades in or out each frame, under or from a roof."""
SNOW_MIX_SPEED = 0.06
"""Share of the way rain turns to snow (or back) each frame, at a border."""


@dataclass(frozen=True, slots=True)
class Ground:
    """What the ground across the view is made of."""

    names: list[str]
    """Block names of the surface of the sampled columns that are land."""
    rows: list[int]
    """The surface rows of those columns."""
    woods: float
    """How much of the grass in view is forest, by its tree trunks."""


class WorldRenderer:
    """Draws a world as a player sees it: sky, clouds, tiles, players.

    Also animates the players; call `tick` once per game tick.
    """

    def __init__(self, app: App) -> None:
        """Create the renderer."""
        self.app = app
        self.tiles = TileRenderer(app.assets, app.content.game.tile_size)
        self.animators: dict[int, Animator] = {}
        """Animation of each player, by id."""
        self._flame_kinds: dict[str, tuple[str, ...]] = {}
        """Particles of the flame of each item, by name."""
        self.flashes = Flashes()
        """Who was hurt just now, for the red flash."""
        self.lightmap = LightMap(app.ctx)
        self._sky_memo: Memo[np.ndarray] = Memo()
        self._torch_memo: Memo[np.ndarray] = Memo()
        self._night_memo: Memo[np.ndarray] = Memo()
        self._moon_spot: tuple[float, float] | None = None
        """Where the moon was drawn this frame, on the screen."""
        self._ground_memo: Memo[Ground] = Memo()
        self.snow_mix = 0.0
        """How much of the fall is snow: 0 rain, 1 snow."""
        self.rain_cover = 1.0
        """How much rain reaches the camera: 0 under a roof, 1 in the open."""
        self.biome_sky = BiomeSky()
        """The eased mix of biomes the sky is tinted with."""
        self._sky_time = time.monotonic()
        self._land_columns = 0
        """Sampled columns of the last look that were land, with no water."""
        self._ground_rows: list[int] = []
        """Surface rows of those columns."""
        self._woods = 0.0
        """How much of the grass in view is forest, by its tree trunks."""
        self._trunk_ids: np.ndarray | None = None
        self.player_renderer = PlayerRenderer(
            app.assets, app.animations.tool_use.get("player")
        )
        self.deaths = Deaths()
        """Creatures and players being shown dying."""
        self.crowd = Crowd()
        """Creatures that came or went in plain view, fading."""
        self.mob_bars = MobBars()
        """Which creatures were hit lately, for their health bars."""
        self.looks = MobLooks(
            app.animations.variants, app.content.game.tile_size
        )
        """The colouring and timing of each creature."""

    def release(self) -> None:
        """Free what this renderer holds on the graphics card."""
        self.lightmap.release()

    def _ground_in_view(self, world: WorldView, camera: Camera) -> list[str]:
        """Name the surface block of a few columns across the view.

        Looks at the same tiles as the frame before, so it only works
        things out again when they or the view changed.

        Returns:
            list[str]: Block names, the middle ones twice.

        """
        app = self.app
        size = app.content.game.tile_size
        width = app.screen[0] / camera.zoom / size
        half = math.ceil(width / 2) + 1
        column = math.floor(camera.center_x / size)
        row = math.floor(camera.center_y / size)
        top = math.floor(world.horizon / size) - ROOF_SEARCH
        # From a row above the top, to see what lies over the ground, to
        # the deepest row the ground is looked at.
        region = world.tilemap.region(
            column - half,
            top - 1,
            column + half,
            row + SNOW_DEPTH + max(LAND_DEPTHS) + 1,
        )
        key = (column, row, top, width)
        ground = self._ground_memo.recall(key, (region,))
        if ground is None:
            ground = self._read_ground(region, key)
            self._ground_memo.keep(key, (region,), ground)
        self._land_columns = len(ground.names)
        self._ground_rows = ground.rows
        self._woods = ground.woods
        return ground.names

    def _read_ground(
        self, ids: np.ndarray, key: tuple[int, int, int, float]
    ) -> Ground:
        """Read the surface of the sampled columns from the tiles of a view.

        Args:
            ids: Block ids from the column `half` left of the camera and the
                row above `top`, down past the deepest row looked at.
            key: Camera column and row, `top`, and the width of the view.

        Returns:
            Ground: What the columns stand on, and the trees among them.

        """
        _, row, top, width = key
        blocks = self.app.content.blocks
        solid = blocks.solid[ids]
        half = ids.shape[1] // 2
        names: list[str] = []
        rows: list[int] = []
        water = blocks.id_of("water")
        sight = max(row + SNOW_DEPTH - top, 0)
        for share in SKY_SAMPLES:
            at = half + round(width * share)
            hits = np.flatnonzero(solid[1 : 1 + sight, at])
            if not hits.size:
                continue
            surface = int(hits[0]) + 1  # in `ids`, the row above `top` is 0
            if not any(solid[surface + depth, at] for depth in LAND_DEPTHS):
                continue
            if ids[surface - 1, at] == water:
                continue  # a lake or river bed says nothing of the biome
            block = blocks.get(int(ids[surface, at]))
            if block is not None:
                names.append(block.name)
                rows.append(top - 1 + surface)
        return Ground(
            names, rows, wood_share(self._trunks(ids[1 : 1 + sight]))
        )

    def _trunks(self, ids: np.ndarray) -> int:
        """Count the tree trunks standing on the ground across the view.

        A trunk is at least two tall, which leaves out fallen logs.

        Returns:
            int: Columns whose topmost solid tile carries a trunk.

        """
        blocks = self.app.content.blocks
        if self._trunk_ids is None:
            self._trunk_ids = np.zeros(len(blocks.solid), dtype=np.bool_)
            for block in blocks:
                self._trunk_ids[block.id] = block.spec.tree == TreePart.TRUNK
        solid = blocks.solid[ids]
        if not solid.shape[0]:
            # Far above the world there are no rows to look at.
            return 0
        first = solid.argmax(axis=0)
        grounded = solid.any(axis=0) & (first >= TRUNK_HEIGHT)
        trunk = self._trunk_ids[ids]
        columns = np.flatnonzero(grounded)
        rows = first[columns, None] - np.arange(TRUNK_HEIGHT, 0, -1)
        return int(trunk[rows, columns[:, None]].all(axis=1).sum())

    def _biome_sky(self, world: WorldView, camera: Camera) -> SkyConfig:
        """Tint the daytime sky with the biomes the camera looks at.

        Returns:
            SkyConfig: The world's sky, coloured for the biome and eased
            from the last one at borders.

        """
        now = time.monotonic()
        seconds, self._sky_time = now - self._sky_time, now
        ground = self._ground_in_view(world, camera)
        target = biome_weights(ground, self._woods)
        self.biome_sky.update(
            target, seconds, land=self._land_columns >= MIN_LAND_COLUMNS
        )
        return tint_sky(self.app.content.game.sky, self.biome_sky.tint())

    def _draw_scenery(
        self,
        world: WorldView,
        camera: Camera,
        sky: SkyConfig,
        day_phase: float,
    ) -> None:
        """Draw the far hills, mountains and trees of the biomes in view.

        They fade away below the ground and where there is no land.
        """
        app = self.app
        config = app.content.game.scenery
        app.scenery.load(app.assets.textures, config, app.assets.generation)
        rows = sorted(self._ground_rows)
        ground = (
            rows[len(rows) // 2] * app.content.game.tile_size
            if rows
            else world.surface
        )
        app.scenery.draw(
            config,
            SceneryView(
                camera=camera,
                screen=app.screen,
                anchor=world.surface,
                ground=ground,
                weights=self.biome_sky.weights,
                haze=sky.horizon,
                light=daylight(day_phase),
                visible=self.biome_sky.land
                * surface_fade(camera.center_y - ground, config.fade),
                underground=sky.underground,
                pit=pit_depth(camera.center_y - ground, config.pit),
            ),
        )

    def snowing_here(self, world: WorldView, camera: Camera) -> bool:
        """Tell whether the ground under the camera is snow, so it snows.

        Returns:
            bool: True over snow.

        """
        size = self.app.content.game.tile_size
        column = math.floor(camera.center_x / size)
        row = math.floor(camera.center_y / size)
        top = math.floor(world.horizon / size) - ROOF_SEARCH
        surface = world.tilemap.surface_y(column, top, row + SNOW_DEPTH)
        if surface is None:
            return False
        block = world.tilemap.get(column, surface)
        blocks = self.app.content.blocks
        return block in {blocks.id_of("snow"), blocks.id_of("snowy_grass")}

    def _rain_floor(self, world: WorldView, camera: Camera) -> Floor:
        """Find where the ground or a roof stops the rain, per column.

        Returns:
            Floor: Screen y of the topmost solid tile of every column in
            view, looking from above the world's top down to the view's
            bottom edge.

        """
        app = self.app
        size = app.content.game.tile_size
        view = camera.view(app.screen)
        first = math.floor(view.x / size)
        last = math.ceil(view.right / size)
        top = math.floor(world.horizon / size) - ROOF_SEARCH
        bottom = max(math.ceil(view.bottom / size), top + 1)
        solid = world.tilemap.blocks.solid[
            world.tilemap.region(first, top, last, bottom)
        ]
        hits = solid.any(axis=0)
        rows = np.where(hits, solid.argmax(axis=0) + top, 0)
        left, upper = camera.offset(app.screen)
        zoom = camera.zoom
        stop = np.where(hits, (rows * size - upper) * zoom, np.inf)
        return Floor((first * size - left) * zoom, size * zoom, stop)

    def draw_rain(self, world: WorldView, camera: Camera) -> None:
        """Draw the weather over the world: rain, snow, fog, flashes.

        Rain and snow fade out under a roof; fog and cloud do not.
        """
        app = self.app
        game = app.content.game
        weather = weather_at(world.clock, game.tick_rate, world.weather)
        flash = lightning(world.clock, game.tick_rate, world.weather)
        if (
            weather.rain <= 0.0
            and self.rain_cover <= 0.0
            and not (weather.fog or weather.cloud or flash)
        ):
            return
        size = game.tile_size
        column = math.floor(camera.center_x / size)
        row = math.floor(camera.center_y / size)
        top = math.floor(world.horizon / size) - ROOF_SEARCH
        covered = world.tilemap.any_solid(column, top, column + 1, row)
        target = 0.0 if covered else 1.0
        self.rain_cover += (target - self.rain_cover) * RAIN_COVER_SPEED
        app.batch.begin(app.screen)
        wind = world.ambience.wind.strength
        draw_cloud_gloom(app.batch, app.screen, weather.cloud)
        fall = weather.rain * self.rain_cover
        fall *= 1.0 - dryness(self.biome_sky.weights)
        floor = self._rain_floor(world, camera) if fall > MIN_FALL else None
        snowy = 1.0 if self.snowing_here(world, camera) else 0.0
        if fall > MIN_FALL:
            # Crossing into the snow, the rain turns to flakes over a
            # moment instead of switching in one frame.
            self.snow_mix += (snowy - self.snow_mix) * SNOW_MIX_SPEED
        else:
            self.snow_mix = snowy
        draw_snow(
            app.batch,
            app.screen,
            fall * self.snow_mix,
            world.clock,
            wind,
            floor=floor,
        )
        draw_rain(
            app.batch,
            app.screen,
            fall * (1.0 - self.snow_mix),
            world.clock,
            (
                wind * (STORM_BEND if weather.storm else 1.0),
                STORM_DENSITY if weather.storm else 1.0,
            ),
            floor=floor,
        )
        draw_fog(app.batch, app.screen, weather.fog, world.clock)
        # Lightning says nothing about being hurt: with the effects off it is
        # left out, unlike the red flash of a hit.
        if app.settings.screen_shake is not ShakeLevel.OFF:
            flash *= FLASH_SCALE[app.settings.screen_shake]
        else:
            flash = 0.0
        draw_flash(app.batch, app.screen, flash * self.rain_cover)

    def _night_tiles(self, camera: Camera) -> tuple[int, int, int, int]:
        size = self.app.content.game.tile_size
        view = camera.view(self.app.screen)
        return (
            math.floor(view.x / size) - 1,
            math.floor(view.y / size) - 1,
            math.ceil(view.right / size) + 1,
            math.ceil(view.bottom / size) + 1,
        )

    def draw_night(
        self,
        world: WorldView,
        camera: Camera,
        local_id: int | None = None,
    ) -> None:
        """Darken the screen at night, except where lights shine.

        Draws in screen space, over the world.
        """
        app = self.app
        game = app.content.game
        bounds = self._night_tiles(camera)
        pixels = self._night_pixels(
            self._torch_light(world, bounds, local_id),
            self._sky_light(world, bounds),
            (
                darkness(phase(world.clock, game.tick_rate)),
                self._night_dim(world, local_id),
            ),
        )
        x0, y0, x1, y1 = bounds
        size, zoom = game.tile_size, camera.zoom
        left, top = camera.offset(app.screen)
        if self._moon_spot is not None:
            # Tiles on the screen are `size * zoom` pixels; the moon is as
            # wide as `MOON_SIZE * MOON_CELL` of them.
            tile = size * zoom
            pixels = moonlit(
                pixels,
                (
                    (self._moon_spot[0] / zoom + left) / size - x0 - 0.5,
                    (self._moon_spot[1] / zoom + top) / size - y0 - 0.5,
                    MOON_SIZE * MOON_CELL / 2 / tile + 0.5,
                ),
                moon_phase_of(world.clock, game.tick_rate),
            )
        rect = (
            (x0 * size - left) * zoom,
            (y0 * size - top) * zoom,
            (x1 - x0) * size * zoom,
            (y1 - y0) * size * zoom,
        )
        app.batch.begin(app.screen)
        self.lightmap.draw(app.batch, pixels, rect)
        glowing = self._glowing(world, bounds)
        if glowing:
            app.batch.begin(app.screen, camera.offset(app.screen), zoom)
            draw_glows(app.batch, app.assets, glowing)
            app.batch.begin(app.screen)

    def _look(self, world: WorldView, mob_id: int, mob: Mob) -> Look:
        """Tell how a creature is drawn.

        Returns:
            Look: Its colouring and timing.

        """
        return self.looks.of(mob_id, mob, world.tilemap)

    def _glowing(
        self, world: WorldView, bounds: tuple[int, int, int, int]
    ) -> list[tuple[Mob, float, Look]]:
        """Find the glowing creatures in view, and how dark it is there.

        Returns:
            list[tuple[Mob, float, Look]]: Each one, with the darkness
            around it (the night's, or that of the caves where no sun
            reaches) and its look.

        """
        glowing = [
            (mob_id, mob)
            for mob_id, mob in world.mobs.items()
            if mob.kind.glows
        ]
        if not glowing:
            return []
        night = darkness(phase(world.clock, self.app.content.game.tick_rate))
        sky = self._sky_light(world, bounds)
        size = self.app.content.game.tile_size
        x0, y0, _, _ = bounds
        found = []
        for mob_id, mob in glowing:
            column = math.floor(mob.body.center[0] / size) - x0
            row = math.floor(mob.body.center[1] / size) - y0
            if not (0 <= row < sky.shape[0] and 0 <= column < sky.shape[1]):
                continue
            shade = (1.0 - float(sky[row, column])) * CAVE_SHADE
            dark = max(night, shade)
            if dark > 0:
                found.append((mob, dark, self._look(world, mob_id, mob)))
        return found

    def _night_pixels(
        self,
        field: np.ndarray,
        sky: np.ndarray,
        darkness_dim: tuple[float, float],
    ) -> np.ndarray:
        """Color the night, as it was last time if nothing changed.

        Returns:
            np.ndarray: `(h, w, 4)` uint8 RGBA, a pixel per tile.

        """
        pixels = self._night_memo.recall(darkness_dim, (field, sky))
        if pixels is None:
            pixels = night_pixels(field, darkness_dim[0], sky, darkness_dim[1])
            self._night_memo.keep(darkness_dim, (field, sky), pixels)
        return pixels

    @staticmethod
    def _night_dim(world: WorldView, local_id: int | None) -> float:
        """Tell how much of the dark the own player sees.

        Returns:
            float: One, or less with night vision.

        """
        player = world.players.get(local_id) if local_id is not None else None
        if player is not None and player.vitals.effects.has(
            EffectKind.NIGHT_VISION
        ):
            return NIGHT_VISION_DIM
        return 1.0

    def _sky_light(
        self, world: WorldView, bounds: tuple[int, int, int, int]
    ) -> np.ndarray:
        """Work out where the sun reaches, for the tiles of `bounds`.

        Returns:
            np.ndarray: Sunlight from 0 to 1, a value per tile.

        """
        x0, y0, x1, y1 = bounds
        tilemap = world.tilemap
        sky_top = min(
            y0, math.floor(world.horizon / self.app.content.game.tile_size) - 1
        )
        area = (x0 - SKY_REACH, sky_top, x1 + SKY_REACH, y1 + SKY_REACH)
        blocks = tilemap.region(*area)
        walls = tilemap.wall_region(*area)
        key = (bounds, sky_top)
        kept = self._sky_memo.recall(key, (blocks, walls))
        if kept is not None:
            return kept
        sky = sky_light(
            tilemap.blocks.solid[blocks],
            walls != 0,
            rows=(y0 - sky_top, y1 - sky_top),
        )
        shaped = sky[:, SKY_REACH:-SKY_REACH]
        self._sky_memo.keep(key, (blocks, walls), shaped)
        return shaped

    def _torch_light(
        self,
        world: WorldView,
        bounds: tuple[int, int, int, int],
        local_id: int | None,
    ) -> np.ndarray:
        """Spread the light of torches, and a little around the own player.

        Returns:
            np.ndarray: Light from 0 to 1, a value per tile.

        """
        x0, y0, x1, y1 = bounds
        tilemap = world.tilemap
        origin = (x0 - MAX_LIGHT, y0 - MAX_LIGHT)
        region = tilemap.region(*origin, x1 + MAX_LIGHT, y1 + MAX_LIGHT)
        spot = self._player_spot(world, local_id, origin, region.shape)
        beat = world.clock // FLICKER_STEP
        key = (bounds, spot)
        kept = self._torch_memo.recall(key, (region,), beat)
        if kept is not None:
            return kept
        blocks = tilemap.blocks
        flames = blocks.flickers[region]
        field = torch_light(
            Surroundings(
                blocks.light[region],
                flames,
                blocks.solid[region],
                origin,
                world.clock,
                spot,
            ),
            PLAYER_LIGHT,
        )
        self._torch_memo.keep(
            key, (region,), field, beat if flames.any() else None
        )
        return field

    def _player_spot(
        self,
        world: WorldView,
        local_id: int | None,
        origin: tuple[int, int],
        shape: tuple[int, ...],
    ) -> tuple[int, int] | None:
        """Find the own player's tile among the tiles lit from a region.

        Returns:
            tuple[int, int] | None: Row and column from the region's corner,
            `None` if there is no player or it stands outside the region.

        """
        player = world.players.get(local_id) if local_id is not None else None
        if player is None:
            return None
        size = self.app.content.game.tile_size
        column = math.floor(player.body.center[0] / size) - origin[0]
        row = math.floor(player.body.center[1] / size) - origin[1]
        if 0 <= row < shape[0] and 0 <= column < shape[1]:
            return (row, column)
        return None

    def _animator(self, player_id: int, player: Player) -> Animator:
        animator = self.animators.get(player_id)
        if animator is None:
            assets = self.app.assets
            fidgets = self.app.animations.fidgets.get("player", ())
            clips = {
                action: animation
                for (mob, action), animation in assets.mobs.items()
                if mob == "player"
            }
            clips |= {
                fidget_clip(fidget): assets.fidgets["player", fidget.name]
                for fidget in fidgets
            }
            animator = self.animators[player_id] = Animator(
                clips,
                self.app.animations.transitions.get("player", ()),
                player.action.value,
                fidgets,
                seed=player_id,
            )
        return animator

    def tick(
        self,
        world: WorldView,
        deaths: Iterable[Death] = (),
        view: Rect | None = None,
    ) -> None:
        """Advance every player's animation by one tick.

        Start showing `deaths`, and move on those being shown; those far
        outside `view` are let go.
        """
        deaths = list(deaths)
        self.crowd.tick(world.mobs, {death.mob for death in deaths}, view)
        self.mob_bars.tick(world.mobs, self.app.content.game.tick_rate)
        self.looks.tick(
            world.mobs,
            world.tilemap,
            [player.body.center for player in world.players.values()],
        )
        for death in deaths:
            if death.kind == PLAYER or death.kind in KINDS:
                look = None
                if death.seen is not None and death.mob is not None:
                    look = self._look(world, death.mob, death.seen)
                self.deaths.start(fall_of(self.app.assets, death, look))
        self.deaths.tick(
            world.tilemap,
            self.app.content.game.tile_size,
            view=view,
            players=world.players.keys(),
        )
        self.tiles.breaking.tick(
            world.tilemap, (p.body.center for p in world.players.values())
        )
        self.tiles.doors.tick(world.tilemap)
        self.flashes.tick(world.players)
        for player_id in self.animators.keys() - world.players.keys():
            del self.animators[player_id]
        for player_id, player in world.players.items():
            self._animator(player_id, player).update(
                player.action.value,
                paused=player.action is Action.CLIMB
                and player.body.vy > -CLIMB_MOVING,
                busy=player.swing is not None or player.sleeping,
                rate=_stride_rate(player),
            )
        self._emit_held_flames(world, view)

    def flame_kinds(self, item: ItemDef) -> tuple[str, ...]:
        """Tell what particles a flame of an item gives off.

        These are the sparks and smoke of the item's block, if it has any.

        Returns:
            tuple[str, ...]: Particle kinds; none for most items.

        """
        kinds = self._flame_kinds.get(item.name)
        if kinds is None:
            content = self.app.content
            block = (
                None
                if item.spec.places is None
                else content.blocks.by_name(item.spec.places)
            )
            kinds = ()
            if block is not None:
                particles = content.game.particles
                kinds = tuple(
                    kind
                    for kind in (block.spec.particle, block.spec.smoke)
                    if kind in particles and not particles[kind].sheds
                )
            self._flame_kinds[item.name] = kinds
        return kinds

    def _emit_held_flames(self, world: WorldView, view: Rect | None) -> None:
        """Let torches and the like in swinging hands spark and smoke.

        Only for the players in `view`. Cosmetic and local: it reads what
        every client already knows of a swing.
        """
        if view is None:
            return
        reach = self.app.content.game.tile_size
        for player_id, player in world.players.items():
            swing = player.swing
            if swing is None or swing.item is None:
                continue
            kinds = self.flame_kinds(swing.item)
            if not kinds:
                continue
            tip = self.player_renderer.held_point(
                player, self._animator(player_id, player)
            )
            if tip is not None and view.inflated(reach).contains_point(*tip):
                world.ambience.flame(kinds, tip)

    def _draw_numbers(self, ambience: Ambience, zoom: float = 1.0) -> None:
        """Draw the damage figures floating up.

        Zoomed out they are drawn larger, so they stay as big on the screen.
        """
        size = round(NUMBER_SIZE / min(1.0, zoom))
        for number in ambience.numbers:
            pos = (round(number.x), round(number.y))
            shadow = TextStyle(
                size,
                (*NUMBER_SHADOW, number.fade * NUMBER_SHADOW_ALPHA),
                Anchor.BOTTOM_CENTER,
            )
            color = PLAYER_NUMBER_COLOR if number.of_player else NUMBER_COLOR
            style = TextStyle(
                size, (*color, number.fade), Anchor.BOTTOM_CENTER
            )
            text, batch = self.app.text, self.app.batch
            text.draw(batch, number.text, (pos[0] + 1, pos[1] + 1), shadow)
            text.draw(batch, number.text, pos, style)

    def draw(
        self,
        world: WorldView,
        camera: Camera,
        *,
        show_players: bool = True,
    ) -> None:
        """Draw everything but the HUD. Leaves a world space batch open."""
        app = self.app
        batch = app.batch
        offset = camera.offset(app.screen)

        game = app.content.game
        day_phase = phase(world.clock, game.tick_rate)
        sky = sky_at(self._biome_sky(world, camera), day_phase)
        app.sky.draw(sky, camera, app.screen, world.horizon, world.surface)
        batch.begin(app.screen)
        sky_horizon = horizon_on_screen(
            camera, world.horizon, app.screen[1], sky.parallax
        )
        draw_stars_and_moon(
            batch,
            app.screen,
            sky_horizon,
            day_phase,
            moon_phase_of(world.clock, game.tick_rate),
            world.clock,
        )
        self._moon_spot = moon_spot(app.screen, sky_horizon, day_phase)
        view = camera.view(app.screen)
        draw_clouds(batch, app.assets, world, view.center, app.screen)
        batch.flush()
        self._draw_scenery(world, camera, sky, day_phase)

        batch.begin(app.screen, offset, camera.zoom)
        self.tiles.draw(
            batch,
            world.tilemap,
            camera.view(app.screen),
            plant_tint=plant_tint(self.biome_sky.tint()),
        )
        draw_weeds(
            batch,
            app.assets.atlas,
            {
                kelp: (
                    app.assets.particles[name].frames[0],
                    app.assets.particles[name].frames[-1],
                )
                for kelp, name in ((False, "seaweed"), (True, "kelp"))
            },
            world.tilemap,
            view=camera.view(app.screen),
            clock=world.clock,
            size=game.tile_size,
        )
        draw_puddles(batch, app.assets, world.puddles)
        # What may be sunk in a liquid is noted as it is queued; the
        # particles and numbers between are not.
        sunk: list[np.ndarray] = []
        mark = batch.mark()
        if show_players:
            for player_id, player in world.players.items():
                self.player_renderer.draw(
                    batch,
                    player,
                    self._animator(player_id, player),
                    self.flashes.left(player_id),
                    app.settings.screen_shake,
                )
        sunk.append(batch.rows_since(mark))
        draw_particles(batch, app.assets, world.ambience, game.tile_size)
        self._draw_numbers(world.ambience, camera.zoom)
        draw_wind_streaks(batch, world.ambience)
        mark = batch.mark()
        draw_floating_items(batch, app.assets, world.floating_items)
        draw_mobs(
            batch,
            app.assets,
            world.mobs,
            lambda mob_id, mob: self._look(world, mob_id, mob),
            self.crowd,
        )
        bars = self.mob_bars.bars(world.mobs)
        draw_mob_bars(batch, bars, camera.zoom)
        draw_pet_marks(
            batch, world.mobs, (mob for mob, _, _ in bars), camera.zoom
        )
        self.deaths.draw(
            batch,
            app.assets.atlas,
            players=show_players,
            level=app.settings.screen_shake,
        )
        draw_projectiles(batch, app.assets, world.projectiles)
        sunk.append(batch.rows_since(mark))
        rows = sunk_rows(
            np.concatenate(sunk),
            batch.origin,
            world.tilemap,
            game.tile_size,
            app.assets.liquid_tints,
        )
        batch.extend(app.assets.atlas, rows, relative=True)
        if show_players:
            draw_hooks(batch, app.assets, world.players)


def read_start_map(map_path: Path | None, content: Content) -> TileMap:
    """Load a map file, or the default map.

    Returns:
        TileMap: The map.

    """
    return load_tilemap(map_path or map_file(DEFAULT_MAP), content.blocks)


def load_start_map(app: App) -> TileMap:
    """Load the map chosen on the command line, or the default one.

    Returns:
        TileMap: The map.

    """
    return read_start_map(app.options.map_path, app.content)
