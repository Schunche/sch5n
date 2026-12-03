# Copyright (c) 2026 Schunche
"""GUI layout and widgets. Layout is plain geometry, testable without GL."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from enum import StrEnum
from itertools import starmap
from typing import TYPE_CHECKING, Protocol

from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.style import BUTTON_LABEL_PADDING, FIELD_HEIGHT
from sch5n.client.textedit import TextEdit
from sch5n.client.ui_sound import note_hover
from sch5n.game.config import GUI_PIXELS_AT_ONE
from sch5n.game.inventory import HOTBAR_SIZE
from sch5n.i18n import tr
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from sch5n.client.app import App
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.render.text import TextRenderer
    from sch5n.client.style import Style


GAP = 8
"""Pixels between neighbouring buttons, rows and slots on every screen."""
TABLE_LABEL_WIDTH = 200
TABLE_CELL_WIDTH = 160
TABLE_GAP = GAP
TABLE_COLUMNS = 2
TABLE_WIDTH = TABLE_LABEL_WIDTH + TABLE_COLUMNS * (
    TABLE_CELL_WIDTH + TABLE_GAP
)
PANEL_RADIUS = 10
PLATE_PAD = 6
"""Space a label plate keeps round its text, at the 100% GUI scale."""
PLATE_ALPHA = 0.6
"""Opacity of the dark plate under a label."""
FIELD_PADDING = 10
FIELD_LABEL_SIZE = 14
FIELD_COUNTER_SHARE = 0.75
"""How full a text field must be for its count ("20/24") to show."""
FIELD_COUNTER_GAP = 8
"""Pixels kept between a field's label and its count."""
FIELD_COUNTER_FLASH = 0.5
"""Seconds the count is lit after typing was refused for being too long."""
PANEL_BORDER = 2
CRAFTING_GAP = 16
"""Pixels between the inventory slots and the crafting panel's edge."""
PANEL_PAD = 10
"""Pixels between a panel's frame and the slots inside."""
PANEL_TITLE = 24
"""Height of the title strip at the top of a panel."""
GAME_PANEL_ALPHA = 0.92
"""Opacity of panels over the game world, high enough to keep their text
readable on any background."""
MENU_BUTTON_MINIMUM = 160
"""Least width of the buttons of the main menu, which are its focus."""
PANEL_PADDING = 24
"""Pixels between a menu panel's frame and what is inside."""
FOOTER_MARGIN = 16
"""Space above and below the buttons under a panel."""
PANEL_WIDTH = 560
"""Width of the panels of the single player screens."""
FOOTER_WIDTH = 160
"""Width of the buttons under a panel, like Back."""
LIST_ROW_HEIGHT = FIELD_HEIGHT
SIDE_BUTTON_WIDTH = 80
"""Width of the small buttons at the end of a list row."""
FIELD_LABEL_GAP = 30
"""Space above a field, for its label."""
FIELD_LABEL_OFFSET = 4
"""Pixels between a field's label and the field."""
TABLE_ROW_HEIGHT = 40
"""Height of a settings row: a standard button and a gap."""


class Align(StrEnum):
    """Which point of a widget its position refers to."""

    TOP_LEFT = "top_left"
    CENTER = "center"
    BOTTOM_RIGHT = "bottom_right"


def aligned_rect(
    pos: tuple[float, float],
    size: tuple[float, float],
    align: Align = Align.TOP_LEFT,
) -> Rect:
    """Rectangle of `size` positioned by `align` at `pos`.

    Returns:
        Rect: The placed rectangle.

    """
    x, y = pos
    w, h = size
    match align:
        case Align.TOP_LEFT:
            return Rect(x, y, w, h)
        case Align.CENTER:
            return Rect(x - w / 2, y - h / 2, w, h)
        case Align.BOTTOM_RIGHT:
            return Rect(x - w, y - h, w, h)


_PRESS: list[tuple[float, float] | None] = [None]
"""Where the main mouse button went down, while it is held."""


def set_press(origin: tuple[float, float] | None) -> None:
    """Tell the buttons where the held main mouse button went down."""
    _PRESS[0] = origin


@dataclass(slots=True)
class Button:
    """A clickable labelled rectangle."""

    id: str
    label: str
    rect: Rect

    def contains(self, pos: tuple[float, float]) -> bool:
        """Whether a screen position is on the button.

        Returns:
            bool: True if hovered.

        """
        return self.rect.contains_point(*pos)

    def shown_label(self, text: TextRenderer, style: Style) -> str:
        """Shorten the label with an ellipsis if it is too wide for the button.

        Returns:
            str: The text that fits the button.

        """
        room = self.rect.w - 2 * style.button_padding()
        return text.fit(self.label, style.font(style.button.font_size), room)

    def draw(  # ruff: ignore[too-many-arguments]
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        mouse: tuple[float, float],
        *,
        selected: bool = False,
        focused: bool = False,
        enabled: bool = True,
    ) -> None:
        """Queue the button for drawing.

        `selected` adds an accent border, for a button that is on. `focused`
        is where the keyboard is: the accent border too, and lit like under
        the mouse, so it shows even on a button that is on. A button that is
        not `enabled` is dim and does not light up; acting on it is up to
        the caller.
        """
        b = style.button
        r = self.rect
        rect = (r.x, r.y, r.w, r.h)
        selected = (selected or focused) and enabled
        under = self.contains(mouse) and enabled
        focused = focused and enabled
        if under:
            note_hover(self.id)
        lit = focused or under
        origin = _PRESS[0]
        pressed = under and origin is not None and self.contains(origin)
        selected = selected or pressed
        inner = "button_hover" if lit and not pressed else "button_inner"
        radius = style.px(b.border_radius)
        batch.shape(rect, rgba(style.color(inner)), radius=radius)
        border = "accent" if selected else "button_border"
        batch.shape(
            rect,
            rgba(style.color(border)),
            radius=radius,
            border=style.px(
                b.border_width if selected else b.border_width / 2
            ),
        )
        text.draw(
            batch,
            self.shown_label(text, style),
            r.center,
            TextStyle(
                size=style.font(b.font_size),
                color=rgba(style.color("text" if enabled else "text_dim")),
                anchor=Anchor.CENTER,
            ),
        )


