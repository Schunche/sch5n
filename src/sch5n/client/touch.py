# Copyright (c) 2026 Schunche
"""On-screen touch controls: one more source of the game's actions.

Touch feeds the same `Action`s as the keys and the mouse do: the play scene
asks `TouchControls.held` next to the keybinds, runs the actions a touch
starts as if their key was pressed, and aims where the finger is. Nothing
here changes the game itself.

Each finger gets a role when it comes down, and keeps it until it leaves:

- the stick, bottom left: walks left and right; pushed up it jumps, and
  pulled past its rim the player sprints;
- a button, bottom right: holds its action, which starts when pressed;
- the GUI (the hotbar, the open inventory, or everything while a menu like
  the chat is in front): a pretend mouse with the left button held; on a
  list that scrolls (`scrollable`) the press waits for the finger to let go,
  and a finger that drags up or down scrolls the list instead. One that
  rests in place for `LONG_PRESS_SECONDS` makes a `Hold`, which the scene
  takes for a right click;
- the world: a finger that rests there, or moves, uses the held item there
  (mining, attacking) until it leaves; a quick tap is a `Tap`, which places
  or opens what is there;
- a second finger on the world: the two pinch to zoom.

`TouchScreen` is the app's part: it lets the mouse act as a finger
(`--touch` on desktops), keeps the buttons that touches hold out of the
held input, and turns drags into scrolling in menus with lists.

Sizes come from `ui.json` (`touch`), at the 100% GUI scale.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass, field, replace
from enum import Enum, auto
from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.hud_layout import scaled
from sch5n.client.keybinds import Action
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.touch_map import HOLD_SECONDS as LONG_PRESS_SECONDS
from sch5n.client.window import (
    MouseButtonEvent,
    MouseMoveEvent,
    ScrollEvent,
    TouchEvent,
    TouchPhase,
)
from sch5n.game.config import GUI_PIXELS_AT_ONE
from sch5n.i18n import tr
from sch5n.log.logger import LOGGER
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from sch5n.client.keybinds import InputState
    from sch5n.client.render.batch import RGBA, SpriteBatch
    from sch5n.client.render.text import TextRenderer
    from sch5n.client.style import Style
    from sch5n.client.window import Event
    from sch5n.game.config import Rgba, TouchStyle

type Point = tuple[float, float]

MOUSE_FINGER = -2
"""Finger id of the mouse when it stands in for a finger."""
SMALLEST_SHRINK = 0.5
"""Least share of their size the controls shrink to, to keep off the HUD."""
SHRINK_STEP = 0.1
BUTTON_ROUNDING = 4
"""Share of a button's side its corners are rounded by: a quarter."""
BUTTON_COLUMNS = 3
"""Columns of buttons the layout has: the jump button spans two."""
WIDEST_BUTTON = 1.6
"""Most a button grows beyond the square for a long label, as a multiple."""
LABEL_ROOM = 6
"""Pixels left around a label, over its width, inside a button."""
LABEL_FLOOR = 0.7
"""Least share of the font size a button's label shrinks to, before the
button grows or the label is cut."""


@dataclass(frozen=True, slots=True)
class Tap:
    """A finger touched the world briefly, at `pos` (window coordinates)."""

    pos: Point


@dataclass(frozen=True, slots=True)
class Hold:
    """A finger rested on the GUI at `pos` (window coordinates).

    It is the right click a touch screen lacks, after the left press the
    finger came down with.
    """

    pos: Point


type TouchOutput = (
    Action | Tap | Hold | MouseButtonEvent | MouseMoveEvent | ScrollEvent
)
"""What a touch does: start an action, tap the world, hold on the GUI, or
act as the mouse, wheel included."""


@dataclass(frozen=True, slots=True)
class StickLayout:
    """Where the stick is and how far it reaches, in window coordinates."""

    center: Point
    radius: float
    """How far the knob goes from the center."""
    knob: float
    """Radius of the knob."""
    catch: float
    """How far from the center a finger still takes the stick."""

    @property
    def rect(self) -> Rect:
        """The base the knob moves on."""
        x, y = self.center
        r = self.radius
        return Rect(x - r, y - r, 2 * r, 2 * r)

    def catches(self, pos: Point) -> bool:
        """Whether a finger coming down at `pos` takes the stick.

        Returns:
            bool: True within `catch` of the center.

        """
        return math.dist(pos, self.center) <= self.catch

    def deflection(self, pos: Point) -> tuple[float, float, float]:
        """Work out how far a finger at `pos` pushes the stick.

        Returns:
            tuple[float, float, float]: The knob's offset in radii, x then
            y (down positive), no longer than one; then the finger's
            distance from the center, in radii, which may be more.

        """
        dx = (pos[0] - self.center[0]) / self.radius
        dy = (pos[1] - self.center[1]) / self.radius
        reach = math.hypot(dx, dy)
        if reach > 1:
            return dx / reach, dy / reach, reach
        return dx, dy, reach


