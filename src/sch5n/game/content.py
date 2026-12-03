# Copyright (c) 2026 Schunche
"""Block and item definitions, and the bundle of all loaded game data."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Literal, Self

import numpy as np
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from sch5n.game.achievements import load_achievements
from sch5n.game.config import (
    LEGACY_SETTINGS,
    AnimationsConfig,
    Color,
    GameConfig,
    Settings,
    UiConfig,
    load_model,
)
from sch5n.game.effects import MAX_STRENGTH, POTION_SECONDS, EffectKind
from sch5n.game.inventory import CRAFTING_SIDE, MAX_CRAFTING_SIDE
from sch5n.log.logger import LOGGER
from sch5n.utility.files import keep_copy, set_aside, write_atomic

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from sch5n.game.achievements import AchievementDef

AIR = 0
"""Block id of empty space."""
SWORD = "sword"
"""Tool power of swords. It only picks their swing; it breaks no block."""


type Layers = Annotated[tuple[str, ...], Field(min_length=1)]
"""Textures drawn over each other into one tile, bottom first."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Surface(StrEnum):
    """What a block is made of, as far as walking on it and breaking it go."""

    GRASS = "grass"
    DIRT = "dirt"
    STONE = "stone"
    SAND = "sand"
    SNOW = "snow"
    MUD = "mud"
    WOOD = "wood"
    METAL = "metal"
    GLASS = "glass"
    """Brittle and bright: it shatters instead of crumbling."""


class TreePart(StrEnum):
    """What a block is in a tree."""

    TRUNK = "trunk"
    """Wood: falls with the tree and drops its log."""
    CROWN = "crown"
    """Leaves: fall with the tree."""


class Trim(_Model):
    """A tool that turns a block into another one instead of breaking it."""

    tool: str
    """Tool type that trims, like `lopper`."""
    into: str
    """Block left after trimming."""
    durability: int = Field(default=50, gt=0)
    hand_power: int = Field(default=0, ge=0)
    """Durability an empty hand removes per hit; zero: hands cannot trim."""


class ChanceDrop(_Model):
    """An extra item a broken block may drop, on top of its `drop`."""

    item: str
    chance: float = Field(default=1.0, gt=0, le=1)
    """Probability that it drops at all."""
    min_amount: int = Field(default=1, gt=0)
    max_amount: int = Field(default=1, gt=0)
    instead: bool = False
    """Whether it replaces the block's own `drop` when it comes up."""


class TrunkEnds(_Model):
    """Textures for the two ends of a vertical stack of one block."""

    root: str
    """Shown by the lowest block of a stack: the trunk flares into roots."""
    top: str
    """Shown by the highest block of a stack, where the crown starts."""
    alone: str | None = None
    """Shown by a block with none of its kind above or below it; without
    one, such a block shows its own texture."""
    lies: bool = True
    """Whether a row of the block with none of it above or below is drawn
    lying on its side, like a fallen log."""


