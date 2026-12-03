# Copyright (c) 2026 Schunche
"""A running game: the world and everything in it, stepped in fixed ticks."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

import numpy as np

from sch5n.game import grapple
from sch5n.game.achievements import TriggerKind
from sch5n.game.ambient import Ambience
from sch5n.game.chat import ChatKind
from sch5n.game.config import Difficulty, DifficultyRules, GameMode
from sch5n.game.content import AIR, TreePart
from sch5n.game.critters import (
    CRITTER_CHANCE,
    CRITTERS,
    CRITTERS_PER_PLAYER,
    DAWN_LEAVE,
    DAY_ONLY,
    NIGHT_ONLY,
    SHORE_REACH,
    choose,
    most_near,
)
from sch5n.game.daylight import (
    DAY_SECONDS,
    START,
    SUNRISE,
    daylight,
    phase,
)
from sch5n.game.death import Death, note
from sch5n.game.effects import MIN_POTION_GAIN, EffectKind
from sch5n.game.floating_item import FloatingItem
from sch5n.game.fluids import Fluids
from sch5n.game.inventory import CRAFTING_SIDE, Inventory, ItemStack
from sch5n.game.jelly import PUDDLE_LIMIT, STICKY_TICKS, Puddle
from sch5n.game.loot import treasure
from sch5n.game.mining import (
    CLING_STANDING,
    HAMMER,
    HAND_USE_TICKS,
    HitResult,
    can_place,
    can_place_wall,
    cling_held,
    cling_variant,
    fell_tree,
    hammer_hit,
    hand_hit,
    hit_tile,
    ladder_held,
    log_of,
    mount_held,
    mount_variant,
    stands_held,
    trunk_held,
)
from sch5n.game.mobs import (
    ACT_CAST,
    ACT_CAST_VOLLEY,
    BREED_REACH,
    BREED_WAIT,
    CALL_TICKS,
    CAST_TICKS,
    CONTACT_COOLDOWN,
    CUE_LAND,
    CUE_LOB,
    CUE_SPLIT,
    DEFAULT_PUSH,
    FISH_TURN,
    HERD_LIMIT,
    KINDS,
    LOVE_TICKS,
    PET_BITE_WAIT,
    PET_HEAL,
    PET_LEASH,
    PET_SIT_WAIT,
    SHOOT_EVERY,
    Mob,
    PetState,
    spread_apart,
)
from sch5n.game.plants import Garden, can_stand
from sch5n.game.player import STRIKE_AT, Player
from sch5n.game.projectiles import ArrowWorld, Projectile, advance, aim
from sch5n.game.sight import eye_of, line_of_sight, rect_in_sight
from sch5n.game.smelting import (
    FURNACE,
    LIT_FURNACE,
    Furnace,
    tick_furnace,
    will_light,
)
from sch5n.game.swordplay import blade_touches, damage_for
from sch5n.game.vitals import MAX_HEALTH
from sch5n.game.water_life import (
    DEEPEST,
    SWIMMERS_PER_KIND,
    WATER_LIFE_PER_PLAYER,
    Pool,
    choose_swimmer,
)
from sch5n.game.weather import Sky
from sch5n.math.rect import Rect
from sch5n.world.terrain import (
    BASE,
    BOTTOM,
    SKY_TOP,
    SPAWN_ROOM,
    SPAWN_SHORE,
)
from sch5n.world.tilemap import CHUNK_SHIFT, CHUNK_SIZE

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from sch5n.game.achievements import AchievementDef
    from sch5n.game.content import BlockDef, Content, ItemDef, TraitSpec
    from sch5n.game.mobs import MobKind
    from sch5n.game.physics import Body
    from sch5n.world.tilemap import TileMap

SPAWN_CLEAR_REACH = 16
"""How many columns to move a new player's start to get out of a tree."""
SPAWN_LIFT = 64
"""Tiles a spawn spot is raised over what was built on the ground."""
SPAWN_SEARCH_DEPTH = 512
"""How many tiles below the spawn point to look for ground."""

STREAM_RADIUS = (3, 2)
"""Chunks kept made around every player, sideways and up/down."""
STREAM_ORDER = sorted(
    (
        (dx, dy)
        for dx in range(-STREAM_RADIUS[0], STREAM_RADIUS[0] + 1)
        for dy in range(-STREAM_RADIUS[1], STREAM_RADIUS[1] + 1)
    ),
    key=lambda step: (step[0] ** 2 + step[1] ** 2, step),
)
"""Offsets of the chunks around a player, the nearest first."""
STREAM_PER_TICK = 1
"""Chunks made each tick for a player beyond those in sight."""
STREAM_PREFETCH = 256
"""Columns each side of a player whose caves are worked out ahead of time,
a small piece a tick, when no chunk had to be made."""
VOID_DEPTH = 32
"""How many tiles below the world's bottom players respawn and items vanish."""


@dataclass(slots=True)
class TickInput:
    """Player intent for one tick."""

    move_x: int = 0
    """-1 left, 0 none, 1 right."""
    jump: bool = False
    """Jump was pressed since the last tick."""
    jump_held: bool = False
    """Jump is held down, for higher jumps."""
    use: bool = False
    """Use the held item (break blocks)."""
    place: bool = False
    """Place the held block."""
    sprint: bool = False
    """Run faster while walking; it makes hunger come sooner."""
    target: tuple[int, int] | None = None
    """Tile under the cursor, `None` when the cursor is over the GUI."""
    view: Rect | None = None
    """Visible world area, in pixels. Particles only spawn inside it."""


@dataclass(frozen=True, slots=True)
class GameSetup:
    """How a session starts."""

    mode: GameMode = GameMode.SURVIVAL
    seed: int | None = None
    """Seed for cosmetic randomness and item scatter."""
    spawn: tuple[float, float] = (640.0, 360.0)
    """Preferred spawn position in pixels. Players are dropped onto the
    ground below it."""
    host_player: bool = True
    """Start with a player. Servers start empty and add players as they
    join."""
    cheats: bool = False
    """Whether the world allows the host's cheat commands."""
    difficulty: Difficulty = Difficulty.NORMAL
    """How hard the world starts out; the host may change it later."""


DEFAULT_SETUP = GameSetup()


def teleport(player: Player, to: Player) -> None:
    """Put a player where another one stands, at rest, out of any bed."""
    player.sleeping = False
    body = player.body
    body.x, body.y = to.body.x, to.body.y
    body.vx = body.vy = 0.0
    player.reset_fall()
    player.hurt_cooldown = RESPAWN_SAFE_TICKS


def wields_weapon(player: Player) -> bool:
    """Whether the held item is a pure weapon, which breaks no block.

    Returns:
        bool: True for swords, bows and slings in hand.

    """
    held = player.inventory.held
    return held is not None and held.item.is_weapon


def face_target(player: Player, inp: TickInput, tile_size: int) -> None:
    """Turn the player to the tile it mines, builds on or attacks.

    Done after the tick as well as when a swing starts: walking the other
    way between two swings, or aiming at a tile out of reach, must not
    leave the player looking away from what it works at. Shared by the game
    and by clients predicting their own player.
    """
    if (inp.use or inp.place) and inp.target is not None:
        player.face((inp.target[0] + 0.5) * tile_size)


def swing_tool(
    player: Player, inp: TickInput, tilemap: TileMap, tile_size: int
) -> bool:
    """Swing the held tool at the target if the input asks and it is ready.

    Tools swing whether or not they hit anything, like in the air, but only
    at tiles within reach and in sight. Shared by the game and by clients
    predicting their own player.

    Returns:
        bool: Whether a swing started.

    """
    held = player.inventory.held
    if not inp.use or inp.target is None or held is None:
        return False
    if not held.item.is_tool or player.use_cooldown < held.item.spec.use_time:
        return False
    if not player.can_reach(inp.target, tilemap):
        return False
    player.start_swing(held.item, (inp.target[0] + 0.5) * tile_size)
    player.use_cooldown = 0
    return True


def mob_at(
    mobs: Mapping[int, Mob], target: tuple[int, int], tile_size: int
) -> int | None:
    """Find the creature a punch at a tile reaches.

    Returns:
        int | None: The id of a creature standing in the tile that is not
        tamed, or `None`.

    """
    spot = Rect(
        target[0] * tile_size, target[1] * tile_size, tile_size, tile_size
    )
    return next(
        (
            mob_id
            for mob_id, mob in mobs.items()
            if not mob.tamed and mob.body.rect.collides(spot)
        ),
        None,
    )


def longest_use_wait(content: Content) -> int:
    """Find the longest wait a player's `use_cooldown` is ever compared with.

    Past it the counter tells nothing more: it is only asked whether it
    reached a wait. Every comparison is with an item's `use_time`, the
    punch, the bare hand, cooking or sitting a pet (see the sites of
    `use_cooldown` in this module); a new one belongs here.

    Returns:
        int: Ticks.

    """
    config = content.game
    return max(
        *(item.spec.use_time for item in content.items),
        COOK_TICKS,
        PET_SIT_WAIT,
        SMASH_TICKS,
        HAND_USE_TICKS,
        round(config.player.punch_seconds * config.tick_rate),
    )


def hand_wait(
    player: Player,
    target: tuple[int, int],
    tilemap: TileMap,
    *,
    creature: bool,
) -> int | None:
    """Tell how long the bare hand waits between uses at a tile.

    The hand (or a held plain item) punches a creature in the tile, picks a
    plant up whole, breaks a soft block, or in creative mode smashes any
    block. Weapons, shots and hooks never; tools (which swing instead) only
    at a creature when they do no damage themselves.

    Returns:
        int | None: The wait in ticks, or `None` if the hand does nothing
        there.

    """
    held = player.inventory.held
    if held is not None:
        spec = held.item.spec
        busy = held.item.is_weapon or spec.hook_range > 0
        if busy or (held.item.is_tool and not (creature and spec.damage <= 0)):
            return None
    if creature:
        return round(player.tuning.punch_seconds * player.config.tick_rate)
    block = tilemap.blocks.get(tilemap.get(*target))
    if block is None:
        return None
    if block.spec.hand_pickup and block.spec.drop is not None:
        return 0
    trim = block.spec.trim
    soft = block.spec.hand_power > 0 or (
        trim is not None and trim.hand_power > 0
    )
    creative = player.mode.creative
    if soft or (creative and not block.spec.liquid):
        return SMASH_TICKS if creative else HAND_USE_TICKS
    return None


def punch_swing(
    player: Player,
    inp: TickInput,
    tilemap: TileMap,
    *,
    creature: bool,
) -> bool:
    """Start the jab of a punch if the hand has something to do and is ready.

    The game starts it when it lands the blow; this is for clients
    predicting their own player. Like `swing_tool` it spends the wait; a
    plant is picked at once, so it only waits for the last jab to end.

    Returns:
        bool: Whether a jab started.

    """
    if not inp.use or inp.target is None:
        return False
    wait = hand_wait(player, inp.target, tilemap, creature=creature)
    if wait is None or not player.can_reach(inp.target, tilemap):
        return False
    if wait == 0:
        if player.swing is not None:
            return False
    elif player.use_cooldown < wait:
        return False
    else:
        player.use_cooldown = 0
    held = player.inventory.held
    size = player.config.tile_size
    player.start_swing(
        None if held is None else held.item,
        (inp.target[0] + 0.5) * size,
        punch=True,
    )
    return True


def can_sprint(player: Player, inp: TickInput) -> bool:
    """Whether a player runs this tick: it asked to and is not too hungry.

    Shared by the game and by clients predicting their own player.

    Returns:
        bool: True when the player sprints.

    """
    return inp.sprint and player.vitals.hunger > MIN_SPRINT_HUNGER


def throw_hook(
    player: Player,
    item: ItemDef,
    inp: TickInput,
    tile_size: int,
    *,
    pressed: bool,
) -> None:
    """Shoot the grappling hook at the target, or let go of it.

    Acts once per press: a hook that is out is taken back, otherwise a new
    one flies to the cursor. Shared by the game and by clients predicting
    their own player.
    """
    if not pressed:
        return
    if player.hook is not None:
        player.release_hook()
        return
    spec = item.spec
    if inp.target is None or player.use_cooldown < spec.use_time:
        return
    aim_at = (
        (inp.target[0] + 0.5) * tile_size,
        (inp.target[1] + 0.5) * tile_size,
    )
    player.hook = grapple.launch(
        player.body.center,
        aim_at,
        spec.hook_speed,
        spec.hook_range * tile_size,
    )
    player.use_cooldown = 0


def fly_hook(player: Player, tilemap: TileMap, tile_size: int) -> None:
    """Fly a player's hook a tick.

    It loses its hold when its tile breaks, and goes when its owner puts
    the grappling hook away. Shared by the game and by clients predicting
    their own player.
    """
    hook = player.hook
    if hook is None:
        return
    held = player.inventory.held
    if (
        held is None
        or held.item.spec.hook_range <= 0
        or not grapple.advance(hook, player.body.center, tilemap, tile_size)
    ):
        player.release_hook()


SPAWN_MARGIN = 3
FIRE_HEAL_SECONDS = 6
"""Seconds between the points of health a campfire mends."""
FIRE_REACH = 3
"""Tiles from a campfire within which it mends."""
GRAZE_GROWTH = 2
"""Times faster a shorn sheep regrows its wool while standing on grass."""
RAIN_BITE = 0.6
"""Share of the usual wait before a fish bites while it rains."""
TILLABLE = ("dirt", "grass")
"""Blocks a hoe turns into farmland."""
BREED_FOODS = frozenset(
    kind.breed_item for kind in KINDS.values() if kind.breed_item
)
"""Foods that put a creature in the mood to breed."""
BLOOMS = (
    "tall_grass",
    "tall_grass",
    "poppy",
    "dandelion",
    "bluebell",
    "daisy",
)
"""What fertilizer scatters on bare grass; tall grass is twice as likely."""
BLOOM_REACH = 2
"""Columns either side of the clicked grass that may bloom too."""
BLOOM_CHANCE = 0.5
LANE_NEAR = 1.25
"""Tiles within which hostile creatures share out the places round a player."""
LANE_STEP = 0.4
"""Tiles between two creatures sharing out the places round a player."""
LANE_SLEW = 0.15
"""Pixels a lane may shift in a tick."""
LANE_TOUCH = 0.7
"""Share of the reach of a touch within which a creature stays to a lane, so
that it still hurts the player it is spreading round."""
PET_CALL_REACH = 4
"""Tiles either side of its player where a called pet looks for room."""
PET_SIGHT = 8
"""Tiles within which a tamed wolf goes for hostile creatures."""
MILKERS = ("cow", "goat")
"""Animals a bucket takes milk from."""
MILK_REGROW = 120
"""Seconds a milked cow needs before it gives milk again."""
COW_SHARE = 0.15
CHICKEN_SHARE = 0.1
"""Share of the animals that come out that are chickens."""
HATCH_CHANCE = 0.125
"""Chance a thrown egg that lands hatches a chick."""
EGG_SECONDS = 150
"""Average seconds a grown chicken takes to lay an egg."""
"""Share of the animals that come out that are cows."""
ARROW_RECOVERY = 0.5
"""Chance an arrow that hit a block can be picked up again."""
LAMP_SCAN = 10
"""Tiles around a spawn spot searched for lamps, as far as any lights."""
"""Tiles beyond the edge of every player's view where creatures may appear."""
SPAWN_SPREAD = 10
"""How many tiles further out than the margin a creature may appear."""
DEFAULT_VIEW = (1280, 720)
"""View size in pixels assumed for a player who has not said."""
SPAWN_SPAN = 40
"""Rows above and below a player searched for ground to appear on."""
CAVE_DEPTH = 24
"""Tiles under the ground where it is dark all day, and creatures live."""
SPAWN_EVERY = 130
"""Ticks between tries to spawn a creature."""
MOBS_PER_PLAYER = 2
MAX_MOBS = 16
NIGHT_LIGHT = 0.35
"""Daylight below which creatures spawn."""
DAY_LIGHT = 0.7
"""Daylight above which they start to fade away."""
FADE_CHANCE = 0.004
DESPAWN_TILES = 48
"""Creatures farther than this from every player vanish."""
DESPAWN_SLACK = 6
"""Tiles beyond where a creature may come out that it still lives."""
BOSS_LEASH = 3600
"""Ticks a boss may stay farther than `DESPAWN_TILES` from every player
(after a death and respawn, say) before it withdraws."""
PLAYER_KNOCK = 3.0
BAT_LIFT = (4, 9)
"""Rows above the ground where flying creatures appear, fewest and most."""
ARROW_SPEED = 7.0
"""Pixels per tick the arrows of creatures fly at."""
BOSS = "slime_baron"
SLIME = "slime"
LATER_BOSSES = tuple(k for k in KINDS.values() if k.trigger is not None)
"""Bosses that come of their own accord, once enough of a kind is slain."""
"""Kind whose kills count towards the boss coming."""
GLOB_SPEED = 5.5
"""Pixels per tick a lobbed glob of jelly leaves the boss at."""
GLOB_SPREAD = (-2.0, 0.0, 2.0)
"""Tiles to the side of a player at which the three globs are aimed."""
GLOB_DAMAGE = 2
"""Health a glob that hits a player takes."""
GLOB_ITEM = "slime_ball"
"""Item whose `projectile` picture is a glob of jelly."""
SPLIT_KNOCK = 4.0
"""Sideways push the two heirs of a boss get, to part them."""
SPLIT_HOP = 3.0
"""Upward speed the two heirs of a boss start with."""
GLOB_SCAN = 12
"""Rows below where a glob struck that are searched for the ground."""
SUMMON_TRIES = 30
"""Spots tried when a summoning item calls a boss."""
SUMMON_PLACES = {
    "frost_warden": "in the tundra",
    "dune_pharaoh": "in a desert or badlands",
    "bog_hag": "in a swamp or jungle",
    "abyss_wyrm": "deep underground",
}
"""Where each summoning item works, as the call that fails says it."""
CAVE_BOSS_TRIES = 16
"""Spots looked at in one go for a boss of the caves to come to."""
CAVE_BOSS_NEAR = 5
"""Tiles beside a player a boss of the caves keeps away at least."""
CAVE_BOSS_FAR = 30
"""Tiles beside a player a boss of the caves may come from at most."""
CAVE_BOSS_ROWS = 16
"""Rows above and below a player a boss of the caves may come from."""
SIGHT_EVERY = 12
"""Ticks between two looks of a hostile creature for a player it hunts."""
ALERT_TICKS = 240
"""Ticks a hostile keeps hunting a player who slipped out of its sight."""
IDLE_TICKS = 1200
"""Ticks an unseen hostile creature may stand about, never having noticed a
player, before it leaves. One stuck behind rock would otherwise hold a place
of the world's quota of creatures for as long as it lives."""
HEARING_TILES = 4
"""Tiles within which a hostile creature notices a player through walls."""
SHOT_REACH = 28
"""Tiles beyond which a boss does not fire, about the edge of the screen."""
BOSS_CHANCE = 0.04
"""Chance per try, at night, that the boss comes, if none is around."""
SLIMES_FOR_BOSS = 12
"""Slimes that must be killed before the boss may come."""
SLEEP_SAFE_TILES = 16
"""A bed will not let you sleep with a creature this close."""
SLEEP_SPEED = 90
"""Ticks of the day's clock that pass each tick while everybody sleeps."""
MORNING = 0.3
"""Moment of the day (see `daylight.phase`) a night's sleep ends at."""
RESPAWN_SAFE_TICKS = 180
"""Ticks a player who just respawned cannot be touched by creatures."""
SPAWN_SHIELD_TICKS = 120
"""Ticks after a respawn in which nothing at all can hurt the player: not
creatures, falls or fire."""
DROWN_DAMAGE = 2
"""Health lost each second a player has no air left."""
THROW_SPEED = 4.0
"""Sideways speed of a thrown item."""
THROW_LIFT = 1.5
"""Upward speed of a thrown item."""
MIN_SPRINT_HUNGER = 6
"""A hungrier player than this (in hunger points left) cannot sprint."""
SPRINT_HUNGER = 2
"""Extra ticks of hunger each tick of sprinting costs."""
HAZARD_EVERY = 15
"""Ticks between hurts while a player touches a harmful block."""
HAUNTED_SHARE = 0.6
"""Share of creatures born on a plank floor that are skeletons."""
LAVA_MOB_DAMAGE = 3
"""Health a creature loses each time lava burns it."""
FLOW_EVERY = 6
"""Ticks between steps of running water."""
ANIMAL_EVERY = 200
"""Ticks between tries to bring a rabbit out."""
ANIMAL_RANGE = 40
"""Tiles either side of a player in which rabbits live."""
ANIMALS_PER_PLAYER = 3
BIRD_SHARE = 0.4
"""Share of the animals that come out that are birds."""
SHEEP_SHARE = 0.25
"""Share of the animals that come out that are sheep."""
FISH_EVERY = 90
"""Ticks between tries to add a fish to a lake."""
FISH_RANGE = 24
"""Tiles either side of a player in which fish live."""
FISH_WAIT = (3, 9)
"""Fewest and most seconds a line hangs before a fish bites."""
FISH_TREASURE_CHANCE = 0.08
"""Chance that a bite brings up treasure instead of a fish."""
FISH_TREASURE = (
    "bucket",
    "lantern",
    "glow_crystal",
    "gold_ingot",
    "compost",
    "string",
    "leather",
    "bone",
)
"""What a lucky cast can bring up."""
MAX_SIGN = 60
"""Most characters on a sign."""
MERGE_EVERY = 30
"""Ticks between two rounds of folding dropped stacks together."""
MERGE_REACH = 14
"""Pixels within which dropped stacks of one item fold together."""
LOOSE_EVERY = 4
"""Ticks a falling block takes to drop one tile."""
TRAPPED_EVERY = 10
"""Ticks between two looks at whether a player is stuck inside blocks."""
TRAPPED_LOOKS = 3
"""Looks in a row that find a player inside blocks before it is lifted out:
a block falling through a player is out of the way in less time."""
TRAPPED_LIFT = 8
"""Most tiles a player stuck inside blocks is lifted to get out."""
SHEAR_REGROW = 90
"""Seconds a shorn sheep takes to grow its wool back."""
ITEM_LIFETIME = 600
"""Seconds a dropped item lies about before it is gone."""
COOK_TICKS = 30
"""Ticks between two things cooked on a campfire."""
HAND_DAMAGE = 1
"""Damage of a punch: a bare hand, or anything held that is no weapon."""
DAMAGE_HEAL_SECONDS = 10
"""Seconds a half broken tile may be left alone before it is whole again."""
SMASH_TICKS = 6
"""Ticks between two blocks a creative hand breaks."""
ACHIEVEMENT_EVERY = 10
"""Ticks between looks at what players carry and how deep they are."""
SAFE_FALL = 7
"""Tiles a player may fall without harm."""
FALL_DAMAGE = 1
CUSHION_DIVISOR = 4
"""Hay takes this fraction of the fall damage."""
"""Health lost for each tile fallen beyond that."""
LIT_SAFE = 8
"""Creatures do not appear this many tiles from a light."""
WALLED_ROWS = 2
"""Rows above the ground that must be free of built walls for a creature to
appear there."""


