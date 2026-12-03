# Copyright (c) 2026 Schunche
"""The HUD with the touch controls on, in the window sizes of phones.

Through a real (hidden) window, skipped without a display. Every part the
layout places stays on the screen, off the touch buttons, the open panels
and the player's figure.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.hud import EFFECT_LABEL_SIZE
from sch5n.client.hud_layout import EFFECT_SPACE, scaled
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.game.chat import ChatKind
from sch5n.game.effects import EffectKind
from sch5n.net.protocol import ChatMessage
from tests.ui_rig import hud_flaws, open_app

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App

PHONES = (
    (360, 640),
    (360, 740),
    (412, 915),
    (480, 800),
    (640, 360),
    (740, 360),
    (800, 360),
    (915, 412),
)
"""Window sizes of phones held upright and on their side."""
WARMUP_TICKS = 20
LONG_TIP = (
    "Stick left and right move, Jump jumps. Holding mines, a tap places."
)


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with the touch controls on.

    Yields:
        App: The application.

    """
    try:
        application = open_app(tmp_path_factory.mktemp("user"), touch=True)
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.fixture
def play(app: App) -> Iterator[PlayScene]:
    """Start a game and let it settle.

    Yields:
        PlayScene: The game.

    """
    scene = PlayScene.singleplayer(app)
    app.scene = scene
    scene.on_enter()
    for _ in range(WARMUP_TICKS):
        scene.tick()
    yield scene
    scene.leave(save=False)


def resized(app: App, play: PlayScene, size: tuple[int, int]) -> None:
    """Give the window a size and lay the game out again."""
    app.window.set_size(size)
    app._update_viewport()  # ruff: ignore[private-member-access]
    play.update_layout()
    play.tick()
    play.update_layout()


@pytest.mark.parametrize("inventory", [False, True])
@pytest.mark.parametrize("size", PHONES)
def test_the_hud_stays_apart_on_a_phone(
    app: App, play: PlayScene, size: tuple[int, int], *, inventory: bool
) -> None:
    """Bars, tips and notices touch neither buttons, panels nor the player."""
    resized(app, play, size)
    play.inventory_open = inventory
    play.chat.add(ChatMessage(kind=ChatKind.TIP, text=LONG_TIP), play.ticks)
    play.update_layout()
    assert app.screen == size
    assert hud_flaws(play, size) == []


@pytest.mark.parametrize("size", [(360, 640), (360, 740), (412, 915)])
def test_the_armor_stays_on_the_window_beside_a_bench(
    app: App, play: PlayScene, size: tuple[int, int]
) -> None:
    """With a 3 by 3 grid the armor row goes under it, not off the window."""
    resized(app, play, size)
    play.world.inventory.resize_crafting(3)
    play.inventory_open = True
    play.update_layout()
    play._lay_out_crafting()  # ruff: ignore[private-member-access]
    play._lay_out_armor()  # ruff: ignore[private-member-access]
    armor = play.armor_layout.bounds(hotbar_only=False)
    crafting = play.crafting_layout.bounds()
    assert armor.right <= size[0]
    assert not armor.collides(crafting)


def test_a_shaking_screen_does_not_re_wrap_the_hud(
    app: App, play: PlayScene
) -> None:
    """The top left stack stops short of the figure where it rests."""
    resized(app, play, (360, 640))
    play.chat.add(ChatMessage(kind=ChatKind.TIP, text=LONG_TIP), play.ticks)
    before = play.hud_plan().rects()
    figure = play._figure()  # ruff: ignore[private-member-access]
    play.camera.kick(40.0)
    assert play.camera.shake != (0.0, 0.0)
    assert play._figure() == figure  # ruff: ignore[private-member-access]
    assert play.hud_plan().rects() == before


def test_the_figure_is_where_the_camera_watches_a_death(
    app: App, play: PlayScene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stack stops short of where the death is shown, not of the spawn."""
    resized(app, play, (800, 360))
    assert play.player is not None
    body = play.player.body
    spot = (body.center[0] + 300.0, body.center[1])
    rest = play._figure()  # ruff: ignore[private-member-access]
    assert rest is not None
    monkeypatch.setattr(play.renderer.deaths, "held", lambda _id: spot)
    held = play._figure()  # ruff: ignore[private-member-access]
    assert held is not None
    assert held.x == pytest.approx(rest.x + 300.0 * play.camera.zoom)
    assert held.y == pytest.approx(rest.y)


@pytest.mark.parametrize("size", PHONES)
def test_an_effect_chip_is_as_wide_as_its_time(
    app: App, play: PlayScene, size: tuple[int, int]
) -> None:
    """The font stops shrinking at a small scale: chips make room for it."""
    resized(app, play, size)
    player = play.player
    assert player is not None
    player.vitals.effects.apply(EffectKind.SWIFTNESS, 600)
    plan = play.hud_plan()
    assert plan.effects
    unit = round(app.batch.ui_pixel)
    time_width = app.text.measure("00:00", scaled(EFFECT_LABEL_SIZE, unit))[0]
    chip = plan.effects[0]
    room = chip.w - chip.h - scaled(EFFECT_SPACE, unit)
    assert room >= time_width
