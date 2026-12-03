# Copyright (c) 2026 Schunche
"""Keyboard control of a menu of buttons, and of forms.

Up and Down (or Tab and Shift+Tab) move a focus over the buttons, which are
drawn with an accent border, and the arrow keys go to the nearest one in
their direction; Enter or Space picks the focused one, and with none
focused Enter picks the first. Moving the mouse hands the focus back. In a
form the text fields are stops of the focus too. Each move of the focus
ticks as the mouse coming onto a button does (`ui_sound`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.ui import Button
from sch5n.client.ui_sound import note_focus, note_pick
from sch5n.client.window import KeyEvent, MouseMoveEvent

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from sch5n.client.ui import TextField
    from sch5n.client.window import Event

NEXT_KEYS = frozenset({keys.KEY_DOWN, keys.KEY_TAB})
PREVIOUS_KEYS = frozenset({keys.KEY_UP})
PICK_KEYS = frozenset({keys.KEY_ENTER, keys.KEY_KP_ENTER, keys.KEY_SPACE})
ONCE_KEYS = frozenset({
    keys.KEY_ESCAPE,
    keys.KEY_ENTER,
    keys.KEY_KP_ENTER,
})
"""Keys that act once per press: a held Escape must not go back a second
level, nor a held Enter do the form's default after the focused button."""
HELD = frozenset({keys.PRESS, keys.REPEAT})
"""Key actions that move the focus; only a press picks."""
SIDEWAYS_KEYS = frozenset({keys.KEY_LEFT, keys.KEY_RIGHT})
DIRECTION_KEYS = frozenset({
    keys.KEY_UP,
    keys.KEY_DOWN,
    keys.KEY_LEFT,
    keys.KEY_RIGHT,
})
OFF_AXIS_WEIGHT = 3.0
"""How much farther off the line of travel counts against a neighbour."""
MIN_STEP = 0.25
"""Share of its size a button must lie beyond another to count as being
above, below or beside it, so buttons in one row are not above each other."""


def field_stop(field: TextField) -> Button:
    """Make a text field a stop of the focus, beside the buttons.

    Returns:
        Button: One with the field's id and place.

    """
    return Button(field.id, field.label, field.rect)


def _neighbour(buttons: Sequence[Button], start: int, key: int) -> int | None:
    """Find the button nearest to one in the direction of an arrow key.

    Returns:
        int | None: Its index; `None` if nothing lies that way.

    """
    here = buttons[start].rect
    cx, cy = here.center
    vertical = key in {keys.KEY_UP, keys.KEY_DOWN}
    sign = 1 if key in {keys.KEY_DOWN, keys.KEY_RIGHT} else -1
    best: tuple[float, int] | None = None
    for index, button in enumerate(buttons):
        if index == start:
            continue
        x, y = button.rect.center
        along = ((y - cy) if vertical else (x - cx)) * sign
        across = abs((x - cx) if vertical else (y - cy))
        size = min(here.h, button.rect.h) if vertical else here.w
        if along <= MIN_STEP * size:
            continue
        score = along + OFF_AXIS_WEIGHT * across
        if best is None or score < best[0]:
            best = score, index
    return None if best is None else best[1]


class ButtonFocus:
    """Which of some buttons the keyboard is on, if any."""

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

    def follow(self, button_id: str | None, buttons: Sequence[Button]) -> None:
        """Keep the focus on a button that moved in the list.

        Call it after the buttons were made again with the id `focused`
        gave before; the focus goes nowhere if that button is gone.
        """
        ids = [button.id for button in buttons]
        self.index = ids.index(button_id) if button_id in ids else None

    def handle(
        self,
        event: Event,
        buttons: Sequence[Button],
        *,
        typing: Collection[str] = (),
        current: str | None = None,
    ) -> str | None:
        """Follow a key press or a mouse move.

        Tab and Shift+Tab walk the buttons in order; the arrow keys go to
        the nearest button in their direction, and Up and Down wrap round
        the ends.

        `typing` holds the ids of the stops that are text fields: Space and
        Enter pick nothing there, and Left and Right are the field's. For a
        form, `current` is the id of the field typing goes to; it is where
        the focus starts from, and Enter with nothing focused is left to
        the form instead of picking the first button.

        Returns:
            str | None: The id of the button that was picked, if one was.

        """
        if isinstance(event, MouseMoveEvent):
            self.index = None
            return None
        if (
            not isinstance(event, KeyEvent)
            or event.action not in HELD
            or not buttons
        ):
            return None
        key = event.key
        if key in PICK_KEYS:
            # Holding Enter must not pick again and again.
            picked = (
                self._pick(buttons, typing, current) if event.pressed else None
            )
            if picked is not None:
                note_pick(picked)
            return picked
        if key in NEXT_KEYS | PREVIOUS_KEYS | SIDEWAYS_KEYS:
            before = self.index
            self._move(event, buttons, typing, current)
            if self.index is not None and self.index != before:
                note_focus(buttons[self.index].id)
        return None

    def _pick(
        self,
        buttons: Sequence[Button],
        typing: Collection[str],
        current: str | None,
    ) -> str | None:
        if self.index is None:
            return None if current is not None else buttons[0].id
        if not 0 <= self.index < len(buttons):
            return None
        picked = buttons[self.index].id
        return None if picked in typing else picked

    def _move(
        self,
        event: KeyEvent,
        buttons: Sequence[Button],
        typing: Collection[str],
        current: str | None,
    ) -> None:
        key = event.key
        count = len(buttons)
        ids = [button.id for button in buttons]
        if self.index is None and current in ids:
            self.index = ids.index(current)
        if self.index is not None and not 0 <= self.index < count:
            self.index = None
        if self.index is not None and key in SIDEWAYS_KEYS:
            if ids[self.index] in typing:
                return
            found = _neighbour(buttons, self.index, key)
            if found is not None:
                self.index = found
            return
        backwards = key in PREVIOUS_KEYS or (
            key == keys.KEY_TAB and event.mods & keys.MOD_SHIFT
        )
        if self.index is None:
            self.index = count - 1 if backwards or key == keys.KEY_LEFT else 0
            return
        if key in DIRECTION_KEYS:
            found = _neighbour(buttons, self.index, key)
            if found is not None:
                self.index = found
                return
        self.index = (self.index + (-1 if backwards else 1)) % count

    def press(
        self,
        event: Event,
        buttons: Sequence[Button],
        *,
        typing: Collection[str],
        current: str,
    ) -> tuple[bool, str | None]:
        """Follow a key press in a form, and say if the form may leave it.

        Returns:
            tuple[bool, str | None]: Whether the key was the focus's (so the
            field must not take it too), and the id of the button picked.

        """
        moves = False
        if isinstance(event, KeyEvent) and event.action in HELD:
            on_field = self.types_into_field(buttons, typing)
            moves = event.key in NEXT_KEYS | PREVIOUS_KEYS or (
                event.key in SIDEWAYS_KEYS and not on_field
            )
        picked = self.handle(event, buttons, typing=typing, current=current)
        return moves or picked is not None, picked

    def types_into_field(
        self, buttons: Sequence[Button], typing: Collection[str]
    ) -> bool:
        """Whether typed characters go to a field and not a focused button.

        Returns:
            bool: False while the focus is on a button, so the space that
            picked it is not typed as well.

        """
        focused = self.focused(buttons)
        return focused is None or focused in typing
