# Copyright (c) 2026 Schunche
"""Bodies are drawn between ticks, so any refresh rate shows even steps."""

from __future__ import annotations

import itertools
import statistics
from types import SimpleNamespace
from typing import Any

import pytest

from sch5n.client.camera import Camera
from sch5n.client.motion import EASE, MAX_EASED, Motion
from sch5n.game.grapple import Hook
from sch5n.game.physics import Body

TICK = 1.0 / 60
SCREEN = (1280.0, 720.0)
SPRITE_HALF = 7
PAN = 100.0
DRAWN = 100.0
"""Where a player was drawn when the server corrected it."""
PLACE = 70.0
"""Where the server put it."""
EASING_TICKS = 40


def world_with(
    body: Body, *, deaths: int = 0, hook: Hook | None = None
) -> Any:  # ruff: ignore[any-type]
    """Make the little of a world that `Motion` reads.

    Returns:
        Any: A stand-in world with one player, which stands for a `WorldView`
        that the tests may change freely.

    """
    player = SimpleNamespace(body=body, hook=hook, deaths=deaths)
    return SimpleNamespace(
        players={1: player}, mobs={}, floating_items=[], projectiles={}
    )


def run_frames(
    *,
    hertz: float,
    speed: float,
    zoom: float,
    smooth: bool,
    seconds: float = 20,
) -> tuple[list[float], list[float]]:
    """Run along at a speed, drawing at a refresh rate.

    Returns:
        tuple[list[float], list[float]]: Where the sprite and a fixed point
        of the world are on the screen, in screen pixels, at each frame once
        the run is steady.

    """
    body = Body(0.0, 0.0, 14.0, 28.0)
    world = world_with(body)
    camera = Camera((0.0, 0.0), zoom)
    motion = Motion()
    motion.enabled = smooth
    lag, now, seen, ground = 0.0, 0.0, [], []
    frame = 1.0 / hertz
    while now < seconds:
        lag += frame
        now += frame
        while lag >= TICK:
            body.x += speed
            body.vx = speed
            camera.track((body.x + 7, 0.0), speed, 2.0 / 60)
            motion.record(world, camera)
            lag -= TICK
        with motion.shown(world, camera, lag / TICK):
            left = round(body.x + 7) - SPRITE_HALF
            seen.append((left - camera.offset(SCREEN)[0]) * zoom)
            # Something standing still in the world, to run past.
            ground.append((100000 - camera.offset(SCREEN)[0]) * zoom)
    cut = len(seen) // 2
    return seen[cut:], ground[cut:]


def spread(places: list[float]) -> float:
    """Measure how uneven the steps are.

    Returns:
        float: Standard deviation of the distance moved from frame to frame.

    """
    steps = [b - a for a, b in itertools.pairwise(places)]
    return statistics.pstdev(steps)


@pytest.mark.parametrize("hertz", [144, 120, 90, 75])
@pytest.mark.parametrize("zoom", [1.0, 2.0])
def test_steps_are_even_on_a_screen_that_is_not_60_hertz(
    hertz: int, zoom: float
) -> None:
    """The step lengths of a run barely vary, where they were 0 or 3.7."""
    runs = {
        smooth: run_frames(hertz=hertz, speed=3.7, zoom=zoom, smooth=smooth)
        for smooth in (False, True)
    }
    plain, even = spread(runs[False][1]), spread(runs[True][1])
    assert even < plain / 2
    # The runner holds one place on the screen all the while.
    assert max(runs[True][0]) - min(runs[True][0]) == 0


def test_a_jump_is_not_smeared_across_the_screen() -> None:
    """A respawn or a teleport is drawn where the body is, not on the way."""
    body = Body(0.0, 0.0, 14.0, 28.0)
    world = world_with(body)
    camera = Camera((7.0, 14.0))
    motion = Motion()
    motion.record(world, camera)
    body.x = 5000.0
    camera.center_on((5007.0, 14.0))
    motion.record(world, camera)
    with motion.shown(world, camera, 0.5):
        assert body.x == pytest.approx(5000.0)
        assert camera.center_x == pytest.approx(5007.0)


def test_a_respawn_close_by_is_a_jump_too() -> None:
    """Dying counts, however near the bed is."""
    body = Body(0.0, 0.0, 14.0, 28.0)
    world = world_with(body)
    camera = Camera()
    motion = Motion()
    motion.record(world, camera)
    body.x = 20.0
    world.players[1].deaths = 1
    motion.record(world, camera)
    with motion.shown(world, camera, 0.5):
        assert body.x == pytest.approx(20.0)


