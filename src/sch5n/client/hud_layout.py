# Copyright (c) 2026 Schunche
"""Where each part of the heads-up display goes, so none covers another.

Everything is placed from sizes the caller measured, so the layout is plain
arithmetic that tests can run at any window size and GUI scale. The screen
is split into zones:

- top left: the hotbar, the name of the held item, and under it the notices
  and pickup popups, or the player list;
- top right: one column with the health and hunger bars, the breath meter,
  the effects, the boss bar, the map and the achievement toast;
- bottom left: the chat; bottom right: the F3 lines; with the touch
  controls, whose stick takes the bottom left, the chat hangs at the top
  left instead, under the hotbar, and the notices go under it;
- the middle: the death message.

What has no free place is left out, never drawn over something else.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sch5n.client.render.minimap import MAP_TILES
from sch5n.client.ui import (
    PANEL_PAD,
    PANEL_TITLE,
    CraftingLayout,
    InventoryLayout,
)
from sch5n.game.config import GUI_PIXELS_AT_ONE, MAX_GUI_PIXEL, MIN_GUI_PIXEL
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from sch5n.client.style import Style

AUTO_PIXEL_DIVISOR = 240
"""Window height per UI pixel when the GUI scale is automatic."""
AUTO_MIN_PIXEL = 3
COLUMN_WIDTH = 288
"""Width of the right column at the 100% scale."""
GAP = 8
"""Space between neighbours at the 100% scale."""
MIN_COLUMN = 100
"""Narrowest the right column gets beside the player's figure."""
EFFECT_ROWS = 2
"""Rows of effect icons the column keeps room for: one per three kinds."""
BAR_HEIGHT = 16
BUBBLE_SIZE = 12
BUBBLE_GAP = 4
BUBBLES = 10
EFFECT_ICON = 20
EFFECT_LABEL = 38
EFFECT_SPACE = 4
"""Space between an effect icon and its time."""
MIN_DEBUG_LINES = 3
"""Fewest F3 lines worth showing."""
DEATH_TOP_SHARE = 0.35
"""Where, as a share of the height, the death message starts."""
MIN_CHAT_HEIGHT = 40


def auto_pixel(height: float) -> int:
    """Size the UI pixel from the window height.

    Returns:
        int: Screen pixels per UI pixel, at least `AUTO_MIN_PIXEL`.

    """
    return max(AUTO_MIN_PIXEL, round(height / AUTO_PIXEL_DIVISOR))


def factor(unit: float) -> float:
    """Tell how much bigger than at the 100% scale the interface is.

    Returns:
        float: 1.0 at 100%.

    """
    return unit / GUI_PIXELS_AT_ONE


def scaled(size: float, unit: float) -> int:
    """Scale a size in pixels that is meant for the 100% scale.

    Returns:
        int: At least 1.

    """
    return max(1, round(size * factor(unit)))


def map_scale(unit: float) -> int:
    """Screen pixels per tile of the minimap.

    Returns:
        int: Two at the 100% scale, more as the interface grows.

    """
    return max(1, round(2 * factor(unit)))


def column_width(unit: float) -> int:
    """Width of the right column.

    Returns:
        int: Pixels.

    """
    return scaled(COLUMN_WIDTH, unit)


def column_block_height(unit: float) -> int:
    """Height of the part of the right column that is always kept free.

    The bars, the breath meter and the effects.

    Returns:
        int: Pixels.

    """
    gap = scaled(GAP, unit)
    return (
        scaled(BAR_HEIGHT, unit)
        + scaled(BUBBLE_SIZE, unit)
        + EFFECT_ROWS * scaled(EFFECT_ICON, unit)
        + (EFFECT_ROWS + 3) * gap
    )


def reserved_column(
    screen: tuple[float, float], unit: float, pad: float, *, minimap: bool
) -> Rect:
    """Area the open inventory's panels keep clear of.

    Returns:
        Rect: The right column's top block, plus the map if it is open.

    """
    width = column_width(unit)
    height = column_block_height(unit)
    if minimap:
        height += MAP_TILES[1] * map_scale(unit)
    return Rect(screen[0] - pad - width, pad, width, height)


FURNACE_SLOTS_ACROSS = 2.5
"""Slot steps from the furnace's first slot to its last, across."""
FURNACE_SLOTS_DOWN = 2
"""Slot steps from the furnace's first slot to its last, down."""


