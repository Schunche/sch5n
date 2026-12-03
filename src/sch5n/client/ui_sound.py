# Copyright (c) 2026 Schunche
"""Soft sounds of the menus.

A tick as the mouse comes onto a button, or the keyboard focus moves onto
one (`ButtonFocus` notes that), and a click as it is pressed, with the mouse
or with Enter or Space on the focused one (`ButtonFocus` notes that too).
Buttons note when the mouse is over them as they are drawn
(`ui.Button.draw`), so every screen that draws buttons has the sounds without
knowing of them. `UiSounds` looks at what was noted once a frame. It follows
the effects volume, throttles the tick so a sweep across a row of buttons does
not chatter, and says nothing in the first frame of a screen, when a mouse
that rests on a button has not moved onto it, nor while the pointer is a
finger: a drag that scrolls a list is no sweep across its buttons.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.client.audio import Audio
    from sch5n.game.config import Settings

HOVER_GAP = 0.08
"""Seconds between two ticks of the mouse coming onto buttons."""
HOVER_SOUND, CLICK_SOUND = "ui_hover", "ui_click"

_HOVERED: set[str] = set()
_FOCUSED: set[str] = set()
_PICKED: set[str] = set()


def note_hover(button_id: str) -> None:
    """Note that the mouse is over a button of this frame."""
    _HOVERED.add(button_id)


def take_hovered() -> frozenset[str]:
    """Hand over the buttons the mouse was over since the last call.

    Returns:
        frozenset[str]: The ids of the buttons.

    """
    taken = frozenset(_HOVERED)
    _HOVERED.clear()
    return taken


def note_focus(button_id: str) -> None:
    """Note that the keyboard moved the focus onto a button."""
    _FOCUSED.add(button_id)


def take_focused() -> frozenset[str]:
    """Hand over the buttons the keyboard focus moved onto since the last call.

    Returns:
        frozenset[str]: The ids of the buttons.

    """
    taken = frozenset(_FOCUSED)
    _FOCUSED.clear()
    return taken


def note_pick(button_id: str) -> None:
    """Note that the keyboard picked a button."""
    _PICKED.add(button_id)


def take_picked() -> bool:
    """Hand over whether the keyboard picked a button since the last call.

    Returns:
        bool: True if it did.

    """
    picked = bool(_PICKED)
    _PICKED.clear()
    return picked


class UiSounds:
    """Plays the ticks and clicks of the menu buttons."""

    def __init__(
        self, audio: Audio, clock: Callable[[], float] = time.monotonic
    ) -> None:
        """Start silent: the first screen has just been built."""
        self.audio = audio
        self._clock = clock
        self._over: frozenset[str] = frozenset()
        """The buttons the mouse was over in the last frame."""
        self._quiet = True
        """Whether the next frame only looks: a screen was just built."""
        self._last = float("-inf")
        """When the last tick played."""
        self._finger = False
        """Whether the pointer was last moved or pressed by a finger."""

    def arrive(self) -> None:
        """Hold the sounds for a frame, as a new screen is built."""
        self._quiet = True
        self._over = frozenset()
        take_hovered()
        take_focused()
        take_picked()

    def pointer(self, *, finger: bool) -> None:
        """Note whether the last pointer event came from a finger."""
        self._finger = finger

    def frame(self, settings: Settings) -> None:
        """Play the tick of the mouse or the focus coming onto a button.

        Moving the keyboard focus ticks like the mouse does, finger or not.
        """
        over = take_hovered()
        moved = take_focused()
        came = over - self._over
        self._over = over
        if self._quiet:
            self._quiet = False
            return
        now = self._clock()
        if (
            moved or (came and not self._finger)
        ) and now - self._last >= HOVER_GAP:
            self._last = now
            self.audio.play(HOVER_SOUND, settings)

    def pressed(self, settings: Settings) -> None:
        """Play the click of a press of the mouse button on a button."""
        if self._over and not self._quiet and not self._finger:
            self.audio.play(CLICK_SOUND, settings)

    def picked(self, settings: Settings) -> None:
        """Play the click of Enter or Space on the focused button.

        The same click as a mouse press, whatever the pointer last was.
        """
        if take_picked() and not self._quiet:
            self.audio.play(CLICK_SOUND, settings)