class BlockSpec(_Model):
    """A block as written in `blocks.json`."""

    textures: tuple[str | Layers, ...]
    """Tile variants: each a texture, or a list of textures to layer."""
    solid: bool = False
    surface: Surface | None = None
    """What it sounds like underfoot and when it breaks. Blocks that say
    nothing sound like stone; water is always heard as water."""
    durability: int | None = None
    tool: str | None = None
    """Tool type that breaks it best. `None` means unbreakable."""
    unbreakable: bool = False
    """Nothing breaks it: no tool, no hand, not even a creative blow. The
    layer at the bottom of the world is made of it."""
    hand_power: int = Field(default=0, ge=0)
    """Durability an empty hand removes per hit. Zero: hands cannot break
    it."""
    min_power: int = Field(default=0, ge=0)
    """Least power of its own tool type that can break it. Weaker tools
    cannot dent it, so ores come in tiers."""
    slower_tools: tuple[str, ...] = ()
    """Other tool types that break it too, with `slower_tool_power` of
    their power. A pickaxe digs dirt, but a shovel is made for it."""
    slower_tool_power: float = Field(default=0.7, gt=0, le=1)
    drop: str | None = None
    """Item id dropped when broken."""
    extra_drops: tuple[ChanceDrop, ...] = ()
    """Items that may also drop when the block is broken."""
    transform_to: str | None = None
    """Block left behind instead of air when broken."""
    particle: str | None = None
    """Ambient particle emitted by the block."""
    smoke: str | None = None
    """A second ambient particle the block emits, like smoke over a flame."""
    trim: Trim | None = None
    """Like a lopper turning a leafy log into a log: nothing drops and
    nothing falls."""
    tree: TreePart | None = None
    """Part of a tree: breaking a trunk block fells everything above."""
    aliases: tuple[str, ...] = ()
    """Legacy names accepted when loading maps."""
    plant_on: tuple[str, ...] = ()
    """For plants: the blocks it can be planted on."""
    spreads_onto: tuple[str, ...] = ()
    """For grass: the blocks it slowly turns into itself when they lie
    open to the sky next to it."""
    grows_after: tuple[float, float] | None = None
    """For saplings: the shortest and longest seconds until it is a tree."""
    grows_into: str | None = None
    """For crops: the block it turns into when it has grown."""
    loot: bool = False
    """A new one holds treasure, found by chance, instead of being empty."""
    container: int | None = Field(default=None, gt=0, le=256)
    """For chests: how many slots of storage the block holds."""
    voids: bool = False
    """For storage: whatever is put into it is destroyed on the spot."""
    station: str | None = None
    """For stations: a name recipes can require, like `furnace`."""
    crafting_side: int | None = Field(
        default=None, ge=CRAFTING_SIDE, le=MAX_CRAFTING_SIDE
    )
    """For stations: the crafting grid side of players within reach."""
    falls: bool = False
    """Loose, like sand: it drops down when nothing holds it up. It sinks
    through liquid and falls through bodies, hurting each by `crush`."""
    crush: int = Field(default=0, ge=0)
    """For a loose block: health every body it falls through loses, once."""
    crush_cause: str = "was crushed by a falling block"
    """How a player it kills is said to have died."""
    hand_pickup: bool = False
    """An empty hand picks it up at once."""
    flickers: bool = False
    """Whether its light wavers like a flame."""
    scatter: bool = False
    """Whether the client shows each tile with a texture picked from its
    position, ignoring the variant stored with the tile: for a liquid, whose
    stored variant means the surface, and that fills whole caves."""
    cooks: bool = False
    """Raw food used on it is cooked on the spot."""
    washes_away: bool = False
    """Whether flowing liquid sweeps the block away."""
    clings: bool = False
    """Stands on the block below (texture 0) or hangs from the one above
    (texture 1, upside down), and drops when neither holds it (crystals)."""
    mounts: bool = False
    """Hangs on what is beside it: wall-side textures 1 (left) and 2 (right),
    and it drops when nothing holds it any more (torches)."""
    stands: bool = False
    """Rests on the block below, and drops when that goes (signs, beds,
    doors, campfires)."""
    cushion: bool = False
    """Whether landing on it softens a fall (hay)."""
    sign: bool = False
    """Whether right clicking it reads the text written on it."""
    door: str | None = None
    """For a door: the block it turns into when used, open or shut."""
    bed: bool = False
    """Using it sets the spawn point of the player."""
    rally: bool = False
    """Using it makes it the world's shared rally point (rally banners)."""
    bed_partner: str | None = None
    """For a half of a two tile bed: the block of the other half."""
    bed_side: int = Field(default=0, ge=-1, le=1)
    """For a half of a two tile bed: which side (-1 left, 1 right) the
    other half is on."""
    light: int = Field(default=0, ge=0, le=32)
    """How many tiles around it the block lights up at night."""
    smelter: bool = False
    """A furnace: its three slots are the input, the fuel and the output."""
    climbable: bool = False
    """Players inside it can climb: jump goes up, otherwise they slide."""
    liquid: bool = False
    """Not solid: bodies inside it swim, and blocks can be built over it."""
    hurts: int = Field(default=0, ge=0)
    """Health a body inside it loses every quarter second."""
    hurt_cause: str = "was hurt"
    """How the player is said to have died of it."""
    slippery: bool = False
    outline: bool | None = None
    """Whether the renderer shades its edges where it meets air or another
    material. `None` decides by the block: solid full blocks are shaded,
    stations, doors, beds and the like are not."""
    joins: tuple[str, ...] = ()
    """Blocks that count as the same material as this one for edges: no
    edge is drawn between them (ores in stone, leafy logs in logs)."""
    blends: tuple[str, ...] = ()
    """Blocks this one fades into: along an edge shared with one of them, a
    ragged fringe of the other block's colour creeps into this block."""
    hosts: tuple[str, ...] = ()
    """For ores: the blocks a vein may sit in. The first is the one the
    textures were drawn on: the renderer draws only what differs from it (the
    vein) over whichever host the tile has around it."""
    overhang: bool = False
    """For capped soil like grass: where a side is open, the cap creeps
    down that side."""
    leafy: bool = False
    """For leaves and leafy logs: the renderer picks the texture by the
    tile's place in the world (the four textures make one wrap around
    picture), so leaves join up across the crown; and where a side is open
    to the air it cuts the leaves into a ragged, rounded outline."""
    ends: TrunkEnds | None = None
    """For trunks: the renderer shows these instead of the textures at the
    bottom and top of a stack of the same block, so a tree has roots and a
    crown while the plain textures chain seamlessly in between."""
    sticky: bool = False
    """Whether a body in it is held back, like in a cobweb."""
    """Bodies standing on it speed up and slow down slowly, like on ice."""