def plate_rect(
    text: Measures,
    label: str,
    pos: tuple[float, float],
    text_style: TextStyle,
    style: Style,
) -> Rect:
    """Measure the plate behind `label`, so it reads on any background.

    `pos` and the anchor in `text_style` place the text as `text.draw` does.

    Returns:
        Rect: The text's area with a little padding around it.

    """
    width, height = text.measure(label, text_style.size)
    pad = style.px(PLATE_PAD)
    name = text_style.anchor.name
    x = pos[0] - width / 2
    if name.endswith("LEFT"):
        x = pos[0]
    elif name.endswith("RIGHT"):
        x = pos[0] - width
    y = pos[1] - height / 2
    if name.startswith("TOP"):
        y = pos[1]
    elif name.startswith("BOTTOM"):
        y = pos[1] - height
    return Rect(x - pad, y - pad / 2, width + 2 * pad, height + pad)


def draw_plate(batch: SpriteBatch, rect: Rect, style: Style) -> None:
    """Queue the dark rounded plate of a label (see `plate_rect`)."""
    batch.shape(
        (rect.x, rect.y, rect.w, rect.h),
        (0.0, 0.0, 0.0, PLATE_ALPHA),
        radius=style.px(PANEL_RADIUS) / 2,
    )


def draw_panel(batch: SpriteBatch, rect: Rect, style: Style) -> None:
    """Queue a translucent rounded panel with a thin border."""
    box = (rect.x, rect.y, rect.w, rect.h)
    radius = style.px(PANEL_RADIUS)
    batch.shape(box, rgba(style.color("panel")), radius=radius)
    batch.shape(
        box,
        rgba(style.color("button_border"), 0.6),
        radius=radius,
        border=style.px(PANEL_BORDER),
    )


def label_gap(
    text: Measures, style: Style, base: float = FIELD_LABEL_GAP
) -> float:
    """Space above a field for its label.

    Returns:
        float: Pixels: `base` at the GUI scale, or more where the label's
        text is taller than that, so it never rests on the field above.

    """
    height = text.measure("Mg", style.font(FIELD_LABEL_SIZE))[1]
    return max(style.px(base), height + 2 * style.px(FIELD_LABEL_OFFSET))


def button_at(
    button_id: str,
    label: str,
    pos: tuple[float, float],
    style: Style,
    align: Align = Align.CENTER,
) -> Button:
    """Create a standard sized button.

    Returns:
        Button: The button.

    """
    size = (style.px(style.button.width), style.button_height())
    return Button(button_id, label, aligned_rect(pos, size, align))


def button_rows(
    widths: Sequence[float], available: float, gap: float
) -> list[list[int]]:
    """Split a row of buttons into several if it is wider than `available`.

    Returns:
        list[list[int]]: The indices of the buttons in each row, in order.

    """
    rows: list[list[int]] = [[]]
    used = 0.0
    for index, width in enumerate(widths):
        needed = width if not rows[-1] else gap + width
        if rows[-1] and used + needed > available:
            rows.append([])
            needed = width
            used = 0.0
        rows[-1].append(index)
        used += needed
    return rows


class Measures(Protocol):
    """Anything that can measure text, like a `TextRenderer`."""

    def measure(self, text: str, size: int) -> tuple[int, int]:
        """Measure rendered text.

        Returns:
            tuple[int, int]: Width and height in pixels.

        """
        ...


class Justify(StrEnum):
    """Where a row of buttons sits in the room it has."""

    START = "start"
    CENTER = "center"
    END = "end"


@dataclass(frozen=True, slots=True)
class ButtonSpec:
    """A button to be placed by `button_row` or `button_stack`."""

    id: str
    label: str
    others: tuple[str, ...] = ()
    """Other labels the button will show, like a toggle's other value, so
    it is made wide enough for all of them and never changes size."""


def specs(entries: Iterable[tuple[str, str]]) -> list[ButtonSpec]:
    """Make plain specs from `(id, label)` pairs.

    Returns:
        list[ButtonSpec]: One spec for each pair.

    """
    return list(starmap(ButtonSpec, entries))


