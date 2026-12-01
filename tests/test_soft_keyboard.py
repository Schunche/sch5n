# Copyright (c) 2026 Schunche
"""Text input, and so Android's keyboard, follows the focused text field."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from sch5n.client.scenes.base import Scene
from sch5n.client.soft_keyboard import SoftKeyboard
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from sch5n.client.app import App
    from sch5n.client.window import Window

FIELD = Rect(10.2, 20.0, 100.0, 30.0)
FIELD_PIXELS = (10, 20, 100, 30)
ON_FIELD = (50.0, 30.0)
OFF_FIELD = (300.0, 300.0)


class Recorder:
    """Notes the text input calls a window gets."""

    def __init__(self) -> None:
        """Start with none."""
        self.calls: list[object] = []

    def start_text_input(self) -> None:
        """Note it."""
        self.calls.append("start")

    def stop_text_input(self) -> None:
        """Note it."""
        self.calls.append("stop")

    def set_text_input_rect(self, rect: tuple[int, int, int, int]) -> None:
        """Note it."""
        self.calls.append(rect)

    def take(self) -> list[object]:
        """Give the calls since the last time.

        Returns:
            list[object]: "start", "stop" or a rectangle, in order.

        """
        calls, self.calls = self.calls, []
        return calls


class Typing(Scene):
    """A scene with a field that is focused or not."""

    def __init__(self, field: Rect | None = None) -> None:
        """Focus `field`, if any; no app is needed."""
        super().__init__(cast("App", None))
        self.field = field

    @property
    def text_field(self) -> Rect | None:
        """The field, if focused."""
        return self.field


class Form(Typing):
    """A form whose field always has the focus."""

    keyboard_on_tap = True


def keyboard() -> tuple[SoftKeyboard, Recorder]:
    """Make a keyboard on a window that notes its calls.

    Returns:
        tuple[SoftKeyboard, Recorder]: Both.

    """
    window = Recorder()
    return SoftKeyboard(cast("Window", window)), window


def test_focus_starts_and_stops_text_input() -> None:
    """A field gaining the focus starts text input, there; losing it stops."""
    soft, window = keyboard()
    scene = Typing()
    soft.follow(scene)
    assert window.take() == []
    scene.field = FIELD
    soft.follow(scene)
    assert window.take() == [FIELD_PIXELS, "start"]
    soft.follow(scene)
    assert window.take() == [], "nothing again while it stays"
    scene.field = Rect(10, 80, 100, 30)
    soft.follow(scene)
    assert window.take() == [(10, 80, 100, 30)], "moved, still on"
    scene.field = None
    soft.follow(scene)
    assert window.take() == ["stop"]


def test_a_tap_on_the_field_shows_the_keyboard_again() -> None:
    """After the player hid the keyboard, tapping the field brings it back."""
    soft, window = keyboard()
    scene = Typing(FIELD)
    soft.follow(scene)
    window.take()
    soft.tapped(scene, OFF_FIELD)
    assert window.take() == []
    soft.tapped(scene, ON_FIELD)
    assert window.take() == ["start"]


def test_forms_wait_for_a_tap() -> None:
    """A form's field has the focus, but the keyboard waits to be wanted."""
    soft, window = keyboard()
    form = Form(FIELD)
    soft.follow(form)
    assert window.take() == []
    soft.tapped(form, ON_FIELD)
    soft.follow(form)
    assert window.take() == [FIELD_PIXELS, "start"]
    soft.tapped(form, OFF_FIELD)
    soft.follow(form)
    assert window.take() == ["stop"]

    # Another scene starts without the tap, even of the same kind.
    soft.tapped(form, ON_FIELD)
    soft.follow(form)
    window.take()
    soft.follow(Form(FIELD))
    assert window.take() == ["stop"]