@dataclass(frozen=True, slots=True)
class TouchButton:
    """An on-screen button that holds an action."""

    action: Action
    label: str
    rect: Rect


@dataclass(frozen=True, slots=True)
class TouchLayout:
    """Where every control is."""

    stick: StickLayout
    buttons: tuple[TouchButton, ...] = ()
    unit: float = float(GUI_PIXELS_AT_ONE)
    """Screen pixels per UI pixel this was laid out at, which is less than
    the interface's where the controls shrank to keep off the HUD."""

    def rects(self) -> list[Rect]:
        """List what the controls cover, for the HUD to keep clear of.

        Returns:
            list[Rect]: The stick's base and every button.

        """
        return [self.stick.rect, *(button.rect for button in self.buttons)]


def _buttons(style: TouchStyle) -> list[tuple[Action, str, int, int, int]]:
    """Read the buttons of the style, leaving out unknown actions.

    Returns:
        list: Action, label, column, row and span of each button.

    """
    found = []
    for button in style.buttons:
        try:
            action = Action(button.action)
        except ValueError:
            LOGGER.warning("Ignoring touch button of %r", button.action)
            continue
        found.append((
            action,
            button.label,
            button.column,
            button.row,
            button.span,
        ))
    return found


def _lay_out_at(
    style: TouchStyle,
    screen: tuple[float, float],
    unit: float,
    wide: float = 0.0,
) -> TouchLayout:
    """Place the controls for one size of the interface.

    Returns:
        TouchLayout: The stick in the bottom left corner, the buttons on a
        grid that starts in the bottom right one.

    """
    width, height = screen
    margin = scaled(style.margin, unit)
    radius = scaled(style.stick_radius, unit)
    stick = StickLayout(
        center=(margin + radius, height - margin - radius),
        radius=radius,
        knob=scaled(style.knob_radius, unit),
        catch=radius * style.stick_catch,
    )
    gap = scaled(style.button_gap, unit)
    # Wider than the square for a long label, but never so wide that the
    # three columns reach the stick.
    room = width - margin - (stick.center[0] + radius) - gap
    square = scaled(style.button_size, unit)
    size = max(
        square,
        min(
            wide * unit,
            square * WIDEST_BUTTON,
            (room - (BUTTON_COLUMNS - 1) * gap) / BUTTON_COLUMNS,
        ),
    )
    step = size + gap
    buttons = []
    for action, label, column, row, span in _buttons(style):
        side = span * size + (span - 1) * gap
        right = width - margin - column * step
        bottom = height - margin - row * step
        buttons.append(
            TouchButton(
                action, label, Rect(right - side, bottom - side, side, side)
            )
        )
    return TouchLayout(stick, tuple(buttons), unit)


def lay_out_touch(
    style: TouchStyle,
    screen: tuple[float, float],
    unit: float,
    avoid: Sequence[Rect] = (),
    wide: float = 0.0,
) -> TouchLayout:
    """Place the controls in the bottom corners, clear of `avoid`.

    They follow the GUI scale (`unit` screen pixels per UI pixel), and
    shrink, down to half their size, where they would cover what is in
    `avoid`, like the hotbar. A button is wider than a square, up to a
    little over half again, where `wide` (screen pixels for each unit of
    the interface) says its label would not fit.

    Returns:
        TouchLayout: Where each control goes.

    """
    shrink = 1.0
    while True:
        layout = _lay_out_at(style, screen, unit * shrink, wide)
        clear = not any(
            rect.collides(other) for rect in layout.rects() for other in avoid
        )
        if clear or shrink - SHRINK_STEP < SMALLEST_SHRINK:
            return layout
        shrink -= SHRINK_STEP


def button_text(label: str) -> str:
    """Translate the label of a touch button.

    A button is small and the pixel font cannot shrink, so a language may
    give a shorter word under the key "<label> button" (Hungarian
    "Csevegés" is wider than any button).

    Returns:
        str: The short form if the catalog has one, else the plain
        translation.

    """
    key = f"{label} button"
    short = tr(key)
    return tr(label) if short == key else short


