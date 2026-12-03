# Copyright (c) 2026 Schunche
"""The touch controls, without a window: fingers in, actions out."""

from __future__ import annotations

import pytest

from sch5n.client import keys
from sch5n.client.keybinds import Action
from sch5n.client.touch import (
    MOUSE_FINGER,
    Hold,
    Tap,
    TouchControls,
    TouchScreen,
    lay_out_touch,
)
from sch5n.client.window import (
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ScrollEvent,
    TouchEvent,
    TouchPhase,
)
from sch5n.game.config import GUI_PIXELS_AT_ONE, TouchStyle
from sch5n.game.content import load_ui
from sch5n.math.rect import Rect
from sch5n.utility import path

SCREEN = (1280, 720)
TICK_RATE = 60
HOTBAR = Rect(16, 16, 480, 48)
WIDE = 30.0
"""Screen pixels per unit a long label needs."""
HUGE = 1000.0
FAR = (640.0, 300.0)
"""A spot on the world, away from every control."""


def style() -> TouchStyle:
    """Load the controls of `ui.json`.

    Returns:
        TouchStyle: The game's own.

    """
    return load_ui(path.DATA_DIR).touch


def controls(unit: int = GUI_PIXELS_AT_ONE) -> TouchControls:
    """Make controls laid out on a 720p screen.

    Returns:
        TouchControls: Ready for fingers.

    """
    made = TouchControls(style(), TICK_RATE)
    made.lay_out(SCREEN, unit, [HOTBAR])
    return made


def down(finger: int, pos: tuple[float, float]) -> TouchEvent:
    """Make a finger come down.

    Returns:
        TouchEvent: The event.

    """
    return TouchEvent(finger, TouchPhase.DOWN, pos)


def move(finger: int, pos: tuple[float, float]) -> TouchEvent:
    """Make a finger move.

    Returns:
        TouchEvent: The event.

    """
    return TouchEvent(finger, TouchPhase.MOVE, pos)


def up(finger: int, pos: tuple[float, float]) -> TouchEvent:
    """Make a finger leave.

    Returns:
        TouchEvent: The event.

    """
    return TouchEvent(finger, TouchPhase.UP, pos)


def nowhere(_pos: tuple[float, float]) -> bool:
    """Say no GUI is anywhere.

    Returns:
        bool: Always False.

    """
    return False


def everywhere(_pos: tuple[float, float]) -> bool:
    """Say the GUI is everywhere.

    Returns:
        bool: Always True.

    """
    return True


def button(touch: TouchControls, action: Action) -> Rect:
    """Find the button of an action.

    Returns:
        Rect: Where it is.

    """
    return next(b.rect for b in touch.layout.buttons if b.action is action)


def test_every_button_of_the_game_holds_an_action() -> None:
    """`ui.json` names only actions that exist, and jump has a button."""
    touch = controls()
    assert len(touch.layout.buttons) == len(style().buttons)
    assert Action.JUMP in {b.action for b in touch.layout.buttons}
    assert Action.INVENTORY in {b.action for b in touch.layout.buttons}


def test_controls_sit_in_the_bottom_corners_clear_of_each_other() -> None:
    """The stick is bottom left, the buttons bottom right, none overlap."""
    touch = controls()
    stick = touch.layout.stick.rect
    assert stick.right < SCREEN[0] / 2
    assert stick.bottom <= SCREEN[1]
    assert stick.bottom > SCREEN[1] * 0.75
    rects = touch.layout.rects()
    for rect in touch.layout.rects()[1:]:
        assert rect.x > SCREEN[0] / 2
        assert rect.right <= SCREEN[0]
        assert rect.bottom <= SCREEN[1]
    for i, rect in enumerate(rects):
        assert not rect.collides(HOTBAR)
        for other in rects[i + 1 :]:
            assert not rect.collides(other)


def test_controls_follow_the_gui_scale() -> None:
    """A bigger interface has bigger controls."""
    small = controls(2).layout
    large = controls(4).layout
    assert large.stick.radius > small.stick.radius
    assert (
        button(controls(4), Action.JUMP).w > button(controls(2), Action.JUMP).w
    )