_UNSHADED = (
    "door",
    "bed_partner",
    "container",
    "station",
    "sign",
)


def shaded(spec: BlockSpec) -> bool:
    """Whether the renderer shades the edges of a block.

    Returns:
        bool: `spec.outline` when it is set; else true for solid blocks
        that are no door, bed, station, chest, sign or hanging thing.

    """
    if spec.outline is not None:
        return spec.outline
    return spec.solid and not (
        spec.stands
        or spec.mounts
        or spec.clings
        or spec.bed
        or spec.smelter
        or any(getattr(spec, name) for name in _UNSHADED)
    )


class WallSpec(_Model):
    """A background wall as written in `blocks.json`.

    Walls sit in a layer behind the blocks and are drawn darker. They never
    block movement.
    """

    texture: str
    """Texture drawn behind the blocks."""
    variants: tuple[str, ...] = ()
    """More textures of the same wall. Each tile shows one of them, picked
    from its position, so a wide wall does not repeat."""
    drop: str
    """Item dropped when the wall is broken with a hammer."""
    natural: bool = False
    """Made by world generation. Creatures also spawn in front of natural
    walls, but keep away from the ones players build."""
    blends: tuple[str, ...] = ()
    """Walls this one fades into: along an edge shared with one of them, a
    ragged fringe of the other wall's colour creeps into this one."""


MAX_WALLS = 255
"""Most wall kinds: wall ids are stored in one byte, 0 meaning no wall."""


class BlocksFile(_Model):
    """`blocks.json`."""

    default_durability: int = 100
    blocks: dict[str, BlockSpec]
    walls: dict[str, WallSpec] = Field(default_factory=dict)
    """Background walls by name."""


class ItemSpec(_Model):
    """An item as written in `items.json`."""

    name: str
    icon: str
    description: str = ""
    """Shown when the item is hovered in the inventory: how to use it."""
    flavour: str = ""
    """A short line on what the item is like, shown last in its tooltip.
    It never tells how to make or where to find anything."""
    tier: str | None = None
    """For gear: the material tier, a key of `ItemsFile.tiers`. Its
    colour tints the item's name."""
    max_stack: int = 64
    use_time: int = 30
    """Ticks between uses."""
    tool_power: dict[str, int] = Field(default_factory=dict)
    damage: int = 0
    knockback: int = 0
    places: str | None = None
    """Block id placed by this item."""
    places_wall: str | None = None
    """Name of the background wall placed by this item."""
    scoops: str | None = None
    """Block this item picks up when used on it, like a bucket on water."""
    milks: str | None = None
    """Item that replaces this one when it is used on a cow."""
    tills: bool = False
    """Whether using it on dirt or grass makes farmland."""
    shears: bool = False
    """Whether using it on a sheep takes its wool without harm."""
    feeds: bool = False
    """Whether using it on a shorn sheep feeds it, so its wool regrows."""
    tames: bool = False
    """Whether using it on a wolf tames it, so it follows and never bites."""
    summons: str | None = None
    """Name of the boss that using it calls, where that boss may come."""
    fishes: bool = False
    """Whether holding it over water can catch fish."""
    fertilizes: bool = False
    """Whether using it on a growing plant makes the plant grow at once."""
    scoops_into: dict[str, str] = Field(default_factory=dict)
    """More blocks it picks up, each with the item that results."""
    sips: bool = False
    """Whether scooping leaves the block where it is, like a bottle taking
    a little water from a lake."""
    effect: EffectKind | None = None
    """The status effect drinking it gives."""
    effect_seconds: int = Field(default=POTION_SECONDS, gt=0)
    """How long that effect lasts."""
    effect_strength: int = Field(default=1, ge=1, le=MAX_STRENGTH)
    """How strong that effect is."""
    becomes: str | None = None
    """Item that takes the place of one of these once it scooped or placed."""
    drop_size: int = 16
    """Size in pixels of the item when lying in the world."""
    aliases: tuple[str, ...] = ()
    """Legacy names accepted when loading saved inventories."""
    fuel: float = Field(default=0.0, ge=0)
    """Seconds one of it burns in a furnace. Zero means it is no fuel."""
    food: int = Field(default=0, ge=0)
    """Hunger points eating it restores. Zero means it is not food."""
    uses: int | None = Field(default=None, gt=0)
    """How many blocks or blows a tool lasts before it breaks. `None` means
    it never wears out."""
    ammo: str | None = None
    """Name of the item a bow-like item shoots. Using it uses one up."""
    shot_damage: int = Field(default=0, ge=0)
    """Health an arrow shot with it takes away."""
    shot_speed: float = Field(default=9.0, gt=0)
    """Pixels per tick the arrow leaves at."""
    hook_range: float = Field(default=0.0, ge=0)
    """Tiles a hook shot with it flies. Zero means it is no grappling
    hook."""
    hook_speed: float = Field(default=14.0, gt=0)
    """Pixels per tick the hook flies at."""
    armor: Literal["head", "chest", "legs", "feet", "accessory"] | None = None
    """The part of the body it is worn on, if it is armor. Accessories have
    a slot of their own and give an ability instead of (or besides) defense."""
    wall_climb: bool = False
    """Whether wearing it lets the player slide down walls and jump off
    them."""
    defense: int = Field(default=0, ge=0)
    """Defense points it adds while worn."""


