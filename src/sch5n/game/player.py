# Copyright (c) 2026 Schunche
"""The player character: movement, jumping and wall sliding."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from sch5n.game import grapple
from sch5n.game.config import GameMode
from sch5n.game.content import SWORD
from sch5n.game.effects import FEATHER_FALL_SPEED, EffectKind
from sch5n.game.grapple import Hook, HookState
from sch5n.game.physics import Body, approach, move_and_collide
from sch5n.game.sight import eye_of, line_of_sight
from sch5n.game.swordplay import COMBO_SLACK, next_style

if TYPE_CHECKING:
    from sch5n.game.config import GameConfig
    from sch5n.game.content import ItemDef
    from sch5n.game.inventory import Inventory
    from sch5n.game.physics import Collisions
    from sch5n.game.vitals import Vitals
    from sch5n.world.tilemap import TileMap


HEAD_OFFSET = 8
TREAD_DEPTH = 0.5
"""How far under the middle of the body, in tiles, water must be for a
swimmer holding jump to tread it at the surface."""
WEB_SPEED = 0.6
"""Fastest a player moves, sideways or down, inside a cobweb."""
"""Pixels below the top of the body where the eyes are."""
BREATH_REFILL = 6
"""Ticks of air a player takes back each tick with the head in the open."""
SPRINT_SPEED = 1.5
"""How much faster a sprinting player runs."""
SLICK_GRIP = 0.15
"""Share of its grip a player keeps on slippery ground."""
STRIKE_AT = 0.6
"""How far into a tool swing (0 to 1) it lands on the tile it is aimed at."""
GROUND_REACH = 0.5
"""Pixels below the feet that still count as standing on something."""


class Action(StrEnum):
    """What the player is doing. Animation names match these."""

    IDLE = "idle"
    RUN = "run"
    JUMP = "jump"
    """In the air, going up."""
    FALL = "fall"
    """In the air, going down."""
    WALL_SLIDE = "wall_slide"
    CLIMB = "climb"
    """On a ladder."""
    SWIM = "swim"
    """In water, the middle of the body under the surface."""


CONSUME_STYLE = 10
"""`Swing.style` of eating or drinking: not one of the sword combo's."""


@dataclass(slots=True)
class Swing:
    """The player swinging an item, or punching.

    A swing is a tool, or a block being placed; a punch is a bare hand or
    an item that is no tool.
    """

    item: ItemDef | None
    """What is in the hand; `None` for a bare hand."""
    duration: int
    """Ticks the swing takes."""
    age: int = 0
    style: int = 0
    """Which swing of a sword combo this is, see `swordplay.STYLES`; or
    `CONSUME_STYLE` for a bite or a sip of the item."""
    punch: bool = False
    """Whether this is a quick jab of the fist (holding `item`, if any)
    instead of a swing of the item."""
    hit: set[int] = field(default_factory=set)
    """Creatures this swing already struck; each is struck once."""
    target: tuple[int, int] | None = None
    """The tile this swing is aimed at, hit when the tool lands. Only the
    server knows it."""

    @property
    def progress(self) -> float:
        """How far the swing is, from 0 to 1."""
        return min(self.age / max(self.duration, 1), 1.0)


FACE_DEAD_ZONE = 0.25
"""Tiles a target must be off the body's middle sideways to turn the player."""