def test_controls_shrink_to_keep_off_the_hotbar() -> None:
    """On a short screen they get smaller rather than cover the hotbar."""
    short = (640, 200)
    hotbar = Rect(16, 16, 400, 48)
    full = lay_out_touch(style(), short, GUI_PIXELS_AT_ONE)
    assert any(r.collides(hotbar) for r in full.rects())
    shrunk = lay_out_touch(style(), short, GUI_PIXELS_AT_ONE, [hotbar])
    assert shrunk.stick.radius < full.stick.radius
    assert not any(r.collides(hotbar) for r in shrunk.rects())


def test_buttons_widen_for_long_labels_but_stay_off_the_stick() -> None:
    """A button grows to hold its label, and not into the stick."""
    phone = (480.0, 640.0)
    plain = lay_out_touch(style(), phone, GUI_PIXELS_AT_ONE)
    wider = lay_out_touch(style(), phone, GUI_PIXELS_AT_ONE, wide=WIDE)
    side = plain.buttons[1].rect.w
    assert wider.buttons[1].rect.w > side
    assert wider.buttons[1].rect.w <= side * 2
    assert plain.unit == GUI_PIXELS_AT_ONE
    stick = wider.stick.rect
    assert not any(b.rect.collides(stick) for b in wider.buttons)
    huge = lay_out_touch(style(), phone, GUI_PIXELS_AT_ONE, wide=HUGE)
    assert not any(b.rect.collides(huge.stick.rect) for b in huge.buttons)


def test_the_stick_walks_past_its_dead_zone() -> None:
    """A small push does nothing; further, the player walks that way."""
    touch = controls()
    stick = touch.layout.stick
    x, y = stick.center
    assert touch.handle(down(1, (x, y)), nowhere) == []
    nudge = stick.radius * style().dead_zone / 2
    touch.handle(move(1, (x + nudge, y)), nowhere)
    assert not touch.held(Action.MOVE_RIGHT)
    touch.handle(move(1, (x + stick.radius, y)), nowhere)
    assert touch.held(Action.MOVE_RIGHT)
    assert not touch.held(Action.MOVE_LEFT)
    assert touch.knob == pytest.approx((x + stick.radius, y))
    touch.handle(move(1, (x - stick.radius * 3, y)), nowhere)
    assert touch.held(Action.MOVE_LEFT)
    # The knob stays on the rim however far the finger goes.
    assert touch.knob == pytest.approx((x - stick.radius, y))
    touch.handle(up(1, (x, y)), nowhere)
    assert not touch.held(Action.MOVE_LEFT)
    assert touch.knob == stick.center


def test_a_finger_near_the_stick_takes_it() -> None:
    """The stick catches a finger a little off its base too."""
    touch = controls()
    stick = touch.layout.stick
    x, y = stick.center
    touch.handle(down(1, (x + stick.radius * 1.2, y)), nowhere)
    assert touch.held(Action.MOVE_RIGHT)


def test_pushing_the_stick_up_jumps_once_and_holds() -> None:
    """Up starts a jump once, and holds it for a higher jump."""
    touch = controls()
    stick = touch.layout.stick
    x, y = stick.center
    touch.handle(down(1, (x, y)), nowhere)
    assert touch.handle(move(1, (x, y - stick.radius)), nowhere) == [
        Action.JUMP
    ]
    assert touch.held(Action.JUMP)
    assert touch.handle(move(1, (x + 2, y - stick.radius)), nowhere) == []
    touch.handle(move(1, (x, y)), nowhere)
    assert not touch.held(Action.JUMP)
    assert touch.handle(move(1, (x, y - stick.radius)), nowhere) == [
        Action.JUMP
    ]


def test_pulling_the_stick_past_its_rim_sprints() -> None:
    """Sprinting needs the finger well past the rim, sideways."""
    touch = controls()
    stick = touch.layout.stick
    x, y = stick.center
    touch.handle(down(1, (x, y)), nowhere)
    touch.handle(move(1, (x + stick.radius, y)), nowhere)
    assert not touch.sprinting
    touch.handle(move(1, (x + stick.radius * 2, y)), nowhere)
    assert touch.sprinting