def test_everything_is_put_back_after_a_frame() -> None:
    """The simulation never sees a place between two ticks, error or not.

    Raises:
        RuntimeError: The test makes a drawing error to see it undone.

    """
    body = Body(0.0, 0.0, 14.0, 28.0)
    hook = Hook(10.0, 10.0, 1.0, 0.0)
    world = world_with(body, hook=hook)
    camera = Camera((7.0, 14.0))
    motion = Motion()
    motion.record(world, camera)
    body.x, hook.x = 4.0, 14.0
    camera.track((11.0, 14.0), 4.0, 0.5)
    motion.record(world, camera)
    after = (body.x, hook.x, camera.pose)
    with motion.shown(world, camera, 0.25):
        assert body.x == pytest.approx(1.0)
        assert hook.x == pytest.approx(11.0)
        assert camera.center_x < after[2].center_x
    assert (body.x, hook.x, camera.pose) == after
    message = "boom"
    with pytest.raises(RuntimeError), motion.shown(world, camera, 0.25):
        raise RuntimeError(message)
    assert (body.x, hook.x, camera.pose) == after


def test_a_pan_made_between_ticks_stays() -> None:
    """Zooming around the pointer moves the camera; the blend keeps that."""
    body = Body(0.0, 0.0, 14.0, 28.0)
    world = world_with(body)
    camera = Camera((7.0, 14.0))
    motion = Motion()
    motion.record(world, camera)
    body.x = 3.0
    camera.track((10.0, 14.0), 3.0, 0.5)
    motion.record(world, camera)
    camera.pan(PAN, 0.0)
    with motion.shown(world, camera, 0.5):
        assert camera.center_x > PAN


def test_it_can_be_switched_off_and_stands_still_when_held() -> None:
    """Off draws the plain places; a held game does not wobble."""
    body = Body(0.0, 0.0, 14.0, 28.0)
    world = world_with(body)
    camera = Camera()
    motion = Motion()
    motion.record(world, camera)
    body.x = 4.0
    motion.record(world, camera)
    motion.enabled = False
    with motion.shown(world, camera, 0.5):
        assert body.x == pytest.approx(4.0)
    motion.enabled = True
    motion.hold()
    with motion.shown(world, camera, 0.5):
        assert body.x == pytest.approx(4.0)


def test_items_and_arrows_are_followed_from_snapshot_to_snapshot() -> None:
    """They have no ids and are made anew each snapshot: match by kind."""
    world = world_with(Body(0.0, 0.0, 14.0, 28.0))
    camera = Camera()
    motion = Motion()

    def arrow(x: float) -> SimpleNamespace:
        return SimpleNamespace(item="arrow", x=x, y=0.0)

    def drop(x: float, name: str) -> SimpleNamespace:
        stack = SimpleNamespace(item=SimpleNamespace(name=name))
        return SimpleNamespace(stack=stack, body=Body(x, 0.0, 4.0, 4.0))

    world.projectiles = {0: arrow(0.0)}
    world.floating_items = [drop(10.0, "dirt"), drop(10.0, "stone")]
    motion.record(world, camera)
    # New objects, as a snapshot makes them; the list order differs too.
    world.projectiles = {0: arrow(10.0), 1: arrow(500.0)}
    world.floating_items = [drop(10.0, "stone"), drop(18.0, "dirt")]
    motion.record(world, camera)
    with motion.shown(world, camera, 0.5):
        assert world.projectiles[0].x == pytest.approx(5.0)
        # Nothing it could have come from: it stays where it is.
        assert world.projectiles[1].x == pytest.approx(500.0)
        assert world.floating_items[0].body.x == pytest.approx(10.0)
        assert world.floating_items[1].body.x == pytest.approx(14.0)
    assert world.projectiles[0].x == pytest.approx(10.0)
    assert world.floating_items[1].body.x == pytest.approx(18.0)


def test_creatures_are_blended_by_id() -> None:
    """A creature seen for the first time is drawn where it stands."""
    world = world_with(Body(0.0, 0.0, 14.0, 28.0))
    camera = Camera()
    motion = Motion()
    old = SimpleNamespace(body=Body(0.0, 0.0, 8.0, 8.0))
    world.mobs = {7: old}
    motion.record(world, camera)
    world.mobs = {
        7: SimpleNamespace(body=Body(2.0, 0.0, 8.0, 8.0)),
        8: SimpleNamespace(body=Body(90.0, 0.0, 8.0, 8.0)),
    }
    motion.record(world, camera)
    with motion.shown(world, camera, 0.5):
        assert world.mobs[7].body.x == pytest.approx(1.0)
        assert world.mobs[8].body.x == pytest.approx(90.0)


