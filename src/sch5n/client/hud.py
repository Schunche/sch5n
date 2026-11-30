# Copyright (c) 2026 Schunche
"""Heads-up display: hotbar, inventory and the item held by the cursor."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from sch5n.client.assets import whole_factor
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


EFFECT_ICON = 20
"""Side of an effect icon, in pixels."""
EFFECT_GAP = 8
EFFECT_LABEL_WIDTH = 38
EFFECT_LABEL_SIZE = 12
EFFECT_LIFT = 6
"""Pixels between the effect row and the health bar under it."""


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


@dataclass(frozen=True, slots=True)
class VitalsLook:
    """Where and how the health and hunger bars are drawn."""

    center_x: float
    bottom: float


VITAL_COLORS = {"health": (214, 64, 64), "hunger": (222, 148, 56)}
BAR_WIDTH = 150
BAR_HEIGHT = 14
BAR_GAP = 16
VITALS_HEIGHT = BAR_HEIGHT + BAR_GAP / 2
"""Height the bars take at the bottom, with the space above them."""


def draw_vitals(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    batch: SpriteBatch,
    text: TextRenderer,
    style: Style,
    where: VitalsLook,
    health: tuple[int, int],
    hunger: tuple[int, int],
) -> None:
    """Draw two bars, health left and hunger right, with their numbers.

    `health` and `hunger` are current and maximum values.
    """
    bars = (("health", health), ("hunger", hunger))
    left = where.center_x - BAR_GAP / 2 - BAR_WIDTH
    for index, (name, (value, top)) in enumerate(bars):
        x = left + index * (BAR_WIDTH + BAR_GAP)
        y = where.bottom - BAR_HEIGHT
        box = (x, y, BAR_WIDTH, BAR_HEIGHT)
        batch.shape(box, rgba(style.color("button_inner"), 0.8), radius=3)
        fill = BAR_WIDTH * max(0, min(value, top)) / max(1, top)
        if fill > 0:
            batch.shape(
                (x, y, fill, BAR_HEIGHT),
                rgba(VITAL_COLORS[name]),
                radius=3,
            )
        batch.shape(
            box, rgba(style.color("button_border")), radius=3, border=1.5
        )
        text.draw(
            batch,
            f"{value}",
            (x + BAR_WIDTH / 2, y + BAR_HEIGHT / 2),
            TextStyle(
                size=12,
                color=rgba(style.color("text")),
                anchor=Anchor.CENTER,
            ),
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
        gui_size: int,
    ) -> None:
        """Create the HUD renderer."""
        self.assets = assets
        self.text = text
        self.style = style
        self.gui_size = gui_size

    def draw_stack(
        self, batch: SpriteBatch, stack: ItemStack, center: tuple[float, float]
    ) -> None:
        """Draw an item icon with its amount, centered at `center`."""
        size = self.gui_size
        x, y = round(center[0] - size / 2), round(center[1] - size / 2)
        region = self.assets.slot_icon(stack.item, size * 3 // 2)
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
        where: VitalsLook,
        effects: Sequence[tuple[str, int]],
    ) -> None:
        """Draw a row of effect icons above the bars, each with its time left.

        `effects` lists the effect names and the seconds they have left.
        """
        step = EFFECT_ICON + EFFECT_LABEL_WIDTH + EFFECT_GAP
        left = where.center_x - BAR_GAP / 2 - BAR_WIDTH
        top = where.bottom - BAR_HEIGHT - EFFECT_LIFT - EFFECT_ICON
        for index, (name, seconds) in enumerate(effects):
            x = left + index * step
            region = self.assets.effects[name]
            batch.sprite(
                self.assets.atlas, (x, top, EFFECT_ICON, EFFECT_ICON), region
            )
            self.text.draw(
                batch,
                format_duration(seconds),
                (x + EFFECT_ICON + 4, top + EFFECT_ICON / 2),
                TextStyle(
                    size=EFFECT_LABEL_SIZE,
                    color=rgba(self.style.color("text")),
                    anchor=Anchor.MIDDLE_LEFT,
                ),
            )

    def _draw_amount(
        self, batch: SpriteBatch, amount: str, corner: tuple[float, float]
    ) -> None:
        """Write a stack size with a dark outline, so it reads on any icon."""
        step = max(1, round(batch.ui_pixel / 2))
        size = self.style.slot.amount_font_size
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

        if not full:
            held = inventory[inventory.selected]
            if held is not None:
                bounds = layout.bounds(hotbar_only=True)
                self.text.draw_shadowed(
                    batch,
                    held.display_name,
                    (bounds.x, bounds.bottom + 6),
                    TextStyle(
                        size=style.button.font_size,
                        color=rgba(style.color("text")),
                    ),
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
        factor = whole_factor(self.gui_size * 3 // 2, region.width)
        w, h = region.width * factor, region.height * factor
        batch.sprite(
            self.assets.atlas,
            (round(center[0] - w / 2), round(center[1] - h / 2), w, h),
            region,
            rgba(self.style.color("text"), HINT_ALPHA),
        )

    def draw_panel(self, batch: SpriteBatch, rect: Rect, title: str) -> None:
        """Frame an area on its own, with a title strip on top."""
        style = self.style
        batch.shape(
            (rect.x, rect.y, rect.w, rect.h),
            rgba(style.color("button_inner"), GAME_PANEL_ALPHA),
            radius=6,
        )
        batch.shape(
            (rect.x, rect.y, rect.w, rect.h),
            rgba(style.color("accent"), 0.6),
            radius=6,
            border=2,
        )
        self.text.draw(
            batch,
            title,
            (rect.x + PANEL_PAD, rect.y + PANEL_TITLE / 2 + 2),
            TextStyle(
                size=style.button.font_size,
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
                (x + icon.width + TOOLTIP_PADDING, cy),
                TextStyle(
                    size=self.style.button.font_size,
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