def test_buttons_start_and_hold_their_action() -> None:
    """Pressing a button starts its action and holds it until let go."""
    touch = controls()
    jump = button(touch, Action.JUMP).center
    assert touch.handle(down(2, jump), nowhere) == [Action.JUMP]
    assert touch.held(Action.JUMP)
    # A slide within the slop keeps it held.
    touch.handle(move(2, (jump[0] + 1, jump[1] + 1)), nowhere)
    assert touch.held(Action.JUMP)
    touch.handle(up(2, jump), nowhere)
    assert not touch.held(Action.JUMP)
    assert touch.handle(
        down(3, button(touch, Action.INVENTORY).center), nowhere
    ) == [Action.INVENTORY]


def test_sliding_off_a_button_lets_go_of_it() -> None:
    """As with a mouse button dragged off a button, it is let go of."""
    touch = controls()
    jump = button(touch, Action.JUMP)
    touch.handle(down(2, jump.center), nowhere)
    assert touch.held(Action.JUMP)
    touch.handle(move(2, FAR), nowhere)
    assert not touch.held(Action.JUMP)
    # Coming back does not press it again; the finger is spent.
    touch.handle(move(2, jump.center), nowhere)
    assert not touch.held(Action.JUMP)
    assert touch.fingers == 1
    touch.handle(up(2, jump.center), nowhere)
    assert touch.fingers == 0
    assert not any(touch.held(action) for action in Action)


def test_stick_and_button_work_at_once() -> None:
    """One thumb walks while the other jumps."""
    touch = controls()
    stick = touch.layout.stick
    touch.handle(down(1, stick.center), nowhere)
    touch.handle(
        move(1, (stick.center[0] + stick.radius, stick.center[1])), nowhere
    )
    touch.handle(down(2, button(touch, Action.JUMP).center), nowhere)
    assert touch.held(Action.MOVE_RIGHT)
    assert touch.held(Action.JUMP)
    assert touch.fingers == len((Action.MOVE_RIGHT, Action.JUMP))


def test_a_quick_tap_on_the_world_taps() -> None:
    """A tap is not a hold: it uses nothing while down, and taps on up."""
    touch = controls()
    assert touch.handle(down(1, FAR), nowhere) == []
    assert touch.aim == FAR
    touch.tick()
    assert not touch.held(Action.USE_ITEM)
    assert touch.handle(up(1, FAR), nowhere) == [Tap(FAR)]
    assert touch.aim is None
    assert touch.pointer == FAR


def test_resting_on_the_world_uses_the_item_until_let_go() -> None:
    """After `hold_seconds` the finger mines, and leaving does not tap."""
    touch = controls()
    touch.handle(down(1, FAR), nowhere)
    for _ in range(touch.hold_ticks - 1):
        touch.tick()
    assert not touch.held(Action.USE_ITEM)
    touch.tick()
    assert touch.held(Action.USE_ITEM)
    elsewhere = (FAR[0] + 40, FAR[1])
    touch.handle(move(1, elsewhere), nowhere)
    assert touch.aim == elsewhere
    assert touch.handle(up(1, elsewhere), nowhere) == []
    assert not touch.held(Action.USE_ITEM)


def test_dragging_on_the_world_uses_the_item_at_once() -> None:
    """A finger that moves further than a tap would is a hold."""
    touch = controls()
    touch.handle(down(1, FAR), nowhere)
    touch.handle(move(1, (FAR[0] + 2, FAR[1])), nowhere)
    assert not touch.held(Action.USE_ITEM)
    touch.handle(move(1, (FAR[0] + 60, FAR[1])), nowhere)
    assert touch.held(Action.USE_ITEM)


def test_a_finger_on_the_gui_acts_as_the_mouse() -> None:
    """Hotbar and inventory get left clicks; a second finger there not."""
    touch = controls()
    slot = (40.0, 40.0)
    assert touch.handle(down(1, slot), everywhere) == [
        MouseMoveEvent(slot),
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, slot),
    ]
    assert touch.handle(down(2, (80.0, 40.0)), everywhere) == []
    assert touch.handle(move(1, (60.0, 40.0)), everywhere) == [
        MouseMoveEvent((60.0, 40.0))
    ]
    assert touch.handle(up(1, (60.0, 40.0)), everywhere) == [
        MouseMoveEvent((60.0, 40.0)),
        MouseButtonEvent(
            keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, (60.0, 40.0)
        ),
    ]
    assert not touch.held(Action.USE_ITEM)


