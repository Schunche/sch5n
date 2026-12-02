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

from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.game.chat import ChatKind
from sch5n.net.protocol import ChatMessage
from tests.ui_rig import open_app

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App
    from sch5n.math.rect import Rect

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


def parts(play: PlayScene) -> dict[str, Rect]:
    """Find what the HUD draws, with what it must stay off.

    Returns:
        dict[str, Rect]: The HUD's parts by name, the panels and touch
        buttons as `panel N`, and the player's figure.

    """
    plan = play.hud_plan()
    found = dict(plan.rects())
    found["hotbar"] = play.inventory_layout.bounds(hotbar_only=True)
    found.update({f"panel {i}": rect for i, rect in enumerate(play.panels())})
    found.update(
        {f"touch {i}": rect for i, rect in enumerate(play._touch_rects())}  # ruff: ignore[private-member-access]
    )
    figure = play._figure()  # ruff: ignore[private-member-access]
    assert figure is not None
    found["figure"] = figure
    return found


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
    found = parts(play)
    # The panels, the hotbar and the buttons are the givens; what the
    # planner places may touch none of them, nor the player's figure.
    fixed = {
        k
        for k in found
        if k.startswith(("panel", "touch")) or k in {"hotbar", "figure"}
    }
    hud = {k: v for k, v in found.items() if k not in fixed}
    assert app.screen == size
    width, height = size
    for name, rect in found.items():
        if name == "figure":
            continue
        assert rect.x >= 0, name
        assert rect.y >= 0, name
        assert rect.right <= width, name
        assert rect.bottom <= height, name
    for name, rect in hud.items():
        for other, there in found.items():
            if other == name or (other in hud and other < name):
                continue
            assert not rect.collides(there), f"{name} over {other}"
