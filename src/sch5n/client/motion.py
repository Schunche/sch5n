# Copyright (c) 2026 Schunche
"""Drawing bodies between two ticks.

The game ticks at a fixed rate and a screen draws at its own: on a display
that is not a whole multiple of the tick rate a body moves a different
distance from one frame to the next (two, two and three frames to a tick
at 144 Hz against 60). `Motion` remembers where everything was at the end
of the last two ticks and, while a frame is drawn, puts everything the
fraction of a tick of the way between them. It only changes what is drawn:
the game's state is put back right after, so the simulation, the network and
the picking of tiles never see an in-between place.
"""

from __future__ import annotations

import math
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from sch5n.client.camera import Camera, Pose, blend

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from sch5n.client.world_view import WorldView

SNAP_DISTANCE = 40.0
"""Pixels in one tick above which a body is taken to have jumped (a respawn,
a teleport, a creature that appeared elsewhere) and is not smeared across
the screen. The fastest thing that really moves is an arrow at 20."""
MAX_MATCHED = 160
"""Most dropped items or arrows paired with where they were a tick ago;
past it the rest are simply drawn where they are."""

Place = tuple[float, float]
Listed = tuple[Any, str, Place]
"""A body that has no id, its kind and its place."""


def _lerp(a: float, b: float, alpha: float) -> float:
    return a + (b - a) * alpha


def _near(a: Place, b: Place) -> bool:
    """Tell whether two places are no further apart than a tick can carry.

    Returns:
        bool: True if they are.

    """
    return max(abs(a[0] - b[0]), abs(a[1] - b[1])) <= SNAP_DISTANCE


def _pair(now: Sequence[Listed], before: Sequence[Listed]) -> dict[int, Place]:
    """Match the things of this tick with those of the last.

    Dropped items and arrows have no id and come anew with each snapshot,
    so a thing is the one of the same kind that was nearest.

    Returns:
        dict[int, Place]: Where each thing, by `id`, was a tick before. A
        thing that was not seen before is missing.

    """
    known = {id(thing): place for thing, _, place in before}
    free: dict[str, list[Place]] = {}
    current = {id(thing) for thing, _, _ in now[:MAX_MATCHED]}
    for thing, kind, place in before:
        if id(thing) not in current:
            free.setdefault(kind, []).append(place)
    found: dict[int, Place] = {}
    for thing, kind, place in now[:MAX_MATCHED]:
        if id(thing) in known:
            found[id(thing)] = known[id(thing)]
            continue
        options = free.get(kind, [])
        best = min(
            options, key=lambda old: math.dist(old, place), default=None
        )
        if best is not None and _near(best, place):
            options.remove(best)
            found[id(thing)] = best
    return found


class Motion:
    """Where bodies were a tick ago and now, for drawing in between."""

    def __init__(self) -> None:
        """Create a recorder that has seen nothing yet."""
        self.enabled = True
        """Whether to draw between ticks at all."""
        self._before: dict[tuple[str, int], Place] = {}
        self._now: dict[tuple[str, int], Place] = {}
        self._deaths: dict[int, int] = {}
        self._loose: list[Listed] = []
        """Items and arrows at the end of the last tick."""
        self._pairs: dict[int, Place] = {}
        """Where each of them was a tick before."""
        self._poses: tuple[Pose, Pose] | None = None
        self._active = False

    def hold(self) -> None:
        """Stand still: nothing moved, as in a paused single player game."""
        self._before = dict(self._now)
        self._pairs = {}
        if self._poses is not None:
            self._poses = (self._poses[1], self._poses[1])

    def record(self, world: WorldView, camera: Camera) -> None:
        """Take the places of the end of a tick; call once per tick."""
        self._before, self._now = self._now, {}
        for player_id, player in world.players.items():
            key = ("player", player_id)
            body = player.body
            self._now[key] = (body.x, body.y)
            if player.hook is not None:
                self._now["hook", player_id] = (player.hook.x, player.hook.y)
            # A respawn is a jump however short.
            if self._deaths.get(player_id, player.deaths) != player.deaths:
                self._before.pop(key, None)
            self._deaths[player_id] = player.deaths
        for mob_id, mob in world.mobs.items():
            self._now["mob", mob_id] = (mob.body.x, mob.body.y)
        loose: list[Listed] = [
            (item.body, item.stack.item.name, (item.body.x, item.body.y))
            for item in world.floating_items
        ]
        loose += [
            (arrow, arrow.item, (arrow.x, arrow.y))
            for arrow in world.projectiles.values()
        ]
        self._pairs = _pair(loose, self._loose)
        self._loose = loose
        after = camera.pose
        self._poses = (after if self._poses is None else self._poses[1], after)

    def _between(
        self, key: tuple[str, int], now: Place, alpha: float
    ) -> Place:
        """Find where a body is drawn: between its last place and now.

        Returns:
            Place: Where it is now when it is new, moved too far to be the
            same trip, or was moved since the tick ended.

        """
        before = self._before.get(key)
        if (
            before is None
            or self._now.get(key) != now
            or not _near(before, now)
        ):
            return now
        return (
            _lerp(before[0], now[0], alpha),
            _lerp(before[1], now[1], alpha),
        )

    @contextmanager
    def shown(
        self, world: WorldView, camera: Camera, alpha: float
    ) -> Generator[None]:
        """Put everything `alpha` of a tick on from its last tick's place.

        Wraps the drawing of one frame. Bodies and the camera are only moved
        for the time inside, and put back on the way out, also on an error.
        Does nothing when `alpha` is 1, when switched off, or inside
        another `shown`.
        """
        if not self.enabled or self._active or alpha >= 1.0:
            yield
            return
        self._active = True
        saved: list[tuple[Any, float, float]] = []
        pose = camera.pose
        try:
            self._shift(world, alpha, saved)
            self._pan(camera, alpha)
            yield
        finally:
            for thing, x, y in reversed(saved):
                thing.x, thing.y = x, y
            camera.pose = pose
            self._active = False

    def _pan(self, camera: Camera, alpha: float) -> None:
        """Put the camera between its last two places.

        Moved by how far the blend is from the last tick, so a pan or a
        zoom made since the tick stays.
        """
        if self._poses is None:
            return
        before, after = self._poses
        mix = blend(before, after, alpha, SNAP_DISTANCE)
        live = camera.pose
        camera.pose = Pose(
            live.center_x + mix.center_x - after.center_x,
            live.center_y + mix.center_y - after.center_y,
            mix.point_x,
            mix.anchor_x,
            live.zoom + mix.zoom - after.zoom,
        )

    def _shift(
        self,
        world: WorldView,
        alpha: float,
        saved: list[tuple[Any, float, float]],
    ) -> None:
        """Move what is drawn between ticks, noting what to put back."""

        def move(thing: Any, key: tuple[str, int]) -> None:  # ruff: ignore[any-type]
            x, y = self._between(key, (thing.x, thing.y), alpha)
            saved.append((thing, thing.x, thing.y))
            thing.x, thing.y = x, y

        for player_id, player in world.players.items():
            move(player.body, ("player", player_id))
            if player.hook is not None:
                move(player.hook, ("hook", player_id))
        for mob_id, mob in world.mobs.items():
            move(mob.body, ("mob", mob_id))
        for thing, _, place in self._loose:
            old = self._pairs.get(id(thing))
            if old is None or (thing.x, thing.y) != place:
                continue
            saved.append((thing, thing.x, thing.y))
            thing.x, thing.y = (
                _lerp(old[0], place[0], alpha),
                _lerp(old[1], place[1], alpha),
            )
