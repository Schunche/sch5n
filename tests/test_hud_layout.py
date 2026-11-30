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
            FlowItem("tip", 340.0, 12, 3, 20.0, keep=3),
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
    """Dying hides the map, boss, toast and tips, and takes the middle."""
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
    assert not plan.flow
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