def test_a_finger_on_a_list_taps_on_letting_go_and_scrolls_by_dragging() -> (
    None
):
    """The press waits on a list that scrolls, to be a tap or a drag."""
    touch = controls()
    touch.scrollable = everywhere
    slot = (400.0, 300.0)
    assert touch.handle(down(1, slot), everywhere) == [MouseMoveEvent(slot)]
    assert touch.handle(up(1, slot), everywhere) == [
        MouseMoveEvent(slot),
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, slot),
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, slot),
    ]

    row = style().scroll_drag
    touch.handle(down(2, slot), everywhere)
    # A shaking finger is still a tap.
    assert touch.handle(move(2, (slot[0], slot[1] + 3)), everywhere) == []
    pulled = touch.handle(move(2, (slot[0], slot[1] + 2.5 * row)), everywhere)
    assert pulled == [ScrollEvent(0.0, 1.0)] * 2
    pushed = touch.handle(move(2, (slot[0], slot[1] - 0.5 * row)), everywhere)
    assert pushed == [ScrollEvent(0.0, -1.0)] * 2
    # Dragged, so letting go is no click.
    assert touch.handle(up(2, slot), everywhere) == []


def test_a_finger_off_a_list_is_a_plain_mouse_drag() -> None:
    """Without a list under it the press is at once, and nothing scrolls."""
    touch = controls()
    touch.scrollable = nowhere
    slot = (400.0, 300.0)
    assert touch.handle(down(1, slot), everywhere) == [
        MouseMoveEvent(slot),
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, slot),
    ]
    far = (slot[0], slot[1] + 300.0)
    assert touch.handle(move(1, far), everywhere) == [MouseMoveEvent(far)]


def test_leaving_the_game_does_not_tap_a_list_a_finger_rests_on() -> None:
    """A deferred press is dropped, not made, when the fingers let go."""
    touch = controls()
    touch.scrollable = everywhere
    touch.handle(down(1, (400.0, 300.0)), everywhere)
    assert touch.release_all() == []
    assert touch.fingers == 0


def rest(touch: TouchControls, ticks: int) -> list[object]:
    """Tick the controls and collect what comes out.

    Returns:
        list: The outputs of every tick.

    """
    out: list[object] = []
    for _ in range(ticks):
        out.extend(touch.tick())
    return out


def test_a_finger_resting_on_the_gui_holds_once() -> None:
    """Long enough in place, a finger on the GUI makes a `Hold`.

    A quick tap, or a drag, makes none.
    """
    touch = controls()
    touch.scrollable = nowhere
    slot = (400.0, 300.0)
    touch.handle(down(1, slot), everywhere)
    assert rest(touch, touch.long_ticks - 1) == []
    assert rest(touch, touch.long_ticks) == [Hold(slot)]
    assert touch.handle(up(1, slot), everywhere) == [
        MouseMoveEvent(slot),
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, slot),
    ]
    touch.handle(down(2, slot), everywhere)
    rest(touch, touch.long_ticks - 1)
    touch.handle(up(2, slot), everywhere)
    assert rest(touch, touch.long_ticks) == []
    touch.handle(down(3, slot), everywhere)
    touch.handle(move(3, (slot[0] + 80, slot[1])), everywhere)
    assert rest(touch, 2 * touch.long_ticks) == []


def test_holding_a_list_presses_first_and_is_no_scroll() -> None:
    """The press a list waits with is made when the hold comes."""
    touch = controls()
    touch.scrollable = everywhere
    slot = (400.0, 300.0)
    touch.handle(down(1, slot), everywhere)
    assert rest(touch, touch.long_ticks) == [
        MouseMoveEvent(slot),
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, slot),
        Hold(slot),
    ]
    assert touch.handle(up(1, slot), everywhere) == [
        MouseMoveEvent(slot),
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, slot),
    ]


def test_a_finger_on_the_world_never_holds_the_gui() -> None:
    """Resting on the world mines; it is not a `Hold`."""
    touch = controls()
    touch.handle(down(1, FAR), nowhere)
    assert rest(touch, 3 * touch.long_ticks) == []


