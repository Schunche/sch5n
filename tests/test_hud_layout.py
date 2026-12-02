# Copyright (c) 2026 Schunche
"""The HUD planner: placing parts of the HUD without overlaps."""

from __future__ import annotations

from dataclasses import replace

import pytest

from sch5n.client.hud_layout import (
    DebugSpec,
    FlowItem,
    HudSpec,
    column_width,
    plan_hud,
    scaled,
)
from sch5n.client.world_map import EDGE_MARGIN, MARKER_WIDTH, clear_of
from sch5n.math.rect import Rect

WINDOWS = ((800, 600), (1280, 720), (2560, 1440))
PAD = 12
PICKUPS = 5
EFFECTS = 6


def busy_spec(
    window: tuple[int, int], unit: int, **changes: object
) -> HudSpec:
    """Make a busy HUD, with changes.

    Returns:
        HudSpec: Everything on, in a window.

    """
    base = HudSpec(
        screen=window,
        unit=unit,
        pad=PAD,
        hotbar=Rect(PAD, PAD, 158 * unit, 14 * unit),
        name=(120.0, 20.0),
        vitals=True,
        breath=True,
        effects=EFFECTS,
        effect_width=scaled(38, unit),
        boss=(column_width(unit), 40.0),
        minimap=True,
        toast=64.0,
        chat_width=360.0,
        chat_height=lambda room: min(room, 160.0),
        debug=DebugSpec(380.0, 13, 18.0, 6.0),
        flow=[
            FlowItem("notice", 300.0, 0, 1, 20.0),
            FlowItem("pickups", 200.0, 0, PICKUPS, 24.0),
        ],
    )
    return replace(base, **changes)


def collisions(rects: dict[str, Rect]) -> list[tuple[str, str]]:
    """List the pairs of rectangles that overlap.

    Returns:
        list[tuple[str, str]]: Their names.

    """
    names = list(rects)
    return [
        (a, b)
        for i, a in enumerate(names)
        for b in names[i + 1 :]
        if rects[a].collides(rects[b])
    ]


@pytest.mark.parametrize(
    ("window", "unit"),
    [(window, unit) for window in WINDOWS for unit in (2, 3)]
    + [((1280, 720), 4), ((2560, 1440), 4), ((2560, 1440), 6)],
)
def test_a_busy_hud_does_not_overlap(
    window: tuple[int, int], unit: int
) -> None:
    """Everything on at once is placed apart, on the screen."""
    spec = busy_spec(window, unit)
    plan = plan_hud(spec)
    rects = {**plan.rects(), "hotbar": spec.hotbar}
    assert not collisions(rects)
    for rect in rects.values():
        assert rect.x >= 0
        assert rect.right <= window[0]
        assert rect.bottom <= window[1]
    assert plan.vitals is not None
    assert plan.minimap is not None


def test_what_has_no_room_is_left_out() -> None:
    """In a short window the pickups go first and nothing is covered."""
    spec = busy_spec((800, 300), 3)
    plan = plan_hud(spec)
    assert not collisions({**plan.rects(), "hotbar": spec.hotbar})
    assert plan.flow_rows.get("pickups", 0) < PICKUPS


def test_nothing_without_vitals_shows_breath() -> None:
    """Without bars there is no breath meter, but effects stay."""
    plan = plan_hud(busy_spec((1280, 720), 3, vitals=False))
    assert plan.vitals is None
    assert plan.breath is None
    assert len(plan.effects) == EFFECTS


def test_the_death_message_clears_the_rest() -> None:
    """Dying hides the map, boss, toast and notices, and takes the middle."""
    spec = busy_spec((800, 600), 3, dead=True, death=(320.0, 70.0))
    plan = plan_hud(spec)
    assert plan.death is not None
    assert plan.minimap is None
    assert plan.boss is None
    assert plan.toast is None
    assert not plan.flow
    assert not collisions({**plan.rects(), "hotbar": spec.hotbar})


def test_panels_are_kept_clear() -> None:
    """The chat and F3 give way to the panels of the open inventory."""
    panel = Rect(12, 300, 600, 260)
    plan = plan_hud(
        busy_spec((1280, 720), 3, inventory_open=True, panels=[panel])
    )
    assert set(plan.flow) <= {"notice"}
    for rect in plan.rects().values():
        assert not rect.collides(panel)