class TraitSpec(_Model):
    """What gear of one material tier is like, beyond its numbers."""

    title: str
    description: str
    undead_damage: float = 1.0
    """Factor on the damage it deals to undead creatures."""
    spare_chance: float = 0.0
    """Chance that a use costs no wear."""


class ItemsFile(_Model):
    """`items.json`."""

    traits: dict[str, TraitSpec] = Field(default_factory=dict)
    """The trait of the gear of each tier, by tier name."""

    tiers: dict[str, Color] = Field(default_factory=dict)
    """Gear tiers from the weakest to the best, each with the colour of
    the names of its items."""
    items: dict[str, ItemSpec]


class RecipeResult(_Model):
    """What a recipe makes."""

    item: str
    amount: int = Field(default=1, gt=0)


class RecipeSpec(_Model):
    """A recipe in `recipes.json`, shapeless or shaped.

    A shapeless one lists `ingredients`, each filling one slot anywhere. A
    shaped one draws its `pattern`, a row per string, with the items named
    in `key` and spaces for empty slots. It fits anywhere in the grid. A
    symbol may list several items, any of which fills its slots.
    """

    ingredients: tuple[str, ...] = Field(
        default=(), max_length=MAX_CRAFTING_SIDE**2
    )
    pattern: tuple[str, ...] = Field(default=(), max_length=MAX_CRAFTING_SIDE)
    key: dict[str, str | tuple[str, ...]] = Field(default_factory=dict)
    result: RecipeResult
    station: str | None = None
    """A station, named by its block's `station`, that must be in reach."""

    def choices(self, symbol: str) -> tuple[str, ...]:
        """List the items a pattern symbol stands for.

        Returns:
            tuple[str, ...]: The item names.

        """
        named = self.key[symbol]
        return (named,) if isinstance(named, str) else named

    @model_validator(mode="after")
    def _check_shape(self) -> Self:
        if bool(self.ingredients) == bool(self.pattern):
            msg = "A recipe needs ingredients or a pattern, not both"
            raise ValueError(msg)
        if not self.pattern:
            return self
        widths = {len(row) for row in self.pattern}
        if len(widths) != 1 or max(widths) > MAX_CRAFTING_SIDE:
            msg = "Pattern rows must be equally long and fit the grid"
            raise ValueError(msg)
        symbols = set("".join(self.pattern)) - {" "}
        if not symbols or not symbols <= self.key.keys():
            msg = "Every pattern symbol needs an item in the key"
            raise ValueError(msg)
        if not all(self.choices(symbol) for symbol in self.key):
            msg = "A key symbol needs at least one item"
            raise ValueError(msg)
        return self


class SmeltSpec(_Model):
    """What a furnace makes of an item, in `recipes.json`."""

    input: str
    result: RecipeResult
    seconds: float = Field(default=6.0, gt=0)
    """How long one item takes while the fuel burns."""


class RecipesFile(_Model):
    """`recipes.json`."""

    recipes: tuple[RecipeSpec, ...] = ()
    smelting: tuple[SmeltSpec, ...] = ()


@dataclass(frozen=True, slots=True)
class BlockDef:
    """A registered block."""

    id: int
    name: str
    spec: BlockSpec
    durability: int


@dataclass(frozen=True, slots=True)
class WallDef:
    """A registered background wall."""

    id: int
    name: str
    spec: WallSpec


@dataclass(frozen=True, slots=True)
class ItemDef:
    """A registered item."""

    name: str
    spec: ItemSpec

    @property
    def is_stackable(self) -> bool:
        """Whether more than one fits in a slot."""
        return self.spec.max_stack > 1

    @property
    def is_tool(self) -> bool:
        """Whether it is swung like a tool.

        Weapons are, but they never break blocks: see `is_weapon`.
        """
        return bool(self.spec.tool_power)

    @property
    def is_weapon(self) -> bool:
        """Whether it only hurts creatures: swords, bows and slings.

        A pure weapon never breaks, picks or smashes a block. Tools that
        happen to do damage (pickaxes, axes, hammers) are not weapons.
        """
        spec = self.spec
        if any(kind != SWORD for kind in spec.tool_power):
            return False
        return spec.damage > 0 or spec.ammo is not None