def fits(
    screen: tuple[float, float],
    layout: InventoryLayout,
    unit: float,
    pad: float,
) -> bool:
    """Tell whether the interface at this size fits the window.

    The hotbar must leave the right column room, the inventory with its
    crafting grid must fit the height, and so must a furnace: beside the
    inventory if it fits there, else under the armor and its trash slot.

    Returns:
        bool: True if nothing falls off the screen or into the column.

    """
    hotbar = layout.bounds(hotbar_only=True)
    gap = scaled(GAP, unit)
    column = column_width(unit)
    if hotbar.right + gap + column + pad > screen[0]:
        return False
    crafting = CraftingLayout(layout, 2).bounds()
    if crafting.bottom + pad > screen[1]:
        return False
    step = layout.slot_size + layout.padding
    panel_pad = layout.snap(PANEL_PAD * factor(unit))
    frame_w = (
        FURNACE_SLOTS_ACROSS * step
        + layout.slot_size
        + 2 * (layout.border + panel_pad)
    )
    frame_h = (
        layout.snap(PANEL_TITLE * factor(unit))
        + FURNACE_SLOTS_DOWN * step
        + layout.slot_size
        + 2 * (layout.border + panel_pad)
    )
    inventory = layout.bounds(hotbar_only=False)
    if inventory.right + 2 * pad + frame_w <= screen[0] - pad - column - gap:
        return True
    # The trash slot sits under the armor row, a step and a gap lower.
    first = CraftingLayout(layout, 2).slot_rect(0).y
    trash = first + step + layout.padding + layout.slot_size + layout.border
    return trash + pad + frame_h + pad <= screen[1]


def fitting_pixels(
    screen: tuple[float, float],
    inventory: tuple[int, int],
    style: Style,
) -> list[int]:
    """List the UI pixel sizes that fit a window.

    Args:
        screen: Window size.
        inventory: Columns and slots of the player's inventory.
        style: The theme, for borders and padding.

    Returns:
        list[int]: From the smallest, the sizes whose interface fits the
        window; never empty, as the smallest size always counts.

    """
    pad = style.outer_padding
    columns, count = inventory
    sizes = [
        pixel
        for pixel in range(MIN_GUI_PIXEL, MAX_GUI_PIXEL + 1)
        if fits(
            screen,
            InventoryLayout.create(
                columns, count, style, pixel, room=screen[0]
            ),
            pixel,
            pad,
        )
    ]
    return sizes or [MIN_GUI_PIXEL]


def effective_pixel(
    wanted: int | None,
    screen: tuple[float, float],
    inventory: tuple[int, int],
    style: Style,
) -> int:
    """Pick the UI pixel to use: the one asked for, or what the window fits.

    Args:
        wanted: The scale's pixel, or `None` for automatic.
        screen: Window size.
        inventory: Columns and slots of the player's inventory.
        style: The theme.

    Returns:
        int: Screen pixels per UI pixel.

    """
    target = auto_pixel(screen[1]) if wanted is None else wanted
    room = fitting_pixels(screen, inventory, style)
    return max((pixel for pixel in room if pixel <= target), default=room[0])


@dataclass(frozen=True, slots=True)
class FlowItem:
    """Something in the stack under the hotbar: a notice or a list."""

    key: str
    width: float
    header: float
    """Height before the rows."""
    rows: int
    row_height: float
    keep: int = 0
    """Fewest rows to show: fewer than that and it is left out."""

    def height(self, rows: int) -> float:
        """Tell how tall it is with some rows.

        Returns:
            float: Pixels.

        """
        return self.header + rows * self.row_height


@dataclass(frozen=True, slots=True)
class DebugSpec:
    """The F3 lines."""

    width: float
    lines: int
    pitch: float
    """Height of a line with the gap under it."""
    plate: float
    """Space the plate keeps round the text."""


