# Copyright (c) 2026 Schunche
"""Text input that follows the focused text field.

On Android, SDL delivers typed characters only while text input is on,
and turning it on shows the on-screen keyboard. The active scene says
where typing goes (`Scene.text_field`); `SoftKeyboard` turns text input
on and off as that changes, and tells the window where the field is, so
the keyboard keeps clear of it. Desktops deliver typed characters all the
time, so there this only places input method candidates.

Forms whose field always has the focus (`Scene.keyboard_on_tap`) show the
keyboard once the field is tapped, so it does not cover the screen while
the player only wants a button. Tapping the field also brings the
keyboard back after the player hid it, which Android's back button does
before it leaves the field as Escape.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.client.scenes.base import Scene
    from sch5n.client.window import Window
    from sch5n.math.rect import Rect


def _window_rect(field: Rect) -> tuple[int, int, int, int]:
    return (round(field.x), round(field.y), round(field.w), round(field.h))


class SoftKeyboard:
    """Starts and stops the window's text input with the scenes' fields."""

    def __init__(self, window: Window) -> None:
        """Start with text input off, as far as this knows."""
        self.window = window
        self.field: tuple[int, int, int, int] | None = None
        """Where the field is that text input is on for, if any."""
        self._scene: Scene | None = None
        self._tapped = False
        """Whether the field of a `keyboard_on_tap` scene was tapped."""

    def _wanted(self, scene: Scene) -> Rect | None:
        field = scene.text_field
        if field is None or (scene.keyboard_on_tap and not self._tapped):
            return None
        return field

    def _see(self, scene: Scene) -> None:
        """Forget the tap when another scene becomes active."""
        if scene is not self._scene:
            self._scene = scene
            self._tapped = False

    def tapped(self, scene: Scene, pos: tuple[float, float]) -> None:
        """Note a press at `pos`, after `scene` handled it.

        A press on the field typing goes to asks for the keyboard (again);
        one elsewhere lets a `keyboard_on_tap` scene's keyboard go.
        """
        self._see(scene)
        field = scene.text_field
        self._tapped = field is not None and field.contains_point(*pos)
        if self._tapped and self.field is not None:
            # The player may have hidden the keyboard; this shows it again.
            self.window.start_text_input()

    def follow(self, scene: Scene) -> None:
        """Turn text input on or off for the active scene, once a frame."""
        self._see(scene)
        wanted = self._wanted(scene)
        field = None if wanted is None else _window_rect(wanted)
        if field == self.field:
            return
        if field is None:
            self.window.stop_text_input()
        else:
            # Before starting: Android places the keyboard as it shows.
            self.window.set_text_input_rect(field)
            if self.field is None:
                self.window.start_text_input()
        self.field = field
