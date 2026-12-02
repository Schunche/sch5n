# Copyright (c) 2026 Schunche
"""Loads every texture the client needs into a single atlas."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from sch5n.client.breaking import art_alpha, art_dark
from sch5n.client.chest_lid import lid_table
from sch5n.client.death_fx import palettes
from sch5n.client.door_swing import door_pairs
from sch5n.client.render.atlas import AtlasBuilder, Region, create_texture
from sch5n.client.render.connect import (
    ConnectTable,
    overlay_images,
    shape_images,
)
from sch5n.client.render.lying import ENDS, lying_images, lying_name
from sch5n.client.render.veins import (
    VeinTable,
    vein_image,
    vein_name,
    vein_regions,
)
from sch5n.client.textures import TextureSource
from sch5n.game.config import Rig
from sch5n.game.content import TreePart
from sch5n.game.death import PLAYER
from sch5n.game.effects import EffectKind
from sch5n.game.mobs import KINDS
from sch5n.log.logger import LOGGER

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    import moderngl

    from sch5n.game.config import AnimationClip, AnimationsConfig
    from sch5n.game.content import Content, ItemDef

    type TextureFolder = Path | TextureSource

type Key = str
"""Texture path relative to the textures directory, without extension."""

ARROW: Key = "gui/arrow"
"""White arrow pointing right, tinted when drawn."""
SLOT_HINTS = (
    "head",
    "chest",
    "legs",
    "feet",
    "accessory",
    "result",
    "ore",
    "fuel",
    "trash",
)
"""Silhouettes faintly shown in an empty slot with a use of its own, as
`gui/slot_<name>`: white, tinted and dimmed when drawn."""
FRONT_LIQUID = {"water": 0.65, "lava": 0.45}
"""Opacity factor of the liquids drawn again over whatever is sunk in them:
water's own picture is half see-through, lava's is solid."""
FRONT_LIQUID_DEFAULT = 0.5
"""The same for any other liquid."""


def front_alphas(content: Content) -> np.ndarray:
    """Work out the opacity factor of each liquid drawn over its swimmers.

    Returns:
        np.ndarray: A factor per block id, 0 for blocks that are no liquid.

    """
    factors = np.zeros(len(content.blocks), dtype=np.float32)
    for block_def in content.blocks:
        if block_def.spec.liquid:
            factors[block_def.id] = FRONT_LIQUID.get(
                block_def.name, FRONT_LIQUID_DEFAULT
            )
    return factors


def frame_files(directory: Path) -> list[Path]:
    """Animation frames of a directory: PNGs with numeric names, in order.

    Returns:
        list[Path]: Frame files.

    """
    frames = [p for p in directory.glob("*.png") if p.stem.isdigit()]
    return sorted(frames, key=lambda p: int(p.stem))


def shrink_factor(size: int, length: int) -> int:
    """How many whole times `length` is more than `size`, at least once.

    Only a picture that is an exact multiple shrinks, so its pixels stay
    square; any other large picture keeps its size.

    Returns:
        int: The factor, 1 for pictures that are not larger.

    """
    return length // size if length > size and length % size == 0 else 1


def whole_factor(size: int, length: int) -> int:
    """How many whole times `length` fits in `size`, at least once.

    Enlarging by whole factors keeps pixel art sharp and its pixels square.

    Returns:
        int: The factor.

    """
    return max(size // max(length, 1), 1)


def fit_to_tile(pixels: np.ndarray, size: int) -> np.ndarray:
    """Make a texture of any size cover one tile, without blurring it.

    A smaller texture is enlarged by the least whole factor that covers the
    tile, so a 16 pixel one is doubled on a 32 pixel tile. Whatever sticks
    out is cropped evenly, and so is a texture larger than the tile.

    Returns:
        np.ndarray: `size` by `size` pixels.

    """
    factor = -(-size // min(pixels.shape[:2]))
    if factor > 1:
        pixels = pixels.repeat(factor, axis=0).repeat(factor, axis=1)
    height, width = pixels.shape[:2]
    top, left = (height - size) // 2, (width - size) // 2
    return pixels[top : top + size, left : left + size]


def layer_tiles(layers: list[np.ndarray]) -> np.ndarray:
    """Draw tiles of one size over each other, the first one at the bottom.

    Returns:
        np.ndarray: New pixels, opaque where any layer is opaque.

    """
    below = layers[0].astype(np.float32) / 255
    for layer in layers[1:]:
        above = layer.astype(np.float32) / 255
        cover = above[..., 3:]
        under = below[..., 3:] * (1 - cover)
        alpha = cover + under
        color = above[..., :3] * cover + below[..., :3] * under
        color /= np.where(alpha > 0, alpha, 1)
        below = np.concatenate((color, alpha), axis=-1)
    return np.rint(below * 255).astype(np.uint8)


def tile_name(texture: str | tuple[str, ...]) -> Key:
    """Name of a block texture, or of layers composed into one.

    Returns:
        Key: The texture itself, or its layers joined with `+`.

    """
    return texture if isinstance(texture, str) else "+".join(texture)


def add_block_textures(
    builder: AtlasBuilder[Key],
    textures_dir: TextureFolder,
    content: Content,
    colorkey: tuple[int, int, int],
) -> dict[Key, Key]:
    """Pack every block texture, made to cover a tile.

    Layered textures are composed here, each layer fitted to the tile first,
    so their sizes may differ.

    Returns:
        dict[Key, Key]: Where each tile was packed. A enlarged or cropped
        texture gets its own key, apart from items using the original.

    """
    textures = TextureSource.of(textures_dir)
    keys: dict[Key, Key] = {}
    for block in content.blocks:
        for variant, texture in enumerate(block.spec.textures):
            name = tile_name(texture)
            layers = (texture,) if isinstance(texture, str) else texture
            sources = [textures.load(layer, colorkey) for layer in layers]
            tiles = [fit_to_tile(s, content.game.tile_size) for s in sources]
            tile = layer_tiles(tiles) if len(tiles) > 1 else tiles[0]
            changed = len(tiles) == 1 and tile.shape != sources[0].shape
            keys[name] = f"{name}@tile" if changed else name
            builder.add(keys[name], tile)
            if block.spec.ends is not None and isinstance(texture, str):
                for lying, image in lying_images(texture, tile).items():
                    keys[lying] = lying
                    builder.add(lying, image)
            if block.spec.leafy:
                trunk = block.spec.tree == TreePart.TRUNK
                cut = shape_images(
                    block.name,
                    variant,
                    tile,
                    trunk=trunk,
                    under=tiles[0] if trunk and len(tiles) > 1 else None,
                )
                for shape, image in cut.items():
                    builder.add(shape, image)
        if block.spec.ends is not None:
            ends = block.spec.ends
            for name in (ends.root, ends.top, *filter(None, [ends.alone])):
                source = textures.load(name, colorkey)
                tile = fit_to_tile(source, content.game.tile_size)
                keys[name] = (
                    f"{name}@tile" if tile.shape != source.shape else name
                )
                builder.add(keys[name], tile)
    return keys


def add_veins(
    builder: AtlasBuilder[Key], content: Content, tile_keys: Mapping[Key, Key]
) -> dict[int, list[Key]]:
    """Pack the veins split off the textures of every ore.

    Returns:
        dict[int, list[Key]]: Where the vein of each variant of every ore
        was packed, by block id.

    """
    keys: dict[int, list[Key]] = {}
    for block in content.blocks:
        if not block.spec.hosts:
            continue
        host = content.blocks.by_name(block.spec.hosts[0])
        rock = [
            builder.images[tile_keys[tile_name(t)]] for t in host.spec.textures
        ]
        keys[block.id] = []
        for texture in block.spec.textures:
            name = vein_name(tile_name(texture))
            ore = builder.images[tile_keys[tile_name(texture)]]
            builder.add(name, vein_image(ore, rock))
            keys[block.id].append(name)
    return keys


def add_overlays(builder: AtlasBuilder[Key], tile_size: int) -> None:
    """Pack the images that join tiles to their neighbours."""
    for name, image in overlay_images(tile_size).items():
        builder.add(name, image)


def add_wall_textures(
    builder: AtlasBuilder[Key],
    textures_dir: TextureFolder,
    content: Content,
    colorkey: tuple[int, int, int],
) -> dict[int, list[Key]]:
    """Pack the textures of every background wall, made to cover a tile.

    Returns:
        dict[int, list[Key]]: Where the variants of each wall id were
        packed.

    """
    textures = TextureSource.of(textures_dir)
    keys: dict[int, list[Key]] = {}
    for wall in content.blocks.walls:
        keys[wall.id] = []
        for name in (wall.spec.texture, *wall.spec.variants):
            source = textures.load(name, colorkey)
            tile = fit_to_tile(source, content.game.tile_size)
            changed = tile.shape != source.shape
            key = f"{name}@tile" if changed else name
            if key not in builder.images:
                builder.add(key, tile)
            keys[wall.id].append(key)
    return keys


def tile_regions(
    content: Content,
    regions: Mapping[Key, Region],
    tile_keys: Mapping[Key, Key],
) -> tuple[dict[Key, Region], dict[int, tuple[Region, ...]]]:
    """Find the packed block textures.

    Returns:
        tuple[dict[Key, Region], dict[int, tuple[Region, ...]]]: Tiles by
        texture, and the variants of every block by id.

    """
    tiles = {texture: regions[key] for texture, key in tile_keys.items()}
    blocks = {
        block.id: tuple(tiles[tile_name(t)] for t in block.spec.textures)
        for block in content.blocks
    }
    return tiles, blocks


def lying_uvs(
    content: Content, tiles: Mapping[Key, Region], variants: int
) -> tuple[np.ndarray, np.ndarray]:
    """Find the lying textures of the trunks, see `render.lying`.

    Returns:
        tuple[np.ndarray, np.ndarray]: Texture coordinates of the turned
        tiles, `(blocks, variants, 4)`, and of the cut ends of variant 0,
        `(blocks, len(ENDS), 4)`.

    """
    turned = np.zeros((len(content.blocks), variants, 4), dtype=np.float32)
    cut = np.zeros((len(content.blocks), len(ENDS), 4), dtype=np.float32)
    for block in content.blocks:
        names = [t for t in block.spec.textures if isinstance(t, str)]
        if block.spec.ends is None or not names:
            continue
        for variant in range(variants):
            name = names[min(variant, len(names) - 1)]
            turned[block.id, variant] = tiles[lying_name(name)].uv
        for index, end in enumerate(ENDS):
            cut[block.id, index] = tiles[lying_name(names[0], end)].uv
    return turned, cut


def trunk_ends(
    content: Content, tiles: Mapping[Key, Region]
) -> tuple[np.ndarray, np.ndarray]:
    """Find the root and top textures of the blocks that have them.

    Returns:
        tuple[np.ndarray, np.ndarray]: Which blocks have them, and their
        texture coordinates, shaped `(blocks, 2, 4)`.

    """
    has = np.zeros(len(content.blocks), dtype=np.bool_)
    uvs = np.zeros((len(content.blocks), 2, 4), dtype=np.float32)
    for block in content.blocks:
        ends = block.spec.ends
        if ends is not None:
            has[block.id] = True
            uvs[block.id, 0] = tiles[ends.root].uv
            uvs[block.id, 1] = tiles[ends.top].uv
    return has, uvs


def lone_ends(
    content: Content, tiles: Mapping[Key, Region]
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Find what stacking blocks show when alone, and which of them lie.

    Returns:
        tuple[np.ndarray, np.ndarray, np.ndarray]: Which blocks have an
        `alone` texture, its texture coordinates, shaped `(blocks, 4)`, and
        which blocks lie on their side in a row.

    """
    has = np.zeros(len(content.blocks), dtype=np.bool_)
    uvs = np.zeros((len(content.blocks), 4), dtype=np.float32)
    lies = np.zeros(len(content.blocks), dtype=np.bool_)
    for block in content.blocks:
        ends = block.spec.ends
        if ends is None:
            continue
        lies[block.id] = ends.lies
        if ends.alone is not None:
            has[block.id] = True
            uvs[block.id] = tiles[ends.alone].uv
    return has, uvs, lies