class BlockRegistry:
    """Maps block names to dense integer ids used by the tilemap."""

    def _check_references(self) -> None:
        """Check the block names that blocks refer to.

        Raises:
            ValueError: A block names a block that does not exist.

        """
        for block in self._by_name.values():
            if (
                block.spec.grows_into is not None
                and block.spec.grows_into not in self._by_name
            ):
                msg = (
                    f"{block.name}: unknown grows_into "
                    f"{block.spec.grows_into!r}"
                )
                raise ValueError(msg)
            if (
                block.spec.door is not None
                and block.spec.door not in self._by_name
            ):
                msg = f"{block.name}: unknown door {block.spec.door!r}"
                raise ValueError(msg)
            for key, names in (
                ("plant_on", block.spec.plant_on),
                ("spreads_onto", block.spec.spreads_onto),
                ("joins", block.spec.joins),
                ("blends", block.spec.blends),
                ("hosts", block.spec.hosts),
            ):
                for name in names:
                    if name not in self._by_name:
                        msg = f"{block.name}: unknown {key} {name!r}"
                        raise ValueError(msg)

    def __init__(self, data: BlocksFile) -> None:
        """Register all blocks. Id 0 is reserved for air.

        Raises:
            ValueError: A block transforms into an unknown block.

        """
        self._blocks: list[BlockDef | None] = [None]
        self._by_name: dict[str, BlockDef] = {}
        self._aliases: dict[str, str] = {}

        for name, spec in data.blocks.items():
            block = BlockDef(
                id=len(self._blocks),
                name=name,
                spec=spec,
                durability=spec.durability or data.default_durability,
            )
            self._blocks.append(block)
            self._by_name[name] = block
            for alias in spec.aliases:
                self._aliases[alias] = name

        for block in self._by_name.values():
            target = block.spec.transform_to
            if target is not None and target not in self._by_name:
                msg = f"{block.name}: unknown transform_to {target!r}"
                raise ValueError(msg)
            trim = block.spec.trim
            if trim is not None and trim.into not in self._by_name:
                msg = f"{block.name}: unknown trim into {trim.into!r}"
                raise ValueError(msg)

        self._check_references()
        self._register_walls(data)

        count = len(self._blocks)
        self.solid = np.zeros(count, dtype=np.bool_)
        """`solid[block_id]` lookup table."""
        self.climbable = np.zeros(count, dtype=np.bool_)
        """`climbable[block_id]` lookup table."""
        self.liquid = np.zeros(count, dtype=np.bool_)
        """`liquid[block_id]` lookup table."""
        self.water = np.zeros(count, dtype=np.bool_)
        """`water[block_id]` lookup table, liquids that do not hurt: water,
        not lava, which swimmers keep out of."""
        self.hurts = np.zeros(count, dtype=np.uint8)
        """`hurts[block_id]` lookup table, health lost by touching it."""
        self.sticky = np.zeros(count, dtype=np.bool_)
        """`sticky[block_id]` lookup table, webs that hold a body back."""
        self.slippery = np.zeros(count, dtype=np.bool_)
        """`slippery[block_id]` lookup table."""
        self.light = np.zeros(count, dtype=np.uint8)
        """`light[block_id]` lookup table, the radius it lights."""
        self.flickers = np.zeros(count, dtype=np.bool_)
        """`flickers[block_id]` lookup table, flames that waver."""
        self.particle = np.zeros(count, dtype=np.bool_)
        """`particle[block_id]` lookup table, whether it emits particles
        (of either kind)."""
        for block in self._by_name.values():
            self.solid[block.id] = block.spec.solid
            self.light[block.id] = block.spec.light
            self.climbable[block.id] = block.spec.climbable
            self.liquid[block.id] = block.spec.liquid
            self.slippery[block.id] = block.spec.slippery
            self.sticky[block.id] = block.spec.sticky
            self.hurts[block.id] = block.spec.hurts
            self.water[block.id] = block.spec.liquid and not block.spec.hurts
            self.flickers[block.id] = block.spec.flickers
            self.particle[block.id] = (
                block.spec.particle is not None or block.spec.smoke is not None
            )

    def _register_walls(self, data: BlocksFile) -> None:
        """Register the background walls. Id 0 means no wall.

        Raises:
            ValueError: There are too many walls, or a wall blends into an
                unknown one.

        """
        if len(data.walls) > MAX_WALLS:
            msg = f"At most {MAX_WALLS} walls fit"
            raise ValueError(msg)
        self._walls: list[WallDef | None] = [None]
        self._walls_by_name: dict[str, WallDef] = {}
        for name, spec in data.walls.items():
            wall = WallDef(len(self._walls), name, spec)
            self._walls.append(wall)
            self._walls_by_name[name] = wall
        self.wall_natural = np.zeros(len(self._walls), dtype=np.bool_)
        """`wall_natural[wall_id]` lookup table."""
        for wall in self._walls_by_name.values():
            self.wall_natural[wall.id] = wall.spec.natural
            for name in wall.spec.blends:
                if name not in self._walls_by_name:
                    msg = f"{wall.name}: unknown blends {name!r}"
                    raise ValueError(msg)

    def __len__(self) -> int:
        """Count block ids, air included.

        Returns:
            int: Number of ids.

        """
        return len(self._blocks)

    def __iter__(self) -> Iterator[BlockDef]:
        """Iterate over registered blocks (air excluded).

        Returns:
            Iterator: The iterator.

        """
        return iter(self._by_name.values())

    def get(self, block_id: int) -> BlockDef | None:
        """Block for an id. `None` for air.

        Returns:
            BlockDef | None: The block.

        """
        return self._blocks[block_id]

    def by_name(self, name: str) -> BlockDef:
        """Block for a name or legacy alias.

        Returns:
            BlockDef: The block.

        Raises:
            KeyError: Unknown block.

        """
        block = self._by_name.get(self._aliases.get(name, name))
        if block is None:
            msg = f"Unknown block: {name!r}"
            raise KeyError(msg)
        return block

    def id_of(self, name: str) -> int:
        """Id for a block name. Accepts legacy aliases.

        Returns:
            int: The block id.

        """
        return self.by_name(name).id

    @property
    def walls(self) -> Iterator[WallDef]:
        """Iterate over the registered walls.

        Returns:
            Iterator: The iterator.

        """
        return iter(self._walls_by_name.values())

    def wall(self, wall_id: int) -> WallDef | None:
        """Wall for an id. `None` for no wall.

        Returns:
            WallDef | None: The wall.

        """
        return self._walls[wall_id]

    def wall_id_of(self, name: str) -> int:
        """Id for a wall name.

        Returns:
            int: The wall id.

        Raises:
            KeyError: Unknown wall.

        """
        wall = self._walls_by_name.get(name)
        if wall is None:
            msg = f"Unknown wall: {name!r}"
            raise KeyError(msg)
        return wall.id

    def wall_count(self) -> int:
        """Count wall ids, no wall included.

        Returns:
            int: Number of ids.

        """
        return len(self._walls)


