# Copyright (c) 2026 Schunche
"""The ticks and clicks of menu buttons: the rules, and a real menu."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.audio import Audio
from sch5n.client.button_focus import ButtonFocus
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.style import Style
from sch5n.client.synth import NAMES, SOUNDS, Bus
from sch5n.client.ui import Button
from sch5n.client.ui_sound import (
    CLICK_SOUND,
    HOVER_GAP,
    HOVER_SOUND,
    UiSounds,
    note_focus,
    note_hover,
    take_focused,
    take_hovered,
    take_picked,
)
from sch5n.client.window import KeyEvent, MouseMoveEvent, WindowError
from sch5n.game.config import Settings
from sch5n.game.content import load_ui
from sch5n.math.rect import Rect
from sch5n.utility import path
from tests.ui_rig import Rig, open_app, shown_buttons

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App

SETTLE = 3
CLOCK_STEP = 0.5
LOUD_EFFECT = 0.5
"""Level over which a sound is not a soft touch."""


class Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        """Start at 100 seconds."""
        self.now = 100.0

    def __call__(self) -> float:
        """Read the clock.

        Returns:
            float: Seconds.

        """
        return self.now


def hear(sounds: UiSounds, audio: Audio, *over: str) -> list[str]:
    """Show a frame with the mouse over buttons, and list what it played.

    Returns:
        list[str]: The sounds started by the frame.

    """
    audio.played.clear()
    for name in over:
        note_hover(name)
    sounds.frame(Settings())
    return list(audio.played)


@pytest.fixture
def audio() -> Audio:
    """Make an audio that plays nothing but remembers what was asked.

    Returns:
        Audio: With no device.

    """
    take_hovered()
    return Audio(enabled=False)


def test_the_sounds_are_soft_effects(audio: Audio) -> None:
    """They exist, follow the effects volume and stay under the loud ones."""
    assert HOVER_SOUND in NAMES
    assert CLICK_SOUND in NAMES
    for name in (HOVER_SOUND, CLICK_SOUND):
        assert SOUNDS[name].bus is Bus.EFFECTS
        assert SOUNDS[name].level <= LOUD_EFFECT
    muted = Settings(effects_volume=0)
    audio.play(HOVER_SOUND, muted)
    assert not audio.played
    audio.play(HOVER_SOUND, Settings(master_volume=0))
    assert not audio.played


def test_the_first_frame_of_a_screen_is_quiet(audio: Audio) -> None:
    """A mouse resting on a button as a screen opens has not moved onto it."""
    clock = Clock()
    sounds = UiSounds(audio, clock)
    assert hear(sounds, audio, "play") == []
    sounds.pressed(Settings())
    assert list(audio.played) == [CLICK_SOUND]
    audio.played.clear()
    sounds.arrive()
    assert hear(sounds, audio, "quit") == []
    # A press before the new screen showed anything is nothing to click.
    sounds.arrive()
    sounds.pressed(Settings())
    assert not audio.played


def test_a_tick_sounds_when_the_mouse_comes_onto_a_button(
    audio: Audio,
) -> None:
    """Once on arrival, not while it stays, again on another button."""
    clock = Clock()
    sounds = UiSounds(audio, clock)
    hear(sounds, audio)
    assert hear(sounds, audio, "play") == [HOVER_SOUND]
    clock.now += CLOCK_STEP
    assert hear(sounds, audio, "play") == []
    clock.now += CLOCK_STEP
    assert hear(sounds, audio) == []
    clock.now += CLOCK_STEP
    assert hear(sounds, audio, "quit") == [HOVER_SOUND]


def test_a_sweep_across_buttons_does_not_chatter(audio: Audio) -> None:
    """Ticks are at least `HOVER_GAP` apart however fast the mouse goes."""
    clock = Clock()
    sounds = UiSounds(audio, clock)
    hear(sounds, audio)
    ticks = 0
    frames = 60
    for index in range(frames):
        clock.now += 0.016
        ticks += len(hear(sounds, audio, f"button{index}"))
    assert 0 < ticks <= frames * 0.016 / HOVER_GAP + 1


def test_a_click_needs_a_button_under_the_mouse(audio: Audio) -> None:
    """Pressing on the empty background is silent."""
    clock = Clock()
    sounds = UiSounds(audio, clock)
    hear(sounds, audio)
    hear(sounds, audio)
    sounds.pressed(Settings())
    assert not audio.played
    hear(sounds, audio, "play")
    audio.played.clear()
    sounds.pressed(Settings())
    assert list(audio.played) == [CLICK_SOUND]


def test_a_drawn_button_under_the_mouse_notes_itself() -> None:
    """`Button.draw` reports a hover, and only for a mouse over it."""
    config = load_ui(path.DATA_DIR)
    style = Style(config, config.default_theme)
    take_hovered()
    button = Button("play", "Play", Rect(10, 10, 100, 30))
    button.draw(MagicMock(), MagicMock(), style, (500.0, 500.0))
    assert take_hovered() == frozenset()
    button.draw(MagicMock(), MagicMock(), style, (20.0, 20.0))
    assert take_hovered() == frozenset({"play"})


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window.

    Yields:
        App: The application.

    """
    try:
        application = open_app(tmp_path_factory.mktemp("user"))
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