def test_a_notice_shows_beside_the_open_inventory() -> None:
    """Pickups wait, but a refusal is said away from the panels."""
    panel = Rect(12, 12, 480, 260)
    plan = plan_hud(
        busy_spec((1280, 720), 3, inventory_open=True, panels=[panel])
    )
    notice = plan.flow["notice"]
    assert "pickups" not in plan.flow
    assert not notice.collides(panel)
    assert notice.bottom <= 720 - PAD
    assert not collisions({**plan.rects(), "hotbar": Rect(PAD, PAD, 474, 42)})


def test_a_column_under_the_hotbar_goes_below_an_open_panel() -> None:
    """The bars of a narrow window clear the inventory that opens.

    The column hangs under the hotbar there, where the inventory opens.
    """
    window = (360, 640)
    panel = Rect(12, 50, 336, 220)
    spec = busy_spec(
        window,
        2,
        hotbar=Rect(PAD, PAD, 338, 32),
        inventory_open=True,
        panels=[panel],
    )
    plan = plan_hud(spec)
    assert plan.vitals is not None
    assert plan.vitals.y >= panel.bottom
    assert plan.vitals.right <= window[0]
    for rect in plan.rects().values():
        assert not rect.collides(panel)


def test_edge_ping_markers_slide_off_the_hud() -> None:
    """A ping marker at the right edge is moved below the right column."""
    screen = (1280.0, 720.0)
    column = Rect(976, 12, 288, 120)
    marker = (screen[0] - EDGE_MARGIN, 40.0)
    moved = clear_of(marker, screen, [column])
    box = Rect(
        moved[0] - MARKER_WIDTH / 2,
        moved[1] - EDGE_MARGIN,
        MARKER_WIDTH,
        2 * EDGE_MARGIN,
    )
    assert not box.collides(column)
    assert clear_of((40.0, 400.0), screen, [column]) == (40.0, 400.0)


def touch_spec(
    window: tuple[int, int],
    unit: int,
    panels: tuple[Rect, ...] = (),
    **changes: object,
) -> HudSpec:
    """Make a busy HUD with the touch controls: stick and buttons below.

    Returns:
        HudSpec: The chat hangs under the hotbar.

    """
    side = 60 * unit
    stick = Rect(PAD, window[1] - PAD - side, side, side)
    button = Rect(window[0] - PAD - side, window[1] - PAD - side, side, side)
    return busy_spec(
        window,
        unit,
        chat_top=True,
        hotbar=Rect(PAD - 4, PAD, 158 * unit, 14 * unit),
        panels=[stick, button, *panels],
        **changes,
    )


@pytest.mark.parametrize(
    ("window", "unit"),
    [(window, unit) for window in WINDOWS for unit in (2, 3)]
    + [((2400, 1080), 3), ((2400, 1080), 4), ((1200, 540), 2)],
)
def test_touch_hangs_the_chat_under_the_hotbar(
    window: tuple[int, int], unit: int
) -> None:
    """With touch controls the chat is under the hotbar, the notices under it.

    It lines up with the hotbar, starts a gap under the held item's name,
    and nothing covers anything else or the controls.
    """
    spec = touch_spec(window, unit)
    plan = plan_hud(spec)
    rects = {**plan.rects(), "hotbar": spec.hotbar}
    rects |= {f"control {i}": rect for i, rect in enumerate(spec.panels)}
    assert not collisions(rects)
    for rect in rects.values():
        assert rect.x >= 0
        assert rect.right <= window[0]
        assert rect.bottom <= window[1]
    assert plan.chat is not None
    assert plan.name is not None
    gap = scaled(8, unit)
    assert plan.chat.x == spec.hotbar.x
    assert plan.chat.y == pytest.approx(plan.name.bottom + gap)
    for rect in plan.flow.values():
        assert rect.y >= plan.chat.bottom + gap


def test_the_hanging_chat_stays_put_for_a_bare_hand() -> None:
    """An empty hand's name takes no width, yet the chat does not jump."""
    held = plan_hud(touch_spec((1280, 720), 3))
    bare = plan_hud(touch_spec((1280, 720), 3, name=(0.0, 20.0)))
    assert held.chat is not None
    assert held.chat == bare.chat


def test_the_hanging_chat_goes_under_the_open_inventory() -> None:
    """With the inventory open it hangs under its panels, clear of them."""
    panel = Rect(8, 12, 600, 300)
    spec = touch_spec((1280, 720), 3, (panel,), inventory_open=True)
    plan = plan_hud(spec)
    assert plan.chat is not None
    assert plan.chat.x == spec.hotbar.x
    assert plan.chat.y == pytest.approx(panel.bottom + scaled(8, 3))
    assert set(plan.flow) <= {"notice"}
    for rect in plan.rects().values():
        assert not any(rect.collides(other) for other in spec.panels)