class ItemRegistry:
    """All known items by name."""

    def __init__(  # ruff: ignore[complex-structure]
        self, data: ItemsFile, blocks: BlockRegistry
    ) -> None:
        """Register items and validate references to blocks.

        Raises:
            ValueError: An item or block refers to something unknown, or
                a stack size is not positive.

        """
        self._items = {
            name: ItemDef(name=name, spec=spec)
            for name, spec in data.items.items()
        }
        self._aliases = {
            alias: item.name
            for item in self._items.values()
            for alias in item.spec.aliases
        }
        self.tiers = data.tiers
        self.traits = data.traits
        """Colour of each gear tier, weakest first."""
        self.ammo = frozenset(
            ammo
            for item in self._items.values()
            if (ammo := item.spec.ammo) is not None and ammo != item.name
        )
        """Items that something else shoots, like arrows from a bow."""
        self._check_tiers()
        for item in self._items.values():
            if item.spec.places is not None:
                blocks.by_name(item.spec.places)
            if item.spec.scoops is not None:
                blocks.by_name(item.spec.scoops)
            for block_name, result in item.spec.scoops_into.items():
                blocks.by_name(block_name)
                if result not in self._items:
                    msg = f"{item.name}: unknown item {result!r}"
                    raise ValueError(msg)
            if item.spec.becomes is not None and item.spec.becomes not in (
                self._items
            ):
                msg = f"{item.name}: unknown item {item.spec.becomes!r}"
                raise ValueError(msg)
            if item.spec.max_stack < 1:
                msg = f"{item.name}: max_stack must be positive"
                raise ValueError(msg)

        self._check_walls(blocks)
        for block in blocks:
            if block.spec.drop is not None and block.spec.drop not in self:
                msg = f"{block.name}: unknown drop {block.spec.drop!r}"
                raise ValueError(msg)
            for extra in block.spec.extra_drops:
                if extra.item not in self:
                    msg = f"{block.name}: unknown drop {extra.item!r}"
                    raise ValueError(msg)
                if extra.min_amount > extra.max_amount:
                    msg = f"{block.name}: min_amount above max_amount"
                    raise ValueError(msg)

    def _check_tiers(self) -> None:
        """Check that every tier an item names exists.

        Raises:
            ValueError: An item names an unknown tier.

        """
        for item in self._items.values():
            if item.spec.tier is not None and item.spec.tier not in self.tiers:
                msg = f"{item.name}: unknown tier {item.spec.tier!r}"
                raise ValueError(msg)

    def _check_walls(self, blocks: BlockRegistry) -> None:
        """Check the walls that items place and the items walls drop.

        Raises:
            ValueError: An item places, or a wall drops, something unknown.

        """
        for item in self._items.values():
            if item.spec.places_wall is not None:
                blocks.wall_id_of(item.spec.places_wall)
        for wall in blocks.walls:
            if wall.spec.drop not in self:
                msg = f"{wall.name}: unknown drop {wall.spec.drop!r}"
                raise ValueError(msg)

    def __contains__(self, name: object) -> bool:
        """Check whether an item exists, by name or legacy alias.

        Returns:
            bool: True if `name` is a registered item.

        """
        return self._aliases.get(str(name), name) in self._items

    def __iter__(self) -> Iterator[ItemDef]:
        """Iterate over items.

        Returns:
            Iterator: The iterator.

        """
        return iter(self._items.values())

    def __getitem__(self, name: str) -> ItemDef:
        """Get an item by name or legacy alias.

        Returns:
            ItemDef: The item.

        """
        return self._items[self._aliases.get(name, name)]