@dataclass(frozen=True, slots=True)
class HudSpec:
    """What the layout needs to know: sizes and what is on."""

    screen: tuple[float, float]
    unit: int
    pad: float
    hotbar: Rect
    inventory_open: bool = False
    dead: bool = False
    panels: Sequence[Rect] = ()
    """Everything else that is on the screen: the open inventory and what
    is shown with it, which the HUD keeps clear of."""
    keep_clear: Sequence[Rect] = ()
    """What the player looks at and the HUD should stay off where it can
    (the player's own figure): the column under the hotbar steps below
    it, and the chat and notices stop short of it. Unlike `panels`, it
    never makes a part drop out."""
    name: tuple[float, float] | None = None
    """Size of the held item's name, `None` for a bare hand."""
    vitals: bool = False
    breath: bool = False
    effects: int = 0
    effect_width: float = 0.0
    boss: tuple[float, float] | None = None
    """Size of the boss bar, with its name."""
    minimap: bool = False
    toast: float | None = None
    """Height of the toast, if one is shown."""
    chat_width: float = 0.0
    chat_height: Callable[[float], float] | None = None
    """How tall the chat is when it gets this much room, 0 if it shows
    nothing. `None` if there is no chat."""
    chat_top: bool = False
    """Whether the chat hangs under the hotbar and grows down, as with the
    touch controls, instead of standing at the bottom."""
    chat_open: bool = False
    """Whether the chat box is being typed in; it is shown over the panels
    if no free place is left, so that what is typed can be seen."""
    debug: DebugSpec | None = None
    flow: Sequence[FlowItem] = ()
    death: tuple[float, float] | None = None
    """Size of the death message."""


@dataclass(slots=True)
class HudPlan:
    """The places the layout found; `None` where something has no room."""

    column: Rect
    vitals: Rect | None = None
    breath: Rect | None = None
    effects: list[Rect] = field(default_factory=list)
    boss: Rect | None = None
    minimap: Rect | None = None
    toast: Rect | None = None
    name: Rect | None = None
    chat: Rect | None = None
    debug: Rect | None = None
    debug_lines: int = 0
    death: Rect | None = None
    flow: dict[str, Rect] = field(default_factory=dict)
    flow_rows: dict[str, int] = field(default_factory=dict)

    def rects(self) -> dict[str, Rect]:
        """List every placed rectangle by name.

        Returns:
            dict[str, Rect]: The rectangles that are drawn, for checks.

        """
        found: dict[str, Rect | None] = {
            "vitals": self.vitals,
            "breath": self.breath,
            "boss": self.boss,
            "minimap": self.minimap,
            "toast": self.toast,
            "name": self.name,
            "chat": self.chat,
            "debug": self.debug,
            "death": self.death,
        }
        found |= {f"effect {i}": rect for i, rect in enumerate(self.effects)}
        found |= {f"flow {key}": rect for key, rect in self.flow.items()}
        return {key: rect for key, rect in found.items() if rect is not None}


def _gaps(
    taken: Sequence[Rect],
    span: tuple[float, float],
    limits: tuple[float, float],
    margin: float = 0.0,
) -> list[tuple[float, float]]:
    """List the vertical gaps, across `span`, that nothing stands in.

    Returns:
        list[tuple[float, float]]: Top and bottom of each, from the top.

    """
    top, bottom = limits
    blocks = sorted(
        (rect.y - margin, rect.bottom + margin)
        for rect in taken
        if rect.x < span[1] and span[0] < rect.right
    )
    gaps: list[tuple[float, float]] = []
    cursor = top
    for start, end in blocks:
        if start > cursor:
            gaps.append((cursor, min(start, bottom)))
        cursor = max(cursor, end)
    if cursor < bottom:
        gaps.append((cursor, bottom))
    return [gap for gap in gaps if gap[1] > gap[0]]


def _pick_gap(
    gaps: Sequence[tuple[float, float]],
    need: float,
    floor: float,
    *,
    highest: bool = False,
) -> tuple[float, float]:
    """Choose one of `gaps`, listed from the top.

    Returns:
        tuple[float, float]: The lowest gap at least `need` tall, or with
        `highest` the highest one, else the tallest one; `floor` twice if
        there is none.

    """
    if not gaps:
        return floor, floor
    for gap in gaps if highest else reversed(gaps):
        if gap[1] - gap[0] >= need:
            return gap
    return max(gaps, key=lambda gap: gap[1] - gap[0])


