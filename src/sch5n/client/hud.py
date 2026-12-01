# Copyright (c) 2026 Schunche
"""Heads-up display: hotbar, inventory and the item held by the cursor."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from sch5n.client.assets import whole_factor
from sch5n.client.hud_layout import (
    BUBBLE_GAP,
    BUBBLE_SIZE,
    BUBBLES,
    EFFECT_SPACE,
    GAP,
    factor,
    scaled,
)
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.ui import GAME_PANEL_ALPHA, PANEL_PAD, PANEL_TITLE
from sch5n.game.effects import format_duration
from sch5n.game.inventory import HOTBAR_SIZE
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sch5n.client.assets import ClientAssets
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.render.text import TextRenderer
    from sch5n.client.style import Style
    from sch5n.client.ui import CraftingLayout, InventoryLayout
    from sch5n.game.content import ItemDef
    from sch5n.game.inventory import Inventory, ItemStack


TOOLTIP_PADDING = 10
MAX_STATION_ROWS = 6
"""Stations named beside the crafting result; more would not fit."""
TOOLTIP_GAP = 4
"""Pixels between tooltip lines."""
TOOLTIP_OFFSET = (18, 18)
"""Where the tooltip sits relative to the mouse."""
TOOLTIP_TITLE_SIZE = 16
TOOLTIP_TEXT_SIZE = 14
TOOLTIP_RADIUS = 6


OUTLINE = (
    (-1, -1),
    (0, -1),
    (1, -1),
    (-1, 0),
    (1, 0),
    (-1, 1),
    (0, 1),
    (1, 1),
)
"""Offsets, in outline steps, of the dark copies behind a stack size."""
OUTLINE_COLOR = (24, 18, 32)


class LineKind(StrEnum):
    """How a tooltip line looks."""

    TITLE = "title"
    TEXT = "text"
    STAT = "stat"


@dataclass(frozen=True, slots=True)
class TooltipLine:
    """One line of an item tooltip."""

    text: str
    kind: LineKind = LineKind.TEXT


def item_tooltip(stack: ItemStack, tick_rate: int) -> list[TooltipLine]:
    """Describe a hovered item: name, description and what it does.

    Returns:
        list[TooltipLine]: The lines, title first.

    """
    item = stack.item
    spec = item.spec
    lines = [TooltipLine(stack.display_name, LineKind.TITLE)]
    if spec.description:
        lines.append(TooltipLine(spec.description))
    lines.extend(
        TooltipLine(f"{kind.capitalize()} power {power}", LineKind.STAT)
        for kind, power in spec.tool_power.items()
    )
    if item.is_tool:
        seconds = spec.use_time / tick_rate
        lines.append(TooltipLine(f"Swings in {seconds:.2f} s", LineKind.STAT))
    if item.is_tool and spec.damage:
        lines.append(TooltipLine(f"Damage {spec.damage}", LineKind.STAT))
    if spec.ammo:
        lines.append(
            TooltipLine(
                f"Shoots {_plural(spec.ammo)} for {spec.shot_damage} damage",
                LineKind.STAT,
            )
        )
    if spec.uses is not None:
        left = max(0, spec.uses - stack.wear)
        lines.append(
            TooltipLine(f"Durability {left}/{spec.uses}", LineKind.STAT)
        )
    if spec.defense:
        lines.append(TooltipLine(f"Defense {spec.defense}", LineKind.STAT))
    if spec.food:
        lines.append(
            TooltipLine(f"Restores {spec.food} hunger", LineKind.STAT)
        )
    if spec.effect is not None:
        strength = (
            f" {spec.effect_strength}" if spec.effect_strength > 1 else ""
        )
        lines.append(
            TooltipLine(
                f"{spec.effect.label}{strength} for "
                f"{format_duration(spec.effect_seconds)}",
                LineKind.STAT,
            )
        )
    if item.is_stackable:
        lines.append(
            TooltipLine(f"Stacks up to {spec.max_stack}", LineKind.STAT)
        )
    return lines


EFFECT_PLATE_ALPHA = 0.35
"""Opacity of the dark plate behind an effect, for reading it on the sky."""
EFFECT_LABEL_SIZE = 12
"""Font size of an effect's time left, at the 100% scale."""


UNCOUNTABLE = ("gravel",)
"""Ammunition names that take no plural s."""