def content_region(region: Region, pixels: np.ndarray) -> Region:
    """Tight part of an image that is not transparent.

    Used to centre artwork that sits off centre in its texture.

    Returns:
        Region: The smallest sub region holding every visible pixel, or
        `region` itself if it has none.

    """
    atlas_h, atlas_w = pixels.shape[:2]
    x0, y0 = round(region.u0 * atlas_w), round(region.v0 * atlas_h)
    patch = pixels[y0 : y0 + region.height, x0 : x0 + region.width, 3]
    rows = np.flatnonzero(patch.any(axis=1))
    columns = np.flatnonzero(patch.any(axis=0))
    if len(rows) == 0 or len(columns) == 0:
        return region
    left, right = int(columns[0]), int(columns[-1]) + 1
    top, bottom = int(rows[0]), int(rows[-1]) + 1
    u = (region.u1 - region.u0) / region.width
    v = (region.v1 - region.v0) / region.height
    return Region(
        region.u0 + left * u,
        region.v0 + top * v,
        region.u0 + right * u,
        region.v0 + bottom * v,
        right - left,
        bottom - top,
    )


@dataclass(frozen=True, slots=True)
class ItemImages:
    """The images of every item."""

    icons: dict[str, Region]
    """As packed."""
    drawn: dict[str, Region]
    """As drawn in hand."""
    content: dict[str, Region]
    """The visible part of each icon, to centre it."""
    ground: dict[str, Region]
    """As drawn on the ground, centred on the visible part."""