def _free_gap(
    taken: Sequence[Rect],
    span: tuple[float, float],
    limits: tuple[float, float],
    need: float,
    margin: float = 0.0,
) -> tuple[float, float]:
    """Find the vertical room, across `span`, that nothing stands in.

    Returns:
        tuple[float, float]: Top and bottom of the lowest gap at least
        `need` tall, else of the tallest one; they meet if there is none.

    """
    return _pick_gap(_gaps(taken, span, limits, margin), need, limits[1])


def _top(rect: Rect) -> float:
    """Give the top of a rectangle, to sort by.

    Returns:
        float: Its y.

    """
    return rect.y


def _hang(
    spec: HudSpec, left: float, width: float
) -> tuple[float, float, float]:
    """Place the column under the hotbar, where there is no room beside it.

    It hangs under the held item's name and under whatever panel is open
    there, or beside a panel when under it there is no room. The player's
    figure, in the middle of such a window, is stepped round: the column
    gets narrower beside it, or goes under it.

    Returns:
        tuple[float, float, float]: Left, top and width of the column.

    """
    unit = spec.unit
    gap = scaled(GAP, unit)
    top = _under_hotbar(spec)
    bar = scaled(BAR_HEIGHT, unit)
    right = left + width
    for panel in sorted(spec.panels, key=_top):
        if not Rect(left, top, width, bar).collides(panel):
            continue
        beside = panel.right + gap
        no_room = panel.bottom + gap + bar > spec.screen[1]
        # Under a panel that leaves no room for the bars on the window,
        # the column narrows to what is beside it instead.
        if no_room and right - beside >= scaled(MIN_COLUMN, unit):
            left = beside
            width = right - left
        else:
            top = panel.bottom + gap
    block = column_block_height(unit)
    for figure in sorted(spec.keep_clear, key=_top):
        if not Rect(left, top, width, block).collides(figure):
            continue
        if right - figure.right - gap >= scaled(MIN_COLUMN, unit):
            left = figure.right + gap
            width = right - left
        else:
            top = figure.bottom + gap
    return left, top, width