def _plural(name: str) -> str:
    return name if name in UNCOUNTABLE else f"{name}s"


def tooltip_rect(
    size: tuple[float, float],
    mouse: tuple[float, float],
    screen: tuple[float, float],
) -> Rect:
    """Place a tooltip of `size` next to the mouse, inside the screen.

    It flips to the other side of the mouse where it would not fit.

    Returns:
        Rect: The tooltip's rectangle.

    """
    w, h = size
    x, y = mouse[0] + TOOLTIP_OFFSET[0], mouse[1] + TOOLTIP_OFFSET[1]
    if x + w > screen[0]:
        x = mouse[0] - TOOLTIP_OFFSET[0] - w
    if y + h > screen[1]:
        y = mouse[1] - TOOLTIP_OFFSET[1] - h
    return Rect(max(0.0, x), max(0.0, y), w, h)


VITAL_COLORS = {"health": (214, 64, 64), "hunger": (222, 148, 56)}
BAR_NUMBER_SIZE = 12
"""Font size of the number on a bar, at the 100% scale."""
BAR_RADIUS = 3
BREATH_COLOR = (170, 215, 250)
BOSS_COLOR = (200, 50, 60)
BOSS_NAME_SIZE = 16
BOSS_BAR = 12
"""Height of the boss bar's fill at the 100% scale."""
BOSS_FRAME = 2
BOSS_NAME_GAP = 4


def draw_vitals(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    batch: SpriteBatch,
    text: TextRenderer,
    style: Style,
    area: Rect,
    health: tuple[int, int],
    hunger: tuple[int, int],
    unit: float,
) -> None:
    """Draw two bars side by side in `area`, health left and hunger right.

    `health` and `hunger` are current and maximum values; each bar shows
    its number.
    """
    gap = scaled(GAP, unit)
    width = (area.w - gap) / 2
    for index, (name, (value, top)) in enumerate((
        ("health", health),
        ("hunger", hunger),
    )):
        x = area.x + index * (width + gap)
        box = (x, area.y, width, area.h)
        batch.shape(
            box, rgba(style.color("button_inner"), 0.8), radius=BAR_RADIUS
        )
        fill = width * max(0, min(value, top)) / max(1, top)
        if fill > 0:
            batch.shape(
                (x, area.y, fill, area.h),
                rgba(VITAL_COLORS[name]),
                radius=BAR_RADIUS,
            )
        batch.shape(
            box,
            rgba(style.color("button_border")),
            radius=BAR_RADIUS,
            border=1.5,
        )
        text.draw(
            batch,
            f"{value}",
            (x + width / 2, area.y + area.h / 2),
            TextStyle(
                size=scaled(BAR_NUMBER_SIZE, unit),
                color=rgba(style.color("text")),
                anchor=Anchor.CENTER,
            ),
        )


def draw_breath(
    batch: SpriteBatch, area: Rect, share: float, unit: float
) -> None:
    """Draw a row of bubbles, a `share` of them lit, in `area`."""
    lit = math.ceil(BUBBLES * share)
    size = scaled(BUBBLE_SIZE, unit)
    step = size + scaled(BUBBLE_GAP, unit)
    for index in range(BUBBLES):
        batch.shape(
            (area.x + index * step, area.y, size, size),
            rgba(BREATH_COLOR, 0.9 if index < lit else 0.15),
            radius=size / 2,
            pixel=0,
        )


def draw_boss(
    batch: SpriteBatch,
    text: TextRenderer,
    placed: tuple[Rect, float],
    boss: tuple[str, float],
) -> None:
    """Draw the boss's name with its health bar under it.

    `placed` is the area and the UI pixel, `boss` the name and the share of
    its health left.
    """
    area, unit = placed
    name, share = boss
    bar = scaled(BOSS_BAR, unit)
    top = area.bottom - bar - 2 * BOSS_FRAME
    text.draw(
        batch,
        name,
        (area.center[0], top - scaled(BOSS_NAME_GAP, unit)),
        TextStyle(
            size=scaled(BOSS_NAME_SIZE, unit), anchor=Anchor.BOTTOM_CENTER
        ),
    )
    batch.shape(
        (area.x, top, area.w, bar + 2 * BOSS_FRAME), rgba((0, 0, 0), 0.7)
    )
    batch.shape(
        (
            area.x + BOSS_FRAME,
            top + BOSS_FRAME,
            (area.w - 2 * BOSS_FRAME) * share,
            bar,
        ),
        rgba(BOSS_COLOR),
    )