def test_a_zoom_is_drawn_between_ticks_too() -> None:
    """The glide is blended like a move, and put back after."""
    body = Body(0.0, 0.0, 14.0, 28.0)
    world = world_with(body)
    camera = Camera((7.0, 14.0), 1.0)
    motion = Motion()
    motion.record(world, camera)
    camera.zoom_to(2.0)
    camera.ease_zoom()
    motion.record(world, camera)
    rest = camera.zoom
    with motion.shown(world, camera, 0.5):
        assert 1.0 < camera.zoom < rest
    assert camera.zoom == pytest.approx(rest)


def test_a_correction_of_the_own_player_eases_out_instead_of_jumping() -> None:
    """Moved by the server, the player is drawn sliding to its new place."""
    body = Body(DRAWN, 0.0, 14.0, 28.0)
    world = world_with(body)
    camera = Camera((107.0, 14.0))
    motion = Motion()
    motion.record(world, camera)
    # The server says the player is 30 pixels further back than it drew it.
    body.x = PLACE
    motion.nudge(1, DRAWN - PLACE, 0.0)
    motion.record(world, camera)
    drawn = []
    for _ in range(EASING_TICKS):
        with motion.shown(world, camera, 1.0):
            drawn.append(body.x)
        assert body.x == pytest.approx(PLACE)  # the world is put back
        motion.record(world, camera)
    assert drawn[0] == pytest.approx(DRAWN)
    # It slides in steps that are never longer than the first.
    steps = [a - b for a, b in itertools.pairwise(drawn)]
    assert all(step >= 0 for step in steps)
    assert max(steps) <= (DRAWN - PLACE) * (1 - EASE) + 1e-9
    assert drawn[-1] == pytest.approx(PLACE, abs=0.2)
    # Once it is there nothing is moved any more.
    assert not motion._eased  # ruff: ignore[private-member-access]
    with motion.shown(world, camera, 1.0):
        assert body.x == pytest.approx(PLACE)


def test_a_big_move_of_the_own_player_is_a_teleport() -> None:
    """A move too long to be a slip, or a respawn, is not eased."""
    body = Body(DRAWN, 0.0, 14.0, 28.0)
    world = world_with(body)
    camera = Camera((107.0, 14.0))
    motion = Motion()
    motion.record(world, camera)
    body.x = DRAWN - 2 * MAX_EASED
    motion.nudge(1, 2 * MAX_EASED, 0.0)
    motion.record(world, camera)
    with motion.shown(world, camera, 0.5):
        assert body.x == pytest.approx(DRAWN - 2 * MAX_EASED)
    body.x = PLACE
    motion.nudge(1, DRAWN - PLACE, 0.0)
    world.players[1].deaths = 1
    motion.record(world, camera)
    with motion.shown(world, camera, 0.5):
        assert body.x == pytest.approx(PLACE)


def test_a_correction_is_eased_between_two_ticks_too() -> None:
    """Drawing between ticks goes on while a correction eases out."""
    body = Body(DRAWN, 0.0, 14.0, 28.0)
    world = world_with(body)
    camera = Camera((107.0, 14.0))
    motion = Motion()
    motion.record(world, camera)
    body.x = PLACE
    motion.nudge(1, DRAWN - PLACE, 0.0)
    motion.record(world, camera)
    motion.record(world, camera)
    with motion.shown(world, camera, 0.5):
        assert PLACE < body.x < DRAWN