def test_the_map_shrinks_clear_of_a_touch_button() -> None:
    """A button under the column makes the map smaller, not covered."""
    window = (1024, 768)
    full = plan_hud(touch_spec(window, 4)).minimap
    assert full is not None
    button = Rect(window[0] - 128, full.bottom - 20, 96, 96)
    plan = plan_hud(touch_spec(window, 4, (button,)))
    assert plan.minimap is not None
    assert plan.minimap.w < full.w
    assert plan.minimap.right == full.right
    assert not plan.minimap.collides(button)


NARROW = (360, 640)
"""A window like a phone held upright."""


def test_the_column_hangs_under_the_hotbar_in_a_narrow_window() -> None:
    """With no room beside the hotbar, the bars go under it."""
    spec = busy_spec(NARROW, 2, debug=None)
    plan = plan_hud(spec)
    assert plan.vitals is not None
    assert plan.vitals.y >= spec.hotbar.bottom
    assert plan.column.right <= NARROW[0]
    assert not plan.column.collides(spec.hotbar)
    assert collisions(plan.rects()) == []


def test_the_column_stays_at_the_top_where_it_fits() -> None:
    """A wide window keeps the bars beside the hotbar, as ever."""
    plan = plan_hud(busy_spec((1280, 720), 2))
    assert plan.vitals is not None
    assert plan.vitals.y == PAD


def test_an_open_chat_with_no_free_place_covers_the_panels() -> None:
    """A chat with no free place is drawn over the panels, so typing shows."""
    window = (640, 360)
    panels = (Rect(0, 0, window[0], window[1]),)
    shut = plan_hud(busy_spec(window, 2, panels=panels))
    assert shut.chat is None
    plan = plan_hud(busy_spec(window, 2, panels=panels, chat_open=True))
    assert plan.chat is not None
    assert plan.chat.bottom <= window[1] - PAD
    assert plan.chat.y >= 0
    assert plan.chat.right <= window[0]


def test_the_column_steps_round_the_players_figure() -> None:
    """On a phone the bars sit beside the figure, not over it."""
    window = (360, 640)
    figure = Rect(170.0, 297.0, 20.0, 46.0)
    plan = plan_hud(
        busy_spec(
            window,
            2,
            keep_clear=[figure],
            inventory_open=True,
            panels=[Rect(12, 12, 338, 272)],
        )
    )
    assert not collisions({**plan.rects(), "figure": figure})
    assert plan.vitals is not None
    assert plan.vitals.x >= figure.right


def test_the_column_goes_under_a_figure_with_no_room_beside_it() -> None:
    """Where the narrowed column would be too thin it hangs below instead."""
    figure = Rect(100.0, 297.0, 20.0, 46.0)
    plan = plan_hud(
        busy_spec(
            (200, 640),
            2,
            keep_clear=[figure],
            inventory_open=True,
            panels=[Rect(12, 12, 170, 272)],
        )
    )
    assert plan.vitals is not None
    assert not plan.vitals.collides(figure)


def test_the_column_goes_beside_a_panel_that_leaves_no_room_under_it() -> None:
    """In the smallest window the bars narrow beside the crafting grid."""
    window = (400, 300)
    spec = busy_spec(
        window,
        2,
        debug=None,
        inventory_open=True,
        panels=[
            Rect(12, 12, 376, 150),
            Rect(12, 164, 188, 130),
            Rect(212, 164, 176, 40),
        ],
    )
    plan = plan_hud(spec)
    assert plan.vitals is not None
    assert plan.vitals.bottom <= window[1]
    assert plan.vitals.right <= window[0]
    assert not any(plan.vitals.collides(panel) for panel in spec.panels)


def test_a_hanging_open_chat_stays_on_the_window() -> None:
    """The chat hung under the hotbar is as tall as the window allows."""
    window = (1000, 300)
    panels = (Rect(0, 0, window[0], window[1]),)
    plan = plan_hud(
        busy_spec(
            window,
            2,
            panels=panels,
            chat_open=True,
            chat_top=True,
            chat_height=lambda room: min(room, 256.0),
        )
    )
    assert plan.chat is not None
    assert plan.chat.bottom <= window[1]
    assert plan.chat.y >= 0
