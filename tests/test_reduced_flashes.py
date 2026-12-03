# Copyright (c) 2026 Schunche
"""The shake setting also tones down the flashes over the whole screen."""

from __future__ import annotations

import itertools
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.camera import FLASH_SCALE, SHAKE_SCALE
from sch5n.client.death_fx import PLAYER_TIMING, Fall
from sch5n.client.render.atlas import Region
from sch5n.client.scenes.play import HURT_FLASH_ALPHA, PlayScene
from sch5n.client.window import WindowError
from sch5n.client.world_view import (
    BLINK_TICKS,
    BLINK_TINT,
    HURT_TINT,
    SLOW_BLINK,
    STEADY_BLINK_TINT,
    hurt_tint,
)
from sch5n.game.config import ShakeLevel
from sch5n.game.death import PLAYER, Death
from sch5n.game.mobs import KINDS
from tests.ui_rig import open_app

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App

FULL_FLASH = 1.0
TICK_RATE = 60
SAFE_RATE = 3.0
"""Flashes a second that stay safe for those sensitive to them (WCAG)."""
PROTECTION = 120
"""Ticks of protection to look through."""
PICTURE = Region(0.0, 0.0, 0.1, 0.1, 32, 32)


def test_every_level_has_a_flash_scale_that_never_hides_the_flash() -> None:
    """A flash stays: it is part of how a hit is told; only weaker."""
    assert set(FLASH_SCALE) == set(ShakeLevel) == set(SHAKE_SCALE)
    assert 0 < FLASH_SCALE[ShakeLevel.OFF] < FLASH_SCALE[ShakeLevel.LOW]
    assert FLASH_SCALE[ShakeLevel.LOW] < FLASH_SCALE[ShakeLevel.NORMAL]
    assert max(FLASH_SCALE.values()) == FULL_FLASH


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window.

    Yields:
        App: The application.

    """
    try:
        application = open_app(tmp_path_factory.mktemp("flash"))
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


def _hurt_alpha(app: App, level: ShakeLevel) -> float:
    """Draw the red flash of a hit at a shake level.

    Returns:
        float: Opacity of the red layer over the screen.

    """
    app.update_settings(screen_shake=level)
    play = PlayScene.singleplayer(app)
    app.scene = play
    play.on_enter()
    try:
        play.hurt_ticks = 12
        play.death_ticks = 0
        seen: list[float] = []
        shape = app.batch.shape

        def spy(
            box: tuple[float, ...], color: tuple[float, ...], **kw: object
        ) -> None:
            if box[:2] == (0, 0) and color[:3] == (200 / 255, 0.0, 0.0):
                seen.append(color[3])
            shape(box, color, **kw)  # type: ignore[arg-type]

        app.batch.shape = spy  # type: ignore[method-assign]
        play._draw_hurt()  # ruff: ignore[private-member-access]
        del app.batch.shape
    finally:
        play.leave(save=False)
    assert len(seen) == 1
    return seen[0]


def test_the_red_flash_of_a_hit_follows_the_setting(app: App) -> None:
    """Off leaves a faint flash; normal is the full one."""
    off = _hurt_alpha(app, ShakeLevel.OFF)
    normal = _hurt_alpha(app, ShakeLevel.NORMAL)
    assert normal == pytest.approx(HURT_FLASH_ALPHA)
    assert 0 < off < normal


def test_the_warning_of_a_low_bar_stops_pulsing_when_off(app: App) -> None:
    """Off keeps the glow steady; normal lets it rise and fall."""
    pulses: dict[ShakeLevel, set[float]] = {}
    for level in (ShakeLevel.OFF, ShakeLevel.NORMAL):
        app.update_settings(screen_shake=level)
        play = PlayScene.singleplayer(app)
        app.scene = play
        play.on_enter()
        try:
            seen = set()
            for ticks in range(0, 2 * TICK_RATE, 7):
                play.ticks = ticks
                seen.add(play._warning_pulse())  # ruff: ignore[private-member-access]
            pulses[level] = seen
        finally:
            play.leave(save=False)
    assert len(pulses[ShakeLevel.OFF]) == 1
    assert len(pulses[ShakeLevel.NORMAL]) > 1


def _changes(colors: list[tuple[float, ...]]) -> int:
    """Count how often a colour differs from the one before it.

    Returns:
        int: The changes.

    """
    return sum(a != b for a, b in itertools.pairwise(colors))


def _death_flash(kind: str, level: ShakeLevel) -> list[tuple[float, ...]]:
    """Collect the colours a dying thing is tinted with while it flashes.

    Returns:
        list[tuple[float, ...]]: One tint per tick, without the fade.

    """
    size = (20, 50) if kind == PLAYER else KINDS[kind].size
    fall = Fall(Death(kind, 0.0, 0.0, *size), PICTURE, (32, 32))
    colors = []
    while fall.age < fall.timing.flash:
        colors.append(fall.tint(level)[:3])
        fall.age += 1
    return colors


@pytest.mark.parametrize("kind", [PLAYER, "slime_baron", "zombie"])
def test_the_death_flash_gets_calmer_with_the_setting(kind: str) -> None:
    """Normal is the old flicker, low is slower and softer, off holds one."""
    normal = _death_flash(kind, ShakeLevel.NORMAL)
    low = _death_flash(kind, ShakeLevel.LOW)
    off = _death_flash(kind, ShakeLevel.OFF)
    assert _death_flash(kind, ShakeLevel.HIGH) == normal
    assert _changes(normal) > _changes(low) > _changes(off) == 0
    assert len(set(off)) == 1
    assert off[0][1] < 1 < max(max(c) for c in normal)
    assert max(max(c) for c in low) < max(max(c) for c in normal)


def test_the_death_flash_keeps_the_fade() -> None:
    """Whatever the level, a death still fades out in the end."""
    for level in ShakeLevel:
        fall = Fall(Death(PLAYER, 0.0, 0.0, 20, 50), PICTURE, (32, 32))
        fall.age = PLAYER_TIMING.life - 1
        assert fall.tint(level)[3] < 1


def _blinks(level: ShakeLevel) -> list[tuple[float, ...]]:
    """List the tint of a protected player tick by tick.

    Returns:
        list[tuple[float, ...]]: Colours, in the order the ticks run out.

    """
    return [hurt_tint(left, 0, level) for left in range(PROTECTION, 0, -1)]


def test_the_blink_of_protection_follows_the_setting() -> None:
    """Normal blinks as before; low is half as fast; off holds one tint."""
    normal, low, off = (
        _blinks(level)
        for level in (ShakeLevel.NORMAL, ShakeLevel.LOW, ShakeLevel.OFF)
    )
    assert _blinks(ShakeLevel.HIGH) == normal
    assert BLINK_TINT in normal
    assert _changes(normal) > _changes(low) > _changes(off) == 0
    assert set(off) == {STEADY_BLINK_TINT}
    assert BLINK_TINT not in low
    # The most a blink fades at low is less than at normal.
    assert min(c[3] for c in low) > BLINK_TINT[3]
    assert STEADY_BLINK_TINT[3] > BLINK_TINT[3]
    # The slower blink is under the safe rate of flashes.
    assert TICK_RATE / (BLINK_TICKS * SLOW_BLINK * 2) <= SAFE_RATE


def test_protection_is_over_and_a_hit_is_red_at_every_level() -> None:
    """The setting changes how it blinks, not whether the player is hurt."""
    for level in ShakeLevel:
        assert hurt_tint(0, 0, level) == (1.0, 1.0, 1.0, 1.0)
        assert hurt_tint(PROTECTION, 3, level) == HURT_TINT