def _label_size(text: TextRenderer, label: str, size: int, room: float) -> int:
    """Pick the font size a label is shown in: as large as fits.

    Returns:
        int: `size` if the label fits in `room` pixels, else the largest
        smaller size that does, but not below `LABEL_FLOOR` of it.

    """
    floor = max(1, round(size * LABEL_FLOOR))
    for shown in range(size, floor, -1):
        if text.measure(label, shown)[0] <= room:
            return shown
    return floor


class Role(Enum):
    """What a finger does, decided when it comes down."""

    NONE = auto()
    """Nothing: a control under it went away, or another finger leads."""
    STICK = auto()
    BUTTON = auto()
    POINTER = auto()
    WORLD = auto()
    PINCH = auto()


@dataclass(slots=True)
class Finger:
    """A finger on the screen."""

    role: Role
    start: Point
    pos: Point
    button: TouchButton | None = None
    ticks: int = 0
    """Ticks it has been on the world."""
    holding: bool = False
    """On the world: it rested or moved long enough to use the item."""
    deferred: bool = False
    """On a list that scrolls: its press waits until it lets go."""
    dragging: bool = False
    """A deferred finger moved far enough to scroll, so it is no tap."""
    carry: float = 0.0
    """Pixels dragged since the last row the list was scrolled by."""
    last_y: float = 0.0
    """Where a dragging finger was when it last scrolled."""


@dataclass(slots=True)
class _Pinch:
    """Two fingers zooming."""

    fingers: tuple[int, int]
    reference: float
    """Distance between them at the last zoom step."""