def fitted_width(
    text: Measures,
    labels: Iterable[str],
    style: Style,
    minimum: float | None = None,
) -> float:
    """Width of a button that shows the widest of `labels`, with padding.

    `minimum` defaults to the standard button width: labels that are
    shorter do not make buttons narrower than that. Like every size given
    to the layout functions, it is in pixels at the GUI scale in use.

    Returns:
        float: Whole pixels.

    """
    floor = style.px(style.button.width) if minimum is None else minimum
    size = style.font(style.button.font_size)
    widest = max((text.measure(label, size)[0] for label in labels), default=0)
    padding = max(
        style.px(BUTTON_LABEL_PADDING), math.ceil(2.5 * style.button_padding())
    )
    return max(floor, math.ceil(widest + 2 * padding))


def group_width(
    text: Measures,
    group: Sequence[ButtonSpec],
    style: Style,
    minimum: float | None = None,
) -> float:
    """Width that fits every button of a group, so they all line up.

    Returns:
        float: Whole pixels.

    """
    labels = [x for spec in group for x in (spec.label, *spec.others)]
    return fitted_width(text, labels, style, minimum)


@dataclass(frozen=True, slots=True)
class RowArea:
    """Room for a row of buttons, and how to fill it."""

    left: float
    top: float
    width: float
    justify: Justify = Justify.CENTER
    stretch: bool = False
    """Grow the buttons to fill each row, for a layout that wants that."""
    gap: float | None = None
    """Space between buttons; `GAP` at the GUI scale if `None`."""
    minimum: float | None = None
    """Least button width; the standard width if `None`."""
    height: float | None = None
    """Button height; the standard one if `None`."""


def button_row(
    group: Sequence[ButtonSpec],
    text: Measures,
    style: Style,
    area: RowArea,
) -> list[Button]:
    """Place buttons side by side in `area`.

    The buttons are as wide as the widest label needs, all alike. Those
    that do not fit in one row go on further rows, as evenly as possible.

    Returns:
        list[Button]: The buttons, in order.

    """
    count = len(group)
    if not count:
        return []
    high = style.button_height() if area.height is None else area.height
    gap = style.px(GAP) if area.gap is None else area.gap
    each = min(group_width(text, group, style, area.minimum), area.width)
    first = len(button_rows([each] * count, area.width, gap)[0])
    rows = math.ceil(count / first)
    per_row = math.ceil(count / rows)
    buttons: list[Button] = []
    for row in range(rows):
        chunk = group[row * per_row : (row + 1) * per_row]
        gaps = (len(chunk) - 1) * gap
        size = (area.width - gaps) / len(chunk) if area.stretch else each
        free = area.width - (len(chunk) * size + gaps)
        x = (
            area.left
            + {
                Justify.START: 0,
                Justify.CENTER: free / 2,
                Justify.END: free,
            }[area.justify]
        )
        y = area.top + row * (high + gap)
        for spec in chunk:
            rect = aligned_rect((x, y), (size, high))
            buttons.append(Button(spec.id, spec.label, rect))
            x += size + gap
    return buttons


@dataclass(frozen=True, slots=True)
class StackArea:
    """Where a column of buttons starts, and how far apart they are."""

    left: float
    top: float
    width: float | None = None
    """Button width; as wide as the widest label needs if `None`."""
    spacing: float | None = None
    """Distance from one button's top to the next's; the button height and
    a gap if `None`."""
    minimum: float | None = None
    """Least button width; the standard width if `None`."""
    height: float | None = None
    """Button height; the standard one if `None`."""


def button_stack(
    group: Sequence[ButtonSpec],
    text: Measures,
    style: Style,
    area: StackArea,
) -> list[Button]:
    """Place buttons one above the other, all alike.

    Returns:
        list[Button]: The buttons, top to bottom.

    """
    high = style.button_height() if area.height is None else area.height
    each = (
        group_width(text, group, style, area.minimum)
        if area.width is None
        else area.width
    )
    step = high + style.px(GAP) if area.spacing is None else area.spacing
    return [
        Button(
            spec.id,
            spec.label,
            aligned_rect((area.left, area.top + i * step), (each, high)),
        )
        for i, spec in enumerate(group)
    ]


def footer_buttons(
    group: Sequence[ButtonSpec],
    text: Measures,
    style: Style,
    screen_width: float,
    top: float,
) -> list[Button]:
    """Place the buttons under a panel: a centered row, alike in width.

    They wrap onto further rows in a window too narrow for one.

    Returns:
        list[Button]: The buttons, in order.

    """
    edge = style.px(style.outer_padding)
    area = RowArea(edge, top, screen_width - 2 * edge)
    return button_row(group, text, style, area)


def block_height(buttons: Sequence[Button]) -> float:
    """Height of the area some buttons cover.

    Returns:
        float: Pixels, 0 without buttons.

    """
    if not buttons:
        return 0.0
    return max(b.rect.bottom for b in buttons) - min(b.rect.y for b in buttons)


def hit_button(buttons: list[Button], pos: tuple[float, float]) -> str | None:
    """Id of the button under `pos`.

    Returns:
        str | None: The button id, if any.

    """
    for button in buttons:
        if button.contains(pos):
            return button.id
    return None