class Player:
    """The player controlled character."""

    hook: Hook | None = None
    """The grappling hook this player shot, if one is out."""
    was_using = False
    """Whether the use button was down on the previous tick."""
    jump_buffer = 0
    """Ticks a jump pressed in the air still waits for the ground."""
    wall_touch = False
    """Whether the player pressed against a wall in the air this tick, with
    or without the means to slide down it."""
    wall_high = False
    """Whether that wall reaches the head's row; a one block step does not."""

    spawn_shield = 0
    """Ticks left after a respawn in which nothing can hurt at all."""
    typing = False
    """Whether the chat is open, as the player's client last said."""

    can_step_up = False
    """Ability to walk up one block steps. Nothing grants it yet."""

    def __init__(
        self,
        config: GameConfig,
        inventory: Inventory,
        pos: tuple[float, float],
        mode: GameMode,
        *,
        name: str = "",
    ) -> None:
        """Create a player with its top left corner at `pos`."""
        self.config = config
        self.name = name
        """Shown above the player in multiplayer."""
        self.tuning = config.player
        width, height = self.tuning.size
        self.body = Body(pos[0], pos[1], width, height)
        self.inventory = inventory
        self.max_jumps = self.tuning.max_jumps.get(mode, 1)
        self.jumps = self.max_jumps
        self.air_time = 0
        self.wall_slide = False
        self.sleeping = False
        """Lying in a bed, not moving. See `Game.sleep_in`."""
        self.facing_left = False
        self.action = Action.IDLE
        self.action_age = 0
        """Ticks since `action` last changed."""
        self.use_cooldown = 0
        """Ticks since the held item was last used."""
        self.sprinting = False
        """Whether the player ran faster this tick."""
        self.fishing = 0
        """Ticks a line has hung in water without being reeled in."""
        self.bite = 0
        """Ticks the line must hang before a fish bites."""
        self.hurt_cooldown = 0
        """Ticks left before another touch can hurt."""
        self.deaths = 0
        self.mode = mode
        self.jump_hold = 0
        """Ticks the current jump may still be held to rise higher."""
        self.swing: Swing | None = None
        """The item swing in progress, if any."""
        self.combo = 0
        """Style of the last sword swing."""
        self.since_swing = 10**6
        """Ticks since the last swing began."""
        self.jump_speed = self.tuning.jump_velocity
        self.on_ladder = False
        """Whether the body is inside something climbable."""
        self.in_water = False
        """Whether the middle of the body is under water."""
        self.breath = self.tuning.breath_ticks
        """Ticks of air left while the head is under water."""
        self.fall_peak = pos[1]
        """The highest y (smallest) since the feet last left the ground."""
        self.landed_from = 0.0
        """Tiles of the fall that ended this tick; zero if none did."""
        """Upward speed of the current jump, kept while it is held."""

    def _set_action(self, action: Action) -> None:
        if action != self.action:
            self.action = action
            self.action_age = 0

    @property
    def vitals(self) -> Vitals:
        """Health and hunger, kept with the inventory."""
        return self.inventory.vitals

    @property
    def can_wall_climb(self) -> bool:
        """Whether the player may slide down walls and jump off them.

        That takes worn climbing claws (or any accessory that says so);
        admins always can.
        """
        return self.mode is GameMode.ADMIN or self.inventory.wall_climb

    @property
    def is_airborne(self) -> bool:
        """Whether the player has been off the ground for a while."""
        return self.air_time > self.tuning.airborne_after_ticks

    def tick(
        self,
        tilemap: TileMap,
        move_x: int,
        *,
        jump_held: bool = False,
        sprint: bool = False,
    ) -> None:
        """Advance one tick. `move_x` is -1, 0 or 1.

        Holding jump keeps a jump rising for up to `jump_hold_ticks`.
        Sprinting runs faster on the ground.
        """
        body = self.body
        if self.jump_buffer > 0:
            self.jump_buffer -= 1
            if self._try_jump():
                self.jump_buffer = 0
        self.sprinting = sprint and move_x != 0 and self.grounded(tilemap)
        reach = (
            move_x
            * self.tuning.walk_speed
            * self.vitals.effects.speed_factor()
            + body.vx
        )
        hits = move_and_collide(
            body, reach, body.vy, tilemap, self.config.tile_size
        )
        if (
            move_x
            and self.can_step_up
            and self._step_up(hits, reach, move_x, tilemap)
        ):
            hits = body.collisions
        self._walk(move_x, hits, slick=self._on_slippery(tilemap))
        self._fall(hits, jump_held=jump_held)
        self._climb(tilemap, jump_held=jump_held)
        self._swim(tilemap, jump_held=jump_held)
        self._grapple()
        self._snare(tilemap)
        self._choose_action(
            hits,
            move_x,
            tilemap,
            jump_held=jump_held,
            grounded=self.grounded(tilemap),
        )
        self._track_fall(hits)
        self.action_age += 1
        self.use_cooldown += 1
        self.since_swing += 1
        if self.swing is not None:
            self.swing.age += 1
            # Hold the last pose for a tick: a held button starts the next
            # swing then, so back to back swings never blink out.
            if self.swing.age > self.swing.duration:
                self.swing = None

    @property
    def eye(self) -> tuple[float, float]:
        """Where the player looks from, in world pixels."""
        return eye_of(self.body)

    def can_reach(self, tile: tuple[int, int], tilemap: TileMap) -> bool:
        """Whether a tile is close enough to use or build on, and in sight.

        The one rule behind every interaction: the tile's middle is within
        `reach` tiles of the body's, and no solid block lies between the
        eye and the tile (see `sight.line_of_sight`). Server and predicting
        clients both ask this.

        Returns:
            bool: `True` if the player can touch the tile from here.

        """
        size = self.config.tile_size
        cx, cy = self.body.center
        near = (
            math.hypot(
                (tile[0] + 0.5) * size - cx, (tile[1] + 0.5) * size - cy
            )
            <= self.tuning.reach * size
        )
        return near and line_of_sight(tilemap, self.eye, tile, size)

    def start_swing(
        self, item: ItemDef | None, toward_x: float, *, punch: bool = False
    ) -> None:
        """Swing `item` once, turning to face `toward_x` (world pixels).

        The swing takes the item's use time; the player keeps facing that
        way until it ends. A bare hand (`item` is `None`) or a `punch` is a
        quick jab of `jab_seconds` instead, holding the item if there is
        one.
        """
        if item is None or punch:
            self.since_swing = 0
            self.swing = Swing(
                item,
                max(1, round(self.tuning.jab_seconds * self.config.tick_rate)),
                punch=True,
            )
            self.face(toward_x)
            return
        style = 0
        if (
            item.spec.damage > 0
            and next(iter(item.spec.tool_power), None) == SWORD
        ):
            style = next_style(
                self.combo, self.since_swing, item.spec.use_time + COMBO_SLACK
            )
            self.combo = style
        self.since_swing = 0
        self.swing = Swing(item, item.spec.use_time, style=style)
        self.face(toward_x)

    def start_consuming(self, item: ItemDef) -> None:
        """Show `item` being eaten or drunk, facing the way it already does.

        The picture lasts the item's use time. It is only a picture: the
        food or the potion has already done its work.
        """
        self.since_swing = 0
        self.swing = Swing(item, item.spec.use_time, style=CONSUME_STYLE)

    def face(self, toward_x: float) -> None:
        """Turn to face `toward_x` (world pixels).

        A point nearly straight above or below the middle of the body (less
        than a quarter tile off) leaves the facing as it is, so mining
        straight down or up does not flip the player about.
        """
        offset = toward_x - self.body.center[0]
        if abs(offset) >= self.config.tile_size * FACE_DEAD_ZONE:
            self.facing_left = offset < 0

    def _step_up(
        self, hits: Collisions, reach: float, move_x: int, tilemap: TileMap
    ) -> bool:
        """Climb onto a one block step the player walks into.

        Part of the step-up ability (`can_step_up`). Only a walking player
        standing on the ground steps up, and only when there is room for the
        body on top of the step. The whole body moves up at once and then on
        by what was left of this tick's walk.

        Returns:
            bool: Whether the body stepped up.

        """
        blocked = hits.right if move_x > 0 else hits.left
        if not blocked or self.hook is not None:
            return False
        if not (hits.down or self.grounded(tilemap)):
            return False
        size = self.config.tile_size
        body = self.body
        before = (body.x, body.y)
        body.y -= size
        free = not tilemap.any_solid(
            math.floor(body.x / size),
            math.floor(body.y / size),
            math.ceil((body.x + body.w) / size),
            math.ceil((body.y + body.h) / size),
        )
        if free:
            over = move_and_collide(body, reach, 0.0, tilemap, size)
            free = not over.horizontal
        if not free:
            body.x, body.y = before
            body.collisions = hits
            return False
        body.collisions.down = True
        return True

    def _on_slippery(self, tilemap: TileMap) -> bool:
        """Whether the block under the feet is slippery, like ice.

        Returns:
            bool: True on ice.

        """
        size = self.config.tile_size
        body = self.body
        row = math.floor((body.y + body.h + GROUND_REACH) / size)
        column = math.floor(body.center[0] / size)
        return bool(tilemap.blocks.slippery[tilemap.get(column, row)])

    def _walk(
        self, move_x: int, hits: Collisions, *, slick: bool = False
    ) -> None:
        """Speed up towards `move_x`, or slow down without input."""
        tuning = self.tuning
        top = (
            tuning.max_speed
            * (SPRINT_SPEED if self.sprinting else 1.0)
            * self.vitals.effects.speed_factor()
        )
        acceleration = tuning.acceleration * (SLICK_GRIP if slick else 1.0)
        friction = tuning.friction * (SLICK_GRIP if slick else 1.0)
        body = self.body
        if move_x and self.swing is None:
            # While swinging, the player keeps facing what it swings at.
            self.facing_left = move_x < 0
        if move_x > 0:
            if not hits.right:
                body.vx = min(top, body.vx + acceleration)
        elif move_x < 0:
            if not hits.left:
                body.vx = max(-top, body.vx - acceleration)
        elif abs(body.vx) > friction:
            body.vx = approach(body.vx, 0.0, friction)
        else:
            body.vx = 0.0

    def _climb(self, tilemap: TileMap, *, jump_held: bool) -> None:
        """On a ladder, rise while jump is held and sink slowly otherwise."""
        size = self.config.tile_size
        body = self.body
        self.on_ladder = tilemap.any_climbable(
            math.floor(body.x / size),
            math.floor(body.y / size),
            math.ceil((body.x + body.w) / size),
            math.ceil((body.y + body.h) / size),
        )
        if not self.on_ladder:
            return
        tuning = self.tuning
        body.vy = (
            -tuning.climb_speed
            if jump_held
            else min(body.vy, tuning.ladder_slide_speed)
        )
        self.jump_hold = 0
        self.jumps = self.max_jumps
        self.air_time = 0

    def _grapple(self) -> None:
        """Hang from a latched hook: get pulled towards it, without falling."""
        hook = self.hook
        if hook is None or hook.state is not HookState.LATCHED:
            return
        if not grapple.pull(self.body, hook, self.config.tile_size):
            self.hook = None
            return
        self.jump_hold = 0
        self.fall_peak = self.body.y

    def release_hook(self) -> None:
        """Drop the hook at once, whatever it is doing."""
        self.hook = None

    def _snare(self, tilemap: TileMap) -> None:
        """Slow a body that is caught in a cobweb, and break its fall."""
        size = self.config.tile_size
        body = self.body
        caught = tilemap.any_sticky(
            math.floor(body.x / size),
            math.floor(body.y / size),
            math.floor((body.x + body.w - 1) / size) + 1,
            math.floor((body.y + body.h - 1) / size) + 1,
        )
        if not caught:
            return
        body.vx = max(-WEB_SPEED, min(WEB_SPEED, body.vx))
        body.vy = min(body.vy, WEB_SPEED)
        self.fall_peak = body.y

    def _hop_out(self, tilemap: TileMap, *, jump_held: bool) -> None:
        """Hop onto a bank from the surface: feet wet, held against it."""
        body = self.body
        walled = body.collisions.left or body.collisions.right
        if not jump_held or not walled or body.vy < -self.tuning.swim_exit:
            return
        size = self.config.tile_size
        feet = math.floor((body.y + body.h - 1) / size)
        left = math.floor(body.x / size)
        right = math.floor((body.x + body.w - 1) / size)
        if tilemap.any_liquid(left, feet, right + 1, feet + 1):
            body.vy = -self.tuning.swim_exit
            self.fall_peak = body.y

    def _tread(self, tilemap: TileMap, *, jump_held: bool) -> bool:
        """Keep a swimmer holding jump at the surface, head above water.

        Without it, swimming up lifts the middle of the body out of the
        water, the body falls back in and swims up again, over and over.
        A hop onto a bank, which is faster, is left alone.

        Returns:
            bool: True if treading water, which counts as being in it.

        """
        body = self.body
        if not jump_held or body.vy < -self.tuning.swim_up:
            return False
        size = self.config.tile_size
        cx, cy = body.center
        below = math.floor((cy + size * TREAD_DEPTH) / size)
        column = math.floor(cx / size)
        if not tilemap.any_liquid(column, below, column + 1, below + 1):
            return False
        self.in_water = True
        body.vy = min(body.vy, 0.0)
        return True

    def _swim(self, tilemap: TileMap, *, jump_held: bool) -> None:
        """In water, sink slowly, swim up while jump is held and slow down."""
        size = self.config.tile_size
        body = self.body
        cx, cy = body.center
        self.in_water = tilemap.any_liquid(
            math.floor(cx / size),
            math.floor(cy / size),
            math.floor(cx / size) + 1,
            math.floor(cy / size) + 1,
        )
        head = math.floor((body.y + HEAD_OFFSET) / size)
        under = tilemap.any_liquid(
            math.floor(cx / size),
            head,
            math.floor(cx / size) + 1,
            head + 1,
        )
        tuning = self.tuning
        if under:
            self.breath = max(0, self.breath - 1)
        else:
            self.breath = min(tuning.breath_ticks, self.breath + BREATH_REFILL)
        if self.on_ladder:
            return
        treading = False
        if not self.in_water:
            self._hop_out(tilemap, jump_held=jump_held)
            treading = self._tread(tilemap, jump_held=jump_held)
            if not treading:
                return
        body.vx = max(-tuning.swim_speed, min(tuning.swim_speed, body.vx))
        if not treading:
            body.vy = (
                -tuning.swim_up
                if jump_held
                else min(body.vy, tuning.swim_sink)
            )
        self.jump_hold = 0
        self.jumps = self.max_jumps
        self.air_time = 0
        self.fall_peak = body.y

    def _track_fall(self, hits: Collisions) -> None:
        """Measure falls: from the highest point to the landing."""
        body = self.body
        self.landed_from = 0.0
        if self.vitals.effects.has(EffectKind.FEATHERFALL):
            self.fall_peak = body.y  # nothing is fallen while it lasts
        elif hits.down or self.wall_slide or self.on_ladder:
            if hits.down:
                self.landed_from = (
                    body.y - self.fall_peak
                ) / self.config.tile_size
            self.fall_peak = body.y
        else:
            self.fall_peak = min(self.fall_peak, body.y)

    def reset_fall(self) -> None:
        """Forget the fall so far, after being put somewhere else."""
        self.fall_peak = self.body.y
        self.landed_from = 0.0

    def _fall(self, hits: Collisions, *, jump_held: bool) -> None:
        """Apply gravity, a held jump, and landing."""
        body = self.body
        physics = self.config.physics
        hanging = (
            self.hook is not None and self.hook.state is HookState.LATCHED
        )
        gravity = physics.gravity * (grapple.GRAVITY_SHARE if hanging else 1.0)
        fastest = physics.max_fall_speed
        if self.vitals.effects.has(EffectKind.FEATHERFALL):
            fastest = min(fastest, FEATHER_FALL_SPEED)
        body.vy = min(fastest, body.vy + gravity)
        if hits.vertical:
            body.vy = 0.0
            self.jump_hold = 0
        if self.jump_hold > 0 and jump_held:
            body.vy = min(body.vy, -self.jump_speed)
            self.jump_hold -= 1
        else:
            self.jump_hold = 0

        self.air_time += 1
        if hits.down:
            self.air_time = 0
            self.jumps = self.max_jumps

    def grounded(self, tilemap: TileMap) -> bool:
        """Whether a solid block is right under the feet.

        Returns:
            bool: True when standing on something.

        """
        size = self.config.tile_size
        body = self.body
        row = math.floor((body.y + body.h + GROUND_REACH) / size)
        return tilemap.any_solid(
            math.floor(body.x / size),
            row,
            math.ceil((body.x + body.w) / size),
            row + 1,
        )

    def _wall_at_head(self, hits: Collisions, tilemap: TileMap) -> bool:
        """Whether the wall beside reaches the head's row.

        A one block step touches only the feet, and a jump clears it, so it
        is no reason to mention climbing claws.

        Returns:
            bool: Whether the tile beside the head is solid.

        """
        size = self.config.tile_size
        body = self.body
        column = math.floor(
            ((body.x - 1) if hits.left else (body.x + body.w + 1)) / size
        )
        return tilemap.is_solid(column, math.floor(body.y / size))

    def _choose_action(
        self,
        hits: Collisions,
        move_x: int,
        tilemap: TileMap,
        *,
        jump_held: bool,
        grounded: bool,
    ) -> None:
        """Pick the action (and so the animation) for this tick.

        A player on the ground next to a ladder walks, unless it is climbing
        up it.
        """
        self.wall_touch = hits.horizontal and self.is_airborne
        self.wall_high = self.wall_touch and self._wall_at_head(hits, tilemap)
        self.wall_slide = self.wall_touch and self.can_wall_climb
        if self.on_ladder and (jump_held or not grounded):
            self._set_action(Action.CLIMB)
        elif self.in_water:
            self._set_action(Action.SWIM)
        elif self.wall_slide:
            self.body.vy = min(self.body.vy, self.tuning.wall_slide_speed)
            self.facing_left = hits.left
            self._set_action(Action.WALL_SLIDE)
        elif self.is_airborne:
            rising = self.body.vy < 0
            self._set_action(Action.JUMP if rising else Action.FALL)
        elif move_x:
            self._set_action(Action.RUN)
        else:
            self._set_action(Action.IDLE)

    def jump(self) -> bool:
        """Jump, wall jump while sliding on a wall, or let go of a hook.

        Letting go keeps most of the speed, so the player flies on.

        Returns:
            bool: Whether a jump happened.

        """
        if self.hook is not None and self.hook.state is HookState.LATCHED:
            self.release_hook()
            self.body.vx *= grapple.RELEASE_KEEP
            self.body.vy *= grapple.RELEASE_KEEP
            return True
        if self._try_jump():
            return True
        self.jump_buffer = self.tuning.jump_buffer_ticks
        return False

    def _try_jump(self) -> bool:
        """Jump if the ground, a wall or the coyote time allows it.

        Walking off a ledge leaves a short grace (`coyote_ticks`) in which
        the jump still works, but not an extra jump in mid air. Players
        with several jumps (admins) can always jump again.

        Returns:
            bool: Whether a jump happened.

        """
        tuning = self.tuning
        jump_factor = self.vitals.effects.jump_factor()
        if self.wall_slide:
            push, lift = tuning.wall_jump_velocity
            self.body.vx = push if self.facing_left else -push
            self.jump_speed = lift * jump_factor
            self.jumps = max(0, self.jumps - 1)
        elif self.jumps and (
            self.max_jumps > 1 or self.air_time <= tuning.coyote_ticks
        ):
            self.jump_speed = tuning.jump_velocity * jump_factor
            self.jumps -= 1
        else:
            return False
        self.body.vy = -self.jump_speed
        self.jump_hold = tuning.jump_hold_ticks
        self.air_time = tuning.airborne_after_ticks + 1
        return True
