# Copyright (c) 2026 Schunche
"""Hostile creatures: they come out at night and chase players."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.game.mob_ground import (
    GAP_RISE,
    Ahead,
    gap_leap,
    landing,
    scout,
    wall_rise,
)
from sch5n.game.physics import Body, move_and_collide

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sch5n.game.config import PhysicsConfig
    from sch5n.world.tilemap import TileMap


HOP_WAIT = (25, 55)
"""Fewest and most ticks a hopping creature rests between jumps."""
PET_BITE_WAIT = 40
"""Ticks between the bites of a tamed wolf."""
GROW_TICKS = 2400
"""Ticks a baby takes to grow up."""
LOVE_TICKS = 600
"""Ticks a fed adult stays in the mood to breed."""
BREED_WAIT = 1800
"""Ticks an adult rests after having a baby."""
HERD_LIMIT = 12
"""Most creatures of one kind that may live in a world before breeding
stops."""
BREED_REACH = 2.0
"""Tiles within which two adults in the mood have a baby."""
PET_SIT_WAIT = 20
"""Ticks between a player's orders to a pet."""
PET_HEAL = 4
"""Health a tamed wolf regains from one meal."""
PET_LEASH = 24
"""Tiles from its player beyond which a tamed wolf joins them."""
LURE_STOP = 1.5
"""Tiles from a player at which a lured creature stops."""


@dataclass(frozen=True, slots=True)
class PetState:
    """A tamed wolf as it is saved."""

    x: float
    y: float
    health: int
    sitting: bool = False
    baby: int = 0
    """Ticks left until it grows up; zero for an adult."""


@dataclass(frozen=True, slots=True)
class MobKind:
    """What a kind of creature is like. Units are pixels and ticks."""

    name: str
    size: tuple[int, int]
    """Hitbox, which is also the size it is drawn at."""
    health: int
    speed: float
    jump: float
    """Upward speed of a hop over a step in its way."""
    damage: int
    """Health a touch takes from a player."""
    sight: float
    """How far, in tiles, it notices a player."""
    drop: str
    """Item that may drop when it dies."""
    drop_chance: float
    weight: int = 1
    """How often it is picked to spawn, next to the other kinds. Zero
    means it never spawns as one of the crowd."""
    drop_amount: int = 1
    extra_drop: str | None = None
    """A second item that drops along with the first."""
    boss: bool = False
    """Bosses show a health bar."""
    flying: bool = False
    """It flutters through the air, with no gravity."""
    ranged: bool = False
    """It shoots arrows, and keeps its distance."""
    keep: float = 0.0
    """Tiles a ranged creature tries to stay away from a player."""
    roosts: bool = False
    """It hangs from the underside of a block when nothing is near."""
    art_scale: int = 1
    """Whole-number factor between the drawn pixels and world pixels."""
    biome: str | tuple[str, ...] | None = None
    """It only appears in this biome (or one of these); `None` means any."""
    home: str | None = None
    """A timid animal found only on this surface block, besides the usual
    grass ones; `None` for the usual kinds."""
    deep: int = 0
    """Tile row below which it can appear; zero means anywhere."""
    undead: bool = False
    """Silver gear hits it harder."""
    fireproof: bool = False
    """Lava does not hurt it."""
    flee_speed: float = 0.0
    """Speed of a timid creature running away, if faster than its usual
    pace; a hopper on the run does not rest between hops."""
    timid: bool = False
    """It runs from players, is harmless and lives in daylight."""
    swims: bool = False
    """It lives in water: it drifts about there and is harmless."""
    breed_item: str | None = None
    """Item that puts an adult in the mood to breed; two such adults close
    together have a baby."""
    lure: str | None = None
    """Item that makes it follow a player holding it."""
    hops: bool = False
    """It moves in jumps: it waits on the ground, and only travels while
    it is in the air."""
    moves: tuple[str, ...] = ()
    """Moves a boss works through, one after the other: `bounce` or
    `lob`."""
    bounces: int = 0
    """Hops in one of its `bounce` moves."""
    splits_into: str | None = None
    """Kind of the two creatures it breaks into when badly hurt."""
    trigger: str | None = None
    """Kind whose kills count towards this boss coming of its own accord."""
    trigger_kills: int = 0
    """Kills of `trigger` needed before the boss may come."""
    caves: bool = False
    """A boss that only comes deep underground."""
    shots: int = 0
    """Missiles in each volley a boss fires; zero means it fires none."""
    shot_item: str | None = None
    """Item whose `projectile` picture its missiles take."""
    shot_damage: int = 0
    """Health a missile that hits a player takes."""
    shot_speed: float = 6.0
    """Pixels per tick its missiles leave at."""
    shot_wait: int = 120
    """Ticks between two volleys."""
    shot_spread: float = 2.0
    """Tiles between the points of a volley's missiles, round a player."""
    shot_sticky: bool = False
    """Its missiles are globs that leave a sticky puddle."""
    minion: str | None = None
    """Kind of the helpers a boss calls up now and then."""
    minion_wait: int = 400
    """Ticks between two calls for helpers."""
    minion_cap: int = 3
    """Most helpers of its own that stay alive at once."""
    strolls: int = 0
    """Ticks a walk of a walker with nothing to run from lasts: it rests,
    then walks this long one way or the other, and again. Zero means it
    stands still until something comes near."""
    rests: tuple[int, int] = HOP_WAIT
    """Fewest and most ticks it rests between two strolls."""
    glows: bool = False
    """It gives off a faint light of its own, seen in the dark."""
    bottom: bool = False
    """A swimmer that walks the bed of the water instead: it sinks, strolls
    about and turns back where the water ends."""
    drifts: bool = False
    """A swimmer that pulses upwards now and then and sinks back slowly."""
    leaps: bool = False
    """A swimmer that now and then jumps out at the surface and falls back
    in."""
    spreads: bool = False
    """Creatures of its kind that overlap are eased apart (`spread_apart`),
    so a crowd walled in together does not stack on one tile."""

    def lives_in(self, biome: str | None) -> bool:
        """Whether it appears in a biome.

        Returns:
            bool: True if it is not tied to a biome, or to this one.

        """
        if self.biome is None:
            return True
        if isinstance(self.biome, str):
            return self.biome == biome
        return biome in self.biome

    @property
    def hostile(self) -> bool:
        """Whether a touch of it hurts a player."""
        return self.damage > 0

    @property
    def peaceful(self) -> bool:
        """Whether it keeps to its own business: fish and timid animals."""
        return self.swims or self.timid

    @property
    def display_name(self) -> str:
        """Name shown to players."""
        return self.name.replace("_", " ").title()

    @property
    def article_name(self) -> str:
        """Name with its article, as in "a slime" or "the Slime Baron".

        Returns:
            str: The name for use in a sentence.

        """
        if self.boss:
            return f"the {self.display_name}"
        name = self.display_name.lower()
        article = "an" if name[0] in "aeiou" else "a"
        return f"{article} {name}"


