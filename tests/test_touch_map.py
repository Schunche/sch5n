# Copyright (c) 2026 Schunche
"""The world map on a touch screen: zoom and close buttons, a long press."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.app import App, Options
from sch5n.client.scenes.play import PlayScene
from sch5n.client.touch_map import (
    HOLD_SECONDS,
    LABELS,
    LongPress,
    MapButton,
    MapButtons,
    lay_out,
)
from sch5n.client.window import TouchEvent, TouchPhase, WindowError
from sch5n.game.config import TouchStyle
from sch5n.i18n import set_language, set_touch, tr

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.world_map import WorldMap

STYLE = TouchStyle()
SCREENS = [(800, 360), (1280, 720), (320, 240)]
LABEL_WIDTH = 60.0
"""A made up width of a label, about "Center" in the pixel font."""
FINGER = 7


def test_the_buttons_fit_the_screen_and_apart() -> None:
    """In the top right corner of any window, none over another."""
    widths = dict.fromkeys(LABELS, LABEL_WIDTH)
    for screen in SCREENS:
        for unit in (2, 3, 6):
            buttons = lay_out(LABELS, widths, screen, STYLE, unit)
            assert {b.kind for b in buttons} == set(MapButton)
            for button in buttons:
                assert button.rect.x >= 0
                assert button.rect.right <= screen[0]
                assert button.rect.y >= 0
                assert button.rect.bottom <= screen[1]
            for first in buttons:
                for second in buttons:
                    assert first is second or not first.rect.collides(
                        second.rect
                    )


def test_the_buttons_are_as_big_as_the_controls_of_the_game() -> None:
    """A button is no smaller than the game's own, where there is room."""
    widths = dict.fromkeys(LABELS, 10.0)
    buttons = lay_out(LABELS, widths, (1280, 720), STYLE, 3)
    assert all(b.rect.h == STYLE.button_size for b in buttons)
    assert all(b.rect.w >= STYLE.button_size for b in buttons)


def test_a_long_label_widens_its_button() -> None:
    """A word that does not fit a square gets a wider button."""
    widths = dict.fromkeys(LABELS, 10.0)
    widths[MapButton.CLOSE] = 200.0
    buttons = {
        b.kind: b for b in lay_out(LABELS, widths, (1280, 720), STYLE, 3)
    }
    assert buttons[MapButton.CLOSE].rect.w > buttons[MapButton.CENTER].rect.w


def test_a_button_acts_when_the_finger_lets_go_on_it() -> None:
    """Sliding off a button first cancels it."""
    pad = MapButtons()
    pad.buttons = lay_out(
        LABELS, dict.fromkeys(LABELS, LABEL_WIDTH), (800, 360), STYLE, 3
    )
    close = next(b for b in pad.buttons if b.kind is MapButton.CLOSE).rect
    inside = close.center
    assert pad.press(inside)
    assert pad.release(inside) is MapButton.CLOSE
    assert pad.press(inside)
    assert pad.release((5.0, 300.0)) is None
    assert not pad.press((5.0, 300.0))
    assert pad.release((5.0, 300.0)) is None


