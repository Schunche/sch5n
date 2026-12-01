# Copyright (c) 2026 Schunche
"""Hostile creatures: they come out at night and chase players."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.game.mob_ground import Ahead, scout
from sch5n.game.physics import Body, move_and_collide

if TYPE_CHECKING:
    from sch5n.game.config import PhysicsConfig
    from sch5n.world.tilemap import TileMap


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
        damage=3,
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
        drop="stick",
        drop_chance=0.5,
        extra_drop="feather",
        weight=0,
        flying=True,
        timid=True,
    ),
    "zombie": MobKind(
        name="zombie",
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
    ),
    "skeleton": MobKind(
        name="skeleton",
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
KNOCK_STOP = 0.05
"""Push below which a creature stops sliding."""
HOP_WAIT = (25, 55)
"""Fewest and most ticks a hopping creature rests between jumps."""
FLEE_HOP_WAIT = 2
"""Ticks a hopping creature on the run rests between jumps."""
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


class Mob:
    """One creature."""

    def __init__(self, kind: MobKind, pos: tuple[float, float]) -> None:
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

    def hit(self, damage: int, from_x: float) -> bool:
        """Take damage and get pushed away from `from_x`.

        Returns:
            bool: Whether it died.

        """
        self.health -= damage
        self.hurt = HURT_TICKS
        self.roosting = False
        away = 1.0 if self.body.center[0] >= from_x else -1.0
        self.knock = away * KNOCK_SPEED
        self.body.vy = -2.5
        return self.health <= 0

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

    def _hop(
        self,
        walk: float,
        tilemap: TileMap,
        tile_size: int,
        *,
        grounded: bool,
        fleeing: bool = False,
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
        ahead = scout(tilemap, self.body, direction, tile_size, drop=IDLE_DROP)
        if ahead is Ahead.STEP:
            lift = max(lift, STEP_HOP)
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

    def _flutter(  # ruff: ignore[complex-structure]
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
                vx = 0.0 if near else way * dx / dist * self.kind.speed
                vy = 0.0 if flee or near else dy / dist * self.kind.speed
                self.facing_left = vx < 0
                chasing = True
        if not chasing and self.kind.timid:
            if self.age % BIRD_TURN == 0:
                self.facing_left = not self.facing_left
            vx = (-1.0 if self.facing_left else 1.0) * self.kind.speed / 2
        if not chasing and self.kind.roosts:
            vy = self._seek_ceiling(tilemap, tile_size)
        vy += math.sin(self.age * FLUTTER_RATE) * FLUTTER_SIZE
        body.vy = vy
        hits = move_and_collide(body, vx + self.knock, vy, tilemap, tile_size)
        if hits.horizontal and self.kind.timid:
            self.facing_left = not self.facing_left
        if hits.up and self.kind.roosts and not chasing:
            self.roosting = True
            body.vy = 0.0
        self.knock *= KNOCK_DECAY
        if abs(self.knock) < 0.05:  # ruff: ignore[magic-value-comparison]
            self.knock = 0.0
        if self.hurt:
            self.hurt -= 1

    def _swim(
        self, tilemap: TileMap, physics: PhysicsConfig, tile_size: int
    ) -> None:
        """Drift along in water, turning at the edge; fall when stranded."""
        body = self.body
        self.age += 1
        if not self._in_water(tilemap, tile_size):
            body.vy = min(body.vy + physics.gravity, physics.max_fall_speed)
            hits = move_and_collide(body, 0.0, body.vy, tilemap, tile_size)
            if hits.down or hits.up:
                body.vy = 0.0
            return
        if self.age % FISH_TURN == 0 and (self.age // FISH_TURN) % 3 == 0:
            self.facing_left = not self.facing_left
        direction = -1.0 if self.facing_left else 1.0
        ahead = (body.center[0] + direction * (body.w / 2 + 2)) / tile_size
        row = body.center[1] / tile_size
        if not tilemap.any_liquid(
            math.floor(ahead),
            math.floor(row),
            math.floor(ahead) + 1,
            math.floor(row) + 1,
        ):
            self.facing_left = not self.facing_left
            direction = -direction
        bob = FISH_BOB * math.sin(self.age / 20.0)
        hits = move_and_collide(
            body,
            direction * self.kind.speed + self.knock,
            bob,
            tilemap,
            tile_size,
        )
        body.vy = 0.0
        if hits.horizontal:
            self.facing_left = not self.facing_left
        self.knock *= KNOCK_DECAY

    def _in_water(self, tilemap: TileMap, tile_size: int) -> bool:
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
        """Stay put on the ground, shuddering; only a hit moves a boss."""
        body = self.body
        body.vy = min(body.vy + physics.gravity, physics.max_fall_speed)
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

    def _look_ahead(
        self,
        walk: float,
        tilemap: TileMap,
        tile_size: int,
        target: tuple[float, float] | None,
        *,
        chasing: bool,
    ) -> tuple[float, bool]:
        """Check the way ahead before a step: hop up a block, or stop.

        A creature stops at a wall, at lava and deep water, and at a drop
        it will not take. One that chases a player standing lower jumps
        down a cliff, but never into a hazard.

        Returns:
            tuple[float, bool]: The speed to walk at, and whether to hop up
            a block now.

        """
        kind = self.kind
        if not walk or not self.body.collisions.down or kind.hops or kind.boss:
            return walk, False
        body = self.body
        ahead = scout(tilemap, body, walk, tile_size, drop=IDLE_DROP)
        if ahead is Ahead.STEP:
            return walk, True
        if ahead is Ahead.CLIFF and chasing and target is not None:
            lower = target[1] - (body.y + body.h) > CHASE_DROP * tile_size
            if lower and kind.hostile:
                return walk, False
        if ahead in {Ahead.WALL, Ahead.CLIFF, Ahead.HAZARD}:
            return 0.0, False
        return walk, False

    def tick(  # ruff: ignore[complex-structure]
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
        if self.kind.swims:
            self._swim(tilemap, physics, tile_size)
            return
        if self.kind.flying:
            self._flutter(tilemap, tile_size, target, lured=lured)
            return
        if self.kind.moves and self._brawl(
            tilemap, physics, tile_size, target
        ):
            return
        walk = 0.0
        fleeing = False
        if target is not None:
            cx = body.center[0]
            reach = self.kind.sight * tile_size
            if abs(target[0] - cx) < reach and abs(target[1] - body.y) < reach:
                walk = self._walk_towards(target[0] - cx, tile_size)
                if self.kind.timid and not lured:
                    walk = -math.copysign(
                        max(abs(walk), self.kind.flee_speed), walk
                    )
                    fleeing = True
                elif lured and abs(target[0] - cx) < LURE_STOP * tile_size:
                    walk = 0.0
                self.facing_left = walk < 0 if walk else target[0] < cx
        body.vy = min(body.vy + physics.gravity, physics.max_fall_speed)
        if self._in_water(tilemap, tile_size):
            # Creatures bob up to the surface instead of sinking.
            body.vy = -WATER_RISE
            walk *= WATER_WALK
        wet = self._feet_wet(tilemap, tile_size)
        grounded = body.collisions.down
        walk, hopping = self._look_ahead(
            walk,
            tilemap,
            tile_size,
            target,
            chasing=not fleeing,
        )
        if self.kind.hops:
            walk = self._hop(
                walk, tilemap, tile_size, grounded=grounded, fleeing=fleeing
            )
        hits = move_and_collide(
            body, walk + self.knock, body.vy, tilemap, tile_size
        )
        if hits.down or hits.up:
            body.vy = 0.0
        if hopping:
            body.vy = -STEP_HOP
        elif hits.horizontal and (grounded or hits.down or wet):
            # A bump into a wall never weakens a hop already under way.
            bump = max(self.kind.jump, WATER_HOP) if wet else self.kind.jump
            body.vy = min(body.vy, -bump)
        self._fade_hit()