@dataclass(frozen=True, slots=True)
class SlotLook:
    """How a slot box is drawn."""

    hovered: bool = False
    selected: bool = False
    alpha: float = 1.0
    """Opacity of its fill."""
    hint: str | None = None
    """Name of a silhouette (`assets.SLOT_HINTS`) shown dimmed while the slot
    is empty, saying what belongs there."""


PLAIN_SLOT = SlotLook()
HINT_ALPHA = 0.18
"""Opacity of the silhouette in an empty slot."""


WEAR_COLORS = (
    (0.5, (96, 192, 84)),
    (0.25, (222, 196, 64)),
    (0.0, (214, 64, 64)),
)
"""Least share of a tool's life left for its bar to be that colour."""
WEAR_BACK = (20, 20, 24)


def wear_bar(
    uses: int | None, wear: int
) -> tuple[float, tuple[int, int, int]] | None:
    """Work out the durability bar of a worn tool.

    Returns:
        tuple[float, tuple[int, int, int]] | None: Share of life left and
        the bar colour, or `None` for a tool that is new or never wears.

    """
    if uses is None or wear <= 0:
        return None
    left = max(0.0, 1.0 - wear / uses)
    color = next(c for floor, c in WEAR_COLORS if left >= floor)
    return left, color


class Hud:
    """Draws the inventory GUI."""

    def __init__(
        self,
        assets: ClientAssets,
        text: TextRenderer,
        style: Style,
        slot: float,
    ) -> None:
        """Create the HUD renderer for slots `slot` pixels wide."""
        self.assets = assets
        self.text = text
        self.style = style
        self.slot = slot

    def draw_stack(
        self, batch: SpriteBatch, stack: ItemStack, center: tuple[float, float]
    ) -> None:
        """Draw an item icon with its amount, centered at `center`."""
        size = self.slot * 2 / 3
        x, y = round(center[0] - size / 2), round(center[1] - size / 2)
        region = self.assets.slot_icon(stack.item, round(self.slot))
        w, h = region.width, region.height
        batch.sprite(
            self.assets.atlas,
            (round(center[0] - w / 2), round(center[1] - h / 2), w, h),
            region,
        )
        if stack.amount > 1:
            self._draw_amount(batch, str(stack.amount), (x + size, y + size))
        bar = wear_bar(stack.item.spec.uses, stack.wear)
        if bar is not None:
            left, color = bar
            height = max(2.0, batch.ui_pixel)
            width = size * 0.8
            bx, by = x + size * 0.1, y + size - height
            batch.shape((bx, by, width, height), rgba(WEAR_BACK))
            batch.shape((bx, by, width * left, height), rgba(color))

    def draw_effects(
        self,
        batch: SpriteBatch,
        chips: Sequence[tuple[Rect, str, int]],
        unit: float,
    ) -> None:
        """Draw effect icons, each with its time left beside it.

        `chips` lists where each goes, the effect's name and the seconds it
        has left.
        """
        for area, name, seconds in chips:
            batch.shape(
                (area.x - 2, area.y - 1, area.w + 4, area.h + 2),
                (0.0, 0.0, 0.0, EFFECT_PLATE_ALPHA),
                radius=3,
            )
            batch.sprite(
                self.assets.atlas,
                (area.x, area.y, area.h, area.h),
                self.assets.effects[name],
            )
            self.text.draw(
                batch,
                format_duration(seconds),
                (
                    area.x + area.h + scaled(EFFECT_SPACE, unit),
                    area.y + area.h / 2,
                ),
                TextStyle(
                    size=scaled(EFFECT_LABEL_SIZE, unit),
                    color=rgba(self.style.color("text")),
                    anchor=Anchor.MIDDLE_LEFT,
                ),
            )

    def _draw_amount(
        self, batch: SpriteBatch, amount: str, corner: tuple[float, float]
    ) -> None:
        """Write a stack size with a dark outline, so it reads on any icon."""
        step = max(1, round(batch.ui_pixel / 2))
        size = self.style.font(self.style.slot.amount_font_size)
        for dx, dy in OUTLINE:
            self.text.draw(
                batch,
                amount,
                (corner[0] + dx * step, corner[1] + dy * step),
                TextStyle(
                    size=size,
                    color=rgba(OUTLINE_COLOR),
                    anchor=Anchor.BOTTOM_RIGHT,
                ),
            )
        self.text.draw(
            batch,
            amount,
            corner,
            TextStyle(
                size=size,
                color=rgba(self.style.color("text")),
                anchor=Anchor.BOTTOM_RIGHT,
            ),
        )

    def draw_inventory(
        self,
        batch: SpriteBatch,
        layout: InventoryLayout,
        inventory: Inventory,
        mouse: tuple[float, float],
        *,
        full: bool,
    ) -> None:
        """Draw the hotbar, or every slot when `full`."""
        style = self.style
        hovered = layout.slot_at(mouse, hotbar_only=not full)
        alpha = 1.0 if full else style.slot.alpha / 255
        count = len(inventory) if full else HOTBAR_SIZE
        for index in range(count):
            self.draw_slot(
                batch,
                layout.slot_rect(index),
                inventory[index],
                layout.border,
                SlotLook(index == hovered, index == inventory.selected, alpha),
            )

    def draw_held_name(
        self,
        batch: SpriteBatch,
        inventory: Inventory,
        where: tuple[Rect, int],
    ) -> None:
        """Write the name of the held item under the hotbar.

        `where` is the area and the font size.
        """
        held = inventory[inventory.selected]
        if held is not None:
            area, size = where
            self.text.draw_shadowed(
                batch,
                held.display_name,
                (area.x, area.y),
                TextStyle(size=size, color=rgba(self.style.color("text"))),
            )

    def draw_slot(
        self,
        batch: SpriteBatch,
        inner: Rect,
        stack: ItemStack | None,
        border_width: float,
        look: SlotLook = PLAIN_SLOT,
    ) -> None:
        """Draw one slot box and what is in it."""
        style = self.style
        border = inner.inflated(border_width)
        fill = "button_hover" if look.hovered else "button_inner"
        # Fill the whole box, border included, like a button: filling only
        # the inside leaves a see-through row when the pixel UI snaps the
        # fill and the outline to different pixels.
        batch.clean_shape(
            (border.x, border.y, border.w, border.h),
            rgba(style.color(fill), look.alpha),
            radius=style.button.border_radius,
        )
        edge = "accent" if look.selected else "button_border"
        batch.clean_shape(
            (border.x, border.y, border.w, border.h),
            rgba(style.color(edge)),
            radius=style.button.border_radius,
            border=border_width,
        )
        if stack is not None:
            self.draw_stack(batch, stack, inner.center)
        elif look.hint is not None:
            self._draw_hint(batch, look.hint, inner.center)

    def _draw_hint(
        self, batch: SpriteBatch, hint: str, center: tuple[float, float]
    ) -> None:
        """Draw the faint silhouette of what belongs in an empty slot."""
        region = self.assets.slot_hints[hint]
        factor = whole_factor(round(self.slot), region.width)
        w, h = region.width * factor, region.height * factor
        batch.sprite(
            self.assets.atlas,
            (round(center[0] - w / 2), round(center[1] - h / 2), w, h),
            region,
            rgba(self.style.color("text"), HINT_ALPHA),
        )

    def draw_panel(self, batch: SpriteBatch, rect: Rect, title: str) -> None:
        """Frame an area on its own, with a title strip on top.

        The frame and title follow the GUI scale (`Style.px`).
        """
        style = self.style
        px = style.px
        # Pad and title strip on the slots' UI pixel grid, like the
        # frames that `CraftingLayout` and the item palette lay out.
        unit = max(1, round(batch.ui_pixel))
        pad, strip = (
            round(size * factor(unit) / unit) * unit
            for size in (PANEL_PAD, PANEL_TITLE)
        )
        batch.shape(
            (rect.x, rect.y, rect.w, rect.h),
            rgba(style.color("button_inner"), GAME_PANEL_ALPHA),
            radius=px(6),
        )
        batch.shape(
            (rect.x, rect.y, rect.w, rect.h),
            rgba(style.color("accent"), 0.6),
            radius=px(6),
            border=px(2),
        )
        self.text.draw(
            batch,
            title,
            (rect.x + pad, rect.y + strip / 2 + px(2)),
            TextStyle(
                size=style.font(style.button.font_size),
                color=rgba(style.color("accent")),
                anchor=Anchor.MIDDLE_LEFT,
            ),
        )

    def draw_crafting(  # ruff: ignore[too-many-arguments]
        self,
        batch: SpriteBatch,
        layout: CraftingLayout,
        inventory: Inventory,
        result: ItemStack | None,
        mouse: tuple[float, float],
        *,
        arrow_lit: bool = False,
    ) -> None:
        """Draw the framed crafting grid, an arrow and the result.

        The arrow opens the recipe book; `arrow_lit` highlights it.
        """
        self.draw_panel(batch, layout.bounds(), "Crafting")
        hovered = layout.slot_at(mouse)
        border = layout.inventory.border
        for index, stack in enumerate(inventory.crafting):
            self.draw_slot(
                batch,
                layout.slot_rect(index),
                stack,
                border,
                SlotLook(hovered=index == hovered),
            )
        arrow = self.assets.arrow
        rect = layout.arrow_rect((arrow.width, arrow.height), batch.ui_pixel)
        batch.sprite(
            self.assets.atlas,
            (rect.x, rect.y, rect.w, rect.h),
            arrow,
            rgba(self.style.color("accent" if arrow_lit else "text")),
        )
        self.draw_slot(
            batch,
            layout.result_rect,
            result,
            border,
            SlotLook(hovered=layout.on_result(mouse), hint="result"),
        )

    def draw_station(
        self,
        batch: SpriteBatch,
        layout: CraftingLayout,
        stations: Sequence[ItemDef],
    ) -> None:
        """List the stations in reach, one row each: icon and name."""
        x, y = layout.station_pos
        size = round(layout.inventory.slot_size)
        shown = stations[:MAX_STATION_ROWS]
        top = y - size / 2  # The first row stays level with the result.
        for row, station in enumerate(shown):
            icon = self.assets.slot_icon(station, size)
            cy = top + (row + 0.5) * size
            batch.sprite(
                self.assets.atlas,
                (
                    round(x),
                    round(cy - icon.height / 2),
                    icon.width,
                    icon.height,
                ),
                icon,
            )
            self.text.draw(
                batch,
                station.spec.name,
                (x + icon.width + self.style.px(TOOLTIP_PADDING), cy),
                TextStyle(
                    size=self.style.font(self.style.button.font_size),
                    color=rgba(self.style.color("accent")),
                    anchor=Anchor.MIDDLE_LEFT,
                ),
            )

    def draw_tooltip(
        self,
        batch: SpriteBatch,
        lines: list[TooltipLine],
        mouse: tuple[float, float],
        screen: tuple[float, float],
    ) -> None:
        """Draw a tooltip panel next to the mouse."""
        style = self.style
        styles = {
            LineKind.TITLE: TextStyle(
                TOOLTIP_TITLE_SIZE, rgba(style.color("accent"))
            ),
            LineKind.TEXT: TextStyle(
                TOOLTIP_TEXT_SIZE, rgba(style.color("text"))
            ),
            LineKind.STAT: TextStyle(
                TOOLTIP_TEXT_SIZE, rgba(style.color("text_dim"))
            ),
        }
        sizes = [
            self.text.measure(line.text, styles[line.kind].size)
            for line in lines
        ]
        width = max(w for w, _ in sizes) + 2 * TOOLTIP_PADDING
        height = (
            sum(h for _, h in sizes)
            + TOOLTIP_GAP * (len(lines) - 1)
            + 2 * TOOLTIP_PADDING
        )
        rect = tooltip_rect((width, height), mouse, screen)
        box = (rect.x, rect.y, rect.w, rect.h)
        batch.shape(
            box,
            rgba(style.color("panel"), GAME_PANEL_ALPHA),
            radius=TOOLTIP_RADIUS,
        )
        batch.shape(
            box,
            rgba(style.color("button_border")),
            radius=TOOLTIP_RADIUS,
            border=1,
        )
        y = rect.y + TOOLTIP_PADDING
        for line, (_, h) in zip(lines, sizes, strict=True):
            self.text.draw(
                batch,
                line.text,
                (rect.x + TOOLTIP_PADDING, y),
                styles[line.kind],
            )
            y += h + TOOLTIP_GAP

    def draw_cursor_stack(
        self,
        batch: SpriteBatch,
        inventory: Inventory,
        mouse: tuple[float, float],
    ) -> None:
        """Draw the stack held by the cursor."""
        if inventory.cursor is not None:
            self.draw_stack(batch, inventory.cursor, mouse)