def test_a_long_press_fires_once_and_a_drag_cancels_it() -> None:
    """Held still for `HOLD_SECONDS`, then not again until the next press."""
    press = LongPress()
    press.begin((100.0, 100.0), 10.0)
    assert press.due(10.0 + HOLD_SECONDS / 2) is None
    assert press.due(10.0 + HOLD_SECONDS) == (100.0, 100.0)
    assert press.due(20.0) is None
    assert press.end()
    assert not press.end()

    press.begin((100.0, 100.0), 10.0)
    press.moved((105.0, 100.0), 12.0)
    assert press.due(11.0) is not None
    press.end()
    press.begin((100.0, 100.0), 10.0)
    press.moved((160.0, 100.0), 12.0)
    assert press.due(20.0) is None
    assert not press.end()


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with the touch controls on.

    Yields:
        App: The application.

    """
    user = tmp_path_factory.mktemp("user")
    try:
        application = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
                touch=True,
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.fixture
def play(app: App) -> Iterator[PlayScene]:
    """Open the map of a new game, with the buttons laid out.

    Yields:
        PlayScene: The game, its map open.

    """
    scene = PlayScene.singleplayer(app)
    scene.update_layout()
    scene.tick()
    scene.world_map.show()
    scene.render()
    app.batch.flush()
    yield scene
    scene.leave(save=False)


@pytest.fixture
def world_map(play: PlayScene) -> WorldMap:
    """Get the open map.

    Returns:
        WorldMap: The map of the game.

    """
    return play.world_map


def finger(
    play: PlayScene, phase: TouchPhase, pos: tuple[float, float]
) -> None:
    """Put the one finger on the map, move it or lift it."""
    play.on_event(TouchEvent(FINGER, phase, pos))


def button_center(world_map: WorldMap, kind: MapButton) -> tuple[float, float]:
    """Find the middle of a button.

    Returns:
        tuple[float, float]: Window coordinates.

    """
    rect = next(b.rect for b in world_map.buttons.buttons if b.kind is kind)
    return rect.center


def test_the_close_button_closes_the_map(
    play: PlayScene, world_map: WorldMap
) -> None:
    """A phone may have no back button; the map brings its own way out."""
    pos = button_center(world_map, MapButton.CLOSE)
    finger(play, TouchPhase.DOWN, pos)
    assert world_map.open
    finger(play, TouchPhase.UP, pos)
    assert not world_map.open


def test_the_zoom_buttons_and_recenter(
    play: PlayScene, world_map: WorldMap
) -> None:
    """Plus and minus zoom a step; Center goes back to the player."""
    scale = world_map.view.scale
    for kind, step in ((MapButton.ZOOM_IN, 1), (MapButton.ZOOM_OUT, -1)):
        pos = button_center(world_map, kind)
        finger(play, TouchPhase.DOWN, pos)
        finger(play, TouchPhase.UP, pos)
        assert world_map.view.scale == scale + step
        world_map.view.zoom(-step, (0.0, 0.0), world_map.app.screen)
    world_map.view.pan(300.0, 0.0)
    pos = button_center(world_map, MapButton.CENTER)
    finger(play, TouchPhase.DOWN, pos)
    finger(play, TouchPhase.UP, pos)
    assert world_map.view.center_x == pytest.approx(world_map.own_tile()[0])


def test_a_tap_pings_but_a_tap_on_a_button_does_not(
    play: PlayScene, world_map: WorldMap, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The buttons lie over the map without pinging through."""
    pings: list[tuple[int, int]] = []
    monkeypatch.setattr(
        world_map.session, "ping_map", lambda x, y: pings.append((x, y))
    )
    pos = button_center(world_map, MapButton.CENTER)
    finger(play, TouchPhase.DOWN, pos)
    finger(play, TouchPhase.UP, pos)
    assert not pings
    away = (20.0, 200.0)
    finger(play, TouchPhase.DOWN, away)
    finger(play, TouchPhase.UP, away)
    assert len(pings) == 1


def test_a_finger_held_on_the_map_names_a_waypoint(
    play: PlayScene, world_map: WorldMap, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The long press is the right click: no ping, the name box opens."""
    pings: list[tuple[int, int]] = []
    monkeypatch.setattr(
        world_map.session, "ping_map", lambda x, y: pings.append((x, y))
    )
    now = [100.0]
    monkeypatch.setattr(world_map, "clock", lambda: now[0])
    away = (20.0, 200.0)
    finger(play, TouchPhase.DOWN, away)
    world_map.draw(0)
    assert not world_map.box.open
    now[0] += HOLD_SECONDS
    world_map.draw(0)
    assert world_map.box.open
    assert world_map.box.tile == world_map._tile_at(away)  # ruff: ignore[private-member-access]
    finger(play, TouchPhase.UP, away)
    assert not pings


def test_the_hint_names_the_long_press_in_both_languages(
    world_map: WorldMap,
) -> None:
    """No right click or wheel is mentioned on a touch screen."""
    try:
        for language, word in (("en", "Hold"), ("hu", "Nyomva tartás")):
            set_language(language)
            set_touch(on=True)
            hint = world_map._hint_line()  # ruff: ignore[private-member-access]
            assert word in hint
            assert "click" not in hint.lower()
            assert "kattint" not in hint
            assert tr("Center") == ("Center" if language == "en" else "Közép")
    finally:
        set_language("en")
        set_touch(on=False)