def item_images(
    content: Content,
    regions: Mapping[Key, Region],
    tiles: Mapping[Key, Region],
    item_keys: Mapping[str, Key],
    pixels: np.ndarray,
) -> ItemImages:
    """Images of items, as packed and as drawn on the ground and in hand.

    A block item is drawn as its tile, `drop_size` across. Other images
    smaller than `drop_size` are enlarged by a whole factor, and those that
    are a whole number of times larger (a wall's 32 pixel picture) are
    reduced by it; other large ones keep their size.

    Returns:
        ItemImages: The images by item name.

    """
    icons: dict[str, Region] = {}
    drawn: dict[str, Region] = {}
    visible: dict[str, Region] = {}
    ground: dict[str, Region] = {}
    for item in content.items:
        size = item.spec.drop_size
        tile = tiles.get(item.spec.icon)
        if tile is not None:
            icons[item.name] = tile
            drawn[item.name] = tile.drawn_at(size, size)
            visible[item.name] = tile
            ground[item.name] = drawn[item.name]
            continue
        image = regions[item_keys[item.name]]
        length = max(image.size)
        factor = whole_factor(size, length)
        shrink = shrink_factor(size, length)
        icons[item.name] = image
        drawn[item.name] = image.drawn_at(
            image.width * factor // shrink, image.height * factor // shrink
        )
        tight = content_region(image, pixels)
        visible[item.name] = tight
        ground[item.name] = tight.drawn_at(
            max(1, tight.width * factor // shrink),
            max(1, tight.height * factor // shrink),
        )
    return ItemImages(icons, drawn, visible, ground)


def scatter_table(content: Content) -> np.ndarray:
    """Count the textures of every block that is shown by position.

    Returns:
        np.ndarray: Per block id, the number of textures of a `scatter`
        block, 0 for the others.

    """
    counts = np.zeros(len(content.blocks), dtype=np.int64)
    for block in content.blocks:
        if block.spec.scatter:
            counts[block.id] = len(block.spec.textures)
    return counts


@dataclass(frozen=True, slots=True)
class Animation:
    """An animation clip with its atlas regions."""

    clip: AnimationClip
    frames: tuple[Region, ...]

    def frame(self, age: int) -> Region:
        """Region to show after `age` ticks.

        Returns:
            Region: The frame.

        """
        return self.frames[self.clip.frame_index(age, len(self.frames))]

    def frame_index(self, age: int) -> int:
        """Index of the frame shown after `age` ticks.

        Returns:
            int: Index into `frames`.

        """
        return self.clip.frame_index(age, len(self.frames))

    @property
    def duration(self) -> int:
        """Ticks until a non looping clip reaches its last frame's end."""
        steps = len(self.clip.sequence) or len(self.frames)
        return steps * max(self.clip.frame_ticks, 1)


def body_copies(
    animations: AnimationsConfig,
) -> dict[tuple[str, str, str], AnimationClip]:
    """Mob clips read from their armless and bare directories.

    Returns:
        dict[tuple[str, str, str], AnimationClip]: Copies by directory kind
        (`armless` or `bare`), mob and action.

    """
    return {
        (part, mob, action): clip.model_copy(
            update={"path": f"{directory}/{action}"}
        )
        for mob, tool_use in animations.tool_use.items()
        for part, directory in (
            ("armless", tool_use.armless),
            ("bare", tool_use.bare),
        )
        for action, clip in animations.mobs[mob].items()
    }


class ClientAssets:
    """The texture atlas and lookups into it."""

    def __init__(  # ruff: ignore[too-many-locals, too-many-statements]
        self,
        ctx: moderngl.Context,
        textures: TextureFolder,
        content: Content,
        animations: AnimationsConfig,
    ) -> None:
        """Load and pack all textures."""
        textures = TextureSource.of(textures)
        self.textures = textures
        self.generation = 0
        """Counts reloads, so what was made from the atlas can be redone."""
        self._content = content
        self.animations = animations
        self.colorkey = animations.transparent_color
        builder: AtlasBuilder[Key] = AtlasBuilder(width=1024)

        def add(key: Key) -> Key:
            if key not in builder.images:
                builder.add(key, textures.load(key, self.colorkey))
            return key

        def add_clip(clip: AnimationClip) -> list[Key]:
            keys = textures.frames(clip.path)
            if not keys:
                msg = f"No frames in {clip.path}"
                raise FileNotFoundError(msg)
            return [add(key) for key in keys]

        tile_keys = add_block_textures(
            builder, textures, content, self.colorkey
        )
        wall_keys = add_wall_textures(
            builder, textures, content, self.colorkey
        )
        vein_keys = add_veins(builder, content, tile_keys)
        add_overlays(builder, content.game.tile_size)
        item_keys = {item.name: add(item.spec.icon) for item in content.items}
        sprite_keys = {name: add(f"mob/{name}") for name in KINDS}
        shot_keys = {
            item.name: add(f"projectile/{item.name}")
            for item in content.items
            if textures.exists(f"projectile/{item.name}")
        }
        mob_keys = {
            (mob, action): (clip, add_clip(clip))
            for mob, actions in animations.mobs.items()
            for action, clip in actions.items()
        }
        fidget_keys = {
            (mob, fidget.name): (fidget, add_clip(fidget))
            for mob, fidgets in animations.fidgets.items()
            for fidget in fidgets
        }
        body_keys = {
            key: (clip, add_clip(clip))
            for key, clip in body_copies(animations).items()
        }
        arm_keys = {
            mob: [add(key) for key in textures.frames(tool_use.arm)]
            for mob, tool_use in animations.tool_use.items()
        }
        scissor_keys = {
            item: (add(tool.front), add(tool.back))
            for tool_use in animations.tool_use.values()
            for item, tool in tool_use.scissors.items()
        }
        particle_keys = {
            name: (clip, add_clip(clip))
            for name, clip in animations.particles.items()
        }
        cloud_keys = [add(k) for k in textures.frames(animations.clouds)]
        gui_keys = (add(animations.cursor), add(ARROW))
        effect_keys = {
            kind.value: add(f"effect/{kind.value}") for kind in EffectKind
        }
        hint_keys = {name: add(f"gui/slot_{name}") for name in SLOT_HINTS}

        pixels, regions = builder.build()
        LOGGER.debug(
            "Packed %s images into a %sx%s atlas",
            len(regions),
            pixels.shape[1],
            pixels.shape[0],
        )

        self.tiles, self.blocks = tile_regions(content, regions, tile_keys)
        self.connect = ConnectTable.build(
            content.blocks,
            pixels,
            self.blocks,
            regions,
            {
                wall_id: [regions[key] for key in keys]
                for wall_id, keys in wall_keys.items()
            },
        )
        """How tiles join their neighbours, see `render.connect`."""
        images = item_images(content, regions, self.tiles, item_keys, pixels)
        self.icons, self.items = images.icons, images.drawn
        self.icon_content, self.ground_items = images.content, images.ground
        self.mobs = {
            key: Animation(clip, tuple(regions[k] for k in keys))
            for key, (clip, keys) in mob_keys.items()
        }
        self.fidgets = {
            key: Animation(clip, tuple(regions[k] for k in keys))
            for key, (clip, keys) in fidget_keys.items()
        }
        """Clips mobs play now and then while standing about, by mob and
        name, see `AnimationsConfig.fidgets`."""
        self.shots = {name: regions[key] for name, key in shot_keys.items()}
        """What a projectile looks like in flight, drawn pointing right."""
        self.mob_sprites = {
            name: regions[key] for name, key in sprite_keys.items()
        }
        """Single image of every hostile creature, by kind."""
        idle = self.mobs.get((PLAYER, "idle"))
        variant_sprites = {
            name: clip.frame(0)
            for name in {
                variant.name
                for variants in animations.variants.values()
                for variant in variants
            }
            if (clip := self._first_clip(name)) is not None
        }
        self.palettes = palettes(
            pixels,
            {**self.mob_sprites, **variant_sprites},
            idle and idle.frame(0),
        )
        """Main colours of every creature, and of the player, by kind (and by
        variant, like `cow_black`): what they burst into when they die."""
        self.armless, self.bare = (
            {
                (mob, action): Animation(clip, tuple(regions[k] for k in keys))
                for (of, mob, action), (clip, keys) in body_keys.items()
                if of == part
            }
            for part in ("armless", "bare")
        )
        """Copies of mob clips for swinging items: without the front arm,
        and without either arm for two-handed swings."""
        self.arms = {
            mob: tuple(regions[k] for k in keys)
            for mob, keys in arm_keys.items()
        }
        """Front arm poses per mob, matching `rigs[mob].arm`."""
        self.scissors = {
            item: (regions[front], regions[back])
            for item, (front, back) in scissor_keys.items()
        }
        """Front and back halves of items drawn as two halves in use, by
        item name, see `ScissorTool`."""
        self.rigs = {
            mob: Rig.model_validate_json(textures.read_file(tool_use.rig))
            for mob, tool_use in animations.tool_use.items()
        }
        self._check_rigs()
        self.atlas = create_texture(ctx, pixels)
        """Created last: nothing is left to free if loading fails."""
        self._ctx = ctx
        self.particles = {
            name: Animation(clip, tuple(regions[k] for k in keys))
            for name, (clip, keys) in particle_keys.items()
        }
        self.clouds = tuple(
            sorted(
                (regions[k] for k in cloud_keys),
                key=lambda r: r.width * r.height,
            )
        )
        """Cloud images, smallest first."""
        self.cursor, self.arrow = (regions[k] for k in gui_keys)
        self.effects = {
            name: regions[key] for name, key in effect_keys.items()
        }
        """HUD icons of the status effects, by effect name."""
        self.slot_hints = {
            name: regions[key] for name, key in hint_keys.items()
        }
        """Silhouettes for empty slots, by `SLOT_HINTS` name."""

        variants = max((len(v) for v in self.blocks.values()), default=1)
        self.block_uvs = np.zeros(
            (len(content.blocks), variants, 4), dtype=np.float32
        )
        """`block_uvs[block, variant]`: texture coordinates for bulk use."""
        for block, block_regions in self.blocks.items():
            for variant in range(variants):
                region = block_regions[min(variant, len(block_regions) - 1)]
                self.block_uvs[block, variant] = region.uv
        self.block_alpha = art_alpha(pixels, self.block_uvs)
        """`block_alpha[block, variant]`: its opaque art pixels."""
        self.block_dark = art_dark(pixels, self.block_uvs)
        """`block_dark[block, variant]`: pictures cracks must be pale on."""
        self.veins = VeinTable.build(
            content.blocks,
            vein_regions(
                {
                    block: [regions[k].uv for k in keys]
                    for block, keys in vein_keys.items()
                },
                len(content.blocks),
                variants,
            ),
        )
        """Ores drawn over the rock around them, see `render.veins`."""
        self.has_ends, self.end_uvs = trunk_ends(content, self.tiles)
        """Whether a block has root and top textures, and their texture
        coordinates: `end_uvs[block, 0 or 1]`."""
        self.has_alone, self.alone_uvs, self.lies = lone_ends(
            content, self.tiles
        )
        """Whether a block has a texture for standing alone, its texture
        coordinates, and whether a row of it lies on its side."""
        self.lying_uvs, self.cut_uvs = lying_uvs(content, self.tiles, variants)
        """Texture coordinates of trunks lying on their side:
        `lying_uvs[block, variant]`, and `cut_uvs[block, end]` for the ends
        of a row (see `render.lying`)."""
        wall_variants = max((len(v) for v in wall_keys.values()), default=1)
        self.wall_uvs = np.zeros(
            (content.blocks.wall_count(), wall_variants, 4), dtype=np.float32
        )
        """`wall_uvs[wall, variant]`: texture coordinates of the walls."""
        self.wall_counts = np.ones(content.blocks.wall_count(), dtype=np.int64)
        """`wall_counts[wall]`: how many variants a wall has."""
        for wall_id, keys in wall_keys.items():
            self.wall_counts[wall_id] = len(keys)
            for variant in range(wall_variants):
                key = keys[min(variant, len(keys) - 1)]
                self.wall_uvs[wall_id, variant] = regions[key].uv
        self.plants = np.zeros(len(content.blocks), dtype=bool)
        """`plants[block]`: grass and leaves, which biomes tint."""
        for block_def in content.blocks:
            self.plants[block_def.id] = block_def.name.endswith((
                "grass",
                "_leaf",
                "fern",
            ))
        self.scatter_counts = scatter_table(content)
        """`scatter_counts[block]`: how many textures a block that is shown
        by position has (see `BlockSpec.scatter`); 0 for other blocks."""
        self.door_partner, self.door_opened = door_pairs(content)
        """`door_partner[block]`: the other state of a door, trapdoor or gate
        (0 for other blocks), and `door_opened[block]` whether it is the open
        one."""
        self.chest_lids = lid_table(content)
        """`chest_lids[block]`: where the lid of a chest is cut, see
        `chest_lid`; zeros for blocks that are no chest."""
        self.front_alpha = front_alphas(content)
        """`front_alpha[block]`: how much of a liquid is drawn again over the
        creatures in it, so they look sunk in it; 0 for other blocks."""

    def _first_clip(self, mob: str) -> Animation | None:
        """Find a clip of a mob, whichever it has first.

        Returns:
            Animation | None: The idle clip, else any, else `None`.

        """
        idle = self.mobs.get((mob, "idle"))
        if idle is not None:
            return idle
        return next(
            (clip for (owner, _), clip in self.mobs.items() if owner == mob),
            None,
        )

    def _check_rigs(self) -> None:
        """Make sure every rig matches the frames it describes.

        Raises:
            ValueError: A rig and its frames disagree.

        """
        for mob, rig in self.rigs.items():
            arms = self.arms[mob]
            if not len(arms) == len(rig.arm.angles) == len(rig.arm.hands):
                msg = f"{mob}: rig describes another number of arm poses"
                raise ValueError(msg)
            if rig.arm.names and len(rig.arm.names) != len(arms):
                msg = f"{mob}: rig names another number of arm poses"
                raise ValueError(msg)
            self._check_styles(mob, rig)
            for (owner, action), animation in self.mobs.items():
                if owner != mob:
                    continue
                shoulders = rig.shoulders.get(action, ())
                if len(shoulders) != len(animation.frames):
                    msg = f"{mob}/{action}: rig has no shoulder per frame"
                    raise ValueError(msg)

    def _check_styles(self, mob: str, rig: Rig) -> None:
        """Make sure keyframed swings use arm and body poses that exist.

        Raises:
            ValueError: A keyframe names an unknown pose.

        """
        for kind, keys in self.animations.tool_use[mob].styles.items():
            for key in keys:
                for arm in (key.arm, key.off_arm):
                    if arm is not None and arm not in rig.arm.names:
                        msg = f"{mob} {kind} swing: unknown arm pose {arm!r}"
                        raise ValueError(msg)
                if key.body is not None and (mob, key.body) not in self.mobs:
                    msg = f"{mob} {kind} swing: unknown body pose {key.body!r}"
                    raise ValueError(msg)

    def slot_icon(self, item: ItemDef, slot_size: int) -> Region:
        """Image of an item as drawn in an inventory slot.

        Small images are enlarged by the largest whole factor that fits the
        slot. Ones larger than the slot show their middle.

        Returns:
            Region: The image, with the size to draw it at.

        """
        full = self.icons[item.name]
        image = full.crop(slot_size, slot_size)
        factor = whole_factor(slot_size, max(image.size))
        if image is full:
            # Centre the visible artwork, not the texture around it.
            image = self.icon_content[item.name]
        return image.drawn_at(image.width * factor, image.height * factor)

    def load_image(
        self, path: str, size: tuple[int, int] | None = None
    ) -> np.ndarray:
        """Load a texture outside of the atlas, e.g. a background.

        Returns:
            np.ndarray: RGBA pixels.

        """
        return self.textures.load(path, self.colorkey, size)

    def reload(self, textures: TextureFolder) -> None:
        """Load every texture again, from other packs.

        Everything holding these assets sees the new images. When the new
        textures cannot be loaded, nothing changes.
        """
        fresh = ClientAssets(
            self._ctx, textures, self._content, self.animations
        )
        generation = self.generation + 1
        self.release()
        self.__dict__.update(fresh.__dict__)
        self.generation = generation

    def release(self) -> None:
        """Free the atlas textures."""
        self.atlas.release()