class TouchControls:
    """The stick, the buttons and the fingers on the world, of one game.

    The scene says what may be touched with `show`, passes each
    `TouchEvent` to `handle` and runs what comes back, calls `tick` every
    game tick, and reads `held`, `aim` and `sprinting` for its input.
    """

    def __init__(self, style: TouchStyle, tick_rate: int) -> None:
        """Make the controls; `lay_out` places them."""
        self.style = style
        self.hold_ticks = max(1, round(style.hold_seconds * tick_rate))
        """Ticks a finger rests on the world before it uses the item."""
        self.long_ticks = max(1, round(LONG_PRESS_SECONDS * tick_rate))
        """Ticks a finger rests on the GUI before it holds."""
        self._laid = self.layout = lay_out_touch(
            style, (0, 0), GUI_PIXELS_AT_ONE
        )
        """The layout for the window, before a panel made a button lower."""
        self.unit: float = GUI_PIXELS_AT_ONE
        self.shown = True
        """Whether the stick, the buttons and the world take touches."""
        self.blocked: tuple[Rect, ...] = ()
        """What the controls are hidden under, like the open inventory."""
        self.pointer: Point | None = None
        """Where a finger last pointed at the GUI or the world."""
        self._fingers: dict[int, Finger] = {}
        self._stick_finger: int | None = None
        self._jumping = False
        """The stick is pushed up into the jump zone."""
        self._pinch: _Pinch | None = None
        self.scrollable: Callable[[Point], bool] = lambda _pos: False
        """Tells whether a point is on a list the wheel scrolls, where a
        finger scrolls by dragging; the scene sets it."""

    def lay_out(
        self,
        screen: tuple[float, float],
        unit: float,
        avoid: Sequence[Rect] = (),
        text: TextRenderer | None = None,
    ) -> None:
        """Place the controls for the window size and GUI scale.

        With `text`, the buttons are made wide enough for their labels at
        the smallest size those shrink to, which is more than a square in
        some languages.
        """
        self.unit = unit
        self._laid = self.layout = lay_out_touch(
            self.style, screen, unit, avoid, self._label_width(text, unit)
        )
        for finger in self._fingers.values():
            if finger.button is not None:
                finger.button = self._same_button(finger.button)
                if finger.button is None:
                    finger.role = Role.NONE

    def _label_width(self, text: TextRenderer | None, unit: float) -> float:
        """Find how wide a button must be to show its label.

        Returns:
            float: The widest label of a one square button, at the
            smallest size it is shown in, with a little room around it,
            in screen pixels for each unit of the interface; zero without a
            `text` to measure with.

        """
        if text is None or unit <= 0:
            return 0.0
        size = max(1, scaled(self.style.font_size * LABEL_FLOOR, unit))
        widest = max(
            (
                text.measure(button_text(label), size)[0]
                for _, label, _, _, span in _buttons(self.style)
                if span == 1
            ),
            default=0,
        )
        return (widest + LABEL_ROOM) / unit

    def _same_button(self, old: TouchButton) -> TouchButton | None:
        return next(
            (b for b in self.layout.buttons if b.action is old.action), None
        )

    @property
    def stick_usable(self) -> bool:
        """Whether the stick is shown and takes fingers."""
        rect = self.layout.stick.rect
        return self.shown and not any(rect.collides(r) for r in self.blocked)

    def usable(self, button: TouchButton) -> bool:
        """Tell whether a button is shown and takes fingers.

        Returns:
            bool: False while the controls are hidden or it is under
            something in `blocked`. The inventory button is the way out of
            the inventory, so a panel never hides it.

        """
        if button.action is Action.INVENTORY:
            return self.shown
        return self.shown and not any(
            button.rect.collides(r) for r in self.blocked
        )

    def show(self, *, controls: bool, blocked: Sequence[Rect] = ()) -> None:
        """Say what the scene lets the controls do now.

        `controls` off hides the stick and the buttons and lets every
        finger act as the mouse, as when the chat is open; controls that
        collide with `blocked` hide too. Fingers on hidden controls let go.
        """
        self.shown = controls
        self.blocked = tuple(blocked)
        self.layout = self._clear_inventory_button(self._laid)
        for finger_id, finger in self._fingers.items():
            match finger.role:
                case Role.STICK if not self.stick_usable:
                    finger.role = Role.NONE
                    self._release_stick(finger_id)
                case Role.BUTTON if finger.button is None or not self.usable(
                    finger.button
                ):
                    finger.role = Role.NONE
                case Role.WORLD | Role.PINCH if not controls:
                    finger.role = Role.NONE
                    if self._pinch is not None:
                        self._pinch = None
                case _:
                    pass

    def _clear_inventory_button(self, layout: TouchLayout) -> TouchLayout:
        """Make the inventory button lower where a panel would lie under it.

        It stays shown, as the way out of the inventory, so in a small
        window it gives up height (down to `SMALLEST_SHRINK`, from the
        bottom edge up) rather than hide the slots it covers.

        Returns:
            TouchLayout: `layout`, or a copy with a flatter button.

        """
        old = next(
            (b for b in layout.buttons if b.action is Action.INVENTORY), None
        )
        if old is None or not any(old.rect.collides(r) for r in self.blocked):
            return layout
        rect = old.rect
        share = 1.0
        while share - SHRINK_STEP >= SMALLEST_SHRINK - 1e-9:
            share -= SHRINK_STEP
            rect = Rect(
                old.rect.x,
                old.rect.bottom - old.rect.h * share,
                old.rect.w,
                old.rect.h * share,
            )
            if not any(rect.collides(r) for r in self.blocked):
                break
        flat = replace(old, rect=rect)
        return replace(
            layout,
            buttons=tuple(flat if b is old else b for b in layout.buttons),
        )

    def _release_stick(self, finger_id: int) -> None:
        if self._stick_finger == finger_id:
            self._stick_finger = None
            self._jumping = False

    def shown_rects(self) -> list[Rect]:
        """List what the shown controls cover.

        Returns:
            list[Rect]: The stick's base and the buttons that are shown.

        """
        rects = [self.layout.stick.rect] if self.stick_usable else []
        rects.extend(b.rect for b in self.layout.buttons if self.usable(b))
        return rects

    @property
    def fingers(self) -> int:
        """How many fingers are on the screen."""
        return len(self._fingers)

    def handle(
        self, event: TouchEvent, on_gui: Callable[[Point], bool]
    ) -> list[TouchOutput]:
        """Follow a finger; `on_gui` tells where it points at the GUI.

        Returns:
            list[TouchOutput]: What the scene should do: actions to start,
            taps, and mouse events of a finger on the GUI.

        """
        match event.phase:
            case TouchPhase.DOWN:
                return self._down(event.finger, event.pos, on_gui)
            case TouchPhase.MOVE:
                return self._move(event.finger, event.pos)
            case TouchPhase.UP:
                return self._up(event.finger, event.pos)

    def _button_at(self, pos: Point) -> TouchButton | None:
        return next(
            (
                button
                for button in reversed(self.layout.buttons)
                if self.usable(button) and button.rect.contains_point(*pos)
            ),
            None,
        )

    def _down(
        self, finger_id: int, pos: Point, on_gui: Callable[[Point], bool]
    ) -> list[TouchOutput]:
        out: list[TouchOutput] = []
        if finger_id in self._fingers:  # missed its leaving
            out.extend(self._up(finger_id, pos))
        finger = Finger(Role.NONE, pos, pos)
        self._fingers[finger_id] = finger
        button = self._button_at(pos) if self.shown else None
        if button is not None:
            finger.role, finger.button = Role.BUTTON, button
            out.append(button.action)
        elif (
            self._stick_finger is None
            and self.stick_usable
            and self.layout.stick.catches(pos)
        ):
            finger.role = Role.STICK
            self._stick_finger = finger_id
            out.extend(self._push_stick(pos))
        elif not self.shown or on_gui(pos):
            if not any(f.role is Role.POINTER for f in self._fingers.values()):
                finger.role = Role.POINTER
                self.pointer = pos
                finger.deferred = self.scrollable(pos)
                out.append(MouseMoveEvent(pos))
                if not finger.deferred:
                    out.append(
                        MouseButtonEvent(
                            keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos
                        )
                    )
        else:
            self._touch_world(finger_id, finger)
        return out

    def _touch_world(self, finger_id: int, finger: Finger) -> None:
        """Put a finger on the world: it aims, or pinches with another."""
        other = next(
            (
                (other_id, other)
                for other_id, other in self._fingers.items()
                if other.role is Role.WORLD and other_id != finger_id
            ),
            None,
        )
        if other is None:
            finger.role = Role.WORLD
            self.pointer = finger.pos
            return
        other_id, other_finger = other
        other_finger.role = finger.role = Role.PINCH
        other_finger.holding = False
        self._pinch = _Pinch(
            (other_id, finger_id),
            max(1.0, math.dist(other_finger.pos, finger.pos)),
        )

    def _push_stick(self, pos: Point) -> list[TouchOutput]:
        """Move the knob; entering the jump zone jumps once.

        Returns:
            list[TouchOutput]: `Action.JUMP` when it enters the zone.

        """
        zone = self.style.jump_zone
        _, y, _ = self.layout.stick.deflection(pos)
        was = self._jumping
        self._jumping = zone is not None and y <= -zone
        return [Action.JUMP] if self._jumping and not was else []

    def _move(self, finger_id: int, pos: Point) -> list[TouchOutput]:
        finger = self._fingers.get(finger_id)
        if finger is None:
            return []
        finger.pos = pos
        match finger.role:
            case Role.STICK:
                return self._push_stick(pos)
            case Role.POINTER if finger.deferred:
                self.pointer = pos
                return self._scroll(finger)
            case Role.POINTER:
                self.pointer = pos
                slop = scaled(self.style.tap_slop, self.unit)
                finger.dragging |= math.dist(pos, finger.start) > slop
                return [MouseMoveEvent(pos)]
            case Role.WORLD:
                self.pointer = pos
                slop = scaled(self.style.tap_slop, self.unit)
                if math.dist(pos, finger.start) > slop:
                    finger.holding = True
            case Role.PINCH:
                return self._zoom()
            case Role.BUTTON if not self._on_button(finger):
                # Slid off, as a mouse dragged off a button: let go of it.
                finger.role, finger.button = Role.NONE, None
            case _:
                pass
        return []

    def _scroll(self, finger: Finger) -> list[TouchOutput]:
        """Scroll a list a row for each stretch a finger drags along it.

        Returns:
            list[TouchOutput]: A `ScrollEvent` per row, positive (up) when
            the finger goes down, as the wheel's would be.

        """
        slop = scaled(self.style.tap_slop, self.unit)
        if not finger.dragging:
            if math.dist(finger.pos, finger.start) <= slop:
                return []
            finger.dragging = True
            finger.carry = 0.0
            last = finger.start[1]
        else:
            last = finger.last_y
        finger.last_y = finger.pos[1]
        finger.carry += finger.pos[1] - last
        row = scaled(self.style.scroll_drag, self.unit)
        out: list[TouchOutput] = []
        while abs(finger.carry) >= row:
            step = 1 if finger.carry > 0 else -1
            finger.carry -= step * row
            out.append(ScrollEvent(0.0, float(step)))
        return out

    def _on_button(self, finger: Finger) -> bool:
        """Whether a finger of a button is still on it, give or take a slop.

        Returns:
            bool: False once it left the button's rectangle.

        """
        button = finger.button
        if button is None:
            return False
        slop = scaled(self.style.tap_slop, self.unit)
        return button.rect.inflated(slop).contains_point(*finger.pos)

    def _zoom(self) -> list[TouchOutput]:
        """Zoom a step each time the pinching fingers spread or close enough.

        Returns:
            list[TouchOutput]: `ZOOM_IN` or `ZOOM_OUT`, if a step was made.

        """
        pinch = self._pinch
        if pinch is None:
            return []
        first, second = (self._fingers[i].pos for i in pinch.fingers)
        distance = max(1.0, math.dist(first, second))
        ratio = distance / pinch.reference
        step = self.style.pinch_step
        if ratio >= step:
            pinch.reference = distance
            return [Action.ZOOM_IN]
        if ratio <= 1 / step:
            pinch.reference = distance
            return [Action.ZOOM_OUT]
        return []

    def _up(self, finger_id: int, pos: Point) -> list[TouchOutput]:
        finger = self._fingers.pop(finger_id, None)
        if finger is None:
            return []
        finger.pos = pos
        match finger.role:
            case Role.STICK:
                self._release_stick(finger_id)
            case Role.POINTER if finger.deferred:
                self.pointer = pos
                if finger.dragging:
                    return []
                # A tap: press and release where it came down.
                at = finger.start
                return [
                    MouseMoveEvent(at),
                    MouseButtonEvent(
                        keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, at
                    ),
                    MouseButtonEvent(
                        keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, at
                    ),
                ]
            case Role.POINTER:
                self.pointer = pos
                return [
                    MouseMoveEvent(pos),
                    MouseButtonEvent(
                        keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, pos
                    ),
                ]
            case Role.WORLD if not finger.holding:
                self.pointer = pos
                return [Tap(pos)]
            case Role.PINCH:
                # The other finger stays out of it until it leaves too.
                for other in self._fingers.values():
                    if other.role is Role.PINCH:
                        other.role = Role.NONE
                self._pinch = None
            case _:
                pass
        return []

    def release_all(self) -> list[TouchOutput]:
        """Let go of every finger, as when the game is left or paused.

        Returns:
            list[TouchOutput]: The mouse release of a finger on the GUI.

        """
        out: list[TouchOutput] = []
        for finger_id, finger in list(self._fingers.items()):
            if finger.role is Role.WORLD:
                finger.role = Role.NONE  # no tap
            finger.dragging |= finger.deferred  # no press either
            out.extend(self._up(finger_id, finger.pos))
        return out

    def tick(self) -> list[TouchOutput]:
        """Count how long fingers rest; long enough, they hold.

        On the world that uses the item. On the GUI it is a `Hold`; a
        finger that waited to press (on a list) presses first, as it must
        now be a press, not a scroll.

        Returns:
            list[TouchOutput]: The holds of fingers on the GUI.

        """
        out: list[TouchOutput] = []
        for finger in self._fingers.values():
            if finger.role is Role.WORLD:
                finger.ticks += 1
                if finger.ticks >= self.hold_ticks:
                    finger.holding = True
            elif finger.role is Role.POINTER and not (
                finger.dragging or finger.holding
            ):
                finger.ticks += 1
                if finger.ticks >= self.long_ticks:
                    finger.holding = True
                    at = finger.start
                    if finger.deferred:
                        finger.deferred = False
                        out.extend((
                            MouseMoveEvent(at),
                            MouseButtonEvent(
                                keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, at
                            ),
                        ))
                    out.append(Hold(at))
        return out

    def _stick(self) -> tuple[float, float, float] | None:
        if self._stick_finger is None:
            return None
        finger = self._fingers.get(self._stick_finger)
        if finger is None:
            return None
        return self.layout.stick.deflection(finger.pos)

    @property
    def knob(self) -> Point:
        """Where the knob of the stick is drawn."""
        stick = self.layout.stick
        pushed = self._stick()
        if pushed is None:
            return stick.center
        x, y, _ = pushed
        return (
            stick.center[0] + x * stick.radius,
            stick.center[1] + y * stick.radius,
        )

    def held(self, action: Action) -> bool:
        """Tell whether the touches hold an action down.

        Returns:
            bool: True while the stick, a button or a finger on the world
            holds it.

        """
        pushed = self._stick()
        dead = self.style.dead_zone
        match action:
            case Action.MOVE_LEFT if pushed is not None and pushed[0] < -dead:
                return True
            case Action.MOVE_RIGHT if pushed is not None and pushed[0] > dead:
                return True
            case Action.JUMP if self._jumping:
                return True
            case Action.USE_ITEM if any(
                f.role is Role.WORLD and f.holding
                for f in self._fingers.values()
            ):
                return True
            case _:
                pass
        return self.pressed(action)

    def pressed(self, action: Action) -> bool:
        """Tell whether a finger is on a button of `action`.

        Returns:
            bool: True while one is.

        """
        return any(
            f.role is Role.BUTTON
            and f.button is not None
            and f.button.action is action
            for f in self._fingers.values()
        )

    @property
    def sprinting(self) -> bool:
        """Whether the finger on the stick is pulled past the sprint reach."""
        reach = self.style.sprint_reach
        pushed = self._stick()
        return (
            reach is not None
            and pushed is not None
            and pushed[2] >= reach
            and abs(pushed[0]) > self.style.dead_zone
        )

    @property
    def aim(self) -> Point | None:
        """Where a finger on the world points, if one does."""
        return next(
            (f.pos for f in self._fingers.values() if f.role is Role.WORLD),
            None,
        )

    def draw(self, batch: SpriteBatch, text: TextRenderer, ui: Style) -> None:
        """Queue the stick and the buttons that are shown."""
        if not self.shown:
            return
        opacity = self.style.opacity
        unit = self.layout.unit
        border = max(1.0, scaled(ui.button.border_width, unit) / 2)
        if self.stick_usable:
            self._draw_stick(batch, ui, border)
        size = scaled(self.style.font_size, unit)
        for button in self.layout.buttons:
            if not self.usable(button):
                continue
            down = self.pressed(button.action)
            r = button.rect
            box = (r.x, r.y, r.w, r.h)
            radius = r.w / BUTTON_ROUNDING
            fill = "button_hover" if down else "button_inner"
            batch.shape(box, _faded(ui.color(fill), opacity), radius=radius)
            batch.shape(
                box,
                _faded(
                    ui.color("accent" if down else "button_border"), opacity
                ),
                radius=radius,
                border=border * 2 if down else border,
            )
            label = button_text(button.label)
            shown = _label_size(text, label, size, r.w - 2 * border)
            text.draw(
                batch,
                text.fit(label, shown, r.w - 2 * border),
                r.center,
                TextStyle(
                    size=shown,
                    color=_faded(ui.color("text"), min(1.0, opacity + 0.3)),
                    anchor=Anchor.CENTER,
                ),
            )

    def _draw_stick(
        self, batch: SpriteBatch, ui: Style, border: float
    ) -> None:
        opacity = self.style.opacity
        stick = self.layout.stick
        base = stick.rect
        box = (base.x, base.y, base.w, base.h)
        batch.shape(box, _faded(ui.color("panel"), opacity), radius=base.w / 2)
        batch.shape(
            box,
            _faded(ui.color("button_border"), opacity),
            radius=base.w / 2,
            border=border,
        )
        x, y = self.knob
        k = stick.knob
        knob = (x - k, y - k, 2 * k, 2 * k)
        active = self._stick_finger is not None
        fill = "button_hover" if active else "button_inner"
        batch.shape(knob, _faded(ui.color(fill), opacity), radius=k)
        batch.shape(
            knob,
            _faded(ui.color("accent" if active else "button_border"), opacity),
            radius=k,
            border=border,
        )