def test_two_fingers_on_the_world_pinch_to_zoom() -> None:
    """Spreading zooms in a step at a time; closing zooms out; no mining."""
    touch = controls()
    left, right = (600.0, 300.0), (680.0, 300.0)
    touch.handle(down(1, left), nowhere)
    assert touch.handle(down(2, right), nowhere) == []
    assert touch.handle(move(2, (690.0, 300.0)), nowhere) == []
    assert touch.handle(move(2, (720.0, 300.0)), nowhere) == [Action.ZOOM_IN]
    assert touch.handle(move(2, (640.0, 300.0)), nowhere) == [Action.ZOOM_OUT]
    for _ in range(touch.hold_ticks * 2):
        touch.tick()
    assert not touch.held(Action.USE_ITEM)
    assert touch.handle(up(1, left), nowhere) == []
    # The other finger does nothing more until it leaves.
    assert touch.handle(up(2, right), nowhere) == []
    assert touch.aim is None


def test_hidden_controls_let_every_finger_be_the_mouse() -> None:
    """With the chat or map in front, the stick and buttons step aside."""
    touch = controls()
    stick = touch.layout.stick
    touch.handle(down(1, stick.center), nowhere)
    touch.handle(
        move(1, (stick.center[0] + stick.radius, stick.center[1])), nowhere
    )
    touch.show(controls=False)
    assert not touch.held(Action.MOVE_RIGHT)
    assert touch.shown_rects() == []
    jump = button(touch, Action.JUMP).center
    assert touch.handle(down(2, jump), nowhere) == [
        MouseMoveEvent(jump),
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, jump),
    ]


def test_controls_under_an_open_panel_hide() -> None:
    """A button under the open inventory cannot be pressed; others can."""
    touch = controls()
    jump = button(touch, Action.JUMP)
    touch.show(controls=True, blocked=[jump])
    assert jump not in touch.shown_rects()
    assert touch.handle(down(1, jump.center), nowhere) == []
    assert not touch.held(Action.JUMP)
    items = button(touch, Action.INVENTORY)
    assert touch.handle(down(2, items.center), nowhere) == [Action.INVENTORY]


def test_the_inventory_button_stays_under_an_open_panel() -> None:
    """A panel over it must not leave a finger no way to close the panel."""
    touch = controls()
    items = button(touch, Action.INVENTORY)
    panel = Rect(items.x, items.y, items.w, items.h)
    touch.show(controls=True, blocked=[panel])
    low = (items.center[0], items.bottom - 1)
    assert touch.handle(down(1, low), nowhere) == [Action.INVENTORY]
    touch.show(controls=False, blocked=[panel])
    assert not any(r.collides(items) for r in touch.shown_rects())


def test_the_inventory_button_gets_flat_to_clear_a_panel() -> None:
    """A panel that ends part way down the button leaves it the room below."""
    touch = controls()
    items = button(touch, Action.INVENTORY)
    panel = Rect(items.x - 10, items.y - 10, items.w + 20, items.h / 2 + 10)
    touch.show(controls=True, blocked=[panel])
    flat = next(
        b.rect for b in touch.layout.buttons if b.action is Action.INVENTORY
    )
    assert flat.bottom == items.bottom
    assert flat.x == items.x
    assert items.h / 2 <= flat.h < items.h
    assert not flat.collides(panel)
    assert touch.handle(down(1, flat.center), nowhere) == [Action.INVENTORY]
    # Closed again, it is as tall as before.
    touch.show(controls=True)
    assert button(touch, Action.INVENTORY) == items


def test_letting_go_of_everything_releases_the_mouse() -> None:
    """Leaving the game lets go of fingers without tapping the world."""
    touch = controls()
    touch.handle(down(1, FAR), nowhere)
    touch.handle(down(2, (40.0, 40.0)), everywhere)
    assert touch.release_all() == [
        MouseMoveEvent((40.0, 40.0)),
        MouseButtonEvent(
            keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, (40.0, 40.0)
        ),
    ]
    assert touch.fingers == 0


def test_a_timing_from_the_style() -> None:
    """The hold time is in seconds; it becomes ticks."""
    touch = TouchControls(TouchStyle(hold_seconds=0.5), TICK_RATE)
    assert touch.hold_ticks == TICK_RATE // 2