KINDS = {
    "slime": MobKind(
        name="slime",
        hops=True,
        art_scale=2,
        size=(32, 24),
        health=8,
        speed=0.55,
        jump=4.2,
        damage=2,
        sight=14.0,
        drop="slime_ball",
        drop_chance=0.7,
        weight=2,
    ),
    "magma_slime": MobKind(
        name="magma_slime",
        hops=True,
        art_scale=2,
        size=(32, 24),
        health=12,
        speed=0.6,
        jump=4.6,
        damage=4,
        sight=16.0,
        drop="charcoal",
        drop_chance=0.7,
        weight=3,
        deep=150,
        fireproof=True,
    ),
    "rabbit": MobKind(
        name="rabbit",
        breed_item="carrot",
        lure="carrot",
        hops=True,
        size=(24, 18),
        health=3,
        speed=0.7,
        flee_speed=3.2,
        jump=3.2,
        damage=0,
        sight=9.0,
        drop="raw_meat",
        drop_chance=0.9,
        weight=0,
        timid=True,
    ),
    "sheep": MobKind(
        name="sheep",
        breed_item="wheat",
        lure="wheat",
        size=(40, 28),
        health=6,
        speed=0.4,
        jump=2.6,
        damage=0,
        sight=8.0,
        drop="cloth",
        drop_chance=1.0,
        drop_amount=2,
        extra_drop="raw_meat",
        weight=0,
        timid=True,
        strolls=90,
        rests=(150, 420),
    ),
    "cow": MobKind(
        name="cow",
        size=(40, 28),
        health=8,
        speed=0.35,
        jump=2.6,
        damage=0,
        sight=8.0,
        drop="raw_meat",
        drop_chance=1.0,
        drop_amount=2,
        extra_drop="leather",
        weight=0,
        timid=True,
        lure="wheat",
        breed_item="wheat",
        strolls=100,
        rests=(180, 480),
    ),
    "chicken": MobKind(
        name="chicken",
        breed_item="wheat_seeds",
        lure="wheat_seeds",
        size=(20, 16),
        health=3,
        speed=0.45,
        jump=2.2,
        damage=0,
        sight=8.0,
        drop="raw_meat",
        drop_chance=1.0,
        extra_drop="feather",
        weight=0,
        timid=True,
        strolls=50,
        rests=(40, 200),
    ),
    "spider": MobKind(
        name="spider",
        size=(36, 18),
        health=8,
        speed=0.55,
        jump=3.0,
        damage=2,
        sight=14.0,
        drop="string",
        drop_chance=0.8,
        weight=2,
        spreads=True,
    ),
    "scorpion": MobKind(
        name="scorpion",
        biome="badlands",
        size=(36, 18),
        health=10,
        speed=0.6,
        jump=3.0,
        damage=3,
        sight=14.0,
        drop="string",
        drop_chance=0.5,
        weight=3,
    ),
    "frog": MobKind(
        name="frog",
        hops=True,
        size=(24, 18),
        health=3,
        speed=0.6,
        jump=3.4,
        damage=0,
        sight=7.0,
        drop="slime_ball",
        drop_chance=0.5,
        weight=0,
        timid=True,
        home="mud",
    ),
    "goat": MobKind(
        name="goat",
        breed_item="wheat",
        lure="wheat",
        size=(40, 28),
        health=7,
        speed=0.5,
        jump=4.4,
        damage=0,
        sight=8.0,
        drop="raw_meat",
        drop_chance=1.0,
        extra_drop="leather",
        weight=0,
        timid=True,
        home="stone",
    ),
    "dune_shambler": MobKind(
        name="dune_shambler",
        undead=True,
        biome=("desert", "badlands"),
        size=(20, 46),
        health=18,
        speed=0.45,
        jump=3.6,
        damage=3,
        sight=18.0,
        drop="cloth",
        drop_chance=0.6,
        weight=3,
    ),
    "frostbone": MobKind(
        name="frostbone",
        undead=True,
        biome=("tundra", "mountains"),
        size=(20, 46),
        health=12,
        speed=0.45,
        jump=3.6,
        damage=3,
        sight=20.0,
        drop="arrow",
        drop_chance=0.8,
        drop_amount=4,
        extra_drop="snowball",
        ranged=True,
        keep=9.0,
        weight=3,
    ),
    "wolf": MobKind(
        name="wolf",
        breed_item="raw_meat",
        biome=("plains", "forest"),
        size=(40, 24),
        health=8,
        speed=0.8,
        jump=3.0,
        damage=2,
        sight=20.0,
        drop="raw_meat",
        drop_chance=0.8,
        weight=2,
    ),
    "bird": MobKind(
        name="bird",
        lure="wheat_seeds",
        size=(32, 24),
        art_scale=2,
        health=2,
        speed=0.8,
        jump=0.0,
        damage=0,
        sight=8.0,
        drop="feather",
        drop_chance=0.5,
        extra_drop="stick",
        weight=0,
        flying=True,
        timid=True,
    ),
    "zombie": MobKind(
        name="zombie",
        undead=True,
        size=(20, 46),
        health=14,
        speed=0.4,
        jump=3.6,
        damage=3,
        sight=18.0,
        drop="cloth",
        drop_chance=0.5,
    ),
    "bat": MobKind(
        name="bat",
        size=(32, 24),
        art_scale=2,
        health=4,
        speed=0.9,
        jump=0.0,
        damage=1,
        sight=20.0,
        drop="leaf",
        drop_chance=0.1,
        weight=2,
        flying=True,
        roosts=True,
        spreads=True,
    ),
    "skeleton": MobKind(
        name="skeleton",
        undead=True,
        size=(20, 46),
        health=10,
        speed=0.45,
        jump=3.6,
        damage=3,
        sight=20.0,
        drop="arrow",
        drop_chance=0.7,
        drop_amount=3,
        extra_drop="bone",
        ranged=True,
        keep=9.0,
    ),
    "fish": MobKind(
        name="fish",
        size=(20, 12),
        health=2,
        speed=0.35,
        jump=0.0,
        damage=0,
        sight=0.0,
        drop="raw_fish",
        drop_chance=1.0,
        weight=0,
        swims=True,
    ),
    "squirrel": MobKind(
        name="squirrel",
        size=(24, 16),
        health=3,
        speed=1.2,
        flee_speed=3.4,
        jump=3.6,
        damage=0,
        sight=8.0,
        drop="raw_meat",
        drop_chance=0.4,
        weight=0,
        timid=True,
        strolls=14,
    ),
    "arctic_hare": MobKind(
        name="arctic_hare",
        breed_item="carrot",
        lure="carrot",
        hops=True,
        size=(24, 18),
        health=3,
        speed=0.7,
        flee_speed=3.2,
        jump=3.4,
        damage=0,
        sight=9.0,
        drop="raw_meat",
        drop_chance=0.9,
        weight=0,
        timid=True,
    ),
    "lizard": MobKind(
        name="lizard",
        size=(28, 10),
        health=2,
        speed=2.0,
        flee_speed=3.6,
        jump=3.0,
        damage=0,
        sight=6.0,
        drop="leather",
        drop_chance=0.25,
        weight=0,
        timid=True,
        strolls=8,
    ),
    "crab": MobKind(
        name="crab",
        size=(22, 14),
        health=4,
        speed=0.6,
        flee_speed=1.4,
        jump=2.6,
        damage=0,
        sight=5.0,
        drop="raw_fish",
        drop_chance=0.5,
        weight=0,
        timid=True,
        strolls=40,
    ),
    "snail": MobKind(
        name="snail",
        size=(20, 14),
        health=2,
        speed=0.12,
        jump=0.0,
        damage=0,
        sight=3.0,
        drop="slime_ball",
        drop_chance=0.4,
        weight=0,
        timid=True,
        strolls=150,
    ),
    "butterfly": MobKind(
        name="butterfly",
        size=(16, 12),
        art_scale=2,
        health=1,
        speed=0.6,
        jump=0.0,
        damage=0,
        sight=4.0,
        drop="yellow_dye",
        drop_chance=0.3,
        weight=0,
        flying=True,
        timid=True,
    ),
    "firefly": MobKind(
        name="firefly",
        size=(10, 8),
        art_scale=2,
        health=1,
        speed=0.3,
        jump=0.0,
        damage=0,
        sight=3.0,
        drop="leaf",
        drop_chance=0.0,
        weight=0,
        flying=True,
        timid=True,
        glows=True,
    ),
    "minnow": MobKind(
        name="minnow",
        size=(12, 6),
        health=1,
        speed=0.55,
        flee_speed=1.6,
        jump=0.0,
        damage=0,
        sight=3.0,
        drop="raw_fish",
        drop_chance=0.3,
        weight=0,
        swims=True,
        leaps=True,
    ),
    "carp": MobKind(
        name="carp",
        size=(28, 14),
        health=4,
        speed=0.2,
        flee_speed=0.7,
        jump=0.0,
        damage=0,
        sight=3.0,
        drop="raw_fish",
        drop_chance=1.0,
        drop_amount=2,
        weight=0,
        swims=True,
        leaps=True,
    ),
    "crayfish": MobKind(
        name="crayfish",
        size=(18, 10),
        health=3,
        speed=0.4,
        flee_speed=1.2,
        jump=0.0,
        damage=0,
        sight=3.0,
        drop="raw_fish",
        drop_chance=0.5,
        weight=0,
        swims=True,
        bottom=True,
        strolls=30,
    ),
    "tadpole": MobKind(
        name="tadpole",
        size=(10, 6),
        health=1,
        speed=0.4,
        flee_speed=1.2,
        jump=0.0,
        damage=0,
        sight=2.0,
        drop="slime_ball",
        drop_chance=0.0,
        weight=0,
        swims=True,
    ),
    "jellyfish": MobKind(
        name="jellyfish",
        size=(14, 16),
        health=2,
        speed=0.15,
        jump=0.0,
        damage=0,
        sight=0.0,
        drop="slime_ball",
        drop_chance=0.5,
        weight=0,
        swims=True,
        drifts=True,
        glows=True,
    ),
    "glowfish": MobKind(
        name="glowfish",
        size=(16, 8),
        health=2,
        speed=0.45,
        flee_speed=1.4,
        jump=0.0,
        damage=0,
        sight=3.0,
        drop="raw_fish",
        drop_chance=1.0,
        weight=0,
        swims=True,
        glows=True,
    ),
    "slime_baron": MobKind(
        name="slime_baron",
        hops=True,
        size=(72, 96),
        health=120,
        speed=0.35,
        jump=5.2,
        damage=4,
        sight=40.0,
        drop="slime_ball",
        drop_chance=1.0,
        weight=0,
        drop_amount=10,
        boss=True,
        art_scale=2,
        moves=("bounce", "lob"),
        bounces=3,
        splits_into="slime_baronet",
    ),
    "slime_baronet": MobKind(
        name="slime_baronet",
        hops=True,
        size=(48, 64),
        health=20,
        speed=0.45,
        jump=4.6,
        damage=3,
        sight=40.0,
        drop="slime_ball",
        drop_chance=1.0,
        weight=0,
        drop_amount=5,
        boss=True,
        art_scale=2,
        moves=("bounce",),
        bounces=2,
    ),
    "frost_warden": MobKind(
        name="frost_warden",
        undead=True,
        biome="tundra",
        size=(40, 80),
        health=240,
        speed=0.5,
        jump=4.4,
        damage=5,
        sight=40.0,
        drop="frost_core",
        drop_chance=1.0,
        drop_amount=3,
        weight=0,
        boss=True,
        trigger="frostbone",
        trigger_kills=10,
        shots=3,
        shot_item="frost_shard",
        shot_damage=3,
        shot_speed=7.0,
        shot_wait=110,
        shot_spread=1.5,
        minion="frostbone",
        minion_wait=500,
        minion_cap=2,
    ),
    "dune_pharaoh": MobKind(
        name="dune_pharaoh",
        undead=True,
        biome=("desert", "badlands"),
        size=(40, 84),
        health=320,
        speed=0.55,
        jump=4.4,
        damage=7,
        sight=40.0,
        drop="sun_shard",
        drop_chance=1.0,
        drop_amount=3,
        weight=0,
        boss=True,
        trigger="dune_shambler",
        trigger_kills=10,
        shots=4,
        shot_item="sand_dart",
        shot_damage=4,
        shot_speed=7.5,
        shot_wait=100,
        shot_spread=1.2,
        minion="dune_shambler",
        minion_wait=420,
        minion_cap=3,
    ),
    "bog_hag": MobKind(
        name="bog_hag",
        biome=("swamp", "jungle"),
        size=(44, 80),
        health=520,
        speed=0.6,
        jump=4.6,
        damage=8,
        sight=40.0,
        drop="bog_heart",
        drop_chance=1.0,
        drop_amount=3,
        weight=0,
        boss=True,
        trigger="spider",
        trigger_kills=12,
        shots=3,
        shot_item="bog_glob",
        shot_damage=4,
        shot_speed=5.5,
        shot_wait=130,
        shot_spread=2.0,
        shot_sticky=True,
        minion="spider",
        minion_wait=380,
        minion_cap=3,
    ),
    "abyss_wyrm": MobKind(
        name="abyss_wyrm",
        fireproof=True,
        flying=True,
        caves=True,
        size=(72, 48),
        health=760,
        speed=0.8,
        jump=0.0,
        damage=12,
        sight=60.0,
        drop="abyss_heart",
        drop_chance=1.0,
        drop_amount=3,
        weight=0,
        boss=True,
        trigger="bat",
        trigger_kills=15,
        shots=5,
        shot_item="ember_orb",
        shot_damage=6,
        shot_speed=7.0,
        shot_wait=90,
        shot_spread=1.5,
        minion="bat",
        minion_wait=300,
        minion_cap=4,
    ),
}
"""Every kind by name; each has a texture `mob/<name>.png`."""
STEP_HOP = 6.0
"""Upward speed of the hop a walker makes onto a block in its way."""
IDLE_DROP = 3
"""Tiles a walker that is not chasing steps down."""
CHASE_DROP = 2
"""Tiles lower a player must stand for a chasing creature to jump down."""
FISH_BOB = 0.15
"""How far, in pixels a tick, a fish bobs up and down."""
FISH_TURN = 240
"""Ticks after which a fish may turn round for no reason."""
LEAP_CHANCE = 1 / 1200
"""Chance each tick that a leaper at the surface jumps out."""
LEAP_SPEED = 5.5
"""Upward speed of a leap out of the water."""
LEAP_REACH = 2.5
"""How much faster a leap goes sideways than the swim."""
LEAP_LOOKAHEAD = 120
"""Ticks of a leap's arc followed to see where it comes down."""
DRIFT_PULSE = 100
DRIFT_PUSH = 14
"""Ticks between two pulses of a drifter, and ticks a pulse lasts."""
DRIFT_RISE = 0.6
DRIFT_SINK = 0.12
"""Upward speed in a pulse, and downward speed between pulses."""
CRAWL_SINK = 1.0
"""Fastest a bed walker sinks through water."""
BIRD_TURN = 300
"""Ticks after which a wandering bird turns round."""
FLUTTER_RATE = 0.25
FLUTTER_SIZE = 0.6
"""How fast and how far a flying creature bobs."""
KEEP_CLOSE = 0.6
"""Share of its distance below which a ranged creature backs off."""
SHOOT_EVERY = 110
"""Ticks between the arrows of a skeleton."""
HURT_TICKS = 12
"""Ticks a mob flashes after being hit."""
WATER_RISE = 0.8
"""Speed at which a creature floats up in water."""
WATER_WALK = 0.6
"""Share of its walking speed a creature keeps in water."""
WATER_HOP = 6.0
"""Upward speed of the hop that gets a creature out onto a bank."""
KNOCK_DECAY = 0.85
KNOCK_SPEED = 3.0
BOSS_WALL = 3
"""Blocks high a wall may be for a walking boss to jump over it."""
CHASER_WALL = 2
"""Blocks high a wall may be for a hostile creature chasing a player to jump
over it; anything else hops up one block only."""
GAP_WIDTH = 2
"""Widest gap, in tiles, a hostile chaser leaps to get at a player."""
BLOCK_LIMIT = 150
"""Ticks a chaser may stand held up by something in its way, before it gives
up on that player for a while."""
SULK_TICKS = 180
"""Ticks a chaser that gave up walks away from the obstacle."""
WALL_CLEAR = 8.0
"""Pixels a boss's jump over a wall rises beyond the wall's top."""
OVERLAP_ZONE = 5.0
"""Pixels either side of its target within which a chaser stops turning: it
would otherwise flip round every tick while standing on or in a player."""
DETOUR_TICKS = 40
"""Ticks a flying chaser keeps climbing after it bumps into something."""
DEFAULT_PUSH = 3
"""Knockback of an ordinary weapon, which shoves as far as `KNOCK_SPEED`."""
BOSS_PUSH = 0.35
"""Share of a shove a boss feels; it is also not knocked off the ground."""
KNOCK_STOP = 0.05
"""Push below which a creature stops sliding."""
FLEE_HOP_WAIT = 2
"""Ticks a hopping creature on the run rests between jumps."""
SHY_DEAD_ZONE = 8.0
"""Pixels either side of a player's column in which a shy swimmer keeps its
heading instead of choosing a side, so it does not shake over a player."""
SHY_HOLD = 30
"""Ticks a shy swimmer keeps darting off after the player is out of sight."""
ROOST_SEARCH = 8
"""Tiles above a bat in which it looks for a ceiling to hang from."""
ROOST_CLIMB = 0.5
"""Share of its flying speed a bat climbs at towards a ceiling."""
ROOST_WAKE = 6
"""Tiles a player must come within to wake a hanging bat."""
IDLE_HOP = 0.4
"""Chance a resting creature with nothing to chase hops anyway."""
HOP_REACH = 2.0
"""How much faster a hop travels than a walk."""
HOP_BOOST = 1.5
"""How much higher a hop goes than a hop over a step."""
CONTACT_COOLDOWN = 70
"""Ticks a player is safe after being touched."""
ACT_WOBBLE = "wobble"
"""A boss shudders on the spot before a long bounce."""
ACT_BOUNCE = "bounce"
"""A boss bounces towards where a player stood, off any wall it meets."""
ACT_PUFF = "puff"
"""A boss swells up before it lobs jelly."""
ACT_SPLIT = "split"
"""A badly hurt boss quivers before it breaks in two."""
ACT_CAST_VOLLEY = "volley"
"""What a boss is winding up when it casts: a volley, or nothing yet."""
ACT_CAST = "cast"
"""A boss that fires or calls helpers raises its arms first."""
CAST_TICKS = 24
"""Ticks a boss shows its volley coming before it fires, to react to."""
CALL_TICKS = 18
"""Ticks a boss keeps its arms up after calling helpers."""
CUE_LAND = "land"
"""A bouncing boss touched down: it leaves a puddle."""
CUE_LOB = "lob"
"""A boss that swelled up spits its globs now."""
CUE_SPLIT = "split"
"""A boss has quivered long enough and breaks in two now."""
WOBBLE_TICKS = 50
PUFF_TICKS = 55
SPLIT_TICKS = 40
"""Ticks each warning lasts, which is how long a player has to react."""
BOUNCE_LIFT = 8.0
"""Upward speed of a hop of the long bounce."""
BOUNCE_SPEED = 3.2
"""Sideways pixels per tick in a long bounce; a sprinting player is slower."""
BOUNCE_LIMIT = 300
"""Ticks after which a bounce that has not finished is given up."""
MOVE_REST = 150
"""Ticks a boss only hops between two moves; the time to hit it."""
MOVE_REACH = 14.0
"""Tiles within which a player draws a boss into its moves."""
SPLIT_SHARE = 1 / 3
"""Share of its health at or below which a boss splits in two."""
SPREAD_PUSH = 0.3
"""Pixels per tick two creatures right on top of each other are eased
apart, each; the push fades to nothing as they part."""
SPREAD_OVERLAP = 0.6
"""Share of its size within which creatures of a kind push each other."""