def _faded(color: Rgba, opacity: float) -> RGBA:
    """Make a theme color more see-through.

    Returns:
        RGBA: The color, its alpha times `opacity`.

    """
    r, g, b, a = rgba(color)
    return (r, g, b, a * opacity)


@dataclass(slots=True)
class _Drag:
    """A finger dragging a list in a menu."""

    finger: int
    start: Point
    last: Point
    scrolling: bool = False


@dataclass(slots=True)
class _WithoutTouches:
    """Held input, without the mouse buttons that touches hold."""

    window: InputState
    buttons: set[int]

    def is_key_down(self, key: int) -> bool:
        """Whether a key is held.

        Returns:
            bool: As the window says.

        """
        return self.window.is_key_down(key)

    def is_mouse_down(self, button: int) -> bool:
        """Whether a mouse button is held by the mouse, not by a touch.

        Returns:
            bool: True while held.

        """
        return button not in self.buttons and self.window.is_mouse_down(button)

    def held_mods(self) -> int:
        """Get the held modifier flags.

        Returns:
            int: As the window says.

        """
        return self.window.held_mods()


@dataclass(slots=True)
class TouchScreen:
    """How the app takes touches: the controls, and the mouse as a finger.

    With `enabled` the game shows `TouchControls` and the mouse buttons the
    system makes up from touches do not count as held. With `mouse_finger`
    the left mouse button acts as a finger too, to try the controls on a
    desktop: its events are marked as made up from a touch, and come with
    `TouchEvent`s of `MOUSE_FINGER`.
    """

    enabled: bool = False
    mouse_finger: bool = False
    scroll_drag: float = 40.0
    """Pixels a finger drags in a menu per step of the mouse wheel."""
    slop: float = 12.0
    """Pixels a finger moves before it drags."""
    _touch_buttons: set[int] = field(default_factory=set)
    _mouse_down: bool = False
    _drag: _Drag | None = None

    @classmethod
    def create(
        cls,
        style: TouchStyle,
        *,
        requested: bool,
        platform: str = sys.platform,
    ) -> TouchScreen:
        """Turn the controls on where asked for (`--touch`) or on Android.

        Only when asked for on a desktop does the mouse act as a finger;
        a mouse on Android stays a mouse.

        Returns:
            TouchScreen: How the app takes touches.

        """
        android = platform == "android"
        return cls(
            enabled=requested or android,
            mouse_finger=requested and not android,
            scroll_drag=style.scroll_drag,
            slop=style.tap_slop,
        )

    def filter(self, events: Iterable[Event], *, scroll: bool) -> list[Event]:
        """Prepare the window's events for the scene.

        `scroll` turns a finger dragging up or down into mouse wheel steps,
        for scenes with lists.

        Returns:
            list[Event]: The events, with those of the mouse as a finger.

        """
        out: list[Event] = []
        for event in events:
            for each in self._as_finger(event):
                out.append(each)
                self._note_touch_buttons(each)
                if scroll and isinstance(each, TouchEvent):
                    out.extend(self._scroll(each))
        return out

    def _as_finger(self, event: Event) -> list[Event]:
        """Let the left mouse button stand in for a finger.

        Returns:
            list[Event]: The event, and its `TouchEvent` if it makes one.

        """
        if not (self.enabled and self.mouse_finger):
            return [event]
        match event:
            case MouseButtonEvent(
                button=keys.MOUSE_BUTTON_LEFT, touch=False, pos=pos
            ):
                self._mouse_down = event.pressed
                phase = TouchPhase.DOWN if event.pressed else TouchPhase.UP
                return [
                    replace(event, touch=True),
                    TouchEvent(MOUSE_FINGER, phase, pos),
                ]
            case MouseMoveEvent(touch=False, pos=pos):
                moved: list[Event] = [replace(event, touch=True)]
                if self._mouse_down:
                    moved.append(
                        TouchEvent(MOUSE_FINGER, TouchPhase.MOVE, pos)
                    )
                return moved
            case _:
                return [event]

    def _note_touch_buttons(self, event: Event) -> None:
        if not self.enabled or not isinstance(event, MouseButtonEvent):
            return
        if event.touch and event.pressed:
            self._touch_buttons.add(event.button)
        elif not event.pressed:
            self._touch_buttons.discard(event.button)

    def _scroll(self, event: TouchEvent) -> list[Event]:
        """Scroll with a finger that drags up or down.

        Returns:
            list[Event]: A `ScrollEvent` for each move of the drag.

        """
        drag = self._drag
        match event.phase:
            case TouchPhase.DOWN if drag is None:
                self._drag = _Drag(event.finger, event.pos, event.pos)
            case TouchPhase.MOVE if drag is not None and (
                drag.finger == event.finger
            ):
                dx = event.pos[0] - drag.start[0]
                dy = event.pos[1] - drag.start[1]
                if not drag.scrolling and abs(dy) > max(self.slop, abs(dx)):
                    drag.scrolling = True
                if drag.scrolling:
                    step = (event.pos[1] - drag.last[1]) / self.scroll_drag
                    drag.last = event.pos
                    return [ScrollEvent(0.0, step)] if step else []
                drag.last = event.pos
            case TouchPhase.UP if drag is not None and (
                drag.finger == event.finger
            ):
                self._drag = None
            case _:
                pass
        return []

    def state(self, window: InputState) -> InputState:
        """Wrap the window's held input to leave out what touches hold.

        Returns:
            InputState: Keys as the window has them; mouse buttons only
            while held by the mouse, not by a finger.

        """
        if not self._touch_buttons:
            return window
        return _WithoutTouches(window, set(self._touch_buttons))