def _column(spec: HudSpec, plan: HudPlan, taken: list[Rect]) -> None:
    """Stack the right column: bars, breath, effects, boss, map, toast."""
    unit, pad = spec.unit, spec.pad
    gap = scaled(GAP, unit)
    width = column_width(unit)
    left = spec.screen[0] - pad - width
    top = float(pad)
    if spec.hotbar.right + gap > left:
        # No room beside the hotbar (a phone held upright).
        left, top, width = _hang(spec, left, width)
    y = top
    if spec.vitals:
        plan.vitals = Rect(left, y, width, scaled(BAR_HEIGHT, unit))
        y += plan.vitals.h + gap
        if spec.breath:
            size = scaled(BUBBLE_SIZE, unit)
            step = size + scaled(BUBBLE_GAP, unit)
            plan.breath = Rect(left, y, BUBBLES * step - step + size, size)
            y += size + gap
    icon = scaled(EFFECT_ICON, unit)
    chip = icon + scaled(EFFECT_SPACE, unit) + spec.effect_width
    step = chip + gap
    per_row = max(1, int((width + gap) // step))
    for index in range(spec.effects):
        row, column = divmod(index, per_row)
        if row < EFFECT_ROWS:
            plan.effects.append(
                Rect(left + column * step, y + row * (icon + gap), chip, icon)
            )
    if plan.effects:
        y += (plan.effects[-1].bottom - y) + gap
    taken.extend(
        rect
        for rect in (plan.vitals, plan.breath, *plan.effects)
        if rect is not None
    )
    if not spec.dead:
        y = _column_tail(spec, plan, taken, (left, y, width))
    plan.column = Rect(left, top, width, y - top)


def _minimap(spec: HudSpec, corner: tuple[float, float]) -> Rect | None:
    """Place the map with its top right corner at `corner`.

    It shrinks, a screen pixel per tile at a time, where it would cover a
    panel, such as a touch button under the column.

    Returns:
        Rect | None: Where it goes; `None` if even the smallest map
        covers a panel.

    """
    right, top = corner
    for scale in range(map_scale(spec.unit), 0, -1):
        w, h = MAP_TILES[0] * scale, MAP_TILES[1] * scale
        rect = Rect(right - w, top, w, h)
        if not any(rect.collides(panel) for panel in spec.panels):
            return rect
    return None


def _column_tail(
    spec: HudSpec,
    plan: HudPlan,
    taken: list[Rect],
    start: tuple[float, float, float],
) -> float:
    """Add the map, the boss bar and the toast to the column.

    Returns:
        float: Where the column ends.

    """
    gap = scaled(GAP, spec.unit)
    left, y, width = start
    if spec.minimap:
        plan.minimap = _minimap(spec, (left + width, y))
        if plan.minimap is not None:
            taken.append(plan.minimap)
            y += plan.minimap.h + gap
    for name, size in (("boss", spec.boss), ("toast", spec.toast)):
        if size is None:
            continue
        w, h = size if isinstance(size, tuple) else (width, size)
        w = min(w, width)
        rect = Rect(left + width - w, y, w, h)
        if any(rect.collides(other) for other in (*spec.panels, *taken)):
            continue
        setattr(plan, name, rect)
        taken.append(rect)
        y += h + gap
    return y


def _under_hotbar(spec: HudSpec) -> float:
    """Tell where the space under the hotbar and the held item's name starts.

    The name's line counts even for a bare hand, so what is under it does
    not jump as the selected slot changes.

    Returns:
        float: The y coordinate, a gap below them.

    """
    gap = scaled(GAP, spec.unit)
    top = spec.hotbar.bottom + gap
    if spec.name is not None and not spec.inventory_open:
        top += gap / 2 + spec.name[1]
    return top


def _chat(spec: HudSpec, plan: HudPlan, taken: list[Rect]) -> None:
    """Put the chat where it has room, left or else right.

    It stands at the bottom, or with `chat_top` hangs as high as it can,
    under the hotbar and aligned with it.
    """
    if spec.chat_height is None:
        return
    pad = spec.pad
    wanted = spec.chat_height(spec.screen[1])
    if wanted <= 0:
        return
    first = spec.hotbar.x if spec.chat_top else pad
    upper = _under_hotbar(spec) if spec.chat_top else pad
    for left in (first, spec.screen[0] - pad - spec.chat_width):
        limits = (upper, spec.screen[1] - pad)
        top, bottom = _pick_gap(
            _gaps(
                taken,
                (left, left + spec.chat_width),
                limits,
                scaled(GAP, spec.unit),
            ),
            wanted,
            limits[1],
            highest=spec.chat_top,
        )
        height = spec.chat_height(bottom - top)
        if height >= min(wanted, MIN_CHAT_HEIGHT):
            y = top if spec.chat_top else bottom - height
            plan.chat = Rect(left, y, spec.chat_width, height)
            taken.append(plan.chat)
            return
    if spec.chat_open:
        # No gap between the panels: the chat covers them, it is drawn last.
        # It hangs from under the hotbar, as far down as the window goes; if
        # the box does not fit there, it covers the hotbar from the top.
        height = spec.chat_height(spec.screen[1] - pad - upper)
        if height <= 0:
            upper = float(pad)
            height = spec.chat_height(spec.screen[1] - 2 * pad)
        if height > 0:
            y = upper if spec.chat_top else spec.screen[1] - pad - height
            plan.chat = Rect(first, y, spec.chat_width, height)
            taken.append(plan.chat)


def _debug(spec: HudSpec, plan: HudPlan, taken: list[Rect]) -> None:
    """Put the F3 lines at the bottom right, as many as there is room for."""
    debug = spec.debug
    if debug is None:
        return
    gap = scaled(GAP, spec.unit)
    pad = spec.pad
    edge = pad + spec.chat_width + gap if spec.chat_height else pad
    width = min(debug.width + 2 * debug.plate, spec.screen[0] - pad - edge)
    left = spec.screen[0] - pad - width
    top, bottom = _free_gap(
        taken,
        (left, left + width),
        (pad, spec.screen[1] - pad),
        debug.lines * debug.pitch + 2 * debug.plate,
        gap,
    )
    lines = min(
        debug.lines, int((bottom - top - 2 * debug.plate) // debug.pitch)
    )
    if lines < MIN_DEBUG_LINES:
        return
    height = lines * debug.pitch + 2 * debug.plate
    plan.debug = Rect(left, bottom - height, width, height)
    plan.debug_lines = lines
    taken.append(plan.debug)


def _fit_flow(
    items: Sequence[FlowItem], room: float, gap: float
) -> dict[str, int]:
    """Cut the stack down to `room`.

    The pickups go first, then the notice and last the rows of the player
    list.

    Returns:
        dict[str, int]: Rows each item keeps; none if it is left out.

    """
    rows = {item.key: item.rows for item in items}
    by_key = {item.key: item for item in items}

    def height() -> float:
        shown = [item for item in items if rows[item.key] > 0]
        return sum(item.height(rows[item.key]) for item in shown) + gap * max(
            0, len(shown) - 1
        )

    for key, by_row in (
        ("pickups", True),
        ("notice", False),
        ("players", True),
    ):
        if key not in by_key:
            continue
        floor = 1 if key == "players" else 0
        while height() > room and rows[key] > floor:
            rows[key] = rows[key] - 1 if by_row else 0
    return rows


def _flow_notice(spec: HudSpec, plan: HudPlan, taken: list[Rect]) -> None:
    """Put the notice in the lowest free spot at the left.

    That is where the open inventory leaves room, as it fills the space
    under the hotbar.
    """
    item = next((item for item in spec.flow if item.key == "notice"), None)
    if item is None:
        return
    gap = scaled(GAP, spec.unit)
    height = item.height(item.rows)
    width = min(item.width, spec.screen[0] - 2 * spec.pad)
    span = (spec.pad, spec.pad + width)
    top, bottom = _free_gap(
        taken,
        span,
        (spec.hotbar.bottom + gap, spec.screen[1] - spec.pad),
        height,
        gap,
    )
    if bottom - top < height:
        return
    rect = Rect(spec.pad, bottom - height, width, height)
    plan.flow[item.key] = rect
    plan.flow_rows[item.key] = item.rows
    taken.append(rect)


def _flow(spec: HudSpec, plan: HudPlan, taken: list[Rect]) -> None:
    """Stack notices, pickups and the player list under the hotbar.

    With the inventory open only the notice is shown, away from the panels.
    """
    if spec.dead or not spec.flow:
        return
    if spec.inventory_open:
        _flow_notice(spec, plan, taken)
        return
    gap = scaled(GAP, spec.unit)
    left = spec.pad
    top = (plan.name.bottom if plan.name else spec.hotbar.bottom) + gap
    bottom = spec.screen[1] - spec.pad
    across = plan.column.x - gap - left
    if plan.column.y > spec.pad:
        # The column hangs under the hotbar: the stack goes under it.
        top = max(top, plan.column.bottom + gap)
        across = spec.screen[0] - spec.pad - left
    if spec.chat_top:
        limits = (max(top, _under_hotbar(spec)), bottom)
        top, bottom = _pick_gap(
            _gaps(taken, (left, left + across), limits, gap),
            0.0,
            bottom,
            highest=True,
        )
    elif plan.chat is not None:
        bottom = plan.chat.y - gap
    rows = _fit_flow(spec.flow, bottom - top, gap)
    y = top
    for item in spec.flow:
        shown = rows[item.key]
        if shown <= 0:
            continue
        rect = Rect(left, y, min(item.width, across), item.height(shown))
        if any(rect.collides(other) for other in taken):
            continue
        plan.flow[item.key] = rect
        plan.flow_rows[item.key] = shown
        taken.append(rect)
        y += rect.h + gap


def plan_hud(spec: HudSpec) -> HudPlan:
    """Find a place for everything that is on.

    Returns:
        HudPlan: Rectangles that do not overlap each other or `spec.panels`.

    """
    plan = HudPlan(column=Rect(0, 0, 0, 0))
    gap = scaled(GAP, spec.unit)
    taken: list[Rect] = [*spec.panels, spec.hotbar]
    if spec.name is not None and not spec.inventory_open:
        w, h = spec.name
        plan.name = Rect(spec.hotbar.x, spec.hotbar.bottom + gap / 2, w, h)
        taken.append(plan.name)
    _column(spec, plan, taken)
    if spec.dead and spec.death is not None:
        w, h = spec.death
        plan.death = Rect(
            (spec.screen[0] - w) / 2, spec.screen[1] * DEATH_TOP_SHARE, w, h
        )
        taken.append(plan.death)
    _chat(spec, plan, taken)
    _flow(spec, plan, taken)
    _debug(spec, plan, taken)
    return plan
