# Copyright (c) 2026 Schunche
"""Keyboard control of a menu of buttons.

Up and Down (or Tab and Shift+Tab) move a focus over the buttons, which are
drawn with an accent border; Enter or Space picks the focused one, and with
none focused Enter picks the first. Moving the mouse hands the focus back.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.window import KeyEvent, MouseMoveEvent

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sch5n.client.ui import Button
    from sch5n.client.window import Event

NEXT_KEYS = frozenset({keys.KEY_DOWN, keys.KEY_TAB})
PREVIOUS_KEYS = frozenset({keys.KEY_UP})
PICK_KEYS = frozenset({keys.KEY_ENTER, keys.KEY_KP_ENTER, keys.KEY_SPACE})


class ButtonFocus:
    """Which of a column of buttons the keyboard is on, if any."""

    def __init__(self) -> None:
        """Start with the focus nowhere."""
        self.index: int | None = None

    def focused(self, buttons: Sequence[Button]) -> str | None:
        """Find the button the focus is on.

        Returns:
            str | None: Its id; `None` if the focus is nowhere or the
            buttons have changed so it points at none.

        """
        if self.index is None or not 0 <= self.index < len(buttons):
            return None
        return buttons[self.index].id

    def handle(self, event: Event, buttons: Sequence[Button]) -> str | None:
        """Follow a key press or a mouse move.

        Returns:
            str | None: The id of the button that was picked, if one was.

        """
        if isinstance(event, MouseMoveEvent):
            self.index = None
            return None
        if not isinstance(event, KeyEvent) or not event.pressed or not buttons:
            return None
        key = event.key
        step = 0
        if key in NEXT_KEYS:
            step = -1 if event.mods & keys.MOD_SHIFT else 1
        elif key in PREVIOUS_KEYS:
            step = -1
        if step:
            start = -1 if step > 0 else 0
            self.index = (
                (start if self.index is None else self.index) + step
            ) % len(buttons)
            return None
        if key in PICK_KEYS:
            return buttons[self.index if self.index is not None else 0].id
        return None