def _check_recipes(
    recipes: tuple[RecipeSpec, ...], items: ItemRegistry
) -> None:
    """Make sure recipes use known items and make stacks that exist.

    Raises:
        ValueError: A recipe names an unknown item, or makes more than a
            stack of it holds.

    """
    for recipe in recipes:
        result = recipe.result
        keyed = (n for symbol in recipe.key for n in recipe.choices(symbol))
        names = (*recipe.ingredients, *keyed, result.item)
        for name in names:
            if name not in items:
                msg = f"Recipe for {result.item}: unknown item {name!r}"
                raise ValueError(msg)
        if result.amount > items[result.item].spec.max_stack:
            msg = f"Recipe for {result.item}: more than a stack"
            raise ValueError(msg)


def _materials(
    recipes: tuple[RecipeSpec, ...], smelting: tuple[SmeltSpec, ...]
) -> frozenset[str]:
    """Collect every item that crafting or smelting uses up.

    Returns:
        frozenset[str]: The item names.

    """
    used = {smelt.input for smelt in smelting}
    for recipe in recipes:
        used.update(recipe.ingredients)
        used.update(n for symbol in recipe.key for n in recipe.choices(symbol))
    return frozenset(used)


@dataclass(frozen=True, slots=True)
class Content:
    """Everything loaded from the data directory."""

    game: GameConfig
    blocks: BlockRegistry
    items: ItemRegistry
    recipes: tuple[RecipeSpec, ...] = ()
    smelting: dict[str, SmeltSpec] = field(default_factory=dict)
    """What a furnace makes, by the item it is given."""
    achievements: tuple[AchievementDef, ...] = ()
    """What players can unlock, in the order they are listed."""
    materials: frozenset[str] = frozenset()
    """Items that a recipe or a furnace uses up."""

    @classmethod
    def load(cls, data_dir: Path) -> Content:
        """Load and cross-validate the game data files.

        Returns:
            Content: The loaded content.

        Raises:
            ValueError: A smelting recipe names an unknown item.

        """
        blocks = BlockRegistry(
            load_model(BlocksFile, data_dir / "blocks.json")
        )
        items = ItemRegistry(
            load_model(ItemsFile, data_dir / "items.json"), blocks
        )
        file = load_model(RecipesFile, data_dir / "recipes.json")
        recipes = file.recipes
        _check_recipes(recipes, items)
        for smelt in file.smelting:
            for name in (smelt.input, smelt.result.item):
                if name not in items:
                    msg = f"Smelting {smelt.input}: unknown item {name!r}"
                    raise ValueError(msg)
        return cls(
            game=load_model(GameConfig, data_dir / "game.json"),
            blocks=blocks,
            items=items,
            recipes=recipes,
            smelting={smelt.input: smelt for smelt in file.smelting},
            achievements=load_achievements(
                data_dir / "achievements.json", blocks, items
            ),
            materials=_materials(recipes, file.smelting),
        )


