# Copyright (c) 2026 Schunche
"""Touch controls of the world map.

The map is used with a wheel and keys on a desktop: zoom, recenter, close,
and a right click for a waypoint. A touch screen has none of them, so the
map gets buttons for the first three (`MapButtons`), and a finger held
still on the map does what the right click does (`LongPress`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum, auto
from typing import TYPE_CHECKING

from sch5n.client.hud_layout import scaled
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.render.text import TextRenderer
    from sch5n.client.style import Style
    from sch5n.game.config import TouchStyle

type Point = tuple[float, float]

HOLD_SECONDS = 0.5
"""How long a finger rests on the map before it names a waypoint."""
HOLD_SLOP = 12.0
"""Pixels a resting finger may wander, at the 100% scale of the controls."""
BUTTON_ROUNDING = 4
"""Share of a button's side its corners are rounded by: a quarter."""
SMALLEST_SHRINK = 0.5
"""Least share of their size the buttons shrink to, in a narrow window."""
SHRINK_STEP = 0.1
LABEL_ROOM = 18
"""Pixels left around a label, over its width, inside a button, at the 100%
scale: more than the border and the rounded corners take."""


class MapButton(Enum):
    """What a button of the map does."""

    ZOOM_OUT = auto()
    ZOOM_IN = auto()
    CENTER = auto()
    CLOSE = auto()


LABELS = {
    MapButton.ZOOM_OUT: "-",
    MapButton.ZOOM_IN: "+",
    MapButton.CENTER: "Center",
    MapButton.CLOSE: "Close",
}
"""What each button says, before translation."""


@dataclass(frozen=True, slots=True)
class MapTouchButton:
    """A button of the map, and where it is."""

    kind: MapButton
    label: str
    rect: Rect


def lay_out(
    labels: dict[MapButton, str],
    measure: Mapping[MapButton, float],
    screen: Point,
    style: TouchStyle,
    unit: float,
) -> tuple[MapTouchButton, ...]:
    """Place the buttons in a row in the top right corner.

    A button is a square of the touch controls' size, wider where its
    label is. The row shrinks, down to half, to fit a narrow window.

    Returns:
        tuple[MapTouchButton, ...]: The buttons, the last one (Close) at
        the corner.

    """
    margin = scaled(style.margin, unit)
    gap = scaled(style.button_gap, unit)
    width, _ = screen
    room_around = scaled(LABEL_ROOM, unit)
    share = 1.0
    while True:
        side = max(1, round(scaled(style.button_size, unit) * share))
        widths = [
            max(side, math.ceil(measure[kind]) + room_around)
            for kind in labels
        ]
        row = sum(widths) + gap * (len(widths) - 1)
        if row <= width - 2 * margin or share <= SMALLEST_SHRINK:
            break
        share -= SHRINK_STEP
    room = width - 2 * margin
    if row > room:
        # Too narrow even so: equal buttons, whose labels are cut.
        each = max(1.0, (room - gap * (len(widths) - 1)) / len(widths))
        widths = [each] * len(widths)
        row = room
    left = width - margin - row
    buttons = []
    for (kind, label), wide in zip(labels.items(), widths, strict=True):
        buttons.append(
            MapTouchButton(kind, label, Rect(left, margin, wide, side))
        )
        left += wide + gap
    return tuple(buttons)


class MapButtons:
    """The buttons of the map, and the finger that is pressing one."""

    def __init__(self) -> None:
        """Start with no buttons laid out."""
        self.buttons: tuple[MapTouchButton, ...] = ()
        self.down: MapButton | None = None
        """The button a finger came down on, until it leaves."""

    def lay_out(
        self,
        text: TextRenderer,
        screen: Point,
        style: TouchStyle,
        unit: float,
        labels: dict[MapButton, str],
    ) -> None:
        """Place the buttons, labelled with `labels`, for the window."""
        size = max(1, scaled(style.font_size, unit))
        measure = {
            kind: text.measure(label, size)[0]
            for kind, label in labels.items()
        }
        self.buttons = lay_out(labels, measure, screen, style, unit)

    def at(self, pos: Point) -> MapButton | None:
        """Find the button under a finger.

        Returns:
            MapButton | None: The button there, if any.

        """
        return next(
            (b.kind for b in self.buttons if b.rect.contains_point(*pos)),
            None,
        )

    def press(self, pos: Point) -> bool:
        """Take a finger that came down at `pos`.

        Returns:
            bool: Whether it is on a button, which then belongs to it.

        """
        self.down = self.at(pos)
        return self.down is not None

    def release(self, pos: Point) -> MapButton | None:
        """Let go of the finger that was on a button.

        Returns:
            MapButton | None: The button to act on: the one the finger
            came down on, if it is still on it.

        """
        down, self.down = self.down, None
        return down if down is not None and self.at(pos) is down else None

    def draw(
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        ui: Style,
        style: TouchStyle,
        unit: float,
    ) -> None:
        """Queue the buttons; the pressed one is lit."""
        border = max(1.0, scaled(ui.button.border_width, unit) / 2)
        size = scaled(style.font_size, unit)
        for button in self.buttons:
            r = button.rect
            lit = button.kind is self.down
            box = (r.x, r.y, r.w, r.h)
            radius = r.h / BUTTON_ROUNDING
            fill = "button_hover" if lit else "button_inner"
            batch.shape(box, rgba(ui.color(fill)), radius=radius)
            batch.shape(
                box,
                rgba(ui.color("accent" if lit else "button_border")),
                radius=radius,
                border=border * 2 if lit else border,
            )
            text.draw(
                batch,
                text.fit(button.label, size, r.w - scaled(LABEL_ROOM, unit)),
                r.center,
                TextStyle(
                    size=size,
                    color=rgba(ui.color("text")),
                    anchor=Anchor.CENTER,
                ),
            )


class LongPress:
    """A finger resting on the map, which turns into a right click."""

    def __init__(self) -> None:
        """Start with no finger."""
        self._start: Point | None = None
        self._since = 0.0
        self.fired = False
        """Whether the press became a long one, so letting go is no tap."""

    def begin(self, pos: Point, now: float) -> None:
        """Note a finger that came down at `pos`, at the time `now`."""
        self._start, self._since, self.fired = pos, now, False

    def end(self) -> bool:
        """Note the finger leaving.

        Returns:
            bool: Whether the press was long, so the release is no tap.

        """
        fired, self._start, self.fired = self.fired, None, False
        return fired

    @property
    def active(self) -> bool:
        """Whether a finger is down and has not yet held long enough."""
        return self._start is not None and not self.fired

    def moved(self, pos: Point, slop: float) -> None:
        """Note the finger at `pos`: past `slop` pixels it is a drag."""
        if self._start is not None and math.dist(pos, self._start) > slop:
            self._start = None

    def due(self, now: float) -> Point | None:
        """Tell whether the finger has rested long enough.

        Returns:
            Point | None: Where it came down, once, when it has.

        """
        if not self.active or now - self._since < HOLD_SECONDS:
            return None
        self.fired = True
        return self._start