def test_a_slide_is_not_drawn_through_a_wall() -> None:
    """A player that walked into a wall is shown beside it, not inside it.

    The wall arrives with the correction, standing where the player was
    drawn: sliding back from there would show it inside the block.
    """
    size = 32
    wall = int(DRAWN // size)
    tilemap = SimpleNamespace(
        any_solid=lambda x0, _y0, x1, _y1: x0 <= wall < x1
    )
    body = Body(DRAWN, 0.0, 14.0, 28.0)
    world = world_with(body)
    world.tilemap = tilemap
    camera = Camera((107.0, 14.0))
    motion = Motion(size)
    motion.record(world, camera)
    body.x = PLACE
    motion.nudge(1, DRAWN - PLACE, 0.0)
    motion.record(world, camera)
    with motion.shown(world, camera, 1.0):
        assert body.x == pytest.approx(PLACE)
    # A slide that stays clear of every block still eases.
    wall = 1000
    body.x = DRAWN
    motion.record(world, camera)
    body.x = PLACE
    motion.nudge(1, DRAWN - PLACE, 0.0)
    motion.record(world, camera)
    with motion.shown(world, camera, 1.0):
        assert body.x == pytest.approx(DRAWN)


def other_player_world(body: Body) -> Any:  # ruff: ignore[any-type]
    """Make a world where player 1 is the own one and 2 walks by.

    Returns:
        Any: A stand-in world, as `world_with`, with the other player's
        body being `body`.

    """
    world = world_with(Body(0.0, 0.0, 14.0, 28.0))
    world.local_id = 1
    world.players[2] = SimpleNamespace(body=body, hook=None, deaths=0)
    world.tilemap = SimpleNamespace(any_solid=lambda *_: False)
    return world


def drawn_x(motion: Motion, world: Any, camera: Camera, alpha: float) -> float:  # ruff: ignore[any-type]
    """Tell where the other player of `other_player_world` is drawn.

    Returns:
        float: Its x while a frame `alpha` into the tick is drawn.

    """
    with motion.shown(world, camera, alpha):
        return world.players[2].body.x


def test_a_player_goes_on_at_its_speed_when_a_snapshot_is_late() -> None:
    """No snapshot for a tick: the walker keeps walking, then slides on."""
    body = Body(100.0, 0.0, 14.0, 28.0, vx=3.0)
    world = other_player_world(body)
    camera = Camera()
    motion = Motion(32)
    motion.record(world, camera, 1, 1)
    body.x = 103.0
    motion.record(world, camera, 2, 1)
    # Tick 3 is late: still at 103 as far as the snapshots tell.
    motion.record(world, camera, 2, 1)
    assert drawn_x(motion, world, camera, 0.5) == pytest.approx(104.5)
    assert drawn_x(motion, world, camera, 1.0) == pytest.approx(106.0)
    assert body.x == pytest.approx(103.0)
    # Tick 4 brings two snapshots at once: it is slid to, not jumped to.
    body.x = 109.0
    motion.record(world, camera, 4, 1)
    assert drawn_x(motion, world, camera, 0.5) == pytest.approx(107.5)
    assert drawn_x(motion, world, camera, 1.0) == pytest.approx(109.0)


def test_coasting_is_limited_and_never_for_the_own_player() -> None:
    """A long silence stops the walker; the own player is predicted already."""
    body = Body(100.0, 0.0, 14.0, 28.0, vx=3.0)
    world = other_player_world(body)
    own = world.players[1].body
    own.vx = 3.0
    camera = Camera()
    motion = Motion(32)
    motion.record(world, camera, 1, 1)
    for _ in range(10):
        motion.record(world, camera, 1, 1)
    assert drawn_x(motion, world, camera, 1.0) == pytest.approx(109.0)
    with motion.shown(world, camera, 1.0):
        assert own.x == pytest.approx(0.0)


def test_coasting_does_not_run_into_a_wall() -> None:
    """The walker stops short of a block that stands in the way."""
    body = Body(108.0, 0.0, 14.0, 28.0, vx=3.0)
    world = other_player_world(body)
    blocked_from = 5
    world.tilemap = SimpleNamespace(
        any_solid=lambda _x0, _y0, x1, _y1: x1 >= blocked_from
    )
    camera = Camera()
    motion = Motion(32)
    motion.record(world, camera, 1, 1)
    for _ in range(3):
        motion.record(world, camera, 1, 1)
    # Two steps fit before the wall; the third would be inside it.
    assert drawn_x(motion, world, camera, 1.0) == pytest.approx(114.0)


def test_a_snapshot_every_tick_means_no_coasting() -> None:
    """With nothing late the walker is only blended, as before."""
    body = Body(100.0, 0.0, 14.0, 28.0, vx=3.0)
    world = other_player_world(body)
    camera = Camera()
    motion = Motion(32)
    motion.record(world, camera, 1, 1)
    body.x = 103.0
    motion.record(world, camera, 2, 1)
    assert drawn_x(motion, world, camera, 0.5) == pytest.approx(101.5)
    assert drawn_x(motion, world, camera, 1.0) == pytest.approx(103.0)