class Game:  # ruff: ignore[too-many-public-methods]
    """Owns the simulation state of one play session.

    Any number of players may join and leave. A session starts with one
    player unless `GameSetup.host_player` is off, as on a server.
    """

    def __init__(  # ruff: ignore[too-many-statements]
        self,
        content: Content,
        tilemap: TileMap,
        setup: GameSetup = DEFAULT_SETUP,
    ) -> None:
        """Start a session on `tilemap`.

        Args:
            content: Loaded game data.
            tilemap: The world. It is modified in place.
            setup: Game mode, seed and spawn point.

        """
        self.content = content
        self.config = content.game
        self.tilemap = tilemap
        self.setup = setup
        self.rng = np.random.default_rng(setup.seed)
        self._fish_rng = np.random.default_rng(
            None if setup.seed is None else setup.seed + 1
        )
        self._stations = [
            (block.id, block.spec.crafting_side, block.spec.station)
            for block in content.blocks
            if block.spec.crafting_side is not None
            or block.spec.station is not None
        ]
        """Blocks that are a crafting station: id, grid side and name."""
        self._station_ids = np.zeros(len(content.blocks.solid), dtype=np.bool_)
        for block_id, _, _ in self._stations:
            self._station_ids[block_id] = True
        self._streamed: set[tuple[int, int]] = set()
        """Chunks whose surroundings are all made, so they are not looked at
        again every tick."""
        self._streamed_in: tuple[object, object] | None = None
        self.ticks = 0
        self.time_offset = 0
        self.time_scale = 1.0
        """How fast the day passes; 1 is normal, 0 stops the clock."""
        self._time_carry = 0.0
        """Ticks the clock of the day was moved, like by `/time`."""
        self.players: dict[int, Player] = {}
        """Players in the session by id, in joining order."""
        self._next_id = 0
        self._departed: dict[str, Inventory] = {}
        """Inventories of players who left, by name, for when they return."""
        self.floating_items: list[FloatingItem] = []
        self.ambience = Ambience(self.config, self.rng)
        self.garden = Garden(tilemap, self.rng, self.config.tick_rate)
        self.fluids = Fluids(tilemap, self.rng)
        self._loose: set[tuple[int, int]] = set()
        self._crushed: dict[tuple[int, int], set[tuple[str, int]]] = {}
        """Falling blocks by where they are now: who each has hurt."""
        self._trapped: dict[int, int] = {}
        """Players found inside blocks, and in how many looks in a row."""
        tilemap.on_change = self._tile_changed
        tilemap.on_chunk = self.fluids.settle
        for cx, cy in list(tilemap.chunks):
            self.fluids.settle(cx, cy)
        self._ungrounded: set[tuple[int, int]] = set()
        """Tiles above a broken block that is no log: a trunk there that
        has nothing left under it comes down. A log cut out of a trunk
        leaves the ones above standing on purpose."""
        """Tiles of loose blocks that may have lost what held them up."""
        self.difficulty = setup.difficulty
        """How hard creatures and hunger are now; see `rules`."""
        self.sky = Sky()
        self.weather = ""
        """Kind of weather the host set, empty when it is natural."""
        """The weather the host set, if any."""
        self.views: dict[int, tuple[int, int]] = {}
        """Size in pixels of what each player sees, as they last said."""
        self.mobs: dict[int, Mob] = {}
        """Hostile creatures by id."""
        self._next_mob = 0
        self.projectiles: dict[int, Projectile] = {}
        """Arrows in flight by id."""
        self.puddles: list[Puddle] = []
        """Puddles of sticky jelly, the oldest first."""
        self._next_projectile = 0
        self.chests: dict[tuple[int, int], Inventory] = {}
        self.signs: dict[tuple[int, int], str] = {}
        """Text written on the sign blocks, by tile."""
        self.sign_changes: list[tuple[int, int, str]] = []
        """Signs written on or broken since the server last looked."""
        self.new_signs: list[tuple[int, tuple[int, int]]] = []
        """Signs players just put up, by player id, awaiting their text."""
        self._day: int | None = None
        self.slime_kills = 0
        """Slimes killed since the boss last came."""
        self.boss_counts: dict[str, int] = {}
        """Kills towards each later boss's coming, by boss name."""
        self.boss_day = -1
        """The day whose night the boss last came in."""
        self.furnaces: dict[tuple[int, int], Furnace] = {}
        """The fire of every furnace that has been opened, by tile."""
        """Contents of the storage blocks that have been opened or
        filled, by tile."""
        self.unlocks: list[tuple[Player, AchievementDef]] = []
        """Achievements just unlocked, for servers to tell their owners
        and clear."""
        self.announcements: list[str] = []
        """Things everyone should hear, like deaths. Servers send and clear
        them."""
        self.deaths: list[Death] = []
        """Creatures and players that died, for servers to send and clear,
        so clients can show them going. The game is done with them."""
        self.announcement_kinds: dict[str, ChatKind] = {}
        """What kind of chat line an announcement is, by its text, when it
        is not a plain system line (deaths, achievements)."""
        self.rally: tuple[int, int] | None = None
        """Tile of the rally banner players without a bed come back to."""
        self.horizon, self.void_y = self._limits(tilemap)
        if tilemap.terrain is not None and tilemap.floor is None:
            tilemap.floor = BOTTOM
        """World y of the top of the world, where the sky begins, and the y
        below which things have fallen out of the world."""
        self.surface = (
            BASE * self.config.tile_size
            if tilemap.terrain is not None
            else self.horizon
        )
        """World y of the ground, below which the sky darkens."""
        if setup.host_player:
            self.add_player()

    def _limits(self, tilemap: TileMap) -> tuple[float, float]:
        """Horizon and void, in world y pixels.

        Returns:
            tuple[float, float]: The sky's top and the fall-out line.

        """
        size = self.config.tile_size
        if tilemap.terrain is not None:
            return ((SKY_TOP + 32) * size, (BOTTOM + VOID_DEPTH) * size)
        bounds = tilemap.bounds()
        if bounds is None:
            return (0, math.inf)
        return (bounds[1] * size, (bounds[3] + VOID_DEPTH) * size)

    def _starting_inventory(self) -> Inventory:
        items = self.content.items
        return Inventory(
            self.config.inventory.size,
            (
                ItemStack(items[start.item], start.amount)
                for start in self.config.inventory.starting_items
            ),
        )

    @property
    def rules(self) -> DifficultyRules:
        """What the current difficulty changes."""
        return self.config.rules(self.difficulty)

    @property
    def creative(self) -> bool:
        """Whether this is a creative game."""
        return self.setup.mode.creative

    def add_player(self, name: str = "") -> int:
        """Spawn a player. A returning `name` gets its inventory back.

        Returns:
            int: The new player's id.

        """
        inventory = self._departed.pop(name, None) if name else None
        if inventory is None:
            inventory = self._starting_inventory()
        inventory.endless = self.creative
        player = Player(
            self.config,
            inventory,
            self._spawn_point(self.setup.spawn),
            self.setup.mode,
            name=name,
        )
        player_id = self._next_id
        self._next_id += 1
        self.players[player_id] = player
        return player_id

    def remove_player(self, player_id: int) -> None:
        """Take a player out of the world, keeping its inventory by name."""
        player = self.players.pop(player_id, None)
        self.views.pop(player_id, None)
        if player is None:
            return
        self.return_cursor_stack(player)
        if player.name:
            self._departed[player.name] = player.inventory

    def inventories(self) -> dict[str, Inventory]:
        """Inventories of every named player, present or gone, by name.

        Returns:
            dict[str, Inventory]: What a saved world keeps.

        """
        kept = dict(self._departed)
        for player in self.players.values():
            if player.name:
                kept[player.name] = player.inventory
        return kept

    def chest_at(self, x: int, y: int) -> Inventory | None:
        """Find the storage of the block at a tile, making it if new.

        Returns:
            Inventory | None: The contents, `None` if the tile holds no
            storage block.

        """
        block = self.content.blocks.get(self.tilemap.get(x, y))
        if block is None or block.spec.container is None:
            return None
        chest = self.chests.get((x, y))
        if chest is None:
            chest = self.chests[x, y] = self._new_chest(block, (x, y))
        return chest

    def _new_chest(self, block: BlockDef, tile: tuple[int, int]) -> Inventory:
        """Make the storage of a block nobody has opened yet.

        Returns:
            Inventory: Empty, or full of treasure for a loot chest.

        """
        size = block.spec.container or 1
        if block.spec.loot:
            seed = self.setup.seed or 0
            return treasure(size, self.content.items, seed, tile)
        return Inventory(size)

    def _day_number(self) -> int:
        """Count the days, each starting at sunrise.

        Returns:
            int: Zero on the first day.

        """
        rate = self.config.tick_rate
        return (
            self.clock + round((START - SUNRISE) * DAY_SECONDS * rate)
        ) // (DAY_SECONDS * rate)

    def _boss_due(self) -> bool:
        """Tell whether the boss comes now.

        Enough slimes must have been killed, none may be around, and none
        may have come in this night already.

        Returns:
            bool: True if a try succeeds this tick.

        """
        return (
            self.ticks % SPAWN_EVERY == 0
            and self.slime_kills >= SLIMES_FOR_BOSS
            and self.boss_day != self._day_number()
            and not any(m.kind.boss for m in self.mobs.values())
            and self.rng.random() < BOSS_CHANCE
        )

    def _announce_days(self) -> None:
        """Tell everyone when a new day starts (at the sunrise phase)."""
        day = self._day_number()
        if self._day is not None and day > self._day:
            self.announcements.append(f"Day {day + 1} begins")
        self._day = day

    def void_chest(self, tile: tuple[int, int]) -> None:
        """Destroy what a trash can holds, for good; other storage is left.

        Called when someone put something into the storage at a tile; the
        tick looks at every one again, so nothing stays in a can.
        """
        block = self.content.blocks.get(self.tilemap.get(*tile))
        chest = self.chests.get(tile)
        if block is None or chest is None or not block.spec.voids:
            return
        chest.slots[:] = [None] * len(chest.slots)
        chest.cursor = None

    def _tick_furnaces(self) -> None:
        rate = self.config.tick_rate
        for tile, slots in list(self.chests.items()):
            block = self.content.blocks.get(self.tilemap.get(*tile))
            if block is not None and block.spec.voids:
                self.void_chest(tile)
            if block is None or not block.spec.smelter:
                continue
            fire = self.furnaces.setdefault(tile, Furnace())
            tick_furnace(fire, slots, self.content, rate)
            # A fire that burns out with more fuel waiting is lit again on
            # the next tick: it does not flash cold in between.
            self._show_fire(
                tile, block, lit=fire.lit or will_light(slots, self.content)
            )

    def _show_fire(
        self, tile: tuple[int, int], block: BlockDef, *, lit: bool
    ) -> None:
        """Swap a furnace for its lit (or cold) picture when it changed.

        The block is the only thing every client mirrors of a furnace, so
        the flame and the light of a burning one ride on it.
        """
        wanted = LIT_FURNACE if lit else FURNACE
        if block.name in {FURNACE, LIT_FURNACE} and block.name != wanted:
            self.tilemap.set(*tile, self.content.blocks.id_of(wanted))

    def furnace_fires(self) -> dict[tuple[int, int], Furnace]:
        """Collect the fires of the working furnaces in the world, for saving.

        Returns:
            dict[tuple[int, int], Furnace]: Copies by tile, of the furnaces
            with fuel burning or an item part done.

        """
        return {
            tile: replace(fire)
            for tile, fire in self.furnaces.items()
            if (fire.burning > 0 or fire.progress > 0)
            and (block := self.content.blocks.get(self.tilemap.get(*tile)))
            is not None
            and block.spec.smelter
            and tile in self.chests
        }

    def restore_furnaces(self, fires: dict[tuple[int, int], Furnace]) -> None:
        """Take up saved fires again, where a furnace still stands."""
        for tile, fire in fires.items():
            block = self.content.blocks.get(self.tilemap.get(*tile))
            if block is not None and block.spec.smelter:
                self.furnaces[tile] = replace(fire)

    def pets(self) -> list[PetState]:
        """Tamed wolves, for saving.

        Returns:
            list[PetState]: Each one's place, health, mood and age.

        """
        return [mob.state() for mob in self.mobs.values() if mob.tamed]

    def restore_pets(self, pets: list[PetState]) -> None:
        """Bring saved tamed wolves back into the world."""
        kind = KINDS["wolf"]
        for pet in pets:
            wolf = Mob(kind, (pet.x, pet.y))
            wolf.restore(pet)
            self.mobs[self._next_mob] = wolf
            self._next_mob += 1

    def sign_text(self, tile: tuple[int, int]) -> str | None:
        """Read the sign at a tile.

        Returns:
            str | None: Its text (empty if blank), `None` if no sign is there.

        """
        block = self.content.blocks.get(self.tilemap.get(*tile))
        if block is None or not block.spec.sign:
            return None
        return self.signs.get(tile, "")

    def write_sign(self, player: Player, text: str) -> bool:
        """Write on the sign nearest to a player, within reach.

        Returns:
            bool: Whether there was a sign to write on.

        """
        size = self.config.tile_size
        px, py = player.body.center
        x0, y0 = int(px // size), int(py // size)
        reach = int(player.tuning.reach)
        found = [
            (math.dist((x, y), (x0, y0)), (x, y))
            for x in range(x0 - reach, x0 + reach + 1)
            for y in range(y0 - reach, y0 + reach + 1)
            if self.sign_text((x, y)) is not None
            and player.can_reach((x, y), self.tilemap)
        ]
        if not found:
            return False
        return self.write_sign_at(player, min(found)[1], text)

    def write_sign_at(
        self, player: Player, tile: tuple[int, int], text: str
    ) -> bool:
        """Write on the sign at a tile, if the player can reach it.

        Returns:
            bool: Whether the text was written.

        """
        if self.sign_text(tile) is None or not player.can_reach(
            tile, self.tilemap
        ):
            return False
        text = " ".join(text.split())[:MAX_SIGN]
        self.signs[tile] = text
        self.sign_changes.append((*tile, text))
        return True

    def sign_texts(self) -> dict[tuple[int, int], str]:
        """Collect the writing on signs that are in the world, for saving.

        Returns:
            dict[tuple[int, int], str]: Text by tile.

        """
        return {
            tile: text
            for tile, text in self.signs.items()
            if text and self.sign_text(tile) is not None
        }

    def chest_contents(self) -> dict[tuple[int, int], Inventory]:
        """Storage that is in the world, for saving.

        Returns:
            dict[tuple[int, int], Inventory]: Contents by tile.

        """
        return {
            tile: chest
            for tile, chest in self.chests.items()
            if self.chest_at(*tile) is chest
        }

    def restore_inventories(self, inventories: dict[str, Inventory]) -> None:
        """Give returning players these inventories, by name, on joining."""
        self._departed.update(inventories)

    def prepare_spawn(self) -> None:
        """Make the land around the spawn point ahead of the first player.

        A generated world makes its chunks there, which takes a moment.
        """
        self._spawn_point(self.setup.spawn)

    def _spawn_point(
        self, preferred: tuple[float, float]
    ) -> tuple[float, float]:
        """Find the player's top left corner, standing on the ground.

        The nearest column with ground is used if the preferred one has none.

        Returns:
            tuple[float, float]: Position in pixels, `preferred` if there
            is no ground.

        """
        size = self.config.tile_size
        width, height = self.config.player.size
        x, y = preferred
        column = int(x // size)
        if self.tilemap.terrain is not None:
            column = self.tilemap.terrain.dry_column(column)
            self._stream_around(column, 0)
            column = self._clear_column(column)
            surface = self.tilemap.terrain.surface(column)
            return self._lifted_clear((
                column * size + (size - width) / 2,
                surface * size - height,
            ))
        bounds = self.tilemap.bounds()
        if bounds is None:
            return (x, y)
        top = min(int(y // size), bounds[1]) - 1
        for near in sorted(
            {column, *range(bounds[0], bounds[2])},
            key=lambda c: abs(c - column),
        ):
            ground = self.tilemap.surface_y(
                near, top, top + SPAWN_SEARCH_DEPTH
            )
            if ground is not None:
                return (
                    near * size + (size - width) / 2,
                    ground * size - height,
                )
        return (x, y)

    def _has_room(self, pos: tuple[float, float]) -> bool:
        """Tell whether a player's body fits at a spot, in no solid block.

        Returns:
            bool: True when nothing solid is in the way.

        """
        size = self.config.tile_size
        width, height = self.config.player.size
        return not self.tilemap.any_solid(
            math.floor(pos[0] / size),
            math.floor(pos[1] / size),
            math.ceil((pos[0] + width) / size),
            math.ceil((pos[1] + height) / size),
        )

    def _lifted_clear(self, pos: tuple[float, float]) -> tuple[float, float]:
        """Raise a spot over what was built on it, until a body fits.

        The natural ground is worked out from the terrain, which does not
        know of a house built on it or of blocks piled where a player
        respawns.

        Returns:
            tuple[float, float]: The spot, or `pos` if no room is found in
            `SPAWN_LIFT` tiles.

        """
        size = self.config.tile_size
        for lift in range(SPAWN_LIFT):
            spot = (pos[0], pos[1] - lift * size)
            if self._has_room(spot):
                return spot
        return pos

    def _clear_column(self, column: int) -> int:
        """Find a column with no tree at head height, as near as possible.

        A new player must not start inside a trunk or a crown, or a hut.

        Returns:
            int: The column, or one close by on land as high.

        """
        terrain = self.tilemap.terrain
        if terrain is None:
            return column
        ground = terrain.surface(column)
        room, shore = (
            (SPAWN_ROOM, SPAWN_SHORE)
            if terrain.is_land(column, SPAWN_ROOM, SPAWN_SHORE)
            else (2, 1)
        )
        size = self.config.tile_size
        height = math.ceil(self.config.player.size[1] / size)
        for step in range(SPAWN_CLEAR_REACH):
            for near in (column + step, column - step):
                top = terrain.surface(near)
                if (
                    abs(top - ground) > 1
                    or not terrain.is_land(near, room, shore)
                    or terrain.is_built(near)
                ):
                    continue
                self._stream_around(near, top)
                if not any(
                    self._is_tree(near, row)
                    for row in range(top - height, top)
                ):
                    return near
        return column

    def _is_tree(self, x: int, y: int) -> bool:
        block = self.content.blocks.get(self.tilemap.get(x, y))
        return block is not None and block.spec.tree is not None

    def _home_point(self, player: Player) -> tuple[float, float] | None:
        """Where a player's bed stands them up, if it is still there.

        Returns:
            tuple[float, float] | None: Top left of the body, `None` without
            a bed.

        """
        home = player.inventory.home
        if home is None:
            return None
        block = self.content.blocks.get(self.tilemap.get(*home))
        if block is None or not block.spec.bed:
            player.inventory.home = None
            return None
        size = self.config.tile_size
        body = player.body
        spot = (
            home[0] * size + (size - body.w) / 2,
            home[1] * size - body.h,
        )
        # A bed walled in has no room to stand up in: spawn elsewhere.
        return spot if self._has_room(spot) else None

    def rally_tile(self) -> tuple[int, int] | None:
        """Find the rally banner the world gathers at, if it still stands.

        Returns:
            tuple[int, int] | None: Its tile; `None` when none was set or
            it was broken, which also forgets it.

        """
        tile = self.rally
        if tile is None:
            return None
        block = self.content.blocks.get(self.tilemap.get(*tile))
        if block is None or not block.spec.rally:
            self.rally = None
            return None
        return tile

    def _rally_point(self, player: Player) -> tuple[float, float] | None:
        """Where the rally banner stands a player up.

        Returns:
            tuple[float, float] | None: Top left of the body, `None` while
            there is no banner.

        """
        tile = self.rally_tile()
        if tile is None:
            return None
        size = self.config.tile_size
        body = player.body
        spot = (
            tile[0] * size + (size - body.w) / 2,
            (tile[1] + 1) * size - body.h,
        )
        return spot if self._has_room(spot) else None

    def use_rally(self, player: Player, tile: tuple[int, int]) -> bool:
        """Make the banner at a tile the world's rally point.

        Anyone may; the banner then brings back every player who dies
        without a bed of their own. It is a respawn point, not a way to
        travel.

        Returns:
            bool: Whether there was a banner in reach.

        """
        block = self.content.blocks.get(self.tilemap.get(*tile))
        if block is None or not block.spec.rally:
            return False
        if not player.can_reach(tile, self.tilemap):
            return False
        name = player.name or "A player"
        if self.rally_tile() == tile:
            self.announcements.append(f"{name} touched the rally banner")
        else:
            self.rally = tile
            self.announcements.append(f"{name} set the rally point")
        return True

    def toggle_door(self, player: Player, tile: tuple[int, int]) -> bool:
        """Open or shut the door at a tile, and the doors stacked with it.

        A door does not shut on someone standing in it.

        Returns:
            bool: Whether there was a door in reach.

        """
        blocks = self.content.blocks
        x, y = tile
        here = blocks.get(self.tilemap.get(x, y))
        if (
            here is None
            or here.spec.door is None
            or not player.can_reach(tile, self.tilemap)
        ):
            return False
        top = y
        while self._is_door(x, top - 1):
            top -= 1
        bottom = y
        while self._is_door(x, bottom + 1):
            bottom += 1
        size = self.config.tile_size
        shutting = not here.spec.solid
        for row in range(top, bottom + 1):
            spot = Rect(x * size, row * size, size, size)
            if shutting and (
                any(p.body.rect.collides(spot) for p in self.players.values())
                or any(m.body.rect.collides(spot) for m in self.mobs.values())
            ):
                return True
        for row in range(top, bottom + 1):
            door = blocks.get(self.tilemap.get(x, row))
            if door is not None and door.spec.door is not None:
                self.tilemap.set(x, row, blocks.id_of(door.spec.door))
        return True

    def _is_door(self, x: int, y: int) -> bool:
        block = self.content.blocks.get(self.tilemap.get(x, y))
        return block is not None and block.spec.door is not None

    def sleep_in(self, player: Player, tile: tuple[int, int]) -> bool:
        """Set the spawn point to a bed and, at night, lie down in it.

        Time only passes faster once every player is in bed (see
        `_tick_sleep`); leaving or getting hurt gets you up.

        Returns:
            bool: Whether there was a bed in reach.

        """
        block = self.content.blocks.get(self.tilemap.get(*tile))
        if block is None or not block.spec.bed:
            return False
        if not player.can_reach(tile, self.tilemap):
            return False
        player.inventory.home = tile
        if player.sleeping or not self._can_sleep(player):
            return True
        self._lie_down(player, tile, block)
        return True

    def is_night(self) -> bool:
        """Whether it is dark enough to sleep.

        Returns:
            bool: True from dusk until the light is back.

        """
        rate = self.config.tick_rate
        return daylight(phase(self.clock, rate)) < NIGHT_LIGHT

    def _can_sleep(self, player: Player) -> bool:
        """Whether it is night and no hostile creature is near.

        Returns:
            bool: True when the player may lie down.

        """
        if not self.is_night():
            return False
        reach = SLEEP_SAFE_TILES * self.config.tile_size
        # Only a creature that would hurt the sleeper keeps them up: not
        # animals, fish, critters or a tamed wolf.
        if any(
            mob.kind.hostile
            and not mob.tamed
            and not mob.baby
            and not self.ignores(mob, player)
            and math.dist(mob.body.center, player.body.center) < reach
            for mob in self.mobs.values()
        ):
            self.announcements.append(
                f"{player.name or "A player"} cannot sleep with creatures near"
            )
            return False
        return True

    def _lie_down(
        self, player: Player, tile: tuple[int, int], block: BlockDef
    ) -> None:
        """Lay the player across the bed, head to the bed's head."""
        size = self.config.tile_size
        side = block.spec.bed_side
        centre = (
            (tile[0] + min(side, 0) + 1) * size
            if side
            else (tile[0] + 0.5) * size
        )
        is_left = side > 0
        head_here = self.tilemap.get_variant(*tile) == 1
        player.facing_left = is_left == head_here if side else False
        body = player.body
        body.x = centre - body.w / 2
        body.y = (tile[1] + 1) * size - body.h
        body.vx = body.vy = 0.0
        player.sleeping = True
        self.announcements.append(
            f"{player.name or "A player"} is in bed "
            f"({self._sleeping_count()}/{len(self.players)} sleeping)"
        )
        self.achieve(player, TriggerKind.SLEEP)

    def _sleeping_count(self) -> int:
        return sum(player.sleeping for player in self.players.values())

    def wake(self, player: Player) -> None:
        """Get a player out of bed."""
        if not player.sleeping:
            return
        player.sleeping = False
        count = self._sleeping_count()
        if count:
            self.announcements.append(
                f"{player.name or "A player"} left the bed "
                f"({count}/{len(self.players)} sleeping)"
            )

    def _tick_sleep(self) -> None:
        """Let the night run fast while every player is in bed."""
        sleepers = [p for p in self.players.values() if p.sleeping]
        for player in sleepers:
            home = player.inventory.home
            block = self.content.blocks.get(
                self.tilemap.get(*home) if home else AIR
            )
            if block is None or not block.spec.bed:
                self.wake(player)
        if not sleepers or any(not p.sleeping for p in self.players.values()):
            return
        rate = self.config.tick_rate
        left = (MORNING - phase(self.clock, rate)) % 1.0 * DAY_SECONDS * rate
        if left <= SLEEP_SPEED:
            self.set_time(MORNING)
            names = ", ".join(p.name or "A player" for p in sleepers)
            for player in sleepers:
                player.sleeping = False
                player.vitals.health = MAX_HEALTH
            self.announcements.append(f"{names} slept until morning")
        else:
            self.time_offset += SLEEP_SPEED

    def go_home(self, player: Player) -> None:
        """Take a player to their bed, or to spawn without one."""
        self._respawn(player)

    def spawn_tile(self) -> tuple[int, int]:
        """Find the tile a new player appears in, at the world's spawn.

        Returns:
            tuple[int, int]: Column and row.

        """
        size = self.config.tile_size
        x, y = self._spawn_point(self.setup.spawn)
        width, height = self.config.player.size
        return (int((x + width / 2) // size), int((y + height / 2) // size))

    def _announce(self, text: str, kind: ChatKind = ChatKind.SYSTEM) -> None:
        """Tell everyone something, as a chat line of a given kind."""
        self.announcements.append(text)
        if kind is not ChatKind.SYSTEM:
            self.announcement_kinds[text] = kind

    def _note_death(self, player: Player) -> None:
        """Count a death and remember where it happened, for the map."""
        size = self.config.tile_size
        x, y = player.body.center
        player.inventory.death = (int(x // size), int(y // size))
        player.deaths += 1
        if player.body.y <= self.void_y:
            # Nobody sees a fall out of the world end, so nothing is shown.
            for player_id, who in self.players.items():
                if who is player:
                    note(self.deaths, Death.of_player(player_id, player))

    def _respawn(self, player: Player) -> None:
        """Put a player back at spawn, at rest. The inventory is kept."""
        player.breath = player.tuning.breath_ticks
        body = player.body
        body.x, body.y = (
            self._home_point(player)
            or self._rally_point(player)
            or self._spawn_point(self.setup.spawn)
        )
        body.vx = body.vy = 0.0
        player.sleeping = False
        player.release_hook()
        player.jump_hold = 0
        player.jumps = player.max_jumps
        player.air_time = 0
        player.reset_fall()
        player.hurt_cooldown = RESPAWN_SAFE_TICKS
        player.spawn_shield = SPAWN_SHIELD_TICKS

    @property
    def player(self) -> Player:
        """The first player, who is the only one in single player.

        Raises:
            LookupError: Nobody is playing.

        """
        for player in self.players.values():
            return player
        msg = "No player is in the game"
        raise LookupError(msg)

    @property
    def inventory(self) -> Inventory:
        """The first player's inventory."""
        return self.player.inventory

    def drop(
        self,
        stack: ItemStack,
        tile: tuple[int, int],
        owner: Player | None = None,
    ) -> FloatingItem:
        """Pop an item out of a tile with a little random toss.

        `owner` is the player who dropped it, if one did: their magnet
        leaves it alone for a moment.

        Returns:
            FloatingItem: The dropped item.

        """
        size = self.config.tile_size
        floating = FloatingItem(
            stack,
            (
                size * (tile[0] + 0.5) - stack.item.spec.drop_size / 2,
                size * tile[1],
            ),
            owner,
        )
        floating.body.vx = float(self.rng.uniform(-2, 2))
        floating.body.vy = -0.3 - float(self.rng.random()) * 0.2
        self.floating_items.append(floating)
        return floating

    def throw_held(self, player: Player, *, whole: bool = False) -> None:
        """Throw one item, or the whole stack, of the selected slot.

        The item flies in front of the player and cannot be picked up
        again at once; the thrower's magnet ignores it for a while.
        """
        inventory = player.inventory
        self.throw_from(player, inventory, inventory.selected, whole=whole)

    def throw_from(
        self,
        player: Player,
        storage: Inventory,
        index: int,
        *,
        whole: bool = False,
    ) -> None:
        """Throw one item, or the whole stack, of a slot, like `throw_held`.

        `storage` is the player's inventory or the chest they have open. A
        slot that does not exist, or is empty, throws nothing.
        """
        if not 0 <= index < len(storage.slots):
            return
        slot = storage.slots[index]
        if slot is None:
            return
        amount = slot.amount if whole else 1
        stack = ItemStack(slot.item, amount, slot.wear)
        slot.amount -= amount
        if slot.amount <= 0:
            storage.slots[index] = None
        self._launch(player, stack)

    def throw_cursor(self, player: Player, *, whole: bool = False) -> None:
        """Throw one item, or the whole stack, held on the cursor.

        Like `throw_from`; an empty cursor throws nothing.
        """
        held = player.inventory.cursor
        if held is None:
            return
        amount = held.amount if whole else 1
        stack = ItemStack(held.item, amount, held.wear)
        held.amount -= amount
        if held.amount <= 0:
            player.inventory.cursor = None
        self._launch(player, stack)

    def _launch(self, player: Player, stack: ItemStack) -> None:
        """Toss a stack in front of a player, who cannot grab it at once."""
        body = player.body
        direction = -1.0 if player.facing_left else 1.0
        size = stack.item.spec.drop_size
        floating = FloatingItem(
            stack,
            (body.center[0] - size / 2, body.y + body.h / 4),
            player,
        )
        floating.body.vx = direction * THROW_SPEED
        floating.body.vy = -THROW_LIFT
        self.floating_items.append(floating)

    def return_cursor_stack(self, player: Player) -> None:
        """Put the cursor's and the crafting grid's stacks back.

        What won't fit is dropped. Done when the inventory closes, so
        nothing stays on the cursor or in the grid.
        """
        inventory = player.inventory
        loose = [inventory.cursor, *inventory.crafting]
        inventory.cursor = None
        inventory.crafting = [None] * len(inventory.crafting)
        self._stow(player, (stack for stack in loose if stack is not None))

    def _stow(self, player: Player, stacks: Iterable[ItemStack]) -> None:
        """Put stacks into a player's inventory, dropping what won't fit."""
        size = self.config.tile_size
        for stack in stacks:
            leftover = player.inventory.add(stack)
            if leftover is not None:
                body = player.body
                self.drop(
                    leftover,
                    (int(body.center[0] // size), int(body.y // size)),
                    player,
                )

    def _stations_near(self, player: Player) -> tuple[int, frozenset[str]]:
        """Find what crafting a player has in reach.

        Returns:
            tuple[int, frozenset[str]]: The grid side, larger than usual
            near a bench, and the names of the stations in reach.

        """
        size = self.config.tile_size
        cx, cy = (int(v // size) for v in player.body.center)
        around = math.ceil(player.tuning.reach) + 1
        near = self.tilemap.region(
            cx - around, cy - around, cx + around + 1, cy + around + 1
        )
        side = CRAFTING_SIDE
        names: set[str] = set()
        # Ids past the table are no stations; a clipped one only costs the
        # exact search below.
        last = len(self._station_ids) - 1
        if not self._station_ids[np.minimum(near, last)].any():
            return side, frozenset()
        for block_id, grid, station in self._stations:
            ys, xs = np.nonzero(near == block_id)
            if any(
                player.can_reach(
                    (cx - around + x, cy - around + y), self.tilemap
                )
                for x, y in zip(xs.tolist(), ys.tolist(), strict=True)
            ):
                side = max(side, grid or side)
                if station is not None:
                    names.add(station)
        return side, frozenset(names)

    def _fit_crafting_grid(self, player: Player) -> None:
        """Grow or shrink a player's grid with the stations in reach."""
        side, stations = self._stations_near(player)
        player.inventory.stations = stations
        if side != player.inventory.crafting_side:
            self._stow(player, player.inventory.resize_crafting(side))

    def _fire(self, arrow: Projectile) -> None:
        self.projectiles[self._next_projectile] = arrow
        self._next_projectile += 1

    def _shoot(self, player: Player, bow: ItemDef, inp: TickInput) -> None:
        """Loose an arrow at the target tile, if ready and loaded."""
        spec = bow.spec
        if not inp.use or inp.target is None or spec.ammo is None:
            return
        if player.use_cooldown < spec.use_time:
            return
        inventory = player.inventory
        index = next(
            (
                i
                for i, stack in enumerate(inventory)
                if stack is not None and stack.item.name == spec.ammo
            ),
            None,
        )
        if index is None:
            return
        stack = inventory.slots[index]
        if stack is not None and not inventory.endless:
            stack.amount -= 1
            if stack.amount <= 0:
                inventory.slots[index] = None
        size = self.config.tile_size
        start = (player.body.center[0], player.body.y + size / 2)
        aim_at = ((inp.target[0] + 0.5) * size, (inp.target[1] + 0.5) * size)
        vx, vy = aim(start, aim_at, spec.shot_speed)
        self._fire(
            Projectile(
                spec.ammo,
                *start,
                vx,
                vy,
                spec.shot_damage,
                hostile=False,
                shooter=player,
            )
        )
        player.use_cooldown = 0
        # The shot shows as a swing, turned towards the target.
        player.start_swing(bow, aim_at[0])
        if spec.uses is not None:
            self._wear_tool(player)

    def _can_use(self, player: Player, tile: tuple[int, int]) -> bool:
        """Whether a player may break or build at a tile.

        The tile must be in reach and in sight, not hidden behind blocks.

        Returns:
            bool: `True` if so.

        """
        return player.can_reach(tile, self.tilemap)

    def _use_held_item(self, player: Player, inp: TickInput) -> None:
        held = player.inventory.held
        pressed = inp.use and not player.was_using
        player.was_using = inp.use
        if held is not None and held.item.spec.hook_range > 0:
            throw_hook(
                player,
                held.item,
                inp,
                self.config.tile_size,
                pressed=pressed,
            )
        elif held is not None and held.item.spec.ammo is not None:
            self._shoot(player, held.item, inp)
        elif self._punch_creature(player, inp):
            return
        elif not self._cook(player, inp):
            self._use_tool_or_food(player, inp)

    def _punch_creature(self, player: Player, inp: TickInput) -> bool:
        """Hit the creature under the cursor with a bare hand or a plain item.

        Weapons and tools with damage hurt creatures with their swing
        instead (`_tick_swings`). A creature under the cursor takes the
        blow whatever the game mode, hostile or not, and the wait between
        blows is the player's one `use_cooldown` (`punch_seconds`), so nothing
        else the hand does in the meantime (smashing blocks in creative)
        costs a blow. A punched creature also shrugs off every further
        punch for `punch_grace_seconds`.

        Returns:
            bool: Whether a creature is under the cursor, so the use is
            spent on it and not on a block.

        """
        held = player.inventory.held
        if not inp.use or inp.target is None:
            return False
        if held is not None and held.item.spec.damage > 0:
            return False
        if not self._can_use(player, inp.target):
            return False
        mob_id = mob_at(self.mobs, inp.target, self.config.tile_size)
        if mob_id is None:
            return False
        mob = self.mobs[mob_id]
        tuning = self.config.player
        rate = self.config.tick_rate
        if player.use_cooldown >= round(tuning.punch_seconds * rate):
            player.use_cooldown = 0
            self._jab(player, inp.target)
            # A creature that was just punched shrugs the blow off.
            if self.ticks >= mob.punch_free_at:
                mob.punch_free_at = self.ticks + round(
                    tuning.punch_grace_seconds * rate
                )
                if mob.hit(HAND_DAMAGE, player.body.center[0]):
                    self._mob_died(mob_id, player)
        return True

    def _jab(self, player: Player, target: tuple[int, int]) -> None:
        """Show a punch at a tile: the arm jabs, with what is in the hand."""
        held = player.inventory.held
        player.start_swing(
            None if held is None else held.item,
            (target[0] + 0.5) * self.config.tile_size,
            punch=True,
        )

    def _use_plain_item(
        self, player: Player, item: ItemDef, inp: TickInput
    ) -> None:
        """Punch with a held item that is no tool, or build with it."""
        self._work_by_hand(player, inp)
        if item.spec.fishes:
            self._fish(player, item, inp)
            return
        if item.spec.summons is not None:
            self._summon(player, item, inp)
            return
        if not inp.place or inp.target is None:
            return
        if self._can_use(player, inp.target):
            self._use_on_tile(player, item, inp.target)

    def _use_on_tile(
        self, player: Player, item: ItemDef, target: tuple[int, int]
    ) -> None:
        """Do what a plain held item does to a tile in reach."""
        spec = item.spec
        if spec.shears:
            self._shear(player, item, target)
        elif spec.feeds:
            self._feed(player, item, target)
        elif spec.tills:
            self._till(player, item, target)
        elif spec.fertilizes:
            self._fertilize(player, item, target)
        elif spec.milks is not None and self._milk(player, item, target):
            pass
        elif spec.scoops is not None or spec.scoops_into:
            self._scoop(player, item, target)
        elif spec.places_wall is not None:
            self._place_wall(player, item, target)
        elif spec.places is not None:
            self._place_held(player, item, target)

    def _cook(self, player: Player, inp: TickInput) -> bool:
        """Cook the held raw food on the campfire under the cursor.

        Returns:
            bool: Whether the held item was cooked.

        """
        held = player.inventory.held
        if held is None or not inp.place or inp.target is None:
            return False
        block = self.content.blocks.get(self.tilemap.get(*inp.target))
        smelt = self.content.smelting.get(held.item.name)
        if block is None or not block.spec.cooks or smelt is None:
            return False
        if not self.content.items[smelt.result.item].spec.food:
            return False
        if player.use_cooldown < COOK_TICKS or not self._can_use(
            player, inp.target
        ):
            return False
        player.start_swing(
            held.item, (inp.target[0] + 0.5) * self.config.tile_size
        )
        player.inventory.consume_held()
        player.use_cooldown = 0
        self._hand_over(player, smelt.result.item)
        return True

    def _drink(self, player: Player, held: ItemStack, inp: TickInput) -> None:
        """Drink the held potion: it gives its effect and leaves the bottle.

        One that would not strengthen or lengthen the effect running is not
        drunk, so it is not wasted.
        """
        spec = held.item.spec
        if (
            spec.effect is None
            or not inp.use
            or player.use_cooldown < spec.use_time
        ):
            return
        ticks = spec.effect_seconds * self.config.tick_rate
        effects = player.vitals.effects
        # A potion that would only repeat or weaken what runs is kept.
        if not effects.apply(
            spec.effect, ticks, spec.effect_strength, MIN_POTION_GAIN
        ):
            player.use_cooldown = 0
            return
        player.start_consuming(held.item)
        player.inventory.consume_held()
        player.use_cooldown = 0
        self._hand_over(player, spec.becomes, leftover=True)

    def _use_tool_or_food(self, player: Player, inp: TickInput) -> None:
        held = player.inventory.held
        if held is not None and held.item.spec.effect is not None:
            if self._hand_can_break(player, inp):
                self._work_by_hand(player, inp)
            else:
                self._drink(player, held, inp)
            return
        if (
            held is not None
            and held.item.spec.food
            and held.item.spec.places is not None
            and inp.place
        ):
            self._use_plain_item(player, held.item, inp)  # a potato plants
            return
        if held is None or held.item.spec.food:
            self._use_by_hand(player, inp)
            return
        if not held.item.is_tool:
            self._use_plain_item(player, held.item, inp)
            return
        if (
            inp.target is not None
            and player.use_cooldown >= held.item.spec.use_time
            and self._can_use(player, inp.target)
        ):
            self._use_tool(player, held.item, inp, inp.target)

    def _use_tool(
        self,
        player: Player,
        item: ItemDef,
        inp: TickInput,
        target: tuple[int, int],
    ) -> None:
        """Swing a tool at a tile in reach, or place it if it places."""
        if swing_tool(player, inp, self.tilemap, self.config.tile_size):
            if player.swing is not None:
                player.swing.target = target  # it lands later in the swing

        elif inp.place and item.spec.places is not None:
            self._place_held(player, item, target)

    def _hammer(
        self, player: Player, item: ItemDef, target: tuple[int, int]
    ) -> bool:
        """Break the wall behind a tile with a hammer; it drops its item.

        Returns:
            bool: Whether there was a wall to break.

        """
        wall = self.tilemap.blocks.wall(
            hammer_hit(self.tilemap, *target, item)
        )
        if wall is None:
            return False
        self.drop(ItemStack(self.content.items[wall.spec.drop]), target)
        self._wear_tool(player)
        return True

    def _place_wall(
        self, player: Player, item: ItemDef, target: tuple[int, int]
    ) -> None:
        """Put the held item's wall behind a tile, if it can go there."""
        if item.spec.places_wall is None:
            return
        x, y = target
        if not can_place_wall(self.tilemap, x, y):
            return
        wall = self.tilemap.blocks.wall_id_of(item.spec.places_wall)
        self.tilemap.set_wall(x, y, wall)
        player.start_swing(item, (x + 0.5) * self.config.tile_size)
        player.inventory.consume_held()
        player.use_cooldown = 0
        self._hand_over(player, item.spec.becomes, leftover=True)

    def _tame_or_breed(
        self, player: Player, item: ItemDef, inp: TickInput
    ) -> bool:
        """Tame or breed the creature under the cursor with the held food.

        Returns:
            bool: Whether a creature took it.

        """
        if not (item.spec.tames or item.name in BREED_FOODS):
            return False
        if not inp.place or inp.target is None:
            return False
        if not self._can_use(player, inp.target):
            return False
        return self._tame(player, item, inp.target) or self._breed(
            player, item, inp.target
        )

    def _use_by_hand(self, player: Player, inp: TickInput) -> None:
        """Eat the held food, or pick up a plant with an empty hand."""
        held = player.inventory.held
        if held is None:
            if not self._sit_pet(player, inp):
                self._pick_by_hand(player, inp)
            self._punch(player, inp)
        elif self._tame_or_breed(player, held.item, inp):
            return
        elif self._hand_can_break(player, inp):
            self._work_by_hand(player, inp)  # a full hand still picks too
        elif (
            inp.use
            and player.use_cooldown >= held.item.spec.use_time
            and player.vitals.eat(held.item.spec.food)
        ):
            player.start_consuming(held.item)
            player.inventory.consume_held()
            player.use_cooldown = 0
            self._hand_over(player, held.item.spec.becomes, leftover=True)
            self.achieve(player, TriggerKind.EAT, held.item.name)

    def _fish(self, player: Player, item: ItemDef, inp: TickInput) -> None:
        """Hang a line in the water; a fish bites after a while."""
        target = inp.target
        if (
            not inp.place
            or target is None
            or not self._can_use(player, target)
            or self.tilemap.get(*target) != self.content.blocks.id_of("water")
        ):
            player.fishing = 0
            return
        if player.fishing == 0:
            low, high = FISH_WAIT
            ticks = self.config.tick_rate
            player.bite = int(self.rng.integers(low * ticks, high * ticks))
            if self.sky.now(self.clock, ticks).rain > 0:
                player.bite = int(player.bite * RAIN_BITE)
            player.start_swing(item, (target[0] + 0.5) * self.config.tile_size)
        player.fishing += 1
        if player.fishing < player.bite:
            return
        player.fishing = 0
        player.use_cooldown = 0
        self._hand_over(player, self._catch())

    def _sheep_at(self, target: tuple[int, int], *, shorn: bool) -> Mob | None:
        """Find a sheep in a tile whose wool is gone (`shorn`) or grown.

        Returns:
            Mob | None: The sheep, or `None`.

        """
        size = self.config.tile_size
        spot = Rect(target[0] * size, target[1] * size, size, size)
        return next(
            (
                mob
                for mob in self.mobs.values()
                if mob.kind.name == "sheep"
                and bool(mob.fleece) == shorn
                and mob.body.rect.collides(spot)
            ),
            None,
        )

    def _shear(
        self, player: Player, item: ItemDef, target: tuple[int, int]
    ) -> None:
        """Take the wool of a sheep at a tile; it grows back in a while."""
        if player.use_cooldown < item.spec.use_time:
            return
        size = self.config.tile_size
        sheep = self._sheep_at(target, shorn=False)
        if sheep is None:
            return
        sheep.fleece = SHEAR_REGROW * self.config.tick_rate
        player.start_swing(item, (target[0] + 0.5) * size)
        player.use_cooldown = 0
        where = (int(sheep.body.center[0] // size), int(sheep.body.y // size))
        self.drop(ItemStack(self.content.items["cloth"], 2), where)
        self._wear_tool(player)

    def _till(
        self, player: Player, item: ItemDef, target: tuple[int, int]
    ) -> None:
        """Turn the dirt or grass at a tile into farmland."""
        if player.use_cooldown < item.spec.use_time:
            return
        x, y = target
        blocks = self.content.blocks
        block = blocks.get(self.tilemap.get(x, y))
        if (
            block is None
            or block.name not in TILLABLE
            or self.tilemap.is_solid(x, y - 1)
        ):
            return
        self.tilemap.set(x, y, blocks.id_of("farmland"))
        player.start_swing(item, (x + 0.5) * self.config.tile_size)
        player.use_cooldown = 0
        self._wear_tool(player)

    def _feed(
        self, player: Player, item: ItemDef, target: tuple[int, int]
    ) -> None:
        """Feed a shorn sheep at a tile, so its wool grows back at once."""
        if player.use_cooldown < item.spec.use_time:
            return
        sheep = self._sheep_at(target, shorn=True)
        if sheep is None:
            self._breed(player, item, target)
            return
        sheep.fleece = 0
        player.start_swing(item, (target[0] + 0.5) * self.config.tile_size)
        player.inventory.consume_held()
        player.use_cooldown = 0

    def _tame(
        self, player: Player, item: ItemDef, target: tuple[int, int]
    ) -> bool:
        """Win over a wild wolf at a tile with held food, or feed a hurt pet.

        Returns:
            bool: Whether a wolf was tamed.

        """
        if player.use_cooldown < item.spec.use_time:
            return False
        size = self.config.tile_size
        spot = Rect(target[0] * size, target[1] * size, size, size)
        wolf = next(
            (
                mob
                for mob in self.mobs.values()
                if mob.kind.name == "wolf"
                and (not mob.tamed or mob.health < mob.kind.health)
                and mob.body.rect.collides(spot)
            ),
            None,
        )
        if wolf is None:
            return False
        if not wolf.tamed:
            self.announcements.append(
                f"{player.name or "A player"} tamed a wolf"
            )
            self.achieve(player, TriggerKind.TAME, "wolf")
        wolf.tamed = True
        wolf.health = min(wolf.kind.health, wolf.health + PET_HEAL)
        player.start_swing(item, (target[0] + 0.5) * size)
        player.inventory.consume_held()
        player.use_cooldown = 0
        return True

    def _sit_pet(self, player: Player, inp: TickInput) -> bool:
        """Tell the tamed wolf under the cursor to sit, or to follow again.

        Returns:
            bool: Whether a pet was clicked.

        """
        if (
            not inp.place
            or inp.target is None
            or player.use_cooldown < PET_SIT_WAIT
            or not self._can_use(player, inp.target)
        ):
            return False
        size = self.config.tile_size
        x, y = inp.target
        spot = Rect(x * size, y * size, size, size)
        pet = next(
            (
                mob
                for mob in self.mobs.values()
                if mob.tamed and mob.body.rect.collides(spot)
            ),
            None,
        )
        if pet is None:
            return False
        pet.sitting = not pet.sitting
        player.use_cooldown = 0
        return True

    def _breed(
        self, player: Player, item: ItemDef, target: tuple[int, int]
    ) -> bool:
        """Put the adult at a tile in the mood to breed with held food.

        Returns:
            bool: Whether it was fed.

        """
        if player.use_cooldown < item.spec.use_time:
            return False
        size = self.config.tile_size
        spot = Rect(target[0] * size, target[1] * size, size, size)
        parent = next(
            (
                mob
                for mob in self.mobs.values()
                if mob.kind.breed_item == item.name
                and not mob.baby
                and not mob.love
                and not mob.breed_wait
                and (mob.tamed or mob.kind.timid)
                and mob.body.rect.collides(spot)
            ),
            None,
        )
        if parent is None:
            return False
        parent.love = LOVE_TICKS
        player.start_swing(item, (target[0] + 0.5) * size)
        player.inventory.consume_held()
        player.use_cooldown = 0
        return True

    def _tick_breeding(self) -> None:
        """Let two adults in the mood close together have a baby."""
        size = self.config.tile_size
        lovers = [m for m in self.mobs.values() if m.love and not m.baby]
        for first in lovers:
            for second in lovers:
                if (
                    first is second
                    or not first.love
                    or not second.love
                    or first.kind is not second.kind
                    or math.dist(first.body.center, second.body.center)
                    > BREED_REACH * size
                ):
                    continue
                first.love = second.love = 0
                herd = sum(m.kind is first.kind for m in self.mobs.values())
                if herd >= HERD_LIMIT:
                    continue
                first.breed_wait = second.breed_wait = BREED_WAIT
                baby = Mob(first.kind, (first.body.x, first.body.y))
                baby.make_baby()
                baby.tamed = first.tamed
                self.mobs[self._next_mob] = baby
                self._next_mob += 1

    def _fertilize(
        self, player: Player, item: ItemDef, target: tuple[int, int]
    ) -> None:
        """Spend one held fertilizer to bring on the plant at a tile."""
        if player.use_cooldown < item.spec.use_time:
            return
        if (
            not self._grow_up(target)
            and not self.garden.fertilize(*target)
            and not self._bloom(target)
        ):
            return
        player.start_swing(item, (target[0] + 0.5) * self.config.tile_size)
        player.inventory.consume_held()
        player.use_cooldown = 0

    def _grow_up(self, target: tuple[int, int]) -> bool:
        """Bring a baby animal at a tile to adulthood at once.

        Returns:
            bool: Whether there was a baby to grow.

        """
        size = self.config.tile_size
        spot = Rect(target[0] * size, target[1] * size, size, size)
        baby = next(
            (
                mob
                for mob in self.mobs.values()
                if mob.baby and mob.body.rect.collides(spot)
            ),
            None,
        )
        if baby is None:
            return False
        baby.baby = 1  # the next tick grows it
        return True

    def _bloom(self, target: tuple[int, int]) -> bool:
        """Scatter flowers and tall grass over grass around a tile.

        Returns:
            bool: Whether the tile was bare grass, so something grew.

        """
        blocks = self.content.blocks
        grass = blocks.id_of("grass")
        x0, y0 = target
        if self.tilemap.get(x0, y0) != grass or self.tilemap.get(x0, y0 - 1):
            return False
        for x in range(x0 - BLOOM_REACH, x0 + BLOOM_REACH + 1):
            bare = (
                self.tilemap.get(x, y0) == grass
                and self.tilemap.get(x, y0 - 1) == AIR
            )
            if bare and (x == x0 or self.rng.random() < BLOOM_CHANCE):
                name = BLOOMS[int(self.rng.integers(len(BLOOMS)))]
                self.tilemap.set(x, y0 - 1, blocks.id_of(name))
        return True

    def _milk(
        self, player: Player, item: ItemDef, target: tuple[int, int]
    ) -> bool:
        """Fill a held bucket with milk from a grown cow or goat at a tile.

        Returns:
            bool: Whether an animal gave milk.

        """
        if player.use_cooldown < item.spec.use_time or item.spec.milks is None:
            return False
        size = self.config.tile_size
        spot = Rect(target[0] * size, target[1] * size, size, size)
        cow = next(
            (
                mob
                for mob in self.mobs.values()
                if mob.kind.name in MILKERS
                and not mob.baby
                and not mob.fleece
                and mob.body.rect.collides(spot)
            ),
            None,
        )
        if cow is None:
            return False
        cow.fleece = MILK_REGROW * self.config.tick_rate
        player.start_swing(item, (target[0] + 0.5) * size)
        player.inventory.consume_held()
        player.use_cooldown = 0
        self._hand_over(player, item.spec.milks)
        return True

    def _scoop(
        self, player: Player, item: ItemDef, target: tuple[int, int]
    ) -> None:
        """Pick up the block an item scoops, like a bucket taking water."""
        spec = item.spec
        if player.use_cooldown < spec.use_time:
            return
        x, y = target
        blocks = self.content.blocks
        results = dict(spec.scoops_into)
        if spec.scoops is not None and spec.becomes is not None:
            results[spec.scoops] = spec.becomes
        block = blocks.get(self.tilemap.get(x, y))
        result = None if block is None else results.get(block.name)
        if result is None:
            return
        if not spec.sips:
            self.tilemap.set(x, y, AIR)
            self.fluids.wake(x, y)
        player.start_swing(item, (x + 0.5) * self.config.tile_size)
        player.inventory.consume_held()
        player.use_cooldown = 0
        self._hand_over(player, result)

    def _catch(self) -> str:
        """Pick what a bite brings up: nearly always a fish.

        Returns:
            str: The item's name.

        """
        rng = self._fish_rng
        if rng.random() < FISH_TREASURE_CHANCE:
            return FISH_TREASURE[int(rng.integers(len(FISH_TREASURE)))]
        return "raw_fish"

    def _hand_over(
        self, player: Player, name: str | None, *, leftover: bool = False
    ) -> None:
        """Give a player an item, or drop it if there is no room.

        A `leftover` (the empty bucket of a poured one) is not handed to
        those whose items never run out: what they used up is still there.
        """
        if name is None:
            return
        inventory = player.inventory
        if leftover and inventory.endless:
            return
        # What was just used up leaves its place to its leftover (an empty
        # bucket, a bowl), so it does not jump to the first free slot.
        if (
            inventory.cursor is None
            and inventory.slots[inventory.selected] is None
        ):
            inventory.slots[inventory.selected] = ItemStack(
                self.content.items[name]
            )
            return
        left = inventory.add(ItemStack(self.content.items[name]))
        if left is not None:
            size = self.config.tile_size
            self.drop(
                left,
                (
                    int(player.body.center[0] // size),
                    int(player.body.center[1] // size),
                ),
                player,
            )

    def _placed_variant(self, block: BlockDef, x: int, y: int) -> int:
        """Pick the texture of a block being put at a tile.

        Returns:
            int: The variant: by what holds it for torches and crystals,
            the surface for water, otherwise random.

        """
        if block.spec.mounts:
            return mount_variant(self.tilemap, x, y)
        if block.spec.clings:
            return cling_variant(self.tilemap, x, y) or CLING_STANDING
        if block.spec.liquid:
            return int(self.tilemap.get(x, y - 1) == AIR)
        variants = len(block.spec.textures)
        return int(self.rng.integers(variants)) if variants > 1 else 0

    def _place_held(
        self, player: Player, item: ItemDef, target: tuple[int, int]
    ) -> None:
        """Build the held item's block at a tile, if it can go there.

        A block with several textures gets one of them at random.
        """
        if item.spec.places is None:
            return
        x, y = target
        size = self.config.tile_size
        block = self.content.blocks.by_name(item.spec.places)
        if block.spec.bed_partner is not None:
            self._place_bed(player, item, target, block)
            return
        tile = Rect(x * size, y * size, size, size)
        if any(
            other.body.rect.collides(tile) for other in self.players.values()
        ) or not can_place(self.tilemap, x, y, block):
            return
        # A solid block is not built into a creature: it would be left
        # stuck, half inside the block.
        if block.spec.solid and any(
            mob.body.rect.collides(tile) for mob in self.mobs.values()
        ):
            return
        if block.spec.liquid and self.tilemap.get(x, y) != AIR:
            return
        self.tilemap.set(x, y, block.id, self._placed_variant(block, x, y))
        if block.spec.solid:
            self._lift_items(tile)
        if block.spec.sign:
            for pid, who in self.players.items():
                if who is player:
                    self.new_signs.append((pid, (x, y)))
        self.garden.plant(x, y)
        self._loose.add((x, y))
        self.fluids.wake(x, y)
        player.start_swing(item, (x + 0.5) * size)
        player.inventory.consume_held()
        player.use_cooldown = 0
        self._hand_over(player, item.spec.becomes, leftover=True)
        self.achieve(player, TriggerKind.PLACE, block.name)

    def _lift_items(self, tile: Rect) -> None:
        """Set dropped items that a new solid block covers on top of it."""
        for floating in self.floating_items:
            body = floating.body
            if body.rect.collides(tile):
                body.y = tile.y - body.h
                body.vy = 0.0

    def _place_bed(
        self,
        player: Player,
        item: ItemDef,
        target: tuple[int, int],
        block: BlockDef,
    ) -> None:
        """Lay a two tile bed.

        The foot goes at the target, the head beyond it in the direction
        the player faces. Both tiles need free, solid ground below.
        """
        x, y = target
        size = self.config.tile_size
        step = -1 if player.facing_left else 1
        first, second = (x, x + step) if step > 0 else (x + step, x)
        left = block if block.spec.bed_side > 0 else None
        left = left or self.content.blocks.by_name(
            block.spec.bed_partner or ""
        )
        right = self.content.blocks.by_name(left.spec.bed_partner or "")
        tiles = Rect(first * size, y * size, 2 * size, size)
        if any(
            other.body.rect.collides(tiles) for other in self.players.values()
        ) or not all(
            self.tilemap.get(tx, y) == AIR and self.tilemap.is_solid(tx, y + 1)
            for tx in (first, second)
        ):
            return
        head_left = step < 0
        self.tilemap.set(first, y, left.id, 1 if head_left else 0)
        self.tilemap.set(second, y, right.id, 0 if head_left else 1)
        player.start_swing(item, (x + 0.5) * size)
        player.inventory.consume_held()
        player.use_cooldown = 0
        self.achieve(player, TriggerKind.PLACE, left.name)

    def _trait_of(self, item: ItemDef | None) -> TraitSpec | None:
        """Find the trait of an item's material.

        Returns:
            TraitSpec | None: The trait, or None for gear without one.

        """
        if item is None or item.spec.tier is None:
            return None
        return self.content.items.traits.get(item.spec.tier)

    def _wear_tool(self, player: Player, uses: int = 1) -> None:
        """Use up `uses` uses of the held tool; it breaks when they run out.

        Creative players never wear a tool.
        """
        inventory = player.inventory
        stack = inventory.held
        if inventory.endless or stack is None or stack.item.spec.uses is None:
            return
        trait = self._trait_of(stack.item)
        # Tungsten sometimes spares a use.
        if (
            trait is not None
            and trait.spare_chance
            and (self.rng.random() < trait.spare_chance)
        ):
            return
        stack.wear += uses
        if stack.wear >= stack.item.spec.uses:
            if inventory.cursor is stack:
                inventory.cursor = None
            else:
                inventory.slots[inventory.selected] = None
            who = player.name or "A player"
            self.announcements.append(f"{who}'s {stack.item.spec.name} broke")

    def _hand_can_break(self, player: Player, inp: TickInput) -> bool:
        """Whether the cursor is on a block that bare hands can work on.

        Returns:
            bool: `True` if using now breaks it rather than eating.

        """
        if not inp.use or inp.target is None:
            return False
        if not self._can_use(player, inp.target):
            return False
        block = self.tilemap.blocks.get(self.tilemap.get(*inp.target))
        if block is None:
            return False
        trim = block.spec.trim
        return (
            block.spec.hand_power > 0
            or (trim is not None and trim.hand_power > 0)
            or (block.spec.hand_pickup and block.spec.drop is not None)
        )

    def _work_by_hand(self, player: Player, inp: TickInput) -> None:
        """Do what an empty hand would do to the tile under the cursor.

        Whatever is held, picking flowers and breaking soft blocks still
        works: holding something never makes the hand worse.
        """
        if not self._pick_by_hand(player, inp):
            self._punch(player, inp)

    def _hit_by_hand(
        self,
        player: Player,
        target: tuple[int, int],
        swing: int,
    ) -> None:
        """Let a tool that does not suit the block work like a bare hand.

        The swing has already started, so the hand's own wait is skipped.
        The tool's slower swing (`swing` ticks) is made up for by stronger
        blows, so it is never slower than punching.
        """
        if self._pick_by_hand(player, TickInput(use=True, target=target)):
            return
        x, y = target
        hit = hand_hit(self.tilemap, x, y, swing)
        if hit.result is HitResult.BROKEN and hit.block is not None:
            self._broken(hit.block, (x, y))
            self.achieve(player, TriggerKind.BREAK, hit.block.name)
        elif hit.result is HitResult.TRIMMED and hit.block is not None:
            self._drop_extras(hit.block, (x, y))

    def _smash(self, player: Player, target: tuple[int, int]) -> bool:
        """Break any block at once, as a creative player does.

        Returns:
            bool: Whether the game is creative, so the blow is done.

        """
        if not self.creative:
            return False
        block = self.content.blocks.get(self.tilemap.get(*target))
        if block is None or block.spec.liquid or block.spec.unbreakable:
            return True
        self.tilemap.set(*target, AIR)
        self._broken(block, target)
        self.achieve(player, TriggerKind.BREAK, block.name)
        return True

    def _punch(self, player: Player, inp: TickInput) -> None:
        """Break a soft block, like leaves, with an empty hand.

        Whoever wields a weapon breaks nothing.
        """
        if not inp.use or inp.target is None or wields_weapon(player):
            return
        wait = SMASH_TICKS if self.creative else HAND_USE_TICKS
        if player.use_cooldown < wait:
            return
        if not self._can_use(player, inp.target):
            return
        before = self.tilemap.get(*inp.target)
        if self._smash(player, inp.target):
            if self.tilemap.get(*inp.target) != before:
                player.use_cooldown = 0  # only a smashed block costs the wait
                self._jab(player, inp.target)
            return
        x, y = inp.target
        hit = hand_hit(self.tilemap, x, y)
        if hit.result is HitResult.WRONG_TOOL or hit.block is None:
            return
        player.use_cooldown = 0
        self._jab(player, inp.target)
        if hit.result is HitResult.BROKEN:
            self._broken(hit.block, (x, y))
            self.achieve(player, TriggerKind.BREAK, hit.block.name)
        elif hit.result is HitResult.TRIMMED:
            self._drop_extras(hit.block, (x, y))

    def _pick_by_hand(self, player: Player, inp: TickInput) -> bool:
        """Take a block that a hand picks up whole, like a sapling.

        Returns:
            bool: Whether one was taken.

        """
        if not inp.use or inp.target is None or wields_weapon(player):
            return False
        block = self.content.blocks.get(self.tilemap.get(*inp.target))
        if (
            block is None
            or not block.spec.hand_pickup
            or block.spec.drop is None
            or not self._can_use(player, inp.target)
        ):
            return False
        self.tilemap.set(*inp.target, AIR)
        self.drop(ItemStack(self.content.items[block.spec.drop]), inp.target)
        self.achieve(player, TriggerKind.BREAK, block.name)
        if player.swing is None:
            self._jab(player, inp.target)
        return True

    def _replacement(self, block: BlockDef) -> str | None:
        """Roll the chance drops that stand in for a block's own drop.

        Returns:
            str | None: The item that drops instead, or `None`.

        """
        for extra in block.spec.extra_drops:
            if extra.instead and self.rng.random() < extra.chance:
                return extra.item
        return None

    def _drop_extras(self, block: BlockDef, tile: tuple[int, int]) -> None:
        """Roll the block's chance drops, like sticks from leaves."""
        for extra in block.spec.extra_drops:
            if extra.instead:
                continue
            if self.rng.random() >= extra.chance:
                continue
            amount = int(
                self.rng.integers(extra.min_amount, extra.max_amount + 1)
            )
            self.drop(ItemStack(self.content.items[extra.item], amount), tile)

    def _unmount(self, tile: tuple[int, int]) -> None:
        """Knock off what was left with nothing to hold it by a lost block.

        Torches, crystals, ladders, and blocks that stand on the block
        below (signs, doors, beds, campfires) come off and drop as items;
        what hung on them in turn is looked at too.
        """
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            x, y = tile[0] + dx, tile[1] + dy
            block = self.content.blocks.get(self.tilemap.get(x, y))
            if block is None or self._held(block, x, y):
                continue
            self.tilemap.set(x, y, AIR)
            self._broken(block, (x, y))

    def _held(self, block: BlockDef, x: int, y: int) -> bool:
        """Whether a block that hangs on or stands on others still has them.

        Returns:
            bool: True for blocks that need nothing, or have it still.

        """
        spec = block.spec
        if spec.clings:
            return cling_held(
                self.tilemap, x, y, self.tilemap.get_variant(x, y)
            )
        if spec.mounts:
            return mount_held(self.tilemap, x, y)
        if spec.stands:
            return stands_held(self.tilemap, x, y)
        if spec.climbable:
            return ladder_held(self.tilemap, x, y)
        return True

    def _look_above(self, block: BlockDef, tile: tuple[int, int]) -> None:
        """Have what stood on a broken block looked at: it may need to fall.

        A trunk left over a block that was no log is brought down if it has
        nothing under it; cutting a log out of a trunk spares the ones above.
        """
        above = (tile[0], tile[1] - 1)
        self._loose.add(above)
        if block.spec.tree is not TreePart.TRUNK:
            self._ungrounded.add(above)

    def _broken_bed(self, block: BlockDef, tile: tuple[int, int]) -> None:
        """Take the other half of a broken bed with it, and the homes on it.

        A broken bed is no home: the map should not keep marking it.
        """
        partner = block.spec.bed_partner
        if partner is None:
            return
        other = (tile[0] + block.spec.bed_side, tile[1])
        if self.tilemap.get(*other) == self.content.blocks.id_of(partner):
            self.tilemap.set(*other, AIR)
        for who in self.players.values():
            if who.inventory.home in {tile, other}:
                who.inventory.home = None

    def _broken(  # ruff: ignore[complex-structure]
        self,
        block: BlockDef,
        tile: tuple[int, int],
    ) -> int:
        """Drop what a broken block leaves, and fell a tree above it.

        Every felled log drops where it was, so the whole tree comes down.
        Felled leaves and leafy logs roll their chance drops there too.

        Returns:
            int: How many more logs came down with it, which wear the tool
            that did it. Leaves do not count.

        """
        self._look_above(block, tile)
        self.fluids.wake(*tile)
        if block.spec.sign and self.signs.pop(tile, ""):
            self.sign_changes.append((*tile, ""))
        self._unmount(tile)
        swap = self._replacement(block)
        if swap is not None:
            self.drop(ItemStack(self.content.items[swap]), tile)
        elif block.spec.drop is not None:
            self.drop(ItemStack(self.content.items[block.spec.drop]), tile)
        if block.spec.container is not None:
            chest = self.chests.pop(tile, None)
            if chest is None and block.spec.loot:
                chest = self._new_chest(block, tile)
            self.furnaces.pop(tile, None)
            for stack in chest or ():
                if stack is not None:
                    self.drop(stack, tile)
        self._drop_extras(block, tile)
        self._broken_bed(block, tile)
        if (
            self.tilemap.get(*tile) != AIR
            or block.spec.tree is not TreePart.TRUNK
        ):
            return 0
        logs = 0
        for felled, where in fell_tree(self.tilemap, *tile):
            drop = log_of(self.tilemap.blocks, felled)
            if drop is not None:
                self.drop(ItemStack(self.content.items[drop]), where)
            self._drop_extras(felled, where)
            logs += felled.spec.tree is TreePart.TRUNK
        return logs

    def _plant_lost(self, block: BlockDef, tile: tuple[int, int]) -> None:
        """Drop what a plant leaves when it loses its ground."""
        self._broken(block, tile)

    def _nearest_player(self, pos: tuple[float, float]) -> Player | None:
        """Find the player closest to a spot.

        Returns:
            Player | None: The player, or None with nobody there.

        """
        return min(
            self.players.values(),
            key=lambda p: math.dist(p.body.center, pos),
            default=None,
        )

    def _magnet_of(self, floating: FloatingItem) -> Player | None:
        """Find the player whose magnet pulls an item this tick.

        Returns:
            Player | None: The nearest player in range who sees the item and
            has room for it, leaving out the one it still keeps clear of.
            None when nobody pulls it.

        """
        config = self.config.floating_item
        if floating.age < config.pickup_delay:
            return None
        size = self.config.tile_size
        near = sorted(
            (
                player
                for player in self.players.values()
                if floating.in_reach(
                    player.body.center, size, config.magnet_range
                )
                and not floating.ignores(player, config.owner_delay)
            ),
            key=lambda player: math.dist(
                player.body.center, floating.body.center
            ),
        )
        return next(
            (
                player
                for player in near
                if player.inventory.room_for(floating.stack.item)
                and self._sees_item(player, floating)
            ),
            None,
        )

    def _sees_item(self, player: Player, floating: FloatingItem) -> bool:
        """Tell whether nothing solid lies between a player and an item.

        The magnet does not reach through walls into another cave.

        Returns:
            bool: True with a clear line from the player's eye to the tile
            the item's middle is in, or from the item's middle to a tile the
            player stands in. The first looks over a step, the second up out
            of a pit at the player's feet.

        """
        size = self.config.tile_size
        cx, cy = floating.body.center
        tile = (math.floor(cx / size), math.floor(cy / size))
        return line_of_sight(
            self.tilemap, eye_of(player.body), tile, size
        ) or rect_in_sight(
            self.tilemap, floating.body.center, player.body.rect, size
        )

    def _tick_floating_items(self) -> None:
        remaining: list[FloatingItem] = []
        for floating in self.floating_items:
            magnet = self._magnet_of(floating)
            floating.tick(
                self.tilemap,
                self.config.tile_size,
                self.config.floating_item,
                magnet.body.center if magnet else None,
                (magnet.body.vx, magnet.body.vy) if magnet else (0.0, 0.0),
            )
            floating.age += 1
            if (
                floating.body.y > self.void_y
                or floating.age > ITEM_LIFETIME * self.config.tick_rate
                or (not floating.pulled and self._burns(floating))
                or self._pick_up(floating)
            ):
                continue
            remaining.append(floating)
        self.floating_items = remaining
        if not self.ticks % MERGE_EVERY:
            self._merge_items()

    def _merge_items(self) -> None:
        """Fold dropped stacks of one item that lie close together into one."""
        by_item: dict[str, list[FloatingItem]] = {}
        for floating in self.floating_items:
            if floating.age >= self.config.floating_item.pickup_delay:
                by_item.setdefault(floating.stack.item.name, []).append(
                    floating
                )
        gone: set[int] = set()
        for stacks in by_item.values():
            for i, keep in enumerate(stacks):
                if id(keep) in gone:
                    continue
                room = keep.stack.item.spec.max_stack - keep.stack.amount
                for other in stacks[i + 1 :]:
                    if id(other) in gone or other.stack.amount > room:
                        continue
                    near = (
                        abs(keep.body.x - other.body.x) <= MERGE_REACH
                        and abs(keep.body.y - other.body.y) <= MERGE_REACH
                    )
                    if near:
                        keep.stack.amount += other.stack.amount
                        room -= other.stack.amount
                        gone.add(id(other))
        if gone:
            self.floating_items = [
                f for f in self.floating_items if id(f) not in gone
            ]

    def _scorch(self, mob_id: int, mob: Mob) -> bool:
        """Burn a creature that stands in lava, on a beat.

        Returns:
            bool: True when that killed it.

        """
        lava = self.fluids.lava
        if lava is None or mob.kind.fireproof or self.ticks % HAZARD_EVERY:
            return False
        size = self.config.tile_size
        cx, cy = mob.body.center
        if (
            self.tilemap.get(math.floor(cx / size), math.floor(cy / size))
            != lava
        ):
            return False
        if not mob.hit(LAVA_MOB_DAMAGE, cx):
            return False
        self._mob_died(mob_id)
        return True

    def _burns(self, floating: FloatingItem) -> bool:
        """Whether an item has fallen into lava, which destroys it.

        Returns:
            bool: True when it is gone.

        """
        lava = self.fluids.lava
        if lava is None:
            return False
        size = self.config.tile_size
        cx, cy = floating.body.center
        return (
            self.tilemap.get(math.floor(cx / size), math.floor(cy / size))
            == lava
        )

    def _pick_up(self, floating: FloatingItem) -> bool:
        """Give an item to a player it touches or nearly touches.

        Within `pickup_reach` of a player's body the item is taken, unless
        a block lies between them.

        Returns:
            bool: Whether all of it was picked up.

        """
        config = self.config.floating_item
        if floating.age < config.pickup_delay:
            return False
        rect = floating.body.rect
        reach = config.pickup_reach * self.config.tile_size
        for player in self.players.values():
            body = player.body.rect
            if (
                not floating.ignores(player, config.owner_delay)
                and body.inflated(reach).collides(rect)
                and (rect.collides(body) or self._sees_item(player, floating))
                and player.inventory.add(floating.stack) is None
            ):
                return True
        return False

    def step_player(self, player_id: int, inp: TickInput) -> None:
        """Advance one player by one input: jump, use items, move.

        Servers call this once for every input a client sends, so the
        client can predict its player exactly. See `tick_world`.
        """
        player = self.players[player_id]
        if player.sleeping:
            if inp.jump or inp.move_x:
                self.wake(player)
            return
        if inp.jump:
            player.jump()
        self._use_held_item(player, inp)
        player.tick(
            self.tilemap,
            inp.move_x,
            jump_held=inp.jump_held,
            sprint=can_sprint(player, inp),
        )
        face_target(player, inp, self.config.tile_size)
        # With the input, like a predicting client: a tick without one must
        # not fly the hook the client has not moved.
        fly_hook(player, self.tilemap, self.config.tile_size)
        if player.sprinting:
            player.vitals.exert(SPRINT_HUNGER)
        self._land(player)

    def _land(self, player: Player) -> None:
        """Put back a player who fell out of the world, or hurt one landing."""
        if player.body.y > self.void_y:
            # Nobody dies in a game without harm, but the player is still
            # put back somewhere else and should be told why.
            hurt = not self.setup.mode.invulnerable
            if hurt:
                # Like any death: the death screen says "fed and well".
                player.vitals.restore()
                self._note_death(player)
            self._announce(
                f"{player.name or "A player"} fell out of the world",
                ChatKind.DEATH if hurt else ChatKind.SYSTEM,
            )
            self._respawn(player)
            if hurt:
                self.achieve(player, TriggerKind.DIE)
        elif player.landed_from > SAFE_FALL:
            hurt = int(player.landed_from - SAFE_FALL) * FALL_DAMAGE
            if self._cushioned(player):
                hurt //= CUSHION_DIVISOR
            if not self.hurt_player(player, hurt, "fell from a high place"):
                self.achieve(
                    player, TriggerKind.FALL, amount=player.landed_from
                )

    def _tick_vitals(self) -> None:
        """Let players get hungry; one who starves is back at spawn."""
        immune = self.setup.mode.invulnerable
        rules = self.rules
        for player in self.players.values():
            if player.breath <= 0 and not self.ticks % self.config.tick_rate:
                self.hurt_player(player, DROWN_DAMAGE, "drowned")
            if not self.ticks % HAZARD_EVERY:
                harmful = self._touching(player)
                if harmful is not None:
                    self.hurt_player(
                        player, harmful.spec.hurts, harmful.spec.hurt_cause
                    )
            if not self.ticks % (FIRE_HEAL_SECONDS * self.config.tick_rate):
                self._warm_by_fire(player)
            if player.vitals.tick(
                self.config.tick_rate,
                immune=immune,
                hunger_rate=rules.hunger,
                starves=rules.starves,
            ):
                player.vitals.restore()
                self._note_death(player)
                self._respawn(player)
                self._announce(
                    f"{player.name or "A player"} starved", ChatKind.DEATH
                )
                self.achieve(player, TriggerKind.DIE)

    def _warm_by_fire(self, player: Player) -> None:
        """Mend a fed player a little who sits close to a campfire."""
        vitals = player.vitals
        if vitals.hunger <= 0 or vitals.health >= MAX_HEALTH:
            return
        size = self.config.tile_size
        column = int(player.body.center[0] // size)
        row = int(player.body.center[1] // size)
        blocks = self.tilemap.blocks
        for y in range(row - FIRE_REACH, row + FIRE_REACH + 1):
            for x in range(column - FIRE_REACH, column + FIRE_REACH + 1):
                block = blocks.get(self.tilemap.get(x, y))
                if block is not None and block.spec.cooks:
                    vitals.health += 1
                    return

    def _cushioned(self, player: Player) -> bool:
        """Tell whether a player has landed on a cushioning block like hay.

        Returns:
            bool: Whether a cushioning block is under the feet.

        """
        size = self.config.tile_size
        body = player.body
        row = math.floor((body.y + body.h) / size)
        left = math.floor(body.x / size)
        right = math.floor((body.x + body.w - 1) / size)
        blocks = self.tilemap.blocks
        found = (
            blocks.get(self.tilemap.get(col, row))
            for col in range(left, right + 1)
        )
        return any(b is not None and b.spec.cushion for b in found)

    def _touching(self, player: Player) -> BlockDef | None:
        """Find the most harmful block a player's body touches.

        Returns:
            BlockDef | None: A block that hurts, or `None`.

        """
        size = self.config.tile_size
        body = player.body
        x0, y0 = math.floor(body.x / size), math.floor(body.y / size)
        x1 = math.floor((body.x + body.w - 1) / size)
        y1 = math.floor((body.y + body.h - 1) / size)
        blocks = self.tilemap.blocks
        found = np.unique(self.tilemap.region(x0, y0, x1 + 1, y1 + 1))
        harm = blocks.hurts[found]
        if not harm.any():
            return None
        return blocks.get(int(found[int(np.argmax(harm))]))

    @property
    def clock(self) -> int:
        """Ticks the day and night count: time passed plus any shift."""
        return self.ticks + self.time_offset

    def add_time(self, day_fraction: float) -> None:
        """Skip ahead (or back, but not past day 1) by a share of a day."""
        rate = self.config.tick_rate
        self.time_offset = max(
            -self.ticks,
            self.time_offset + round(day_fraction * DAY_SECONDS * rate),
        )

    def set_time(self, day_phase: float) -> None:
        """Jump to a moment of the day. See `daylight.phase`."""
        rate = self.config.tick_rate
        now = phase(self.clock, rate)
        shift = (day_phase - now) % 1.0
        self.time_offset += round(shift * DAY_SECONDS * rate)

    def hurt_player(self, player: Player, damage: int, cause: str) -> bool:
        """Take health from a player. At zero it respawns, fed.

        Admins and creative players cannot be hurt, nor can a player who
        has only just respawned.

        Returns:
            bool: True if the player died of it.

        """
        if self.setup.mode.invulnerable or player.spawn_shield > 0:
            return False
        player.vitals.health -= player.inventory.soften(damage)
        self.wake(player)
        if player.vitals.health <= 0:
            player.vitals.restore()
            self._note_death(player)
            self._respawn(player)
            self._announce(
                f"{player.name or "A player"} {cause}", ChatKind.DEATH
            )
            self.achieve(player, TriggerKind.DIE)
            return True
        return False

    def _biome_at(self, column: int) -> str | None:
        """Name the biome of a column, if the world has biomes.

        Returns:
            str | None: A biome name, else `None`.

        """
        terrain = self.tilemap.terrain
        if terrain is None:
            return None
        return terrain.biome_names(np.array([column]))[0]

    def _floor_name(self, x: int, y: int) -> str | None:
        """Name the block at a tile, `None` for air.

        Returns:
            str | None: The block's name.

        """
        block = self.tilemap.blocks.get(self.tilemap.get(x, y))
        return None if block is None else block.name

    def _pick_kind(
        self, row: int = 0, biome: str | None = None, floor: str | None = None
    ) -> MobKind:
        if floor == "oak_planks" and self.rng.random() < HAUNTED_SHARE:
            return KINDS["skeleton"]  # mineshafts are haunted
        kinds = list(KINDS.values())
        weights = np.array(
            [
                kind.weight
                if (not kind.deep or row >= kind.deep) and kind.lives_in(biome)
                else 0
                for kind in kinds
            ],
            dtype=float,
        )
        total = weights.sum()
        if total <= 0:
            return KINDS["slime"]  # nothing fits here, so the plainest kind
        return kinds[int(self.rng.choice(len(kinds), p=weights / total))]

    def _seen_by_anyone(self, mob: Mob) -> bool:
        """Tell whether any player could see a creature, margin included.

        Returns:
            bool: True if it lies inside someone's view.

        """
        return self._in_view_of_anyone(mob.body.center)

    def _in_view_of_anyone(self, point: tuple[float, float]) -> bool:
        """Tell whether any player could see a point, margin included.

        Returns:
            bool: True if it lies inside someone's view.

        """
        margin = SPAWN_MARGIN * self.config.tile_size
        cx, cy = point
        for player_id, player in self.players.items():
            width, height = self.views.get(player_id, DEFAULT_VIEW)
            px, py = player.body.center
            if (
                abs(cx - px) < width / 2 + margin
                and abs(cy - py) < height / 2 + margin
            ):
                return True
        return False

    def _room_for(
        self, kind: MobKind, column: int, surface: int, lift: int
    ) -> bool:
        """Tell whether a creature may stand here: unlit and not in rock.

        Returns:
            bool: True if it fits.

        """
        lit = self.tilemap.region(
            column - LIT_SAFE,
            surface - LIT_SAFE,
            column + LIT_SAFE + 1,
            surface + LIT_SAFE + 1,
        )
        if self.tilemap.blocks.light[lit].any():
            return False
        return self._body_fits(kind, column, surface - lift)

    def _body_fits(self, kind: MobKind, column: int, bottom: int) -> bool:
        """Tell whether a creature standing on a column touches no solid.

        It is centred on the column with its feet at the top of row `bottom`.
        A cactus or anything else that hurts to touch is no free space.

        Returns:
            bool: True if the whole body is in free space.

        """
        size = self.config.tile_size
        width, height = kind.size
        left = column * size + (size - width) / 2
        top = bottom * size - height
        x0, x1 = math.floor(left / size), math.floor((left + width - 1) / size)
        y0 = math.floor(top / size)
        blocks = self.tilemap.blocks
        body = self.tilemap.region(x0, y0, x1 + 1, bottom)
        return not (blocks.solid[body].any() or blocks.hurts[body].any())

    def place_of(self, player: Player) -> tuple[str, bool]:
        """Tell where a player is, for the player list.

        Returns:
            tuple[str, bool]: The biome's name (empty in a world without
            biomes) and whether the player is deep underground.

        """
        column = int(player.body.center[0] // self.config.tile_size)
        return (self._biome_at(column) or "", self._in_caves(player.body.y))

    def _in_caves(self, y: float) -> bool:
        """Tell whether a world y is deep enough to be dark by day.

        Returns:
            bool: `True` in the caves of a generated world.

        """
        return (
            self.tilemap.terrain is not None
            and y > self.surface + CAVE_DEPTH * self.config.tile_size
        )

    def _lit_up(self, column: int, row: int) -> bool:
        """Whether a torch, lantern or other lamp lights up a tile.

        Returns:
            bool: `True` if a lamp's radius reaches it.

        """
        blocks = self.tilemap.blocks
        for y in range(row - LAMP_SCAN, row + LAMP_SCAN + 1):
            for x in range(column - LAMP_SCAN, column + LAMP_SCAN + 1):
                block = blocks.get(self.tilemap.get(x, y))
                if (
                    block is not None
                    and block.spec.light > 0
                    and not block.spec.liquid
                    and math.hypot(x - column, y - row) <= block.spec.light
                ):
                    return True
        return False

    def walled_in(self, column: int, surface: int) -> bool:
        """Whether a spawn spot has a wall that players built behind it.

        Natural walls, like the dirt behind a cave, do not count.

        Returns:
            bool: `True` if a built wall is behind the creature's tiles.

        """
        blocks = self.tilemap.blocks
        return any(
            (wall := self.tilemap.get_wall(column, row)) != 0
            and not blocks.wall_natural[wall]
            for row in range(surface - WALLED_ROWS, surface)
        )

    def _spawn_spot(
        self, player_id: int, player: Player
    ) -> tuple[int, int] | None:
        """Pick ground just out of a player's view for a creature to come.

        Returns:
            tuple[int, int] | None: Column and surface row, or `None` if
            there is no dry ground there.

        """
        rng = self.rng
        size = self.config.tile_size
        side = int(rng.choice((-1, 1)))
        half_width = self.views.get(player_id, DEFAULT_VIEW)[0] / 2
        reach = math.ceil(half_width / size) + SPAWN_MARGIN
        column = int(player.body.center[0] // size) + side * (
            reach + int(rng.integers(SPAWN_SPREAD))
        )
        row = int(player.body.center[1] // size)
        surface = self.tilemap.surface_y(
            column, row - SPAWN_SPAN, row + SPAWN_SPAN
        )
        if surface is None:
            return None
        if self.tilemap.blocks.liquid[self.tilemap.get(column, surface - 1)]:
            return None  # nothing is born under water
        return column, surface

    def _spawn_mob(
        self,
        kind: MobKind | None = None,
        *,
        caves_only: bool = False,
        only: int | None = None,
        hidden: bool = True,
    ) -> bool:
        """Try to bring a creature out of the dark near a random player.

        Args:
            kind: What comes; picked by weight if not given.
            caves_only: Pick among the players deep underground.
            only: Bring it near this player alone.
            hidden: Fail if the new creature would be in view.

        Returns:
            bool: Whether one came.

        """
        candidates = [
            entry
            for entry in self.players.items()
            if (not caves_only or self._in_caves(entry[1].body.center[1]))
            and (only is None or entry[0] == only)
        ]
        if not candidates:
            return False
        rng = self.rng
        player_id, player = candidates[int(rng.integers(len(candidates)))]
        if kind is not None and kind.caves:
            return self._spawn_cave_boss(
                kind, player_id, player, hidden=hidden
            )
        spot = self._spawn_spot(player_id, player)
        if spot is None:
            return False
        column, surface = spot
        size = self.config.tile_size
        if kind is None and (
            self._lit_up(column, surface) or self.walled_in(column, surface)
        ):
            return False  # lamps and built walls keep the dark things away
        kind = kind or self._pick_kind(
            surface, self._biome_at(column), self._floor_name(column, surface)
        )
        lift = (
            int(rng.integers(BAT_LIFT[0], BAT_LIFT[1])) if kind.flying else 0
        )
        top = ((surface - lift) * size) - kind.size[1]
        mob = Mob(kind, (column * size + (size - kind.size[0]) / 2, top))
        self._toughen(mob)
        if (hidden and self._seen_by_anyone(mob)) or not self._room_for(
            kind, column, surface, lift
        ):
            return False
        self.mobs[self._next_mob] = mob
        self._next_mob += 1
        return True

    def _spawn_cave_boss(
        self, kind: MobKind, player_id: int, player: Player, *, hidden: bool
    ) -> bool:
        """Bring a boss of the caves into open space near a player.

        The ground-seeking spot of the surface does not fit a cave: the
        topmost rock of a column there is the ceiling, and a boss dropped
        above it would be in stone. It looks at a few random places
        beside the player instead (just out of view when it must come
        unseen), for room for its whole body, and does not mind lamps (it
        comes to the light).

        Returns:
            bool: Whether it came.

        """
        rng = self.rng
        size = self.config.tile_size
        row = int(player.body.center[1] // size)
        centre = int(player.body.center[0] // size)
        near, far = CAVE_BOSS_NEAR, CAVE_BOSS_FAR
        if hidden:
            half_width = self.views.get(player_id, DEFAULT_VIEW)[0] / 2
            near = math.ceil(half_width / size) + SPAWN_MARGIN
            far = near + SPAWN_SPREAD
        for _ in range(CAVE_BOSS_TRIES):
            column = centre + int(rng.choice((-1, 1))) * int(
                rng.integers(near, far + 1)
            )
            bottom = row + int(
                rng.integers(-CAVE_BOSS_ROWS, CAVE_BOSS_ROWS + 1)
            )
            if not self._body_fits(kind, column, bottom):
                continue
            top = bottom * size - kind.size[1]
            mob = Mob(kind, (column * size + (size - kind.size[0]) / 2, top))
            self._toughen(mob)
            if hidden and self._seen_by_anyone(mob):
                continue
            self.mobs[self._next_mob] = mob
            self._next_mob += 1
            return True
        return False

    def _tick_strikes(self) -> None:
        """Let tools that have swung far enough land on their tiles.

        The tile is hurt when the tool comes down, not when the swing
        starts. Putting the tool away, or being out of reach by then,
        spoils the blow.
        """
        for player in self.players.values():
            swing = player.swing
            if (
                swing is None
                or swing.target is None
                or swing.progress < STRIKE_AT
            ):
                continue
            target, swing.target = swing.target, None
            held = player.inventory.held
            if (
                swing.item is None
                or held is None
                or held.item is not swing.item
            ):
                continue
            if self._can_use(player, target):
                self._strike(player, swing.item, target)

    def _strike(
        self,
        player: Player,
        item: ItemDef,
        target: tuple[int, int],
    ) -> None:
        """Hurt a tile with a tool: it breaks, wears or is trimmed.

        A hammer hits the wall behind instead, and a tool that does not
        suit the block (a hammer with no wall to break included) works on it
        like a bare hand. A weapon's swing hurts creatures only.
        """
        if item.is_weapon:
            return
        if HAMMER in item.spec.tool_power and self._hammer(
            player, item, target
        ):
            return
        if self._smash(player, target):
            return
        x, y = target
        hit = hit_tile(self.tilemap, x, y, item)
        if hit.result is HitResult.WRONG_TOOL:
            self._hit_by_hand(player, target, item.spec.use_time)
            return
        if hit.result is HitResult.BROKEN and hit.block is not None:
            felled = self._broken(hit.block, (x, y))
            self.achieve(player, TriggerKind.BREAK, hit.block.name)
            self._wear_tool(player, 1 + felled)
        elif hit.result is HitResult.TRIMMED and hit.block is not None:
            self._drop_extras(hit.block, (x, y))
            self._wear_tool(player)

    def _tick_swings(self) -> None:
        """Hurt the creatures that each swung blade touches.

        Only while the swing is in its active part, and each creature at
        most once per swing.
        """
        size = self.config.tile_size
        for player in self.players.values():
            swing = player.swing
            if swing is None or swing.item is None or swing.punch:
                continue
            damage = swing.item.spec.damage
            if damage <= 0:
                continue
            now = swing.progress
            before = max(0.0, now - 1 / max(swing.duration, 1))
            for mob_id, mob in list(self.mobs.items()):
                if (
                    mob.tamed
                    or mob_id in swing.hit
                    or not blade_touches(
                        player.body.rect,
                        facing_left=player.facing_left,
                        style=swing.style,
                        progress=(before, now),
                        tile_size=size,
                        target=mob.body.rect,
                    )
                    or not rect_in_sight(
                        self.tilemap, player.eye, mob.body.rect, size
                    )
                ):
                    continue
                swing.hit.add(mob_id)
                trait = self._trait_of(swing.item)
                hurt = damage_for(swing.style, damage)
                # Silver bites undead harder.
                if trait is not None and mob.kind.undead:
                    hurt = max(1, round(hurt * trait.undead_damage))
                push = (
                    swing.item.spec.knockback or DEFAULT_PUSH
                ) / DEFAULT_PUSH
                died = mob.hit(hurt, player.body.center[0], push)
                self._wear_tool(player)
                if died:
                    self._mob_died(mob_id, player)

    def _add_puddle(self, x: float, y: float) -> None:
        """Let a puddle of sticky jelly lie where something landed."""
        self.puddles.append(Puddle(x, y))
        del self.puddles[:-PUDDLE_LIMIT]

    def _tick_puddles(self) -> None:
        """Dry the puddles up, and stick the players who stand in them."""
        for puddle in self.puddles:
            puddle.ticks -= 1
            for player in self.players.values():
                if puddle.sticks(player.body):
                    player.vitals.effects.apply(
                        EffectKind.STICKY, STICKY_TICKS
                    )
        self.puddles = [p for p in self.puddles if p.ticks > 0]

    def _hunts(self, mob_id: int, mob: Mob, player: Player) -> bool:
        """Tell whether a creature knows where a player is.

        A hostile creature (a boss excepted) hunts a player it can see, or
        hear within `HEARING_TILES`, and keeps on for `ALERT_TICKS` after
        losing sight; walled in, it wanders instead of pressing on the
        rock. The look is cast every `SIGHT_EVERY` ticks, staggered.

        Returns:
            bool: Whether it knows, so it chases or flees.

        """
        kind = mob.kind
        if not kind.hostile or kind.boss or mob.tamed:
            return True
        mob.alert = max(0, mob.alert - 1)
        size = self.config.tile_size
        if math.dist(player.body.center, mob.body.center) <= (
            HEARING_TILES * size
        ) or (
            (self.ticks + mob_id) % SIGHT_EVERY == 0
            # Seeing a player it cannot yet react to (too far, or a bat
            # still hanging) must not hold it alert.
            and mob.can_notice(player.body.center, size)
            and rect_in_sight(
                self.tilemap, eye_of(mob.body), player.body.rect, size
            )
        ):
            mob.alert = ALERT_TICKS
        return mob.alert > 0

    def _lost_interest(self, mob: Mob) -> bool:
        """Count a hostile creature's time unaware of any player.

        Creatures that spawn out of sight and cannot find a way to a player
        stay where they are and, being counted, keep others from coming
        (`_spawn_wave`), so a night can go by with nothing to fear.

        Returns:
            bool: Whether it has been unaware for `IDLE_TICKS` and nobody
            sees it, so it may go and make room.

        """
        kind = mob.kind
        if kind.peaceful or not kind.hostile or kind.boss:
            return False
        mob.idle = 0 if mob.alert else mob.idle + 1
        return mob.idle >= IDLE_TICKS and not self._seen_by_anyone(mob)

    def _boss_cue(self, mob_id: int, mob: Mob, nearest: Player | None) -> bool:
        """Do what a boss has just warned of: lob jelly, leave a puddle, split.

        Returns:
            bool: Whether the boss is gone, replaced by its heirs.

        """
        cue = mob.cue
        if cue == CUE_LAND:
            self._add_puddle(mob.body.center[0], mob.body.y + mob.body.h)
        elif cue == CUE_LOB and nearest is not None:
            self._lob(mob, nearest)
        elif cue == CUE_SPLIT:
            self._split(mob_id, mob)
            return True
        return False

    def _lob(self, boss: Mob, target: Player) -> None:
        """Spit three globs of jelly in arcs, round about a player."""
        size = self.config.tile_size
        start = (boss.body.center[0], boss.body.y + size / 2)
        for spread in GLOB_SPREAD:
            aim_at = (target.body.center[0] + spread * size, target.body.y)
            vx, vy = aim(start, aim_at, GLOB_SPEED)
            self._fire(
                Projectile(
                    GLOB_ITEM,
                    *start,
                    vx,
                    vy,
                    GLOB_DAMAGE,
                    hostile=True,
                    sticky=True,
                )
            )

    def _splat(self, glob: Projectile) -> None:
        """Let a glob that hit a block make a puddle on the ground below."""
        size = self.config.tile_size
        column = math.floor((glob.x - glob.vx) / size)
        row = math.floor((glob.y - glob.vy) / size)
        for below in range(row, row + GLOB_SCAN):
            if self.tilemap.is_solid(column, below):
                self._add_puddle((column + 0.5) * size, below * size)
                return

    def _split(self, mob_id: int, boss: Mob) -> None:
        """Break a badly hurt boss in two, the heirs sharing its health."""
        if boss.kind.splits_into is None:
            return
        heir = KINDS[boss.kind.splits_into]
        del self.mobs[mob_id]
        body = boss.body
        whole = max(1, round(heir.health * self.rules.boss_health))
        share = min(whole, max(1, math.ceil(boss.health / 2)))
        for side in (-1, 1):
            child = Mob(
                heir,
                (
                    body.center[0] - heir.size[0] / 2,
                    body.y + body.h - heir.size[1],
                ),
            )
            child.health = share
            child.max_health = whole
            child.facing_left = side < 0
            child.knock = side * SPLIT_KNOCK
            child.body.vy = -SPLIT_HOP
            self.mobs[self._next_mob] = child
            self._next_mob += 1
        self.announcements.append(
            f"The {boss.kind.display_name} splits in two"
        )

    def _count_kill(self, kind: str) -> None:
        """Count a kill towards the later bosses it is a trigger of."""
        for boss in LATER_BOSSES:
            if boss.trigger == kind:
                self.boss_counts[boss.name] = (
                    self.boss_counts.get(boss.name, 0) + 1
                )

    def _boss_place(self, kind: MobKind, player: Player) -> bool:
        """Tell whether a player stands where a later boss may come.

        Returns:
            bool: True in its biome, or deep underground for a cave boss.

        """
        if kind.caves and not self._in_caves(player.body.center[1]):
            return False
        column = int(player.body.center[0] // self.config.tile_size)
        return kind.lives_in(self._biome_at(column))

    def _tick_later_bosses(self, light: float) -> None:
        """Let a later boss come of its own accord, once its kills are in.

        Surface bosses come at night, the cave boss at any hour; one boss
        at most comes a day, and never while another is around.
        """
        if (
            self.ticks % SPAWN_EVERY
            or self.rules.spawns <= 0
            or self.boss_day == self._day_number()
            or self._boss_around()
        ):
            return
        for kind in LATER_BOSSES:
            if (
                self.boss_counts.get(kind.name, 0) < kind.trigger_kills
                or not (kind.caves or light < NIGHT_LIGHT)
                or self.rng.random() >= BOSS_CHANCE
            ):
                continue
            for player_id, player in self.players.items():
                if self._boss_place(kind, player) and self._spawn_mob(
                    kind, only=player_id
                ):
                    self.boss_counts[kind.name] = 0
                    self.boss_day = self._day_number()
                    self.announcements.append(
                        f"The {kind.display_name} has come to call"
                    )
                    return

    def _summon(self, player: Player, item: ItemDef, inp: TickInput) -> None:
        """Call a boss with the held summoning item, where it may come."""
        if not inp.place or player.use_cooldown < item.spec.use_time:
            return
        kind = KINDS[item.spec.summons or ""]
        player.use_cooldown = 0
        player_id = next(
            (i for i, p in self.players.items() if p is player), None
        )
        if player_id is None:
            return
        if self._boss_around():
            self.announcements.append("A boss already stalks this land")
        elif self.rules.spawns <= 0:
            self.announcements.append("Nothing answers in peaceful lands")
        elif not self._boss_place(kind, player):
            where = SUMMON_PLACES.get(kind.name, "in its own lands")
            self.announcements.append(
                f"The call goes unanswered: use it {where}"
            )
        elif any(
            self._spawn_mob(kind, only=player_id, hidden=False)
            for _ in range(SUMMON_TRIES)
        ):
            player.inventory.consume_held()
            self.announcements.append(f"The {kind.display_name} answers")
        else:
            self.announcements.append("The call goes unanswered: no room here")

    def _boss_volley(self, boss: Mob, target: Player) -> None:
        """Wind up and fire a fan of missiles at a player when ready.

        The boss raises its arms for `CAST_TICKS` first (it stands still and
        shows it, see `mobs.ACT_CAST`), then fires; a player who leaves its
        reach in the meantime spoils the shot.
        """
        kind = boss.kind
        size = self.config.tile_size
        dist = math.dist(target.body.center, boss.body.center)
        in_reach = dist <= min(kind.sight, SHOT_REACH) * size
        if boss.casting == ACT_CAST_VOLLEY:
            if boss.cast_ready:
                boss.casting = ""
                if in_reach:
                    self._fire_volley(boss, target)
            elif not in_reach or boss.act != ACT_CAST:
                boss.act, boss.casting = "", ""
            return
        boss.shoot_wait = max(0, boss.shoot_wait - 1)
        if (
            boss.shoot_wait
            or boss.act
            or not in_reach
            or kind.shot_item is None
        ):
            return
        boss.act, boss.act_ticks = ACT_CAST, CAST_TICKS
        boss.casting = ACT_CAST_VOLLEY

    def _fire_volley(self, boss: Mob, target: Player) -> None:
        """Let a boss's fan of missiles go at a player."""
        kind = boss.kind
        size = self.config.tile_size
        boss.shoot_wait = kind.shot_wait
        start = (boss.body.center[0], boss.body.y + boss.body.h / 3)
        for index in range(kind.shots):
            spread = (index - (kind.shots - 1) / 2) * kind.shot_spread
            aim_at = (target.body.center[0] + spread * size, target.body.y)
            vx, vy = aim(start, aim_at, kind.shot_speed)
            self._fire(
                Projectile(
                    kind.shot_item or "",
                    *start,
                    vx,
                    vy,
                    kind.shot_damage,
                    hostile=True,
                    sticky=kind.shot_sticky,
                )
            )

    def _boss_calls(self, boss: Mob, target: Player) -> None:
        """Call up a helper beside a boss now and then, up to a few.

        The helper comes up on a free side of the boss, never inside rock.
        """
        kind = boss.kind
        boss.summon_wait = max(0, boss.summon_wait - 1)
        size = self.config.tile_size
        if (
            boss.summon_wait
            or kind.minion is None
            or math.dist(target.body.center, boss.body.center)
            > kind.sight * size
        ):
            return
        boss.summon_wait = kind.minion_wait
        helper = KINDS[kind.minion]
        if (
            sum(m.kind is helper for m in self.mobs.values())
            >= kind.minion_cap
        ):
            return
        first = int(self.rng.choice((-1, 1)))
        for side in (first, -first):
            reach = boss.body.center[0] + side * (boss.body.w + 12)
            pos = (
                reach - helper.size[0] / 2,
                boss.body.y + boss.body.h - helper.size[1],
            )
            if self._free_at(helper, pos):
                break
        else:
            return
        child = Mob(helper, pos)
        child.knock = side * SPLIT_KNOCK
        self.mobs[self._next_mob] = child
        self._next_mob += 1
        if not boss.act:
            boss.act, boss.act_ticks, boss.casting = ACT_CAST, CALL_TICKS, ""

    def _free_at(self, kind: MobKind, pos: tuple[float, float]) -> bool:
        """Tell whether a creature of a kind fits at a place, in free space.

        Returns:
            bool: True if its body touches nothing solid.

        """
        size = self.config.tile_size
        return not self.tilemap.any_solid(
            math.floor(pos[0] / size),
            math.floor(pos[1] / size),
            math.floor((pos[0] + kind.size[0] - 1) / size) + 1,
            math.floor((pos[1] + kind.size[1] - 1) / size) + 1,
        )

    def _boss_around(self) -> bool:
        """Tell whether any part of the boss is still alive.

        Returns:
            bool: True while the boss, or one of its heirs, lives.

        """
        return any(m.kind.boss for m in self.mobs.values())

    def _mob_died(self, mob_id: int, killer: Player | None = None) -> None:
        mob = self.mobs.pop(mob_id)
        note(self.deaths, Death.of_mob(mob_id, mob))
        if killer is not None:
            self.achieve(killer, TriggerKind.KILL, mob.kind.name)
            if mob.kind.boss and not self._boss_around():
                self.achieve(killer, TriggerKind.KILL_BOSS)
        if mob.kind.name == SLIME:
            self.slime_kills += 1
        if not self._boss_around():
            self._count_kill(mob.kind.name)
        if mob.kind.boss and not self._boss_around():
            name = (
                KINDS[BOSS] if mob.kind.name == "slime_baronet" else mob.kind
            )
            self.announcements.append(f"The {name.display_name} fell")
        if mob.tamed:
            self.announcements.append("A tamed wolf has died")
        if not mob.baby and self.rng.random() < mob.kind.drop_chance:
            size = self.config.tile_size
            tile = (int(mob.body.center[0] // size), int(mob.body.y // size))
            if not mob.fleece:
                self.drop(
                    ItemStack(
                        self.content.items[mob.kind.drop],
                        mob.kind.drop_amount,
                    ),
                    tile,
                )
            if mob.kind.extra_drop is not None:
                self.drop(
                    ItemStack(self.content.items[mob.kind.extra_drop]), tile
                )

    def _mob_shoots(self, mob: Mob, target: Player) -> None:
        """Let a ranged creature loose an arrow when it is time."""
        mob.shoot_wait = max(0, mob.shoot_wait - 1)
        size = self.config.tile_size
        dist = math.dist(target.body.center, mob.body.center)
        if mob.shoot_wait or dist > mob.kind.sight * size:
            return
        # No shot through rock: it waits for a clear line.
        if not rect_in_sight(
            self.tilemap, eye_of(mob.body), target.body.rect, size
        ):
            return
        mob.shoot_wait = SHOOT_EVERY
        start = (mob.body.center[0], mob.body.y + size / 2)
        vx, vy = aim(start, target.body.center, ARROW_SPEED)
        self._fire(
            Projectile("arrow", *start, vx, vy, mob.kind.damage, hostile=True)
        )

    def _spawn_fish(self) -> None:
        """Let a swimmer, or a shoal, appear in water near a player.

        Who comes depends on the depth, the biome and whether the water
        lies in the caves; a few live near each player at most. See
        `game.water_life`.
        """
        rng = self._fish_rng
        size = self.config.tile_size
        for player in self.players.values():
            near = [
                mob.kind.name
                for mob in self.mobs.values()
                if mob.kind.swims
                and abs(mob.body.center[0] - player.body.center[0])
                < FISH_RANGE * size
            ]
            if len(near) >= WATER_LIFE_PER_PLAYER:
                continue
            column = int(player.body.center[0] // size) + int(
                rng.integers(-FISH_RANGE, FISH_RANGE + 1)
            )
            row = int(player.body.center[1] // size)
            bed = self.tilemap.surface_y(
                column, row - SPAWN_SPAN, row + SPAWN_SPAN
            )
            if bed is None:
                continue
            depth = self._water_depth(column, bed)
            pool = choose_swimmer(
                self._biome_at(column),
                depth,
                float(rng.random()),
                caves=self._in_caves(bed * size),
            )
            if pool is None or near.count(pool.kind) >= SWIMMERS_PER_KIND:
                continue
            room = min(
                WATER_LIFE_PER_PLAYER - len(near),
                SWIMMERS_PER_KIND - near.count(pool.kind),
            )
            self._release_swimmers(pool, (column, bed, depth), room)

    def _release_swimmers(
        self, pool: Pool, where: tuple[int, int, int], room: int
    ) -> None:
        """Put a swimmer, or a shoal heading the same way, in the water.

        `where` is the column, the row of its bed and the rows of water
        over it; at most `room` come. A shoal shares its age and way, so it
        turns as one.
        """
        column, bed, depth = where
        rng = self._fish_rng
        size = self.config.tile_size
        kind = KINDS[pool.kind]
        spot = bed - 1
        if not kind.bottom:
            spot = bed - int(rng.integers(1, min(depth, 4) + 1))
        age = int(rng.integers(FISH_TURN))
        facing = bool(rng.random() < 1 / 2)
        count = min(room, int(rng.integers(pool.group[0], pool.group[1] + 1)))
        for index in range(count):
            x = column * size + (size - kind.size[0]) / 2 + index * 8
            y = spot * size + (size - kind.size[1]) / 2 + index % 2 * 4
            if kind.bottom:
                y = bed * size - kind.size[1]
            mob = Mob(kind, (x, y))
            mob.age = age
            mob.facing_left = facing
            cx, cy = (math.floor(v / size) for v in mob.body.center)
            if not self.tilemap.any_water(cx, cy, cx + 1, cy + 1):
                continue
            self.mobs[self._next_mob] = mob
            self._next_mob += 1

    def _water_depth(self, column: int, bed: int) -> int:
        """Count the rows of water over the bed of a column.

        Returns:
            int: Rows of water, at most `DEEPEST`.

        """
        water = self.fluids.water
        depth = 0
        while (
            depth < DEEPEST
            and self.tilemap.get(column, bed - depth - 1) == water
        ):
            depth += 1
        return depth

    def _spawn_animal(self) -> None:
        """Let a rabbit come out on the grass near a player, in daylight.

        Frogs come out on mud and goats on stone, besides the usual kinds
        on grass.
        """
        rng = self._fish_rng
        size = self.config.tile_size
        blocks = self.content.blocks
        grassy = {blocks.id_of("grass"), blocks.id_of("jungle_grass")}
        homes = {
            blocks.id_of(kind.home): kind
            for kind in KINDS.values()
            if kind.home is not None
        }
        for player_id, player in self.players.items():
            roll = rng.random()
            column, reach = self._animal_column(player_id, player)
            row = int(player.body.center[1] // size)
            ground = self.tilemap.surface_y(
                column, row - SPAWN_SPAN, row + SPAWN_SPAN
            )
            if ground is None or self.tilemap.get(column, ground - 1) != AIR:
                continue
            floor = self.tilemap.get(column, ground)
            if floor in homes:
                kind = homes[floor]
            elif floor in grassy:
                kind = KINDS[
                    "bird"
                    if roll < BIRD_SHARE
                    else "sheep"
                    if roll < BIRD_SHARE + SHEEP_SHARE
                    else "cow"
                    if roll < BIRD_SHARE + SHEEP_SHARE + COW_SHARE
                    else "chicken"
                    if roll
                    < BIRD_SHARE + SHEEP_SHARE + COW_SHARE + CHICKEN_SHARE
                    else "rabbit"
                ]
            else:
                continue
            near = sum(
                mob.kind is kind
                and abs(mob.body.center[0] - player.body.center[0])
                < reach * size
                for mob in self.mobs.values()
            )
            if near >= ANIMALS_PER_PLAYER:
                continue
            lift = int(rng.integers(3, 8)) * size if kind.flying else 0
            if not self._body_fits(kind, column, ground - lift // size):
                continue
            pos = (
                column * size + (size - kind.size[0]) / 2,
                ground * size - kind.size[1] - lift,
            )
            self._come_out(kind, pos)

    def _animal_column(
        self, player_id: int, player: Player
    ) -> tuple[int, int]:
        """Pick the column where an animal may come out near a player.

        Usually `ANIMAL_RANGE` over three to `ANIMAL_RANGE` tiles either
        side; a view as wide as that would show every one of them appearing,
        so for a zoomed out view the band starts at the edge of the view.

        Returns:
            tuple[int, int]: The column, and how many tiles from the player
            the band reaches at most (what counts as near).

        """
        rng = self._fish_rng
        size = self.config.tile_size
        half_width = self.views.get(player_id, DEFAULT_VIEW)[0] / 2
        reach = math.ceil(half_width / size) + SPAWN_MARGIN
        if reach + 2 <= ANIMAL_RANGE:
            low, high = ANIMAL_RANGE // 3, ANIMAL_RANGE
        else:
            low, high = reach, reach + ANIMAL_RANGE // 3
        side = int(rng.choice((-1, 1)))
        offset = side * int(rng.integers(low, high))
        return int(player.body.center[0] // size) + offset, high

    def _come_out(self, kind: MobKind, pos: tuple[float, float]) -> None:
        """Bring an animal or critter out at `pos`.

        Not when a player would see it appear: nothing pops into view.
        """
        centre = (pos[0] + kind.size[0] / 2, pos[1] + kind.size[1] / 2)
        if self._in_view_of_anyone(centre):
            return
        self.mobs[self._next_mob] = Mob(kind, pos)
        self._next_mob += 1

    def _spawn_critters(self, *, day: bool) -> None:
        """Let a critter come out near each player, where one lives.

        Night critters go away again by day, and butterflies at night. See
        `game.critters`.
        """
        rng = self._fish_rng
        for mob_id, mob in list(self.mobs.items()):
            if (
                mob.kind.name in (NIGHT_ONLY if day else DAY_ONLY)
                and rng.random() < DAWN_LEAVE
            ):
                del self.mobs[mob_id]
        size = self.config.tile_size
        rain = self.sky.now(self.clock, self.config.tick_rate).rain > 0
        for player_id, player in self.players.items():
            if rng.random() >= CRITTER_CHANCE:
                continue
            column, reach = self._animal_column(player_id, player)
            row = int(player.body.center[1] // size)
            ground = self.tilemap.surface_y(
                column, row - SPAWN_SPAN, row + SPAWN_SPAN
            )
            if (
                ground is None
                or self.tilemap.get(column, ground - 1) != AIR
                or self._in_caves(ground * size)
            ):
                continue
            shore = self.tilemap.any_liquid(
                column - SHORE_REACH,
                ground - 1,
                column + SHORE_REACH + 1,
                ground + 2,
            )
            haunt = choose(
                self._floor_name(column, ground),
                self._biome_at(column),
                float(rng.random()),
                day=day,
                rain=rain,
                shore=shore,
            )
            if haunt is None or (not day and self._lit_up(column, ground)):
                continue
            kind = KINDS[haunt.kind]
            near = [
                mob.kind.name
                for mob in self.mobs.values()
                if mob.kind.name in CRITTERS
                and abs(mob.body.center[0] - player.body.center[0])
                < reach * size
            ]
            if len(near) >= CRITTERS_PER_PLAYER or near.count(
                kind.name
            ) >= most_near(kind.name):
                continue
            low, high = haunt.lift
            lift = int(rng.integers(low, high + 1))
            if not self._body_fits(kind, column, ground - lift):
                continue
            pos = (
                column * size + (size - kind.size[0]) / 2,
                (ground - lift) * size - kind.size[1],
            )
            self._come_out(kind, pos)

    def _spawn_wave(self, light: float) -> None:
        """Bring creatures out now and then, in the caves by day."""
        if not self.ticks % FISH_EVERY:
            self._spawn_fish()
        if not self.ticks % ANIMAL_EVERY and light >= NIGHT_LIGHT:
            self._spawn_animal()
        if not self.ticks % ANIMAL_EVERY:
            self._spawn_critters(day=light >= NIGHT_LIGHT)
        spawns = self.rules.spawns
        if spawns <= 0:
            return
        wanted = round(
            min(MAX_MOBS, MOBS_PER_PLAYER * len(self.players)) * spawns
        )
        crowd = sum(not mob.kind.peaceful for mob in self.mobs.values())
        if crowd >= wanted or self.ticks % round(SPAWN_EVERY / spawns):
            return
        self._spawn_mob(caves_only=light >= NIGHT_LIGHT)

    def _tick_mobs(self) -> None:  # ruff: ignore[complex-structure, too-many-branches, too-many-statements]
        """Spawn at night, move, touch players and fade with the day."""
        rate = self.config.tick_rate
        light = daylight(phase(self.clock, rate))
        if self.rules.spawns <= 0:
            self._send_hostiles_away()
        self._spawn_wave(light)
        if (
            light < NIGHT_LIGHT
            and self.rules.spawns > 0
            and self._boss_due()
            and self._spawn_mob(KINDS[BOSS])
        ):
            self.slime_kills = 0
            self.boss_day = self._day_number()
            self.announcements.append(
                f"The {KINDS[BOSS].display_name} has come to call"
            )
        self._tick_later_bosses(light)
        size = self.config.tile_size
        range_ = self._despawn_range()
        spread_apart(self.mobs, self.tilemap, size)
        for mob_id, mob in list(self.mobs.items()):
            nearest = self._nearest_player(mob.body.center)
            target = None if nearest is None else nearest.body.center
            if nearest is not None and not self._hunts(mob_id, mob, nearest):
                target = None
            if target is not None and nearest is not None:
                # The lane eases to its place, so that a neighbour coming
                # and going at the edge of `LANE_NEAR` cannot make it flicker.
                want = self._lane(mob_id, mob, nearest.body.w)
                mob.lane += max(-LANE_SLEW, min(LANE_SLEW, want - mob.lane))
                target = (target[0] + mob.lane, target[1])
            if mob.sitting or self.ignores(mob, nearest):
                target = None
            mob.fleece = max(0, mob.fleece - self._graze(mob))
            self._lay_egg(mob)
            held = None if nearest is None else nearest.inventory.held
            foe = self._pet_foe(mob) if mob.tamed else None
            if foe is not None:
                target = foe.body.center
            mob.tick(
                self.tilemap,
                self.config.physics,
                size,
                target,
                lured=(mob.tamed and foe is None)
                or (
                    mob.kind.lure is not None
                    and held is not None
                    and held.item.name == mob.kind.lure
                ),
            )
            if mob.kind.ranged and nearest is not None:
                self._mob_shoots(mob, nearest)
            if mob.kind.shots and nearest is not None:
                self._boss_volley(mob, nearest)
            if mob.kind.minion is not None and nearest is not None:
                self._boss_calls(mob, nearest)
            if self._boss_cue(mob_id, mob, nearest):
                continue
            if self._scorch(mob_id, mob):
                continue
            if mob.tamed and not mob.sitting and nearest is not None:
                self._call_pet(mob, nearest)
            far = nearest is None or (
                math.dist(nearest.body.center, mob.body.center) > range_
            )
            if mob.kind.boss:
                # A boss waits for a player who died and came back.
                mob.far = mob.far + 1 if far else 0
                far = mob.far > BOSS_LEASH
            gone = mob.body.y > self.void_y or (
                not mob.tamed
                and (
                    far
                    or self._lost_interest(mob)
                    or (
                        light > DAY_LIGHT
                        and not mob.kind.peaceful
                        and not mob.kind.boss
                        and not self._in_caves(mob.body.y)
                        and self.rng.random() < FADE_CHANCE
                    )
                )
            )
            if gone:
                del self.mobs[mob_id]
                if mob.kind.boss:
                    self._boss_withdraws(mob)
                continue
            if mob.tamed:
                self._pet_bites(mob_id, mob)
            self._contact_damage(mob)
        for player in self.players.values():
            player.hurt_cooldown = max(0, player.hurt_cooldown - 1)
            player.spawn_shield = max(0, player.spawn_shield - 1)

    def _lane(self, mob_id: int, mob: Mob, player_width: float) -> float:
        """Tell how far to the side of a player a hostile creature aims.

        Chasers that arrive together would all stand on the one spot. Those
        within `LANE_NEAR` tiles of each other take places side by side, in
        the order of their ids (not of where they stand, which would swap
        two that drift past each other and make them shake). The places stay
        within reach of a touch.

        Returns:
            float: Pixels to add to the player's centre, zero when alone.

        """
        kind = mob.kind
        if not kind.hostile or kind.boss or kind.ranged or mob.tamed:
            return 0.0
        size = self.config.tile_size
        near = LANE_NEAR * size
        cx, cy = mob.body.center
        before = alongside = 0
        for other_id, other in self.mobs.items():
            if (
                other_id == mob_id
                or not other.kind.hostile
                or other.kind.boss
                or other.kind.ranged
                or other.tamed
            ):
                continue
            ox, oy = other.body.center
            if abs(ox - cx) >= near or abs(oy - cy) >= near:
                continue
            alongside += 1
            before += other_id < mob_id
        if not alongside:
            return 0.0
        reach = LANE_TOUCH * (player_width + mob.body.w) / 2
        place = (before - alongside / 2) * LANE_STEP * size
        return max(-reach, min(reach, place))

    def _despawn_range(self) -> float:
        """Work out how far from every player a creature may be, in pixels.

        At least `DESPAWN_TILES`, and for a very wide view farther than a
        creature comes out beyond its edge, so that nothing is born only
        to vanish.

        Returns:
            float: The distance.

        """
        size = self.config.tile_size
        widest = max(
            (self.views.get(i, DEFAULT_VIEW)[0] for i in self.players),
            default=DEFAULT_VIEW[0],
        )
        coming = (
            widest / 2 + (SPAWN_MARGIN + SPAWN_SPREAD + DESPAWN_SLACK) * size
        )
        return max(DESPAWN_TILES * size, coming)

    def _boss_withdraws(self, boss: Mob) -> None:
        """Give back the kills a boss cost when it leaves without a fight.

        A boss that withdrew (every player far away for `BOSS_LEASH` ticks,
        or it fell out of the world) was not beaten, so what called it is
        counted again: the kills of its trigger creature are put back to
        what it asked for, and it may come again tonight. A summoning item
        is not given back; the kills make up for it.
        """
        if self._boss_around():
            return
        name = self._boss_name(boss)
        self.slime_kills, self.boss_counts, self.boss_day = self._refunded(
            name, self.slime_kills, self.boss_counts, self.boss_day
        )
        self.announcements.append(
            f"The {KINDS[name].display_name} withdraws into the dark"
        )

    @staticmethod
    def _boss_name(boss: Mob) -> str:
        """Name the boss that called a creature of its fight (a baronet's).

        Returns:
            str: The name of the creature kind that is counted for it.

        """
        if boss.kind.name == "slime_baronet":
            return BOSS
        return boss.kind.name

    def _refunded(
        self,
        name: str,
        slime_kills: int,
        boss_counts: dict[str, int],
        boss_day: int,
    ) -> tuple[int, dict[str, int], int]:
        """Put back what calling the boss `name` cost.

        Returns:
            tuple[int, dict[str, int], int]: The slime kills, the kills of
            each later boss's trigger and the day of the last boss, as they
            are with the boss not having come.

        """
        counts = dict(boss_counts)
        if name == BOSS:
            slime_kills = max(slime_kills, SLIMES_FOR_BOSS)
        else:
            counts[name] = max(counts.get(name, 0), KINDS[name].trigger_kills)
        if boss_day == self._day_number():
            boss_day = -1
        return slime_kills, counts, boss_day

    def boss_progress(self) -> tuple[int, dict[str, int], int]:
        """Collect what saving remembers of the bosses.

        Creatures are not saved, so a boss alive at the save would be gone
        after the load with the kills that called it spent: it counts as
        having withdrawn, and may come again.

        Returns:
            tuple[int, dict[str, int], int]: The slime kills, the kills
            towards each later boss and the day of the last boss.

        """
        kills, counts, day = self.slime_kills, self.boss_counts, self.boss_day
        for mob in self.mobs.values():
            if mob.kind.boss:
                kills, counts, day = self._refunded(
                    self._boss_name(mob), kills, counts, day
                )
        return kills, dict(counts), day

    def _toughen(self, mob: Mob) -> None:
        """Give a boss the health its difficulty asks for."""
        if mob.kind.boss:
            mob.max_health = max(
                1, round(mob.kind.health * self.rules.boss_health)
            )
            mob.health = mob.max_health

    def _send_hostiles_away(self) -> None:
        """Make every wild hostile creature and what it shot go away."""
        for mob_id, mob in list(self.mobs.items()):
            if mob.kind.hostile and not mob.tamed:
                del self.mobs[mob_id]
                if mob.kind.boss:
                    self._boss_withdraws(mob)
        for arrow_id, arrow in list(self.projectiles.items()):
            if arrow.hostile:
                del self.projectiles[arrow_id]

    def _creature_damage(self, damage: int) -> int:
        """Scale the health a creature takes by the difficulty.

        Returns:
            int: At least one point for any harm, none for none.

        """
        if damage <= 0:
            return 0
        scaled = round(damage * self.rules.damage)
        return max(1, scaled) if self.rules.damage > 0 else 0

    def ignores(self, mob: Mob, player: Player | None) -> bool:
        """Whether a hostile creature leaves a player alone.

        Returns:
            bool: `True` if the player cannot be hurt.

        """
        return (
            player is not None
            and self.setup.mode.invulnerable
            and mob.kind.damage > 0
            and not mob.tamed
        )

    def _contact_damage(self, mob: Mob) -> None:
        """Hurt and knock back the players a hostile creature touches."""
        if mob.kind.damage <= 0 or mob.tamed or mob.baby:
            return
        for player in self.players.values():
            if player.hurt_cooldown > 0 or not mob.body.rect.collides(
                player.body.rect
            ):
                continue
            player.hurt_cooldown = CONTACT_COOLDOWN
            away = 1.0 if player.body.center[0] >= mob.body.center[0] else -1.0
            player.body.vx = away * PLAYER_KNOCK
            player.body.vy = -PLAYER_KNOCK
            self.hurt_player(
                player,
                self._creature_damage(mob.kind.damage),
                f"was slain by {mob.kind.article_name}",
            )

    def _pet_foe(self, pet: Mob) -> Mob | None:
        """Find the hostile creature a tamed wolf goes for, if one is near.

        Returns:
            Mob | None: The nearest one within `PET_SIGHT` tiles.

        """
        if pet.sitting or pet.baby:
            return None
        reach = PET_SIGHT * self.config.tile_size
        best: Mob | None = None
        best_dist: float = reach
        for other in self.mobs.values():
            if other.kind.peaceful or other.tamed:
                continue
            dist = math.dist(other.body.center, pet.body.center)
            if dist < best_dist:
                best, best_dist = other, dist
        return best

    def _call_pet(self, pet: Mob, owner: Player) -> None:
        """Bring a tamed wolf that fell far behind to its player's side."""
        size = self.config.tile_size
        if math.dist(owner.body.center, pet.body.center) <= PET_LEASH * size:
            return
        # Feet level of the owner, rounded down to the row they stand in.
        bottom = math.ceil((owner.body.y + owner.body.h) / size - 1e-6)
        column = int(owner.body.center[0] // size)
        spot = (column, bottom)
        blocks = self.tilemap.blocks
        # Free spots beside the owner, nearest first, either side, with
        # ground to stand on (the first without is the second choice).
        spare = None
        for reach in range(1, PET_CALL_REACH + 1):
            for beside in (column - reach, column + reach):
                if not self._body_fits(pet.kind, beside, bottom):
                    continue
                floor = self.tilemap.region(
                    beside, bottom, beside + 1, bottom + 1
                )
                if blocks.solid[floor].all():
                    spot = (beside, bottom)
                    break
                spare = spare or (beside, bottom)
            else:
                continue
            break
        else:
            spot = spare or spot
        width, height = pet.kind.size
        pet.body.x = spot[0] * size + (size - width) / 2
        pet.body.y = spot[1] * size - height
        pet.body.vx = pet.body.vy = 0.0

    def _lay_egg(self, mob: Mob) -> None:
        """Now and then let a grown chicken drop an egg where it stands."""
        if mob.kind.name != "chicken" or mob.baby:
            return
        rate = self.config.tick_rate
        if self._fish_rng.random() * EGG_SECONDS * rate >= 1:
            return
        size = self.config.tile_size
        tile = (int(mob.body.center[0] // size), int(mob.body.y // size))
        self.drop(ItemStack(self.content.items["egg"]), tile)

    def _graze(self, mob: Mob) -> int:
        """Ticks of wool a shorn sheep grows this tick: more on grass.

        Returns:
            int: One, or `GRAZE_GROWTH` for a sheep standing on grass.

        """
        if not mob.fleece:
            return 1
        size = self.config.tile_size
        column = int(mob.body.center[0] // size)
        row = int((mob.body.y + mob.body.h) // size)
        grass = self.content.blocks.id_of("grass")
        return GRAZE_GROWTH if self.tilemap.get(column, row) == grass else 1

    def _pet_bites(self, pet_id: int, pet: Mob) -> None:
        """Let a tamed wolf bite a hostile creature it touches."""
        pet.bite_wait = max(0, pet.bite_wait - 1)
        if pet.bite_wait:
            return
        for mob_id, mob in list(self.mobs.items()):
            if (
                mob_id == pet_id
                or mob.kind.peaceful
                or mob.tamed
                or not mob.body.rect.collides(pet.body.rect)
            ):
                continue
            pet.bite_wait = PET_BITE_WAIT
            if mob.hit(pet.kind.damage, pet.body.center[0]):
                self._mob_died(mob_id)
            return

    def _arrow_hit_mob(self, mob_id: int, mob: Mob, arrow: Projectile) -> None:
        if mob.tamed:
            return
        if mob.hit(arrow.damage, arrow.x - arrow.vx):
            self._mob_died(mob_id, arrow.shooter)

    def _arrow_hit_block(self, arrow: Projectile) -> None:
        """Let an arrow that stuck in a block sometimes be picked up again.

        A thrown egg is lost, but may hatch a chick where it landed. A glob
        of jelly makes a puddle.
        """
        if arrow.sticky:
            self._splat(arrow)
            return
        if arrow.item == "egg":
            self._hatch(arrow)
            return
        if self.rng.random() >= ARROW_RECOVERY:
            return
        size = self.config.tile_size
        tile = (
            math.floor((arrow.x - arrow.vx) / size),
            math.floor((arrow.y - arrow.vy) / size),
        )
        if arrow.item in self.content.items and not self.tilemap.is_solid(
            *tile
        ):
            self.drop(ItemStack(self.content.items[arrow.item]), tile)

    def _hatch(self, egg: Projectile) -> None:
        """Maybe let a chick out of an egg that broke on a block."""
        herd = sum(m.kind.name == "chicken" for m in self.mobs.values())
        if self.rng.random() >= HATCH_CHANCE or herd >= HERD_LIMIT:
            return
        size = self.config.tile_size
        tile = (
            math.floor((egg.x - egg.vx) / size),
            math.floor((egg.y - egg.vy) / size),
        )
        if self.tilemap.is_solid(*tile):
            return
        kind = KINDS["chicken"]
        chick = Mob(
            kind, (tile[0] * size, (tile[1] + 1) * size - kind.size[1])
        )
        chick.make_baby()
        self.mobs[self._next_mob] = chick
        self._next_mob += 1

    def _arrow_hit_player(self, player: Player, arrow: Projectile) -> None:
        if arrow.sticky:
            player.vitals.effects.apply(EffectKind.STICKY, STICKY_TICKS)
        if player.hurt_cooldown > 0:
            return
        player.hurt_cooldown = CONTACT_COOLDOWN // 2
        self.hurt_player(
            player, self._creature_damage(arrow.damage), "was shot"
        )

    def _tick_projectiles(self) -> None:
        advance(
            self.projectiles,
            ArrowWorld(
                self.tilemap,
                self.config.tile_size,
                self.mobs,
                self.players,
                self._arrow_hit_mob,
                self._arrow_hit_player,
                self._arrow_hit_block,
            ),
        )

    def _streamed_chunks(self) -> set[tuple[int, int]]:
        """Give the chunks whose surroundings are all made.

        They are forgotten if the world's land was swapped for another.

        Returns:
            set[tuple[int, int]]: Chunk coordinates, to add to.

        """
        tilemap = self.tilemap
        made = (tilemap.generated, tilemap.terrain)
        if self._streamed_in is None or not all(
            a is b for a, b in zip(self._streamed_in, made, strict=True)
        ):
            self._streamed.clear()
            self._streamed_in = made
        return self._streamed

    def _stream_around(self, column: int, row: int) -> None:
        """Make the chunks around a tile, if the world is generated."""
        reach_x, reach_y = STREAM_RADIUS
        cx, cy = column >> CHUNK_SHIFT, row >> CHUNK_SHIFT
        done = self._streamed_chunks()
        if (cx, cy) in done:
            return
        tilemap = self.tilemap
        for y in range(cy - reach_y, cy + reach_y + 1):
            for x in range(cx - reach_x, cx + reach_x + 1):
                tilemap.ensure(x, y)
        if tilemap.terrain is not None:
            done.add((cx, cy))

    def _stream_ahead(
        self, chunk: tuple[int, int], view: tuple[int, int]
    ) -> None:
        """Make the chunks around one player, the far ones a few at a time.

        What the player can see, and a chunk more, is made at once. The
        rest of the ring is only kept ahead of them: a step into new land
        makes a whole row of chunks, which taken together stall the game
        for a moment, so only `STREAM_PER_TICK` of them are made each tick.
        """
        done = self._streamed_chunks()
        if chunk in done:
            return
        tilemap = self.tilemap
        cx, cy = chunk
        span = CHUNK_SIZE * self.config.tile_size
        near_x = min(STREAM_RADIUS[0], math.ceil(view[0] / 2 / span) + 1)
        near_y = min(STREAM_RADIUS[1], math.ceil(view[1] / 2 / span) + 1)
        for dx, dy in STREAM_ORDER:
            if abs(dx) <= near_x and abs(dy) <= near_y:
                tilemap.ensure(cx + dx, cy + dy)
        left = STREAM_PER_TICK
        for dx, dy in STREAM_ORDER:
            if (cx + dx, cy + dy) in tilemap.generated:
                continue
            if not left:
                return
            left -= 1
            tilemap.ensure(cx + dx, cy + dy)
        done.add(chunk)

    def _stream_terrain(self) -> None:
        """Generate the land as players walk into it."""
        terrain = self.tilemap.terrain
        if terrain is None:
            return
        size = self.config.tile_size
        made = len(self.tilemap.generated)
        for player_id, player in self.players.items():
            x, y = player.body.center
            self._stream_ahead(
                (int(x // size) >> CHUNK_SHIFT, int(y // size) >> CHUNK_SHIFT),
                self.views.get(player_id, DEFAULT_VIEW),
            )
        if len(self.tilemap.generated) != made:
            return
        # A quiet tick: work out a little of the caves the walk is heading
        # into, so that the chunks that need them are not slow.
        for player in self.players.values():
            column = int(player.body.center[0] // size)
            if terrain.prefetch(column, STREAM_PREFETCH):
                return

    def tick_world(self, view: Rect | None = None) -> None:
        """Advance everything but the players by one tick."""
        self._stream_terrain()
        self.tilemap.heal_damage(DAMAGE_HEAL_SECONDS * self.config.tick_rate)
        self.garden.tick(
            self._plant_lost,
            raining=self.sky.now(self.clock, self.config.tick_rate).rain > 0,
        )
        self._tick_loose()
        self._free_trapped()
        if not self.ticks % FLOW_EVERY:
            self.fluids.step()
        self._tick_furnaces()
        for player in self.players.values():
            self._fit_crafting_grid(player)
        self._tick_strikes()
        self._tick_swings()
        self._tick_vitals()
        self._tick_achievements()
        self._tick_sleep()
        self._announce_days()
        self._tick_mobs()
        self._tick_breeding()
        self._tick_projectiles()
        self._tick_puddles()
        self._tick_weather()
        self.ambience.tick(
            self.tilemap, view, self.config.tile_size, surface=self.surface
        )
        self._tick_floating_items()
        self.ticks += 1
        self._run_clock()

    def achieve(
        self,
        player: Player,
        kind: TriggerKind,
        subject: str = "",
        amount: float = 0.0,
    ) -> None:
        """Unlock the achievements an event satisfies, for the player.

        Args:
            player: Who it happened to.
            kind: What happened.
            subject: The item, block or creature it happened with.
            amount: How far, for events that have a measure, like depth.

        """
        unlocked = player.inventory.achievements
        for achievement in self.content.achievements:
            trigger = achievement.trigger
            if (
                trigger.kind is kind
                and achievement.id not in unlocked
                and trigger.matches(subject, amount)
            ):
                unlocked.add(achievement.id)
                self.unlocks.append((player, achievement))
                self._announce(
                    f"{player.name or "A player"} unlocked "
                    f"{{achievement:{achievement.id}}}",
                    ChatKind.ACHIEVEMENT,
                )

    def _tick_achievements(self) -> None:
        """Hand the achievements what players made, carry and reached."""
        look = not self.ticks % ACHIEVEMENT_EVERY
        for player in self.players.values():
            inventory = player.inventory
            for name in sorted(inventory.crafted):
                self.achieve(player, TriggerKind.CRAFT, name)
            inventory.crafted.clear()
            if look:
                self._look_over(player)

    def _look_over(self, player: Player) -> None:
        """Check what a player has on them and how deep they are."""
        inventory = player.inventory
        held = {
            stack.item.name
            for stack in (
                *inventory,
                inventory.cursor,
                *inventory.crafting,
                *inventory.armor,
            )
            if stack is not None
        }
        if not held <= inventory.seen:
            inventory.seen |= held
            inventory.seen_fresh = True
        for name in sorted(held):
            self.achieve(player, TriggerKind.OBTAIN, name)
        depth = (
            player.body.y + player.body.h - self.surface
        ) / self.config.tile_size
        self.achieve(player, TriggerKind.DEPTH, amount=depth)

    def _uproot(self, plant: BlockDef, x: int, y: int) -> None:
        """Break a plant that lost its ground, and look at the tile above."""
        if can_stand(self.tilemap, x, y, plant):
            return
        self.tilemap.set(x, y, AIR)
        if plant.spec.drop is not None:
            self.drop(ItemStack(self.content.items[plant.spec.drop]), (x, y))
        self._loose.add((x, y - 1))

    def _tile_changed(self, x: int, y: int) -> None:
        """React to a tile that became another block, however it did.

        Hooked into the tile map, so every path that builds, breaks, grows
        or swaps a block gets it: water and lava around it are woken (and
        the surface texture of liquid redone), and the block itself and the
        one on top of it are looked at in case they must fall.
        """
        self.fluids.changed(x, y)
        self._loose.add((x, y))
        self._loose.add((x, y - 1))

    def _tick_loose(self) -> None:
        """Let loose blocks with nothing below them fall a tile at a time.

        Plants whose ground is gone break, and so does whatever grows on
        them in turn: a cactus comes down from the broken block up.
        """
        if not self._loose or self.ticks % LOOSE_EVERY:
            return
        blocks = self.content.blocks
        for x, y in sorted(self._loose, key=lambda tile: -tile[1]):
            self._loose.discard((x, y))
            ungrounded = (x, y) in self._ungrounded
            self._ungrounded.discard((x, y))
            hits = self._crushed.pop((x, y), None)
            block = blocks.get(self.tilemap.get(x, y))
            if block is None:
                continue
            if block.spec.plant_on:
                self._uproot(block, x, y)
                continue
            if (
                block.spec.tree is TreePart.TRUNK
                and ungrounded
                and not trunk_held(self.tilemap, x, y)
            ):
                self.tilemap.set(x, y, AIR)
                self._broken(block, (x, y))  # the whole tree comes down
                continue
            if block.spec.falls:
                self._fall(block, x, y, hits)

    def _fall(
        self,
        block: BlockDef,
        x: int,
        y: int,
        hits: set[tuple[str, int]] | None,
    ) -> None:
        """Let a falling block drop a tile if nothing holds it.

        Falling sand breaks what water washes away too (a flower, a torch,
        a sapling), so it never hovers over one.
        """
        blocks = self.content.blocks
        below = self.tilemap.get(x, y + 1)
        soft = blocks.get(below) if below != AIR else None
        if soft is not None and not soft.spec.washes_away:
            soft = None
        if below != AIR and not blocks.liquid[below] and soft is None:
            if hits is not None:
                self._settle_on_bodies(x, y)
            return
        if soft is not None:
            self.tilemap.set(x, y + 1, AIR)
            self._broken(soft, (x, y + 1))
        hits = self._crush(block, (x, y + 1), hits or set())
        variant = self.tilemap.get_variant(x, y)
        self.tilemap.set(x, y, AIR)
        self.tilemap.set(x, y + 1, block.id, variant)
        if soft is None and below != AIR:
            self.tilemap.set(x, y, below)  # the liquid takes its place
        self._crushed[x, y + 1] = hits
        self._loose.add((x, y + 1))
        # Sand that lands on grass smothers it, like a placed block.
        self.garden.plant(x, y + 1)
        self._unmount((x, y))

    def _free_trapped(self) -> None:
        """Lift a player out of the blocks it has been stuck in.

        A block that fell onto a player leaves it where it stood, and a step
        sideways can push it into the next block, from where the physics
        cannot free it. Looked at every few ticks, so that a block that is
        only falling through is let go by.
        """
        if self.ticks % TRAPPED_EVERY:
            return
        size = self.config.tile_size
        for player_id in [p for p in self._trapped if p not in self.players]:
            del self._trapped[player_id]
        for player_id, player in self.players.items():
            body = player.body
            if not self._in_blocks(body.x, body.y, body):
                self._trapped.pop(player_id, None)
                continue
            looks = self._trapped.get(player_id, 0) + 1
            self._trapped[player_id] = looks
            if looks < TRAPPED_LOOKS:
                continue
            feet = math.floor((body.y + body.h - 1) / size)
            for row in range(feet, feet - TRAPPED_LIFT, -1):
                y = row * size - body.h
                if not self._in_blocks(body.x, y, body):
                    body.y = y
                    body.vy = 0.0
                    self._trapped.pop(player_id)
                    break

    def _in_blocks(self, x: float, y: float, body: Body) -> bool:
        """Tell whether a body of this size at a spot overlaps a solid block.

        Returns:
            bool: True when it does.

        """
        size = self.config.tile_size
        return self.tilemap.any_solid(
            math.floor(x / size),
            math.floor(y / size),
            math.ceil((x + body.w) / size),
            math.ceil((y + body.h) / size),
        )

    def _bodies(self) -> dict[tuple[str, int], Body]:
        """Collect every player and creature body.

        Returns:
            dict[tuple[str, int], Body]: The bodies, by a key naming each.

        """
        bodies = {("player", i): p.body for i, p in self.players.items()}
        bodies.update({("mob", i): m.body for i, m in self.mobs.items()})
        return bodies

    def _crush(
        self,
        block: BlockDef,
        tile: tuple[int, int],
        hits: set[tuple[str, int]],
    ) -> set[tuple[str, int]]:
        """Hurt everyone a falling block drops into, once for each fall.

        The block does not stop for them: it falls through.

        Args:
            block: The falling block.
            tile: The tile it is moving into.
            hits: Who this fall has hurt already.

        Returns:
            set[tuple[str, int]]: `hits` and the ones hurt now.

        """
        size = self.config.tile_size
        spot = Rect(tile[0] * size, tile[1] * size, size, size)
        for key, body in self._bodies().items():
            if key in hits or not body.rect.collides(spot):
                continue
            hits.add(key)
            kind, ident = key
            if kind == "player":
                self.hurt_player(
                    self.players[ident],
                    block.spec.crush,
                    block.spec.crush_cause,
                )
            elif ident in self.mobs:
                mob = self.mobs[ident]
                if mob.hit(block.spec.crush, spot.x + size / 2):
                    self._mob_died(ident)
        return hits

    def _settle_on_bodies(self, x: int, y: int) -> None:
        """Lift whoever a block landed in onto it, as it comes to rest."""
        size = self.config.tile_size
        spot = Rect(x * size, y * size, size, size)
        for body in self._bodies().values():
            if body.rect.collides(spot):
                body.y = y * size - body.h
                body.vy = 0.0

    def _tick_weather(self) -> None:
        """End a weather the host set once it runs out; storms blow harder."""
        self.sky.tick(self.clock)
        self.weather = self.sky.override
        weather = self.sky.now(self.clock, self.config.tick_rate)
        self.ambience.wind.storminess = (
            1.0 if weather.storm else weather.rain * 0.5
        )

    def _run_clock(self) -> None:
        """Make the day pass faster or slower than the ticks."""
        speed = self.time_scale
        if math.isclose(speed, 1.0) and math.isclose(self._time_carry, 0.0):
            return
        self._time_carry += speed - 1.0
        whole = int(self._time_carry)
        self._time_carry -= whole
        self.time_offset += whole

    def tick(self, inputs: TickInput | Mapping[int, TickInput]) -> None:
        """Advance the simulation by one tick.

        Args:
            inputs: Input for every player by id, or for the first player.
                Players without input stand still.

        """
        if isinstance(inputs, TickInput):
            view = inputs.view
            inputs = {next(iter(self.players)): inputs} if self.players else {}
        else:
            view = None

        idle = TickInput()
        for player_id in list(self.players):
            self.step_player(player_id, inputs.get(player_id, idle))
        self.tick_world(view)