def load_settings(
    data_dir: Path,
    user_file: Path | None = None,
    problems: list[str] | None = None,
) -> Settings:
    """Load the user's settings.

    `user_file` wins if it exists, otherwise the bundled `settings.json`,
    otherwise built-in defaults. A user file that is not valid JSON is set
    aside (as `settings.json.bad`) so the next save does not write over it.
    One that cannot be read at all (locked by another program for a
    moment) is left where it is: the defaults serve for this run and the
    file is not written to, so the settings in it are not lost.
    What went wrong is added to `problems`, as English lines for the
    player.

    Returns:
        Settings: User settings.

    """
    problems = [] if problems is None else problems
    if user_file is not None and user_file.exists():
        try:
            return _lenient_settings(user_file, problems)
        except OSError as error:
            LOGGER.warning("Could not read settings %s: %s", user_file, error)
            _UNREADABLE_SETTINGS.add(user_file)
            problems.append(
                f"Could not read {user_file.name} just now, so the defaults "
                "are used for this run. The file was left as it is, and "
                "changes to the settings are not saved."
            )
            return Settings()
        # A file nested too deep for the JSON reader is as broken as any.
        except ValueError, RecursionError:
            LOGGER.exception("Ignoring broken settings file %s", user_file)
            kept = set_aside(user_file)
            problems.append(
                f"Could not read {user_file.name}, so the defaults are "
                f"used. The old file was kept as {kept.name}."
                if kept is not None
                else f"Could not read {user_file.name}, so the defaults "
                "are used."
            )
    path = data_dir / "settings.json"
    return load_model(Settings, path) if path.exists() else Settings()


_UNREADABLE_SETTINGS: set[Path] = set()
"""Settings files that could not be read at the start. They are not written
to, as that would replace what they hold with defaults."""


def _lenient_settings(user_file: Path, problems: list[str]) -> Settings:
    """Read a settings file, dropping the entries that do not fit.

    A key this version does not know (one a newer or older version wrote, or
    a typo) or a value that is out of range costs only that entry, which goes
    back to its default, never the whole file. The names of the settings with
    a bad value are added to `problems`, and the file as it was is copied
    (the unknown keys are not told: a newer version wrote them, and they are
    saved back).

    Returns:
        Settings: The settings, with the default for every dropped entry.

    Raises:
        ValidationError: The file is not a JSON object.

    """
    data = json.loads(user_file.read_text(encoding="utf-8-sig"))
    dropped: list[str] = []
    while True:
        try:
            settings = Settings.model_validate(data)
        except ValidationError as error:
            bad = {
                str(problem["loc"][0])
                for problem in error.errors()
                if problem["loc"]
            }
            if not isinstance(data, dict) or not bad & data.keys():
                raise
            LOGGER.warning(
                "Ignoring settings %s in %s", sorted(bad), user_file.name
            )
            dropped += sorted(bad & Settings.model_fields.keys())
            data = {key: v for key, v in data.items() if key not in bad}
        else:
            if dropped:
                problems.append(
                    f"These settings in {user_file.name} were not valid and "
                    f"went back to their defaults: {", ".join(dropped)}."
                )
                # The next save writes the defaults over the bad values.
                if (kept := keep_copy(user_file)) is not None:
                    problems.append(
                        f"The file as it was is kept as {kept.name}."
                    )
            return settings


def save_settings(settings: Settings, user_file: Path) -> bool:
    """Write the user's settings, creating parent directories.

    A crash while writing leaves the old file whole. Keys in the file that
    this version does not know (a newer version wrote them) are written
    back as they were.

    Returns:
        bool: False if the file could not be written, like in a folder that
        is read only or on a full disk, or was not written so that what it
        holds is not lost; the reason is logged.

    """
    if user_file in _UNREADABLE_SETTINGS:
        LOGGER.warning(
            "Not saving the settings to %s: it could not be read", user_file
        )
        return False
    try:
        extra = _unknown_settings(user_file)
        data = {**settings.model_dump(mode="json"), **extra}
        write_atomic(user_file, json.dumps(data, indent=4))
    except OSError as error:
        LOGGER.warning(
            "Could not save the settings to %s: %s", user_file, error
        )
        return False
    return True


def _unknown_settings(user_file: Path) -> dict[str, object]:
    """Read the keys of a settings file that this version has no setting for.

    Returns:
        dict[str, object]: The keys and values, empty if there is no file
        or it is no JSON object (nothing in it to keep).

    """
    try:
        data = json.loads(user_file.read_text(encoding="utf-8-sig"))
    except FileNotFoundError, ValueError, RecursionError:
        return {}
    if not isinstance(data, dict):
        return {}
    known = Settings.model_fields.keys() | LEGACY_SETTINGS
    return {key: v for key, v in data.items() if key not in known}


def load_ui(data_dir: Path) -> UiConfig:
    """Load `ui.json`.

    Returns:
        UiConfig: GUI styling.

    """
    return load_model(UiConfig, data_dir / "ui.json")


def load_animations(data_dir: Path) -> AnimationsConfig:
    """Load `animations.json`.

    Returns:
        AnimationsConfig: Animation definitions.

    """
    return load_model(AnimationsConfig, data_dir / "animations.json")