def test_the_mouse_acts_as_a_finger_when_asked() -> None:
    """`--touch`: left button events also come as touches, marked."""
    screen = TouchScreen.create(TouchStyle(), requested=True, platform="linux")
    pos = (10.0, 20.0)
    press = MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos)
    assert screen.filter([press], scroll=False) == [
        MouseButtonEvent(
            keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos, touch=True
        ),
        TouchEvent(MOUSE_FINGER, TouchPhase.DOWN, pos),
    ]
    assert screen.filter([MouseMoveEvent((11.0, 20.0))], scroll=False) == [
        MouseMoveEvent((11.0, 20.0), touch=True),
        TouchEvent(MOUSE_FINGER, TouchPhase.MOVE, (11.0, 20.0)),
    ]
    release = MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, pos)
    assert screen.filter([release], scroll=False)[1] == TouchEvent(
        MOUSE_FINGER, TouchPhase.UP, pos
    )
    # Without the button, moving is no touch; keys stay as they are.
    key = KeyEvent(keys.KEY_A, keys.PRESS, 0)
    assert screen.filter([MouseMoveEvent(pos), key], scroll=False) == [
        MouseMoveEvent(pos, touch=True),
        key,
    ]


def test_android_takes_touches_and_keeps_the_mouse_a_mouse() -> None:
    """On Android the controls are on; a real mouse is not a finger."""
    screen = TouchScreen.create(
        TouchStyle(), requested=False, platform="android"
    )
    assert screen.enabled
    press = MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, (1, 2))
    assert screen.filter([press], scroll=False) == [press]
    desktop = TouchScreen.create(
        TouchStyle(), requested=False, platform="linux"
    )
    assert not desktop.enabled
    assert desktop.filter([press], scroll=False) == [press]


class Held:
    """Input where the left mouse button is held."""

    @staticmethod
    def is_key_down(key: int) -> bool:
        """Say a key is held: only A.

        Returns:
            bool: Whether it is A.

        """
        return bool(key == keys.KEY_A)

    @staticmethod
    def is_mouse_down(button: int) -> bool:
        """Say the left button is held.

        Returns:
            bool: Whether it is the left button.

        """
        return bool(button == keys.MOUSE_BUTTON_LEFT)

    @staticmethod
    def held_mods() -> int:
        """Say no modifier is held.

        Returns:
            int: None.

        """
        return 0


def test_buttons_held_by_touches_are_not_held() -> None:
    """The system's mouse button of a finger does not mine on its own."""
    screen = TouchScreen.create(
        TouchStyle(), requested=False, platform="android"
    )
    pos = (5.0, 5.0)
    window = Held()
    assert screen.state(window).is_mouse_down(keys.MOUSE_BUTTON_LEFT)
    touched = MouseButtonEvent(
        keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos, touch=True
    )
    screen.filter([touched], scroll=False)
    state = screen.state(window)
    assert not state.is_mouse_down(keys.MOUSE_BUTTON_LEFT)
    assert state.is_key_down(keys.KEY_A)
    released = MouseButtonEvent(
        keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, pos, touch=True
    )
    screen.filter([released], scroll=False)
    assert screen.state(window).is_mouse_down(keys.MOUSE_BUTTON_LEFT)


def test_dragging_a_menu_up_and_down_scrolls_it() -> None:
    """A vertical drag scrolls like the wheel; a sideways one does not."""
    screen = TouchScreen.create(
        TouchStyle(scroll_drag=10), requested=False, platform="android"
    )

    def scrolls(*events: TouchEvent) -> list[float]:
        found = screen.filter(events, scroll=True)
        return [e.dy for e in found if isinstance(e, ScrollEvent)]

    assert scrolls(down(1, (100, 100)), move(1, (104, 100))) == []
    assert scrolls(move(1, (104, 130))) == [3.0]
    # A second finger does not scroll.
    assert scrolls(down(2, (300, 100)), move(2, (300, 200))) == []
    assert scrolls(move(1, (104, 110))) == [-2.0]
    assert scrolls(up(1, (104, 110))) == []
    # Sideways drags are for sliders.
    assert scrolls(down(3, (100, 100)), move(3, (160, 105))) == []
    assert scrolls(move(3, (160, 150))) == []
    # Scenes without lists get no scrolling.
    assert screen.filter(
        [down(4, (0, 0)), move(4, (0, 90))], scroll=False
    ) == [
        down(4, (0, 0)),
        move(4, (0, 90)),
    ]