def wrap_to_width(
    text: TextRenderer, string: str, size: int, width: float
) -> list[str]:
    """Break a sentence into lines that are at most `width` pixels wide.

    Words wider than a line are cut.

    Returns:
        list[str]: At least one line.

    """
    lines: list[str] = []
    current = ""
    for word in string.split():
        while text.measure(word, size)[0] > width and len(word) > 1:
            fit = len(word) - 1
            while fit > 1 and text.measure(word[:fit], size)[0] > width:
                fit -= 1
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:fit])
            word = word[fit:]  # ruff: ignore[redefined-loop-name]
        joined = f"{current} {word}" if current else word
        if current and text.measure(joined, size)[0] > width:
            lines.append(current)
            current = word
        else:
            current = joined
    return [*lines, current]


STEAM_NAME_NOTE = "from Steam: change it in Steam"
"""Added to the label of a name field the Steam name fills."""


def lock_to_steam(field: TextField, app: App) -> None:
    """Show the Steam name in a player name field, which cannot change it.

    Does nothing without Steam.
    """
    if app.steam_name:
        field.text = app.steam_name
        field.locked = True
        field.label = f"{field.label}, {tr(STEAM_NAME_NOTE)}"


class TextField(TextEdit):
    """A one line text input with a label above it."""

    def __init__(
        self,
        id: str,  # ruff: ignore[builtin-argument-shadowing]
        label: str,
        rect: Rect,
        text: str = "",
        max_length: int = 64,
    ) -> None:
        """Make a field showing `text`."""
        super().__init__(text, max_length)
        self.id = id
        self.label = label
        self.rect = rect
        self.hovered = False
        """Whether the mouse is over the field; see `track_mouse`."""
        self.refused_at: float | None = None
        """When typing last lost characters to the length limit."""

    def type(self, chars: str) -> None:
        """Insert characters, noting when some do not fit."""
        before = len(self.text)
        replaced = len(self.selected_text())
        super().type(chars)
        wanted = sum(c.isprintable() for c in chars)
        if not self.locked and len(self.text) - before + replaced < wanted:
            self.refused_at = time.monotonic()

    def counter(self) -> str:
        """Tell how much of the length limit is typed, once it is near.

        Returns:
            str: Like "20/24"; empty while there is plenty of room.

        """
        used = len(self.text)
        if self.locked or used < self.max_length * FIELD_COUNTER_SHARE:
            return ""
        return f"{used}/{self.max_length}"

    def _draw_counter(
        self, batch: SpriteBatch, text: TextRenderer, style: Style
    ) -> None:
        """Queue the count above the field's right end.

        It is lit while typing is refused.
        """
        label = self.counter()
        if not label:
            return
        refused = (
            self.refused_at is not None
            and time.monotonic() - self.refused_at < FIELD_COUNTER_FLASH
        )
        r = self.rect
        text.draw(
            batch,
            label,
            (r.right, r.y - style.px(FIELD_LABEL_OFFSET)),
            TextStyle(
                size=style.font(FIELD_LABEL_SIZE),
                color=rgba(style.color("accent" if refused else "text_dim")),
                anchor=Anchor.BOTTOM_RIGHT,
            ),
        )

    def contains(self, pos: tuple[float, float]) -> bool:
        """Whether a screen position is on the field.

        Returns:
            bool: True if hovered.

        """
        return self.rect.contains_point(*pos)

    def track_mouse(self, pos: tuple[float, float]) -> None:
        """Light the field up if the mouse is over it when drawn."""
        self.hovered = self.contains(pos)

    def draw(
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        *,
        focused: bool,
        caret: bool,
    ) -> None:
        """Queue the field. `caret` shows the blinking text cursor.

        The field lights up like a button while `hovered` is set.
        """
        px = style.px
        r = self.rect
        box = (r.x, r.y, r.w, r.h)
        inner = "button_hover" if self.hovered else "button_inner"
        batch.shape(box, rgba(style.color(inner)), radius=px(4))
        batch.shape(
            box,
            rgba(style.color("accent" if focused else "button_border")),
            radius=px(4),
            # A thicker border as well as the accent colour: the focus must
            # not depend on telling two colours apart.
            border=px(
                style.button.border_width
                if focused
                else style.button.border_width / 2
            ),
        )
        size = style.font(FIELD_LABEL_SIZE)
        room = r.w
        if focused and (count := self.counter()):
            # The label gives way (with an ellipsis) to the count.
            room -= text.measure(count, size)[0] + px(FIELD_COUNTER_GAP)
        text.draw(
            batch,
            text.fit(self.label, size, room),
            (r.x, r.y - px(FIELD_LABEL_OFFSET)),
            TextStyle(
                size=size,
                color=rgba(style.color("text_dim")),
                anchor=Anchor.BOTTOM_LEFT,
            ),
        )
        if focused:
            self._draw_counter(batch, text, style)
        self._draw_text(batch, text, style, focused=focused, caret=caret)

    def _draw_text(
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        *,
        focused: bool,
        caret: bool,
    ) -> None:
        """Queue the typed text, its selection and the text cursor."""
        px = style.px
        size = style.font(style.button.font_size)
        r = self.rect
        padding = px(FIELD_PADDING)
        left = r.x + padding
        first, shown = self.visible(text, size, r.w - 2 * padding)
        last = first + len(shown)
        start, end = (min(max(edge, first), last) for edge in self.selection)
        if focused and start != end:
            x0 = left + (
                text.measure(self.text[first:start], size)[0]
                if start > first
                else 0
            )
            x1 = left + text.measure(self.text[first:end], size)[0]
            batch.shape(
                (x0, r.y + px(4), x1 - x0, r.h - px(8)),
                rgba(style.color("accent"), 0.4),
            )
        text.draw(
            batch,
            shown,
            (left, r.center[1]),
            TextStyle(
                size=size,
                color=rgba(style.color("text")),
                anchor=Anchor.MIDDLE_LEFT,
            ),
        )
        if focused and caret:
            behind = self.text[first : min(max(self.caret, first), last)]
            x = left + (text.measure(behind, size)[0] if behind else 0)
            batch.shape(
                (x, r.y + px(5), px(2), r.h - px(10)),
                rgba(style.color("text")),
            )

    def click(
        self, pos: tuple[float, float], text: TextRenderer, style: Style
    ) -> None:
        """Put the caret between the characters nearest a click.

        Does nothing to the text, and drops any selection.
        """
        size = style.font(style.button.font_size)
        padding = style.px(FIELD_PADDING)
        r = self.rect
        first, shown = self.visible(text, size, r.w - 2 * padding)
        x = pos[0] - (r.x + padding)
        index = 0
        edge = 0.0
        for count in range(1, len(shown) + 1):
            width = text.measure(shown[:count], size)[0]
            if x < (edge + width) / 2:
                break
            index, edge = count, width
        self.move(first + index, select=False)

    def visible(
        self, text: TextRenderer, size: int, room: float
    ) -> tuple[int, str]:
        """Find the part of the text that fits the field, with the caret in it.

        Returns:
            tuple[int, str]: Index of the first shown character, and the
            text shown from there.

        """
        return visible_part(text, self.text, self.caret, size, room)