class Mob:
    """One creature."""

    def __init__(self, kind: MobKind, pos: tuple[float, float]) -> None:  # ruff: ignore[too-many-statements]
        """Place a mob with its top left corner at `pos`."""
        self.kind = kind
        self.body = Body(pos[0], pos[1], *kind.size)
        self.health = kind.health
        self.max_health = kind.health
        """Health it came with: a boss on another difficulty has more or
        less than its kind."""
        self.facing_left = False
        self.hurt = 0
        """Ticks left of the flash after a hit."""
        self.punch_free_at = 0
        """Game tick from which a bare hand may hit it again."""
        self.knock = 0.0
        """Horizontal push from a hit, fading away."""
        self.age = 0
        self.summon_wait = 0
        """Ticks until a boss may call up helpers again."""
        self.shoot_wait = SHOOT_EVERY // 2
        """Ticks until a ranged creature may shoot again."""
        self.hop_wait = HOP_WAIT[0]
        """Ticks a hopping creature still rests."""
        self.fleece = 0
        """Ticks until a shorn creature has grown its wool back."""
        self.baby = 0
        """Ticks until a baby has grown up; zero for an adult."""
        self.love = 0
        """Ticks an adult is still in the mood to breed."""
        self.breed_wait = 0
        """Ticks until an adult may breed again."""
        self.sitting = False
        """Whether a tamed wolf stays where it is."""
        self.bite_wait = 0
        """Ticks until a tamed wolf may bite again."""
        self.tamed = False
        """Whether a wolf follows players and leaves them alone."""
        self.roosting = False
        """Whether a bat is hanging from a block."""
        self.hop_speed = 0.0
        """Horizontal speed of the hop in progress."""
        self.stroll = 0
        """Ticks left of a stroll; between strolls it rests (`hop_wait`)."""
        self.fright = 0
        """Ticks a shy swimmer still darts off after losing sight of a
        player."""
        self.turned = False
        """Whether the last stroll ended at a wall or a drop and turned the
        creature round, so the next one starts the way it now faces."""
        self.lane = 0.0
        """Pixels to the side of a player it aims at, so that creatures
        arriving together stand side by side (see `Game._lane`)."""
        self.leaping = False
        """Whether a swimmer is in the air, out of a leap at the surface."""
        self.act = ""
        """The move a boss is making, one of the `ACT_` names; empty when it
        only hops about."""
        self.act_ticks = 0
        """Ticks left of the move's warning, or of a bounce."""
        self.rest = MOVE_REST // 2
        """Ticks until a boss may start its next move."""
        self.turn = 0
        """How many moves a boss has made, to pick the next."""
        self.bounces_left = 0
        """Hops left in a bounce."""
        self.bounce_dir = 1.0
        """Way a bounce goes, 1 to the right."""
        self.cue = ""
        """Something the game must do for a boss this tick, a `CUE_` name."""
        self.casting = ""
        """What the cast in progress is for: `ACT_CAST_VOLLEY`, or empty for a
        pose after calling helpers."""
        self.alert = 0
        """Ticks a hostile creature keeps hunting a player it lost sight of."""
        self.idle = 0
        """Ticks a hostile creature has gone without knowing where a player
        is; the game lets it go after a while (`IDLE_TICKS`)."""
        self.detour = 0
        """Ticks a flying chaser still climbs, round something in its way."""
        self.far = 0
        """Ticks a boss has stayed away from every player."""
        self.blocked = 0
        """Ticks a chasing walker has stood held up by a wall or a drop."""
        self.sulk = 0
        """Ticks a walker that gave up the chase still walks away."""
        self.cast_ready = False
        """Whether a boss's windup ended this tick: its volley goes now."""

    def make_baby(self) -> None:
        """Turn into a baby: half the size, until it has grown up."""
        self.baby = GROW_TICKS
        self._resize(self.kind.size[0] // 2, self.kind.size[1] // 2)

    def restore(self, pet: PetState) -> None:
        """Take on a saved tamed wolf's mood, health and age."""
        self.tamed = True
        self.health = min(max(pet.health, 1), self.kind.health)
        self.sitting = pet.sitting
        if pet.baby:
            self.baby = pet.baby
            self.body.w, self.body.h = (n // 2 for n in self.kind.size)

    def state(self) -> PetState:
        """Tell what to save of a tamed wolf.

        Returns:
            PetState: Its place, health, mood and age.

        """
        body = self.body
        return PetState(body.x, body.y, self.health, self.sitting, self.baby)

    def _resize(self, width: float, height: float) -> None:
        """Change the hitbox, keeping the feet where they are."""
        body = self.body
        body.x += (body.w - width) / 2
        body.y += body.h - height
        body.w, body.h = width, height

    def _age_up(self) -> None:
        """Count down to adulthood, and the moods of an adult."""
        if self.baby:
            self.baby -= 1
            if not self.baby:
                self._resize(*self.kind.size)
        self.love = max(0, self.love - 1)
        self.breed_wait = max(0, self.breed_wait - 1)

    def hit(self, damage: int, from_x: float, push: float = 1.0) -> bool:
        """Take damage and get pushed away from `from_x`.

        `push` scales the shove: a weapon's knockback relative to
        `DEFAULT_PUSH`. A boss is shoved less and not knocked up.

        Returns:
            bool: Whether it died.

        """
        self.health -= damage
        self.hurt = HURT_TICKS
        self.roosting = False
        away = 1.0 if self.body.center[0] >= from_x else -1.0
        self.knock = away * KNOCK_SPEED * push
        if self.kind.boss:
            self.knock *= BOSS_PUSH
        else:
            self.body.vy = -2.5
        return self.health <= 0

    def can_notice(self, target: tuple[float, float], tile_size: int) -> bool:
        """Tell whether a point is close enough for it to react to.

        A hanging bat only stirs for what comes near (`ROOST_WAKE`); anything
        else reacts within its sight. The game uses this to leave a creature
        unaware of a player it could see but cannot answer.

        Returns:
            bool: Whether the point lies within its reach.

        """
        reach = (ROOST_WAKE if self.roosting else self.kind.sight) * tile_size
        cx, cy = self.body.center
        return abs(target[0] - cx) < reach and abs(target[1] - cy) < reach

    def _walk_towards(self, dx: float, tile_size: int) -> float:
        """Horizontal speed for a target `dx` pixels away.

        A ranged creature backs off when close and waits at its distance.

        Returns:
            float: Speed, negative to the left.

        """
        speed = self.kind.speed
        if self.kind.ranged:
            keep = self.kind.keep * tile_size
            if abs(dx) < keep * KEEP_CLOSE:
                return -math.copysign(speed, dx)
            if abs(dx) < keep:
                return 0.0
        return math.copysign(speed, dx)

    def _climb(self, *, chasing: bool) -> int:
        """Work out how high a wall this creature jumps when walking.

        Returns:
            int: Blocks: a boss and a hostile chaser jump more than one.

        """
        if not chasing:
            return 1
        if self.kind.boss:
            return BOSS_WALL
        return CHASER_WALL if self.kind.hostile else 1

    def _hop(  # ruff: ignore[too-many-arguments]
        self,
        walk: float,
        tilemap: TileMap,
        tile_size: int,
        *,
        grounded: bool,
        gravity: float,
        fleeing: bool = False,
        drops: bool = False,
        climb: int = 1,
    ) -> float:
        """Rest on the ground, jump when rested, and travel only in the air.

        A hop towards a single block in the way goes at least as high as a
        walker's hop onto a step, so small hoppers get up it too.

        Returns:
            float: Horizontal speed for this tick.

        """
        if not grounded:
            return self.hop_speed
        self.hop_speed = 0.0
        if self.hop_wait > 0:
            self.hop_wait -= 1
            return 0.0
        self.hop_wait = random.randint(*HOP_WAIT)  # ruff: ignore[suspicious-non-cryptographic-random-usage]
        if not walk and random.random() > IDLE_HOP:  # ruff: ignore[suspicious-non-cryptographic-random-usage]
            return 0.0
        direction = walk or random.choice((-1.0, 1.0))  # ruff: ignore[suspicious-non-cryptographic-random-usage]
        speed = self.kind.speed * HOP_REACH
        if fleeing and self.kind.flee_speed > speed:
            speed = self.kind.flee_speed
            self.hop_wait = FLEE_HOP_WAIT
        self.hop_speed = math.copysign(speed, direction)
        self.facing_left = direction < 0
        lift = self.kind.jump * HOP_BOOST
        ahead = scout(
            tilemap,
            self.body,
            direction,
            tile_size,
            drop=IDLE_DROP,
            climb=climb,
        )
        if ahead is Ahead.STEP:
            lift = max(lift, STEP_HOP)
        elif ahead is Ahead.WALL and climb > 1:
            lift = max(
                lift,
                self._wall_lift(tilemap, direction, tile_size, gravity, climb),
            )
        verdict = Ahead.OPEN
        if not self._feet_wet(tilemap, tile_size):
            verdict = landing(
                tilemap,
                self.body,
                self.body.center[0]
                + self.hop_speed * 2 * lift / max(gravity, 0.01),
                tile_size,
                drop=IDLE_DROP,
                climb=climb,
            )
        if verdict is Ahead.HAZARD or (verdict is Ahead.CLIFF and not drops):
            # Not into a pit or lava: wait for another try.
            self.hop_speed = 0.0
            return 0.0
        self.body.vy = -lift
        return self.hop_speed

    def _roost(
        self,
        tilemap: TileMap,
        tile_size: int,
        target: tuple[float, float] | None,
    ) -> bool:
        """Keep a hanging creature still, or wake it.

        It wakes when a player comes close, when it is hurt, or when the
        block it hangs from is gone.

        Returns:
            bool: Whether it is still hanging, so nothing else moves.

        """
        if not self.roosting:
            return False
        body = self.body
        column = math.floor(body.center[0] / tile_size)
        row = math.floor((body.y - 1) / tile_size)
        near = (
            target is not None
            and math.hypot(
                target[0] - body.center[0], target[1] - body.center[1]
            )
            < ROOST_WAKE * tile_size
        )
        if (
            near
            or self.hurt
            or not tilemap.any_solid(column, row, column + 1, row + 1)
        ):
            self.roosting = False
            return False
        body.vy = 0.0
        self.knock = 0.0
        return True

    def _seek_ceiling(self, tilemap: TileMap, tile_size: int) -> float:
        """Climb towards a solid block overhead, if one is near.

        Returns:
            float: Vertical speed, negative is up; 0 with no ceiling near.

        """
        body = self.body
        column = math.floor(body.center[0] / tile_size)
        row = math.floor(body.y / tile_size)
        for rise in range(1, ROOST_SEARCH + 1):
            if tilemap.any_solid(
                column, row - rise, column + 1, row - rise + 1
            ):
                return -self.kind.speed * ROOST_CLIMB
        return 0.0

    def _flutter(  # ruff: ignore[complex-structure, too-many-branches]
        self,
        tilemap: TileMap,
        tile_size: int,
        target: tuple[float, float] | None,
        *,
        lured: bool = False,
    ) -> None:
        """Fly towards the target, bobbing up and down, or drift about."""
        body = self.body
        self.age += 1
        if self._roost(tilemap, tile_size, target):
            return
        vx = vy = 0.0
        chasing = False
        if target is not None:
            reach = self.kind.sight * tile_size
            dx = target[0] - body.center[0]
            dy = target[1] - body.center[1]
            if abs(dx) < reach and abs(dy) < reach:
                dist = math.hypot(dx, dy) or 1.0
                flee = self.kind.timid and not lured
                way = -1.0 if flee else 1.0
                near = lured and dist < LURE_STOP * tile_size
                # Right on top of the target it hangs there, facing as it was.
                on_top = not flee and abs(dx) < OVERLAP_ZONE
                vx = (
                    0.0
                    if near or on_top
                    else way * dx / dist * self.kind.speed
                )
                vy = 0.0 if flee or near else dy / dist * self.kind.speed
                if not on_top:
                    self.facing_left = vx < 0
                chasing = True
        if chasing and self.detour:
            # Round an obstacle it bumped into: over the top.
            self.detour -= 1
            vy -= self.kind.speed
        if not chasing and self.kind.timid:
            if self.age % BIRD_TURN == 0:
                self.facing_left = not self.facing_left
            vx = (-1.0 if self.facing_left else 1.0) * self.kind.speed / 2
        if not chasing and self.kind.roosts:
            vy = self._seek_ceiling(tilemap, tile_size)
        vy += math.sin(self.age * FLUTTER_RATE) * FLUTTER_SIZE
        body.vy = vy
        hits = move_and_collide(body, self._shoved(vx), vy, tilemap, tile_size)
        if hits.horizontal and self.kind.timid:
            self.facing_left = not self.facing_left
        elif hits.horizontal and chasing:
            self.detour = DETOUR_TICKS
        elif hits.up and self.detour:
            self.detour = 0
        if hits.up and self.kind.roosts and not chasing:
            self.roosting = True
            body.vy = 0.0
        self.knock *= KNOCK_DECAY
        if abs(self.knock) < 0.05:  # ruff: ignore[magic-value-comparison]
            self.knock = 0.0
        if self.hurt:
            self.hurt -= 1

    def _swim(
        self,
        tilemap: TileMap,
        physics: PhysicsConfig,
        tile_size: int,
        target: tuple[float, float] | None,
    ) -> None:
        """Swim along in water, turning at the edge; fall when stranded.

        A shy swimmer darts away from a player close by, a leaper now and
        then jumps out at the surface and a drifter pulses up and sinks.
        """
        body = self.body
        self.age += 1
        if self.leaping or not self._in_water(tilemap, tile_size):
            self._fly_out(tilemap, physics, tile_size)
            return
        if self.age % FISH_TURN == 0 and (self.age // FISH_TURN) % 3 == 0:
            self.facing_left = not self.facing_left
        speed = self.kind.speed
        shy = self._shy_of(target, tile_size)
        if shy:
            speed = self.kind.flee_speed
        direction = -1.0 if self.facing_left else 1.0
        if not self._water_ahead(tilemap, tile_size, direction):
            if shy:
                # Cornered, with the player behind it: it holds still, as
                # turning would only make it face the player again next tick.
                speed = 0.0
            else:
                self.facing_left = not self.facing_left
                direction = -direction
        leap_speed = direction * max(speed, 1.0) * LEAP_REACH / 2
        if (
            self.kind.leaps
            and self._at_surface(tilemap, tile_size)
            and random.random() < LEAP_CHANCE  # ruff: ignore[suspicious-non-cryptographic-random-usage]
            and self._leap_lands_wet(tilemap, physics, tile_size, leap_speed)
        ):
            self.leaping = True
            body.vy = -LEAP_SPEED
            self.hop_speed = leap_speed
            return
        rise = (
            self._drift(tilemap, tile_size)
            if self.kind.drifts
            else FISH_BOB * math.sin(self.age / 20.0)
        )
        hits = move_and_collide(
            body, direction * speed + self.knock, rise, tilemap, tile_size
        )
        body.vy = 0.0
        if hits.horizontal:
            self.facing_left = not self.facing_left
        self._fade_hit()

    def _leap_lands_wet(
        self,
        tilemap: TileMap,
        physics: PhysicsConfig,
        tile_size: int,
        speed: float,
    ) -> bool:
        """Follow a leap's arc to see that it comes down in water.

        A leap off the edge of a pond would strand the swimmer on the bank.

        Returns:
            bool: Whether the arc ends in water, not in rock or after a
            long fall.

        """
        cx, cy = self.body.center
        vy = -LEAP_SPEED
        for _ in range(LEAP_LOOKAHEAD):
            vy = min(vy + physics.gravity, physics.max_fall_speed)
            cx += speed
            cy += vy
            column, row = (
                math.floor(cx / tile_size),
                math.floor(cy / tile_size),
            )
            if tilemap.any_solid(column, row, column + 1, row + 1):
                return False
            if vy > 0 and tilemap.any_water(column, row, column + 1, row + 1):
                return True
        return False

    def _fly_out(
        self, tilemap: TileMap, physics: PhysicsConfig, tile_size: int
    ) -> None:
        """Fall through the air: out of a leap, or stranded on land."""
        body = self.body
        body.vy = min(body.vy + physics.gravity, physics.max_fall_speed)
        hits = move_and_collide(
            body,
            self.hop_speed if self.leaping else 0.0,
            body.vy,
            tilemap,
            tile_size,
        )
        if hits.down or hits.up:
            body.vy = 0.0
        back = body.vy > 0 and self._in_water(tilemap, tile_size)
        if self.leaping and (back or hits.down):
            self.leaping = False
            self.hop_speed = 0.0
            body.vy = 0.0
        self._fade_hit()

    def _shy_of(
        self, target: tuple[float, float] | None, tile_size: int
    ) -> bool:
        """Turn a shy swimmer away from a player within its sight.

        Returns:
            bool: Whether it is getting away.

        """
        if self.kind.flee_speed <= 0:
            return False
        cx, cy = self.body.center
        reach = self.kind.sight * tile_size
        if (
            target is None
            or abs(target[0] - cx) >= reach
            or abs(target[1] - cy) >= reach
        ):
            # Out of sight, it keeps going a little, so it does not turn
            # back the moment it is clear and come within sight again.
            if self.fright:
                self.fright -= 1
                return True
            return False
        self.fright = SHY_HOLD
        if abs(target[0] - cx) > SHY_DEAD_ZONE:
            self.facing_left = target[0] > cx
        return True

    def _water_ahead(
        self, tilemap: TileMap, tile_size: int, direction: float
    ) -> bool:
        """Tell whether there is water just ahead, at the middle height.

        Returns:
            bool: True if it may go on that way.

        """
        body = self.body
        column = math.floor(
            (body.center[0] + direction * (body.w / 2 + 2)) / tile_size
        )
        row = math.floor(body.center[1] / tile_size)
        return tilemap.any_water(column, row, column + 1, row + 1)

    def _at_surface(self, tilemap: TileMap, tile_size: int) -> bool:
        """Tell whether open air lies just over a swimmer.

        Returns:
            bool: True if its top is within half a tile of the surface.

        """
        body = self.body
        column = math.floor(body.center[0] / tile_size)
        row = math.floor((body.y - tile_size / 2) / tile_size)
        return not tilemap.any_liquid(
            column, row, column + 1, row + 1
        ) and not tilemap.any_solid(column, row, column + 1, row + 1)

    def _drift(self, tilemap: TileMap, tile_size: int) -> float:
        """Pulse upwards now and then, and sink slowly in between.

        It stays under the surface and does not sink into the bed.

        Returns:
            float: Vertical speed for this tick, negative is up.

        """
        body = self.body
        column = math.floor(body.center[0] / tile_size)
        if self.age % DRIFT_PULSE < DRIFT_PUSH:
            row = math.floor((body.y - 2) / tile_size)
            if tilemap.any_water(column, row, column + 1, row + 1):
                return -DRIFT_RISE
            return 0.0
        row = math.floor((body.y + body.h + 2) / tile_size)
        if tilemap.any_solid(column, row, column + 1, row + 1):
            return 0.0
        return DRIFT_SINK

    def _crawl(
        self,
        tilemap: TileMap,
        physics: PhysicsConfig,
        tile_size: int,
        target: tuple[float, float] | None,
    ) -> None:
        """Walk the bed of the water, scuttling off from a player close by.

        It sinks to the bed, wanders there and turns back where the water
        ends; on dry land it only falls.
        """
        body = self.body
        self.age += 1
        wet = self._in_water(tilemap, tile_size)
        body.vy = min(
            body.vy + physics.gravity,
            CRAWL_SINK if wet else physics.max_fall_speed,
        )
        walk = 0.0
        if wet and body.collisions.down:
            shy = self._shy_of(target, tile_size)
            if shy:
                walk = (
                    -self.kind.flee_speed
                    if self.facing_left
                    else (self.kind.flee_speed)
                )
            else:
                walk = self._stroll()
            if walk and not self._water_ahead(
                tilemap, tile_size, math.copysign(1.0, walk)
            ):
                self.stroll = 0
                # Cornered, a shy one holds still and keeps facing away.
                self.facing_left = (
                    self.facing_left if shy else not self.facing_left
                )
                self.turned = not shy
                walk = 0.0
        hits = move_and_collide(
            body, walk + self.knock, body.vy, tilemap, tile_size
        )
        if hits.down or hits.up:
            body.vy = 0.0
        if hits.horizontal:
            self.stroll = 0
            self.facing_left = not self.facing_left
            self.turned = True
        self._fade_hit()

    def _in_water(self, tilemap: TileMap, tile_size: int) -> bool:
        """Whether the creature's middle is in water; lava is not water.

        Returns:
            bool: Whether its middle tile holds water.

        """
        cx, cy = self.body.center
        x, y = math.floor(cx / tile_size), math.floor(cy / tile_size)
        return tilemap.any_water(x, y, x + 1, y + 1)

    def _in_liquid(self, tilemap: TileMap, tile_size: int) -> bool:
        """Whether the creature's middle is in any liquid, lava too.

        Returns:
            bool: Whether its middle tile holds a liquid.

        """
        cx, cy = self.body.center
        x, y = math.floor(cx / tile_size), math.floor(cy / tile_size)
        return tilemap.any_liquid(x, y, x + 1, y + 1)

    def _feet_wet(self, tilemap: TileMap, tile_size: int) -> bool:
        """Whether the creature's feet are in water, so it may hop out.

        Returns:
            bool: Whether its feet are in a liquid.

        """
        body = self.body
        row = math.floor((body.y + body.h - 1) / tile_size)
        left = math.floor(body.x / tile_size)
        right = math.floor((body.x + body.w - 1) / tile_size)
        return tilemap.any_liquid(left, row, right + 1, row + 1)

    def _shoved(self, walk: float) -> float:
        """Add a shove to the way a creature is going this tick.

        Standing still, the weak tail of a shove is lost: it would push a
        creature out of the spot it stops in (right on top of its target)
        and its walk would bring it back, over and over, a sideways shake.
        A boss just hit is not driven back past its own pace either, and
        not moved at all when standing still: the hit only slows or stops
        it. (The heirs of a split boss are shoved apart as before.) None is
        driven back at all while it casts.

        Returns:
            float: The sideways move for this tick.

        """
        if self.act == ACT_CAST:
            # Arms up: a hit does not slide the boss, now or afterwards.
            self.knock = 0.0
        total = walk + self.knock
        if walk == 0 and abs(self.knock) < self.kind.speed:
            return 0.0
        if (
            self.kind.boss
            and self.hurt
            and (walk == 0 or (walk * self.knock < 0 and walk * total < 0))
        ):
            return 0.0
        return total

    def _fade_hit(self) -> None:
        """Let the push and the flash of a hit die down."""
        self.knock *= KNOCK_DECAY
        if abs(self.knock) < KNOCK_STOP:
            self.knock = 0.0
        if self.hurt:
            self.hurt -= 1

    def _stand(
        self, tilemap: TileMap, physics: PhysicsConfig, tile_size: int
    ) -> None:
        """Stay put on the ground, shuddering; only a hit moves a boss.

        Not even a hit moves one with its arms up: the shove of a hit during
        a cast is dropped, so the cast animation does not slide.
        """
        body = self.body
        body.vy = min(body.vy + physics.gravity, physics.max_fall_speed)
        if self.act == ACT_CAST:
            self.knock = 0.0
        hits = move_and_collide(body, self.knock, body.vy, tilemap, tile_size)
        if hits.down or hits.up:
            body.vy = 0.0
        self._fade_hit()

    def _launch(self, target: tuple[float, float] | None) -> None:
        """Leap into a long bounce towards where the target stands."""
        body = self.body
        if target is not None:
            self.bounce_dir = 1.0 if target[0] >= body.center[0] else -1.0
        self.facing_left = self.bounce_dir < 0
        self.act = ACT_BOUNCE
        self.act_ticks = BOUNCE_LIMIT
        self.bounces_left = self.kind.bounces
        body.vy = -BOUNCE_LIFT

    def _bounce(
        self, tilemap: TileMap, physics: PhysicsConfig, tile_size: int
    ) -> None:
        """Fly one tick of a long bounce.

        It rebounds off walls, hops again on landing, and rests after the
        last hop.
        """
        body = self.body
        body.vy = min(body.vy + physics.gravity, physics.max_fall_speed)
        hits = move_and_collide(
            body,
            self.bounce_dir * BOUNCE_SPEED + self.knock,
            body.vy,
            tilemap,
            tile_size,
        )
        self.act_ticks -= 1
        if hits.horizontal:
            self.bounce_dir = -self.bounce_dir
            self.facing_left = self.bounce_dir < 0
        if hits.up:
            body.vy = 0.0
        if hits.down:
            body.vy = 0.0
            self.cue = CUE_LAND
            self.bounces_left -= 1
            if self.bounces_left > 0 and self.act_ticks > 0:
                body.vy = -BOUNCE_LIFT
            else:
                self.act = ""
                self.rest = MOVE_REST
        elif self.act_ticks <= 0:
            self.act = ""
            self.rest = MOVE_REST
        self._fade_hit()

    def _begin_move(
        self, target: tuple[float, float] | None, tile_size: int
    ) -> None:
        """Start the next move, with its warning, if a target is near."""
        body = self.body
        reach = MOVE_REACH * tile_size
        if (
            target is None
            or not body.collisions.down
            or abs(target[0] - body.center[0]) > reach
            or abs(target[1] - body.center[1]) > reach
        ):
            return
        move = self.kind.moves[self.turn % len(self.kind.moves)]
        self.turn += 1
        self.facing_left = target[0] < body.center[0]
        if move == ACT_BOUNCE:
            self.act, self.act_ticks = ACT_WOBBLE, WOBBLE_TICKS
        else:
            self.act, self.act_ticks = ACT_PUFF, PUFF_TICKS

    def _warn(self, target: tuple[float, float] | None) -> None:
        """Count a move's warning down, and carry the move out at its end."""
        self.act_ticks -= 1
        if self.act_ticks > 0:
            return
        if self.act == ACT_WOBBLE:
            self._launch(target)
        elif self.act == ACT_PUFF:
            self.cue = CUE_LOB
            self.act = ""
            self.rest = MOVE_REST
        elif self.act == ACT_SPLIT:
            self.cue = CUE_SPLIT

    def _check_split(self) -> None:
        """Start quivering once too hurt to go on in one piece."""
        if (
            self.kind.splits_into is not None
            and self.act != ACT_SPLIT
            and self.health <= self.max_health * SPLIT_SHARE
        ):
            self.act, self.act_ticks = ACT_SPLIT, SPLIT_TICKS

    def _brawl(
        self,
        tilemap: TileMap,
        physics: PhysicsConfig,
        tile_size: int,
        target: tuple[float, float] | None,
    ) -> bool:
        """Work through a boss's moves: a warning, then the move itself.

        Between moves the boss hops about like a slime. Badly hurt, it
        quivers and then breaks in two, if it has heirs.

        Returns:
            bool: Whether a move moved the boss this tick, so that it does
            not hop as well.

        """
        self.cue = ""
        self._check_split()
        if self.act == ACT_BOUNCE:
            self._bounce(tilemap, physics, tile_size)
            return True
        if self.act:
            self._stand(tilemap, physics, tile_size)
            self._warn(target)
            return True
        if self.rest > 0:
            self.rest -= 1
            return False
        self._begin_move(target, tile_size)
        return False

    def _chases_down(
        self,
        target: tuple[float, float] | None,
        tile_size: int,
        *,
        chasing: bool,
    ) -> bool:
        """Tell whether a hostile chaser may drop down a cliff to its target.

        Returns:
            bool: True if the target stands well below its feet.

        """
        if target is None or not chasing or not self.kind.hostile:
            return False
        body = self.body
        return target[1] - (body.y + body.h) > CHASE_DROP * tile_size

    def _wall_lift(
        self,
        tilemap: TileMap,
        walk: float,
        tile_size: int,
        gravity: float,
        limit: int,
    ) -> float:
        """Work out the hop that gets over a wall of up to `limit` blocks.

        Returns:
            float: Upward speed that clears its top, 0 if it is too high or
            there is no room to jump up it.

        """
        rise = wall_rise(tilemap, self.body, walk, tile_size, limit)
        if not rise:
            return 0.0
        return math.sqrt(2 * gravity * (rise * tile_size + WALL_CLEAR))

    def _look_ahead(  # ruff: ignore[too-many-arguments]
        self,
        walk: float,
        tilemap: TileMap,
        tile_size: int,
        target: tuple[float, float] | None,
        gravity: float,
        *,
        chasing: bool,
    ) -> tuple[float, float]:
        """Check the way ahead before a step: hop up a block, or stop.

        A creature stops at a wall, at lava and deep water, and at a drop
        it will not take. One that chases a player standing lower jumps
        down a cliff, but never into a hazard. A boss that chases jumps
        over a wall of up to `BOSS_WALL` blocks, a hostile chaser over one
        of `CHASER_WALL`, and the latter also leaps a gap of up to
        `GAP_WIDTH` tiles with ground on the far side.

        Returns:
            tuple[float, float]: The speed to walk at, and the upward speed
            of the hop to make now (zero for none).

        """
        kind = self.kind
        if (
            not walk
            or not self.body.collisions.down
            or kind.hops
            or kind.moves
        ):
            return walk, 0.0
        body = self.body
        climb = self._climb(chasing=chasing)
        ahead = scout(
            tilemap, body, walk, tile_size, drop=IDLE_DROP, climb=climb
        )
        if ahead is Ahead.STEP:
            return walk, STEP_HOP
        if ahead is Ahead.WALL and climb > 1:
            lift = self._wall_lift(tilemap, walk, tile_size, gravity, climb)
            if lift:
                return walk, lift
        down = self._chases_down(target, tile_size, chasing=chasing)
        if ahead is Ahead.CLIFF and not down and chasing and kind.hostile:
            speed = gap_leap(
                tilemap,
                body,
                walk,
                tile_size,
                width=GAP_WIDTH,
                gravity=gravity,
            )
            if speed:
                self.hop_speed = speed
                return speed, GAP_RISE
        stopped = ahead in {Ahead.WALL, Ahead.HAZARD} or (
            ahead is Ahead.CLIFF and not down
        )
        return (0.0 if stopped else walk), 0.0

    def _leaping(self, walk: float, *, grounded: bool) -> float:
        """Keep a walker's leap over a gap going at its own speed.

        Returns:
            float: The speed to walk at: the leap's while in the air.

        """
        if self.kind.hops:
            return walk
        if grounded:
            self.hop_speed = 0.0
        elif self.hop_speed:
            return self.hop_speed
        return walk

    def _give_up(
        self, target: tuple[float, float] | None, *, held_up: bool
    ) -> None:
        """Count the ticks a chaser is held up, and turn it away at the limit.

        Having waited `BLOCK_LIMIT` ticks at a wall or a gap it cannot pass,
        it walks the other way for `SULK_TICKS` and then tries again. A boss
        never gives up.
        """
        if (
            not held_up
            or target is None
            or not self.kind.hostile
            or self.kind.boss
        ):
            self.blocked = 0
            return
        self.blocked += 1
        if self.blocked >= BLOCK_LIMIT:
            self.blocked = 0
            self.sulk = SULK_TICKS
            self.facing_left = target[0] > self.body.center[0]

    def _react(
        self,
        target: tuple[float, float] | None,
        tile_size: int,
        *,
        lured: bool,
    ) -> tuple[float, bool, bool]:
        """Walk at a target within sight: towards it, or away if timid.

        A `lured` timid creature follows instead, and stops close by.

        Returns:
            tuple[float, bool, bool]: The speed to walk at, whether it
            flees, and whether it noticed the target at all.

        """
        if target is None:
            return 0.0, False, False
        cx = self.body.center[0]
        reach = self.kind.sight * tile_size
        if (
            abs(target[0] - cx) >= reach
            or abs(target[1] - self.body.y) >= reach
        ):
            return 0.0, False, False
        walk = self._walk_towards(target[0] - cx, tile_size)
        fleeing = self.kind.timid and not lured
        if not fleeing and abs(target[0] - cx) < OVERLAP_ZONE:
            return 0.0, False, True
        if fleeing:
            walk = -math.copysign(max(abs(walk), self.kind.flee_speed), walk)
        elif lured and abs(target[0] - cx) < LURE_STOP * tile_size:
            walk = 0.0
        self.facing_left = walk < 0 if walk else target[0] < cx
        return walk, fleeing, True

    def _stroll(self) -> float:
        """Rest a while, then walk a short way one way or the other.

        Returns:
            float: Horizontal speed for this tick, 0 while resting.

        """
        if self.stroll > 0:
            self.stroll -= 1
            return -self.kind.speed if self.facing_left else self.kind.speed
        if self.hop_wait > 0:
            self.hop_wait -= 1
            return 0.0
        self.hop_wait = random.randint(*self.kind.rests)  # ruff: ignore[suspicious-non-cryptographic-random-usage]
        self.stroll = self.kind.strolls
        if self.turned:
            # The last stroll met a wall or a drop: this one goes the other
            # way, as the turn already faces it.
            self.turned = False
        else:
            self.facing_left = random.choice((True, False))  # ruff: ignore[suspicious-non-cryptographic-random-usage]
        return 0.0

    def _cast(self) -> bool:
        """Count a boss's raised arms down; its volley goes at the end.

        Returns:
            bool: Whether the boss still has its arms up.

        """
        self.cast_ready = False
        if self.act != ACT_CAST:
            return False
        self.act_ticks -= 1
        if self.act_ticks > 0:
            return True
        self.act = ""
        self.cast_ready = self.casting == ACT_CAST_VOLLEY
        return False

    def tick(  # ruff: ignore[complex-structure, too-many-branches]
        self,
        tilemap: TileMap,
        physics: PhysicsConfig,
        tile_size: int,
        target: tuple[float, float] | None,
        *,
        lured: bool = False,
    ) -> None:
        """Advance one tick, walking towards `target` if there is one.

        A `lured` timid creature follows the target instead of fleeing.
        """
        body = self.body
        self._age_up()
        if self._cast():
            # A boss standing with its arms up does not walk on.
            target = None
        if self.kind.swims and self.kind.bottom:
            self._crawl(tilemap, physics, tile_size, target)
            return
        if self.kind.swims:
            self._swim(tilemap, physics, tile_size, target)
            return
        if self.kind.flying:
            self._flutter(tilemap, tile_size, target, lured=lured)
            return
        if self.kind.moves and self._brawl(
            tilemap, physics, tile_size, target
        ):
            return
        sulking = self.sulk > 0
        if sulking:
            # Having given up on a player, it does not look at them for now.
            self.sulk -= 1
            target = None
        walk, fleeing, noticed = self._react(target, tile_size, lured=lured)
        strolling = False
        if sulking:
            walk = -self.kind.speed if self.facing_left else self.kind.speed
            strolling = True
        elif not noticed and self.kind.strolls:
            walk = self._stroll()
            strolling = bool(walk)
        body.vy = min(body.vy + physics.gravity, physics.max_fall_speed)
        if self._in_liquid(tilemap, tile_size):
            # Creatures bob up to the surface instead of sinking.
            body.vy = -WATER_RISE
            walk *= WATER_WALK
        wet = self._feet_wet(tilemap, tile_size)
        grounded = body.collisions.down
        walk = self._leaping(walk, grounded=grounded)
        asked = walk
        chasing = not fleeing and not strolling
        walk, hop_lift = self._look_ahead(
            walk,
            tilemap,
            tile_size,
            target,
            physics.gravity,
            chasing=chasing,
        )
        self._give_up(target, held_up=bool(asked) and not walk and chasing)
        if strolling and not walk:
            # Something in the way: turn round, and go that way next time.
            self.stroll = 0
            self.facing_left = not self.facing_left
            self.turned = True
        if self.kind.hops:
            walk = self._hop(
                walk,
                tilemap,
                tile_size,
                grounded=grounded,
                gravity=physics.gravity,
                fleeing=fleeing,
                drops=self._chases_down(
                    target, tile_size, chasing=not fleeing
                ),
                climb=self._climb(chasing=chasing),
            )
        hits = move_and_collide(
            body, self._shoved(walk), body.vy, tilemap, tile_size
        )
        if hits.down or hits.up:
            body.vy = 0.0
        if hop_lift:
            body.vy = -hop_lift
        elif hits.horizontal and (grounded or hits.down or wet):
            # A bump into a wall never weakens a hop already under way.
            bump = max(self.kind.jump, WATER_HOP) if wet else self.kind.jump
            body.vy = min(body.vy, -bump)
        self._fade_hit()


def spread_apart(
    mobs: Mapping[int, Mob], tilemap: TileMap, tile_size: int
) -> None:
    """Ease creatures that stack on one spot apart, a little each tick.

    Only kinds that `spreads` take part, and only those of the same kind
    overlapping: where they are walled in together they spread out over the
    room instead of piling up on one tile. The push is small, fades as they
    part and stops at walls; a flier also eases up or down, unless it hangs
    from a roost. Fully deterministic: of two creatures at the very same
    place the one with the lower id goes left (and up), and every push is
    worked out before any creature moves.
    """
    crowds: dict[str, list[tuple[float, int, Mob]]] = {}
    for mob_id, mob in mobs.items():
        if mob.kind.spreads and not mob.tamed:
            crowds.setdefault(mob.kind.name, []).append((
                mob.body.center[0],
                mob_id,
                mob,
            ))
    for crowd in crowds.values():
        if len(crowd) > 1:
            # Ids differ, so the creatures themselves are never compared.
            _spread_crowd(sorted(crowd), tilemap, tile_size)


def _spread_crowd(
    crowd: list[tuple[float, int, Mob]], tilemap: TileMap, tile_size: int
) -> None:
    """Ease apart the creatures of one kind, ordered left to right."""
    widest = max(mob.body.w for _, _, mob in crowd) * SPREAD_OVERLAP
    shoves: dict[int, list[float]] = {}
    for index, (ax, a_id, a) in enumerate(crowd):
        for bx, b_id, b in crowd[index + 1 :]:
            if bx - ax >= widest:
                break
            reach_x = SPREAD_OVERLAP * max(a.body.w, b.body.w)
            reach_y = SPREAD_OVERLAP * max(a.body.h, b.body.h)
            dy = b.body.center[1] - a.body.center[1]
            if bx - ax >= reach_x or abs(dy) >= reach_y:
                continue
            push_x = SPREAD_PUSH * (1 - (bx - ax) / reach_x)
            push_y = SPREAD_PUSH * (1 - abs(dy) / reach_y)
            up = -1.0 if dy >= 0 else 1.0
            for mob_id, side, lift in ((a_id, -1.0, up), (b_id, 1.0, -up)):
                shove = shoves.setdefault(mob_id, [0.0, 0.0])
                shove[0] += side * push_x
                shove[1] += lift * push_y
    for _, mob_id, mob in crowd:
        shove = shoves.get(mob_id)
        if shove is None:
            continue
        dx = max(-SPREAD_PUSH, min(SPREAD_PUSH, shove[0]))
        dy = 0.0
        if mob.kind.flying and not mob.roosting:
            dy = max(-SPREAD_PUSH, min(SPREAD_PUSH, shove[1]))
        body = mob.body
        # Not a move of its own: what it was touching stays as it was.
        touching = body.collisions
        move_and_collide(body, dx, dy, tilemap, tile_size)
        body.collisions = touching