def test_the_main_menu_ticks_and_clicks_but_not_when_it_opens(
    app: App,
) -> None:
    """Real buttons, real mouse: quiet on build, a tick on arrival, a click."""
    menu = MainMenu(app)
    app.scene = menu
    menu.on_enter()
    app.ui_sounds.arrive()
    rig = Rig(app)
    first = shown_buttons(menu)[0]
    # The mouse already rests on the first button as the menu is built.
    rig.mouse = first.rect.center
    app.audio.played.clear()
    rig.move(first.rect.center)
    rig.frames(SETTLE)
    assert HOVER_SOUND not in app.audio.played
    other = shown_buttons(menu)[1]
    rig.move(other.rect.center)
    rig.frames(SETTLE)
    assert app.audio.played.count(HOVER_SOUND) == 1
    app.audio.played.clear()
    rig.click(other.rect.center)
    rig.frame()
    assert CLICK_SOUND in app.audio.played
    # The empty corner of the window has no button: no click.
    rig.scene.update_layout()
    app.audio.played.clear()
    rig.click((1.0, 1.0))
    rig.frames(SETTLE)
    assert CLICK_SOUND not in app.audio.played


def test_a_finger_makes_no_ticks_and_no_clicks(audio: Audio) -> None:
    """A drag across a list of buttons is no sweep; the mouse sounds again."""
    clock = Clock()
    sounds = UiSounds(audio, clock)
    hear(sounds, audio)
    sounds.pointer(finger=True)
    clock.now += CLOCK_STEP
    assert hear(sounds, audio, "play") == []
    audio.played.clear()
    sounds.pressed(Settings())
    assert not audio.played
    sounds.pointer(finger=False)
    clock.now += CLOCK_STEP
    assert hear(sounds, audio, "quit") == [HOVER_SOUND]


def test_moving_the_keyboard_focus_ticks_like_the_mouse(audio: Audio) -> None:
    """A focus move ticks (throttled), even after a finger; not on arrival."""
    clock = Clock()
    sounds = UiSounds(audio, clock)
    take_focused()
    note_focus("play")
    sounds.frame(Settings())
    assert not audio.played
    clock.now += CLOCK_STEP
    note_focus("quit")
    sounds.frame(Settings())
    assert list(audio.played) == [HOVER_SOUND]
    audio.played.clear()
    note_focus("play")
    note_focus("quit")
    sounds.frame(Settings())
    assert not audio.played
    clock.now += CLOCK_STEP
    sounds.pointer(finger=True)
    note_focus("play")
    sounds.frame(Settings())
    assert list(audio.played) == [HOVER_SOUND]
    audio.played.clear()
    clock.now += CLOCK_STEP
    sounds.frame(Settings())
    assert not audio.played
    note_focus("play")
    sounds.arrive()
    assert take_focused() == frozenset()


def test_button_focus_notes_each_move_but_not_a_pick() -> None:
    """Tab and arrows note the new button; Enter and the mouse do not."""
    take_focused()
    buttons = [
        Button("a", "A", Rect(0, 0, 100, 30)),
        Button("b", "B", Rect(0, 40, 100, 30)),
    ]
    focus = ButtonFocus()
    focus.handle(KeyEvent(keys.KEY_DOWN, keys.PRESS, 0), buttons)
    assert take_focused() == frozenset({"a"})
    focus.handle(KeyEvent(keys.KEY_TAB, keys.PRESS, 0), buttons)
    assert take_focused() == frozenset({"b"})
    focus.handle(KeyEvent(keys.KEY_ENTER, keys.PRESS, 0), buttons)
    assert not take_focused()
    focus.handle(KeyEvent(keys.KEY_UP, keys.PRESS, 0), buttons)
    assert take_focused() == frozenset({"a"})
    focus.handle(MouseMoveEvent((5.0, 5.0)), buttons)
    assert not take_focused()
    focus.handle(KeyEvent(keys.KEY_UP, keys.PRESS, 0), [buttons[0]])
    assert take_focused() == frozenset({"a"})
    focus.handle(KeyEvent(keys.KEY_UP, keys.PRESS, 0), [buttons[0]])
    assert not take_focused()


def test_enter_on_a_focused_button_clicks_like_the_mouse(audio: Audio) -> None:
    """A pick by key is noted and clicks, even after a finger; held, once."""
    take_picked()
    buttons = [Button("a", "A", Rect(0, 0, 100, 30))]
    focus = ButtonFocus()
    focus.handle(KeyEvent(keys.KEY_DOWN, keys.PRESS, 0), buttons)
    assert not take_picked()
    sounds = UiSounds(audio, Clock())
    hear(sounds, audio)
    sounds.pointer(finger=True)
    audio.played.clear()
    focus.handle(KeyEvent(keys.KEY_ENTER, keys.PRESS, 0), buttons)
    sounds.picked(Settings())
    assert list(audio.played) == [CLICK_SOUND]
    audio.played.clear()
    focus.handle(KeyEvent(keys.KEY_ENTER, keys.REPEAT, 0), buttons)
    sounds.picked(Settings())
    assert not audio.played