def visible_part(
    renderer: TextRenderer, text: str, caret: int, size: int, room: float
) -> tuple[int, str]:
    """Find the part of a line that fits `room` pixels, with the caret in it.

    Returns:
        tuple[int, str]: Index of the first shown character, and the
        text shown from there.

    """
    if renderer.measure(text, size)[0] <= room:
        return 0, text
    first = 0
    while (
        first < caret and renderer.measure(text[first:caret], size)[0] > room
    ):
        first += 1
    shown = text[first:]
    while shown and renderer.measure(shown, size)[0] > room:
        shown = shown[:-1]
    return first, shown


SLOT_PIXELS = 12
"""Width of a slot's inside, in UI pixels."""


@dataclass(frozen=True, slots=True)
class InventoryLayout:
    """Where each inventory slot is drawn on screen."""

    columns: int
    slot_count: int
    slot_size: float
    """Inner size of a slot."""
    padding: float
    """Gap between slots."""
    border: float
    origin: tuple[float, float]
    """Top left of the first slot's inner area."""
    cells: tuple[tuple[float, float], ...] = ()
    """Where each slot goes, in slot steps from `origin` as (column, row),
    instead of a plain grid."""
    rows_shown: int = 0
    """Rows of a plain grid that are visible, scrolled by whole rows; 0
    shows them all. The pinned rows count among them."""
    scroll: int = 0
    """Rows of a plain grid scrolled past, not counting the pinned ones."""
    pinned: int = 0
    """Rows at the top of a scrolled grid that stay where they are: the
    hotbar of a bag that shows only some of its rows."""
    unit: float = 1.0
    """Size of a UI pixel: every slot sits on a whole one."""

    @classmethod
    def create(
        cls,
        columns: int,
        slot_count: int,
        style: Style,
        unit: float = 1.0,
        room: float | None = None,
    ) -> InventoryLayout:
        """Layout for the GUI scale, in whole UI pixels of `unit`.

        A slot is `SLOT_PIXELS` UI pixels wide. The slots, their borders
        and the gaps between them are whole pixels, with a gap of at least
        one pixel, so no two boxes touch and the borders stay crisp at
        every GUI scale and window height.

        With `room` (the width the first row has to fit, margins
        included), the gaps shrink to the least that keeps the slots
        apart when the row is wider than that.

        Returns:
            InventoryLayout: The layout.

        """
        cells = max(1, round(style.slot.border_width / unit))
        border = cells * unit
        step = max(1, round(style.slot.padding / unit))
        # A gap between the border boxes of at least one pixel.
        padding = max(step, 2 * cells + 1) * unit
        slot = SLOT_PIXELS * unit
        origin = round(style.outer_padding / unit) * unit
        if room is not None:
            row = min(columns, HOTBAR_SIZE, slot_count)
            width = row * slot + (row - 1) * padding + 2 * origin
            if width > room:
                padding = (2 * cells + 1) * unit
        return cls(
            columns=columns,
            slot_count=slot_count,
            slot_size=slot,
            padding=padding,
            border=border,
            origin=(origin, origin),
            unit=unit,
        )

    def snap(self, value: float) -> float:
        """Round a position to a whole UI pixel.

        Returns:
            float: The nearest multiple of `unit`.

        """
        return round(value / self.unit) * self.unit

    @property
    def rows(self) -> int:
        """Rows a plain grid needs for every slot."""
        return -(-self.slot_count // self.columns)

    @property
    def max_scroll(self) -> int:
        """Largest useful number of rows scrolled past."""
        if self.rows_shown <= 0:
            return 0
        return max(0, self.rows - self.rows_shown)

    def shown(self, *, hotbar_only: bool) -> Sequence[int]:
        """List the visible slots.

        Returns:
            Sequence[int]: The slots drawn, which are all of them unless the
            grid scrolls.

        """
        count = (
            min(HOTBAR_SIZE, self.slot_count)
            if hotbar_only
            else self.slot_count
        )
        if self.rows_shown <= 0 or self.cells:
            return range(count)
        fixed = min(self.pinned * self.columns, count)
        first = (self.pinned + self.scroll) * self.columns
        last = min(
            first + (self.rows_shown - self.pinned) * self.columns, count
        )
        if not fixed:
            return range(first, last)
        if self.scroll == 0:
            return range(last)
        return [*range(fixed), *range(first, last)]

    def slot_rect(self, index: int) -> Rect:
        """Inner rectangle of a slot.

        Returns:
            Rect: Screen rectangle.

        """
        step = self.slot_size + self.padding
        if self.cells:
            column, row = self.cells[index]
        else:
            column, row = index % self.columns, index // self.columns
            if row >= self.pinned:
                row -= self.scroll
        return Rect(
            self.snap(self.origin[0]) + self.snap(column * step),
            self.snap(self.origin[1]) + self.snap(row * step),
            self.slot_size,
            self.slot_size,
        )

    def slot_at(
        self, pos: tuple[float, float], *, hotbar_only: bool
    ) -> int | None:
        """Slot under `pos`, or the nearest one in a gap between slots.

        Returns:
            int | None: Slot index, if any.

        """
        reach = self.reach
        for index in self.shown(hotbar_only=hotbar_only):
            if self.slot_rect(index).inflated(reach).contains_point(*pos):
                return index
        return None

    @property
    def reach(self) -> float:
        """How far around its inside a slot takes clicks.

        Its border, and half the gap to the next slot, so a click between
        two slots goes to the nearer one.
        """
        return max(self.border, self.padding / 2)

    def bounds(self, *, hotbar_only: bool) -> Rect:
        """Area covered by the visible slots, borders included.

        Returns:
            Rect: Screen rectangle.

        """
        shown = self.shown(hotbar_only=hotbar_only)
        if self.cells:
            rects = [self.slot_rect(i) for i in shown]
            left = min(r.x for r in rects)
            top = min(r.y for r in rects)
            return Rect(
                left - self.border,
                top - self.border,
                max(r.right for r in rects) - left + 2 * self.border,
                max(r.bottom for r in rects) - top + 2 * self.border,
            )
        first = self.slot_rect(shown[0])
        last = self.slot_rect(shown[-1])
        right = self.slot_rect(shown[0] + min(self.columns, len(shown)) - 1)
        return Rect(
            first.x - self.border,
            first.y - self.border,
            right.right - first.x + 2 * self.border,
            last.bottom - first.y + 2 * self.border,
        )


@dataclass(frozen=True, slots=True)
class CraftingLayout:
    """Where the crafting grid and its result are drawn.

    They sit under the slots, the grid left of an arrow and the result.
    """

    inventory: InventoryLayout
    side: int
    """Slots along one side of the grid."""

    @property
    def _step(self) -> float:
        return self.inventory.slot_size + self.inventory.padding

    def _px(self, size: float) -> float:
        """Scale a size meant for the 100% GUI scale to the slots' scale.

        Returns:
            float: Whole UI pixels.

        """
        return self.inventory.snap(
            size * self.inventory.unit / GUI_PIXELS_AT_ONE
        )

    @property
    def _pad(self) -> float:
        """Space between the panel's frame and the slots."""
        return self._px(PANEL_PAD)

    @property
    def title(self) -> float:
        """Height of the title strip at the top of the panel."""
        return self._px(PANEL_TITLE)

    @property
    def _top(self) -> float:
        slots = self.inventory.bounds(hotbar_only=False)
        return (
            slots.bottom
            + self._px(CRAFTING_GAP)
            + self.inventory.border
            + self._pad
            + self.title
        )

    def slot_rect(self, index: int) -> Rect:
        """Inner rectangle of a grid slot.

        Returns:
            Rect: Screen rectangle.

        """
        row, column = divmod(index, self.side)
        size = self.inventory.slot_size
        layout = self.inventory
        return Rect(
            layout.snap(layout.origin[0] + self._pad)
            + layout.snap(column * self._step),
            layout.snap(self._top) + layout.snap(row * self._step),
            size,
            size,
        )

    @property
    def result_rect(self) -> Rect:
        """Inner rectangle of the result slot."""
        layout = self.inventory
        size = layout.slot_size
        return Rect(
            layout.snap(layout.origin[0] + self._pad)
            + layout.snap((self.side + 1) * self._step),
            layout.snap(self._top)
            + layout.snap((self.side - 1) * self._step / 2),
            size,
            size,
        )

    @property
    def arrow_center(self) -> tuple[float, float]:
        """Middle of the space between the grid and the result."""
        left = self.slot_rect(self.side - 1).right
        return ((left + self.result_rect.x) / 2, self.result_rect.center[1])

    def arrow_rect(self, art: tuple[int, int], pixel: float) -> Rect:
        """Place the arrow with each art pixel as one whole UI pixel.

        Returns:
            Rect: Its box, snapped to the UI pixel grid.

        """
        cell = max(1, round(pixel))
        width, height = art[0] * cell, art[1] * cell
        x, y = self.arrow_center
        return Rect(round(x - width / 2), round(y - height / 2), width, height)

    def slot_at(self, pos: tuple[float, float]) -> int | None:
        """Grid slot under `pos`, or the nearest one in a gap.

        Returns:
            int | None: Slot index, if any.

        """
        reach = self.inventory.reach
        for index in range(self.side**2):
            if self.slot_rect(index).inflated(reach).contains_point(*pos):
                return index
        return None

    def on_result(self, pos: tuple[float, float]) -> bool:
        """Whether `pos` is on the result slot.

        Returns:
            bool: True over its border box.

        """
        box = self.result_rect.inflated(self.inventory.border)
        return box.contains_point(*pos)

    def bounds(self) -> Rect:
        """Area of the framed panel: grid, arrow, result and its title.

        Returns:
            Rect: Screen rectangle.

        """
        border = self.inventory.border
        pad, title = self._pad, self.title
        first = self.slot_rect(0)
        last = self.slot_rect(self.side**2 - 1)
        return Rect(
            first.x - border - pad,
            first.y - border - pad - title,
            self.result_rect.right - first.x + 2 * (border + pad),
            last.bottom - first.y + 2 * (border + pad) + title,
        )


@dataclass(frozen=True, slots=True)
class GridLayout:
    """A grid of square cells, scrolled vertically by whole rows."""

    count: int
    columns: int
    visible_rows: int
    origin: tuple[float, float]
    """Top left of the first visible cell."""
    cell: float
    gap: float

    @property
    def rows(self) -> int:
        """Rows needed for every cell."""
        return -(-self.count // self.columns)

    @property
    def max_scroll(self) -> int:
        """Largest useful number of rows scrolled past."""
        return max(0, self.rows - self.visible_rows)

    @property
    def area(self) -> Rect:
        """Screen rectangle of the visible cells."""
        step = self.cell + self.gap
        shown = min(self.rows, self.visible_rows)
        return Rect(
            *self.origin,
            self.columns * step - self.gap,
            max(shown * step - self.gap, 0),
        )

    def clamp_scroll(self, scroll: int) -> int:
        """Limit a scroll offset to the content.

        Returns:
            int: Rows in [0, max_scroll].

        """
        return min(max(scroll, 0), self.max_scroll)

    def scroll_to(self, index: int, scroll: int) -> int:
        """Scroll as little as needed to show a cell.

        Returns:
            int: The new scroll offset.

        """
        row = index // self.columns
        lowest = row - self.visible_rows + 1
        return self.clamp_scroll(min(max(scroll, lowest), row))

    def visible(self, scroll: int) -> range:
        """Cells shown at a scroll offset.

        Returns:
            range: Their indices.

        """
        first = scroll * self.columns
        last = (scroll + self.visible_rows) * self.columns
        return range(first, min(last, self.count))

    def cell_rect(self, index: int, scroll: int) -> Rect:
        """Screen rectangle of a cell.

        Returns:
            Rect: The cell, which may be outside the visible area.

        """
        row, column = divmod(index, self.columns)
        step = self.cell + self.gap
        return Rect(
            self.origin[0] + column * step,
            self.origin[1] + (row - scroll) * step,
            self.cell,
            self.cell,
        )

    def cell_at(self, pos: tuple[float, float], scroll: int) -> int | None:
        """Visible cell under a screen position.

        Returns:
            int | None: Its index, if any.

        """
        for index in self.visible(scroll):
            box = self.cell_rect(index, scroll).inflated(self.gap / 2)
            if box.contains_point(*pos):
                return index
        return None


@dataclass(frozen=True, slots=True)
class TableLayout:
    """A vertically scrolling table: a label column and button columns.

    Only rows lying completely inside `area` are visible.
    """

    rows: int
    area: Rect
    """Visible part of the table on screen."""
    row_height: float
    label_width: float
    cell_width: float
    columns: int = 2
    gap: float = TABLE_GAP
    padding: float = GAP / 2
    """Vertical space between a row's edge and its buttons."""
    stacked: bool = False
    """Each label sits above its buttons, in the top half of a row twice as
    tall as the buttons, instead of beside them."""
    short_rows: frozenset[int] = frozenset()
    """Rows only `short_height` tall (headings, which have no buttons)."""
    short_height: float = 0.0

    @property
    def label_room(self) -> float:
        """Width a label may take: its column, or the table if stacked."""
        return self.area.w if self.stacked else self.label_width

    @classmethod
    def centered(  # ruff: ignore[too-many-arguments]
        cls,
        rows: int,
        screen: tuple[float, float],
        top: float,
        bottom: float,
        row_height: float = TABLE_ROW_HEIGHT,
        *,
        scale: float = 1.0,
    ) -> TableLayout:
        """Lay out a table with the default column widths.

        It is centered horizontally and fills `top` to `bottom`. The
        columns are `scale` times as wide as at the 100% GUI scale, and
        `row_height` is taken as already scaled.

        Returns:
            TableLayout: The layout.

        """
        width = round(TABLE_WIDTH * scale)
        left = (screen[0] - width) / 2
        area = Rect(left, top, width, max(bottom - top, 0))
        return cls.placed(rows, area, row_height, scale=scale)

    @classmethod
    def placed(
        cls,
        rows: int,
        area: Rect,
        row_height: float = TABLE_ROW_HEIGHT,
        *,
        scale: float = 1.0,
    ) -> TableLayout:
        """Lay out a table with the default button columns in `area`.

        An area narrower than `TABLE_WIDTH` (at `scale`) gets a narrower
        label column.

        Returns:
            TableLayout: The layout.

        """
        cell = round(TABLE_CELL_WIDTH * scale)
        gap = round(TABLE_GAP * scale)
        return cls(
            rows=rows,
            area=area,
            row_height=row_height,
            label_width=area.w - TABLE_COLUMNS * (cell + gap),
            cell_width=cell,
            columns=TABLE_COLUMNS,
            gap=gap,
            padding=round(GAP / 2 * scale),
        )

    def extent(self, row: int) -> float:
        """Height of a row.

        Returns:
            float: Pixels.

        """
        return self.short_height if row in self.short_rows else self.row_height

    def offset(self, row: int) -> float:
        """Distance of a row's top edge from the top of the whole table.

        Returns:
            float: Pixels, at scroll 0.

        """
        fewer = sum(1 for r in self.short_rows if r < row)
        return row * self.row_height - fewer * (
            self.row_height - self.short_height
        )

    @property
    def content_height(self) -> float:
        """Height of all the rows together."""
        return self.offset(self.rows)

    @property
    def max_scroll(self) -> float:
        """Largest useful scroll offset."""
        return max(0.0, self.content_height - self.area.h)

    def clamp_scroll(self, scroll: float) -> float:
        """Limit a scroll offset to the content.

        Returns:
            float: Offset in [0, max_scroll].

        """
        return min(max(scroll, 0.0), self.max_scroll)

    def row_top(self, row: int, scroll: float) -> float:
        """Screen y of a row's top edge.

        Returns:
            float: Screen y.

        """
        return self.area.y + self.offset(row) - scroll

    def is_visible(self, row: int, scroll: float) -> bool:
        """Whether a row is completely inside the visible area.

        Returns:
            bool: True if it is drawn.

        """
        top = self.row_top(row, scroll)
        return (
            0 <= row < self.rows
            and top >= self.area.top
            and top + self.extent(row) <= self.area.bottom + 1e-6
        )

    def label_anchor(self, row: int, scroll: float) -> tuple[float, float]:
        """Left middle point of a row's label.

        Returns:
            tuple[float, float]: Screen position.

        """
        shown = 4 if self.stacked else 2
        middle = (
            self.short_height / 2
            if row in self.short_rows
            else self.row_height / shown
        )
        return (self.area.x, self.row_top(row, scroll) + middle)

    def cell_rect(self, row: int, column: int, scroll: float) -> Rect:
        """Button rectangle of a cell.

        Returns:
            Rect: Screen rectangle.

        """
        x = (
            self.area.x
            + self.label_width
            + column * (self.cell_width + self.gap)
            + self.gap
        )
        top = self.row_top(row, scroll) + self.padding
        height = self.row_height - 2 * self.padding
        if self.stacked:
            top += self.row_height / 2 - self.padding
            height = self.row_height / 2 - self.padding
        return Rect(x, top, self.cell_width, height)

    def span_rect(self, row: int, scroll: float) -> Rect:
        """Rectangle covering every button column of a row.

        Returns:
            Rect: Screen rectangle.

        """
        first = self.cell_rect(row, 0, scroll)
        last = self.cell_rect(row, self.columns - 1, scroll)
        return Rect(first.x, first.y, last.right - first.x, first.h)

    def _row_under(self, y: float) -> int:
        """Row at a distance from the top of the whole table.

        Returns:
            int: Row index; past the last row if `y` is below them all.

        """
        if not self.short_rows:
            return int(y // self.row_height)
        return sum(1 for row in range(self.rows) if self.offset(row + 1) <= y)

    def row_at(self, pos: tuple[float, float], scroll: float) -> int | None:
        """Visible row under a screen position.

        Returns:
            int | None: Row index, if any.

        """
        if not self.area.contains_point(*pos):
            return None
        row = self._row_under(pos[1] - self.area.y + scroll)
        return row if self.is_visible(row, scroll) else None

    def cell_at(
        self, pos: tuple[float, float], scroll: float
    ) -> tuple[int, int] | None:
        """Visible cell under a screen position.

        Returns:
            tuple[int, int] | None: `(row, column)`, if any.

        """
        if not self.area.contains_point(*pos):
            return None
        row = self._row_under(pos[1] - self.area.y + scroll)
        if not self.is_visible(row, scroll):
            return None
        for column in range(self.columns):
            if self.cell_rect(row, column, scroll).contains_point(*pos):
                return (row, column)
        return None
