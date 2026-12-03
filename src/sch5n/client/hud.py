# Copyright (c) 2026 Schunche
"""Heads-up display: hotbar, inventory and the item held by the cursor."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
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
from sch5n.client.ui import (
    GAME_PANEL_ALPHA,
    PANEL_PAD,
    PANEL_TITLE,
    draw_plate,
    plate_rect,
    wrap_to_width,
)
from sch5n.game.content import SWORD
from sch5n.game.effects import SECONDS_PER_MINUTE, format_duration
from sch5n.i18n import tr
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sch5n.client.assets import ClientAssets
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.render.text import TextRenderer
    from sch5n.client.style import Style
    from sch5n.client.ui import CraftingLayout, InventoryLayout
    from sch5n.game.config import Color
    from sch5n.game.content import Content, ItemDef, ItemSpec
    from sch5n.game.effects import Effect
    from sch5n.game.inventory import Inventory, ItemStack


TOOLTIP_PADDING = 10
TOOLTIP_GAP = 4
"""Pixels between tooltip lines, at the 100% GUI scale."""
TOOLTIP_SECTION_GAP = 10
"""Pixels between the stats, the description and the flavour line."""
TOOLTIP_OFFSET = 18
"""How far right of and below the mouse the tooltip sits."""
TOOLTIP_WIDTH = 400
"""Widest a tooltip's text runs before it wraps, at the 100% GUI scale."""
TOOLTIP_MARGIN = 4
"""Least room left between a tooltip and the edge of the screen."""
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
    """How a tooltip line looks, and which part of the tooltip it is in."""

    TITLE = "title"
    STAT = "stat"
    """A number or fact taken from the item's data."""
    TAG = "tag"
    """What the item counts as: placeable, a material, ammunition."""
    TEXT = "text"
    """How to use the item."""
    FLAVOUR = "flavour"
    """What the item is like, last."""


SECTIONS = {
    LineKind.TITLE: 0,
    LineKind.STAT: 1,
    LineKind.TAG: 1,
    LineKind.TEXT: 2,
    LineKind.FLAVOUR: 3,
}
"""Parts of a tooltip; a wider gap sets each part off after the title."""


@dataclass(frozen=True, slots=True)
class TooltipLine:
    """One line of an item tooltip."""

    text: str
    kind: LineKind = LineKind.TEXT
    color: Color | None = None
    """Drawn in this colour instead of the one of its kind (tiers)."""


def duration_text(seconds: int) -> str:
    """Write a time for an effect's chip and tooltip.

    Returns:
        str: `45s` (`45 mp` in Hungarian, as every other time of the game)
        below a minute, else `m:ss`.

    """
    if seconds < SECONDS_PER_MINUTE:
        return tr("{seconds}s", seconds=seconds)
    return format_duration(seconds)


WORN_ON = {
    "head": "Worn on the head",
    "chest": "Worn on the body",
    "legs": "Worn on the legs",
    "feet": "Worn on the feet",
    "accessory": "Worn as an accessory",
}
"""Stat line of each armor slot."""
ARMOR_SLOT_NAMES = {
    "head": "Head slot",
    "chest": "Body slot",
    "legs": "Legs slot",
    "feet": "Feet slot",
    "accessory": "Accessory slot",
}
"""Title of the tooltip of each armor slot while it is empty."""


WEAR_HINT = "Wear it in an armor slot of the inventory (shift click)."
"""How the description of a piece of armor says where it goes."""


def item_tooltip(
    stack: ItemStack,
    tick_rate: int,
    content: Content | None = None,
    *,
    worn: bool = False,
) -> list[TooltipLine]:
    """Describe a hovered item: its name, what it does and what it is like.

    Lines run title, description, tags, stats, flavour. The stats come
    from the item's data, always in the same order: harm, speed and
    reach, trait, protection, food and effects, then light, storage, wear
    and stack size. Fuel burn time is a hidden stat. With `content`, the
    name takes its tier's colour and the lines that need other data
    (light, storage, materials, ammunition) are added. A piece of armor
    already `worn` says how to take it off, not where to wear it.

    Returns:
        list[TooltipLine]: The lines in that order.

    """
    spec = stack.item.spec
    tiers = content.items.tiers if content is not None else {}
    lines = [
        TooltipLine(
            stack_title(stack),
            LineKind.TITLE,
            tiers.get(spec.tier) if spec.tier is not None else None,
        )
    ]
    stats = [
        *_combat_stats(stack.item, tick_rate),
        *_trait_stats(spec, content),
        *_wear_stats(spec),
        *(_block_stats(spec, content) if content is not None else ()),
        *_supply_stats(stack),
    ]
    if worn and spec.description == WEAR_HINT:
        lines.append(TooltipLine(tr("Worn. Click to take it off.")))
    elif spec.description:
        lines.append(TooltipLine(tr(spec.description)))
    lines.extend(
        TooltipLine(tag, LineKind.TAG) for tag in _tags(stack.item, content)
    )
    lines.extend(TooltipLine(stat, LineKind.STAT) for stat in stats)
    if spec.flavour:
        lines.append(TooltipLine(tr(spec.flavour), LineKind.FLAVOUR))
    return lines


def stack_title(stack: ItemStack) -> str:
    """Name a stack for its tooltip, with the amount if more than one.

    Returns:
        str: The translated name.

    """
    name = tr(stack.item.spec.name)
    return f"{name} (x{stack.amount})" if stack.amount > 1 else name


def _combat_stats(item: ItemDef, tick_rate: int) -> list[str]:
    """List what an item does to creatures and blocks, and how fast.

    Returns:
        list[str]: Damage, knockback, speed, tool powers and reach.

    """
    spec = item.spec
    seconds = tr("{seconds:.2f} s", seconds=spec.use_time / tick_rate)
    stats: list[str] = []
    if item.is_tool and spec.damage:
        stats.append(tr("Damage {damage}", damage=spec.damage))
        if spec.knockback:
            stats.append(tr("Knockback {value}", value=spec.knockback))
    if spec.ammo == item.name:
        stats.extend((
            tr("Thrown for {damage} damage", damage=spec.shot_damage),
            tr("Throws every {seconds}", seconds=seconds),
        ))
    elif spec.ammo:
        stats.extend((
            tr(
                f"Shoots {_plural(spec.ammo)} for {{damage}} damage",
                damage=spec.shot_damage,
            ),
            tr("Shoots every {seconds}", seconds=seconds),
        ))
    if item.is_tool:
        stats.append(tr("Swings in {seconds}", seconds=seconds))
    stats.extend(
        tr("{kind} power {power}", kind=tr(kind.capitalize()), power=power)
        for kind, power in spec.tool_power.items()
        if kind != SWORD
    )
    if spec.hook_range:
        stats.append(tr("Reaches {tiles:g} tiles", tiles=spec.hook_range))
    return stats


def _trait_stats(spec: ItemSpec, content: Content | None) -> list[str]:
    """List the trait of the item's material, if it has one.

    Returns:
        list[str]: The trait's title and what it does.

    """
    if content is None or spec.tier is None or not spec.uses:
        return []
    trait = content.items.traits.get(spec.tier)
    if trait is None:
        return []
    return [tr("Trait: {title}", title=tr(trait.title)), tr(trait.description)]


def _wear_stats(spec: ItemSpec) -> list[str]:
    """List what wearing, eating or drinking an item gives.

    Returns:
        list[str]: Armor slot, defense, food and effect.

    """
    stats: list[str] = []
    if spec.armor is not None:
        stats.append(tr(WORN_ON[spec.armor]))
    if spec.defense:
        stats.append(tr("Defense {defense}", defense=spec.defense))
    if spec.food:
        stats.append(tr("Restores {food} hunger", food=spec.food))
    if spec.effect is not None:
        strength = (
            f" {spec.effect_strength}" if spec.effect_strength > 1 else ""
        )
        stats.append(
            tr(
                "{effect} for {time}",
                effect=f"{tr(spec.effect.label)}{strength}",
                time=duration_text(spec.effect_seconds),
            )
        )
    return stats


def _supply_stats(stack: ItemStack) -> list[str]:
    """List how long an item lasts: in use and in a stack.

    Returns:
        list[str]: Durability left and stack size.

    """
    spec = stack.item.spec
    stats: list[str] = []
    if spec.uses is not None:
        left = max(0, spec.uses - stack.wear)
        stats.append(tr("Durability {left}/{uses}", left=left, uses=spec.uses))
    if stack.item.is_stackable:
        stats.append(tr("Stacks up to {size}", size=spec.max_stack))
    return stats


def _block_stats(spec: ItemSpec, content: Content) -> list[str]:
    """List what the block an item places does once it stands.

    Returns:
        list[str]: Light and storage, if any.

    """
    if spec.places is None:
        return []
    block = content.blocks.by_name(spec.places).spec
    stats: list[str] = []
    if block.light:
        stats.append(tr("Lights {tiles} tiles around it", tiles=block.light))
    if block.container == 1 and not block.smelter:
        stats.append(tr("Holds a single stack"))
    elif block.container and not block.smelter:
        stats.append(tr("Holds {stacks} stacks", stacks=block.container))
    return stats


def _tags(item: ItemDef, content: Content | None) -> list[str]:
    """Say what an item counts as.

    Returns:
        list[str]: Placeable, material and ammunition, as they apply.

    """
    spec = item.spec
    tags: list[str] = []
    if spec.places is not None:
        tags.append(tr("Can be placed"))
    if spec.places_wall is not None:
        tags.append(tr("Can be placed as a wall"))
    if content is not None and item.name in content.materials:
        tags.append(tr("Material"))
    if content is not None and item.name in content.items.ammo:
        tags.append(tr("Ammunition"))
    return tags


EFFECT_PLATE_ALPHA = 0.6
"""Opacity of the dark plate behind an effect, for reading it on the sky."""
EFFECT_LABEL_SIZE = 12
"""Font size of an effect's time left, at the 100% scale."""


UNCOUNTABLE = ("gravel",)
"""Ammunition names that take no plural s."""


def _plural(name: str) -> str:
    return name if name in UNCOUNTABLE else f"{name}s"


def tooltip_rect(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    size: tuple[float, float],
    mouse: tuple[float, float],
    screen: tuple[float, float],
    offset: float = TOOLTIP_OFFSET,
    margin: float = 0.0,
    avoid: Rect | None = None,
) -> Rect:
    """Place a tooltip of `size` next to the mouse, inside the screen.

    It flips to the other side of the mouse where it would not fit, and
    keeps `margin` from every edge where the screen has room for it. With
    `avoid` (the slot the mouse is over) it also keeps off that rectangle
    where the screen has room: to its right, else its left, below or above.

    Returns:
        Rect: The tooltip's rectangle.

    """
    w, h = size
    x, y = mouse[0] + offset, mouse[1] + offset
    if x + w > screen[0] - margin:
        x = mouse[0] - offset - w
    if y + h > screen[1] - margin:
        y = mouse[1] - offset - h

    def inside(left: float, top: float) -> Rect:
        return Rect(
            max(0.0, min(max(left, margin), screen[0] - margin - w)),
            max(0.0, min(max(top, margin), screen[1] - margin - h)),
            w,
            h,
        )

    rect = inside(x, y)
    gap = max(margin, 1.0)
    # The gap is kept too, so the tooltip glides along the slot's edge as
    # the mouse crosses it instead of jumping.
    if avoid is None or not rect.collides(avoid.inflated(gap)):
        return rect
    for left, top in (
        (avoid.right + gap, y),
        (avoid.x - gap - w, y),
        (x, avoid.bottom + gap),
        (x, avoid.y - gap - h),
    ):
        moved = inside(left, top)
        if not moved.collides(avoid):
            return moved
    return rect


@dataclass(frozen=True, slots=True)
class TooltipRow:
    """One drawn row of a tooltip: a line, or part of a wrapped one."""

    text: str
    style: TextStyle
    pos: tuple[float, float]
    """Top left corner on the screen."""


@dataclass(frozen=True, slots=True)
class TooltipLayout:
    """Where a tooltip and each of its rows go."""

    rect: Rect
    rows: tuple[TooltipRow, ...]


def tooltip_styles(style: Style) -> dict[LineKind, TextStyle]:
    """Pick the size and colour of each kind of tooltip line.

    Returns:
        dict[LineKind, TextStyle]: The look of every kind, for the GUI
        scale in use.

    """
    text = style.font(TOOLTIP_TEXT_SIZE)
    return {
        LineKind.TITLE: TextStyle(
            style.font(TOOLTIP_TITLE_SIZE), rgba(style.color("accent"))
        ),
        LineKind.STAT: TextStyle(text, rgba(style.color("text"))),
        LineKind.TAG: TextStyle(text, rgba(style.color("text_dim"))),
        LineKind.TEXT: TextStyle(text, rgba(style.color("text"))),
        LineKind.FLAVOUR: TextStyle(text, rgba(style.color("text_dim"))),
    }


def _tooltip_rows(
    text: TextRenderer, style: Style, lines: Sequence[TooltipLine], wrap: int
) -> tuple[list[tuple[str, TextStyle, float]], float, float]:
    """Wrap a tooltip's lines and stack them.

    Returns:
        tuple: The rows (text, look and top, from the first row's top), the
        widest row's width and the height of them all.

    """
    looks = tooltip_styles(style)
    gap = style.px(TOOLTIP_GAP)
    rows: list[tuple[str, TextStyle, float]] = []
    widest: float = 0
    y: float = 0
    previous: LineKind | None = None
    for line in lines:
        look = looks[line.kind]
        if line.color is not None:
            look = replace(look, color=rgba(line.color))
        if previous is not None:
            apart = SECTIONS[line.kind] != SECTIONS[previous]
            between = previous is not LineKind.TITLE and apart
            y += style.px(TOOLTIP_SECTION_GAP) if between else gap
        for index, part in enumerate(
            wrap_to_width(text, line.text, look.size, wrap)
        ):
            y += gap if index else 0
            w, h = text.measure(part, look.size)
            rows.append((part, look, y))
            widest = max(widest, w)
            y += h
        previous = line.kind
    return rows, widest, y


def _cut_tooltip(
    text: TextRenderer,
    rows: list[tuple[str, TextStyle, float]],
    room: float,
    wrap: float,
) -> tuple[list[tuple[str, TextStyle, float]], float, float]:
    """Keep the rows of a tooltip that fit `room`, the last ending in dots.

    The last is shortened to fit `wrap` with the dots.

    Returns:
        tuple: The rows, the widest row's width and the height of them.

    """
    kept = [r for r in rows if r[2] + text.measure(r[0], r[1].size)[1] <= room]
    kept = kept or rows[:1]
    if len(kept) < len(rows):
        last, look, top = kept[-1]
        while (
            len(last) > 1 and text.measure(f"{last}...", look.size)[0] > wrap
        ):
            last = last[:-1]
        kept[-1] = (f"{last.rstrip()}...", look, top)
    bottom = kept[-1][2] + text.measure(kept[-1][0], kept[-1][1].size)[1]
    return kept, max(text.measure(r[0], r[1].size)[0] for r in kept), bottom


def lay_out_tooltip(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    text: TextRenderer,
    style: Style,
    lines: Sequence[TooltipLine],
    mouse: tuple[float, float],
    screen: tuple[float, float],
    avoid: Rect | None = None,
) -> TooltipLayout:
    """Wrap a tooltip's lines and place it next to the mouse, on screen.

    `avoid` is the slot under the mouse, which the tooltip keeps off.

    Sizes follow the GUI scale. Lines wrap at `TOOLTIP_WIDTH`, or sooner
    on a narrow screen, and a wider gap sets off each part after the
    title.

    Returns:
        TooltipLayout: The panel and its rows.

    """
    pad = style.px(TOOLTIP_PADDING)
    margin = style.px(TOOLTIP_MARGIN)
    across = round(screen[0] - 2 * (pad + margin))
    narrow = max(1, min(style.px(TOOLTIP_WIDTH), across))
    room = screen[1] - 2 * (margin + pad)
    # A tooltip taller than the screen is made wider, up to the screen's
    # width, and then loses the rows that still do not fit.
    wide = max(narrow, across)
    wrap = narrow
    rows, widest, y = _tooltip_rows(text, style, lines, wrap)
    while y > room and wrap < wide:
        wrap = min(wide, wrap + max(1, narrow // 2))
        rows, widest, y = _tooltip_rows(text, style, lines, wrap)
    if y > room and len(rows) > 1:
        rows, widest, y = _cut_tooltip(text, rows, room, wrap)
    rect = tooltip_rect(
        (widest + 2 * pad, y + 2 * pad),
        mouse,
        screen,
        style.px(TOOLTIP_OFFSET),
        margin,
        avoid,
    )
    return TooltipLayout(
        rect,
        tuple(
            TooltipRow(part, look, (rect.x + pad, rect.y + pad + top))
            for part, look, top in rows
        ),
    )


VITAL_COLORS = {"health": (214, 64, 64), "hunger": (184, 104, 24)}
"""Fills of the bars; the orange is dark enough for the white number on it
(about 4:1; the lighter orange it was gave 2.5:1)."""
VITAL_NAMES = {"health": "Health", "hunger": "Hunger"}
"""What each bar is called: its name goes before the number if it fits, as
the two bars differ only by a red and an orange fill."""
BAR_NUMBER_SIZE = 12
"""Font size of the number on a bar, at the 100% scale."""
BAR_RADIUS = 3
BAR_INK_MARGIN = 1.0
"""Pixels a bar keeps free above its text, for the border."""
LOW_SHARE = 0.3
"""Share of a bar under which it warns: health and hunger, like the point
below which the player can no longer sprint."""
WARNING_COLOR = (255, 70, 60)
"""What a low bar's border and number turn towards, pulsing."""
BREATH_COLOR = (170, 215, 250)
BOSS_COLOR = (200, 50, 60)
BOSS_NAME_SIZE = 16
BOSS_BAR = 12
"""Height of the boss bar's fill at the 100% scale."""
BOSS_FRAME = 2
BOSS_NAME_GAP = 4


def _toward(
    color: tuple[int, ...], goal: tuple[int, ...], share: float
) -> tuple[int, ...]:
    # A colour `share` of the way to another, keeping the alpha if it has one.
    mixed = [
        round(a + (b - a) * share) for a, b in zip(color, goal, strict=False)
    ]
    return (*mixed, *color[len(mixed) :])


def vital_boxes(area: Rect, unit: float) -> tuple[Rect, Rect]:
    """Split the bars' `area` into the health bar and the hunger bar.

    Returns:
        tuple[Rect, Rect]: Health on the left, hunger on the right.

    """
    gap = scaled(GAP, unit)
    width = (area.w - gap) / 2
    return (
        Rect(area.x, area.y, width, area.h),
        Rect(area.x + width + gap, area.y, width, area.h),
    )


def vital_tooltip(name: str, value: int, top: int) -> list[TooltipLine]:
    """Describe a health or hunger bar, for hovering it.

    Returns:
        list[TooltipLine]: The bar's name and how much of it is left.

    """
    return [
        TooltipLine(tr(VITAL_NAMES[name]), LineKind.TITLE),
        TooltipLine(f"{value} / {top}", LineKind.STAT),
    ]


def effect_tooltip(effect: Effect, tick_rate: int) -> list[TooltipLine]:
    """Describe a status effect, for hovering its icon.

    Returns:
        list[TooltipLine]: The effect's name, with its strength above the
        first, and the time it has left.

    """
    strength = f" {effect.strength}" if effect.strength > 1 else ""
    seconds = math.ceil(effect.ticks / tick_rate)
    return [
        TooltipLine(tr(effect.kind.label) + strength, LineKind.TITLE),
        TooltipLine(
            tr("{time} left", time=duration_text(seconds)), LineKind.STAT
        ),
    ]


def name_fits(text: TextRenderer, shown: str, bar: Rect, size: int) -> bool:
    """Whether a bar's text fits inside it, across and up.

    A pixel font cannot shrink below one screen pixel per font pixel, so on
    a small bar a tall accented capital would stick out over the edge: the
    bar then shows its number only (the tooltip still names it).

    Returns:
        bool: True if the text is narrow enough and its top is inside.

    """
    width, height = text.measure(shown, size)
    top = (bar.h - height) / 2 + text.ink_top(shown, size)
    return width + 2 * BAR_RADIUS <= bar.w and top >= BAR_INK_MARGIN


def draw_vitals(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    batch: SpriteBatch,
    text: TextRenderer,
    style: Style,
    area: Rect,
    health: tuple[int, int],
    hunger: tuple[int, int],
    unit: float,
    pulse: float = 0.0,
) -> None:
    """Draw two bars side by side in `area`, health left and hunger right.

    `health` and `hunger` are current and maximum values; each bar shows
    its number. A bar that is low (`LOW_SHARE`) lights its border and number
    in `WARNING_COLOR` by `pulse`, 0 to 1, which the caller makes rise and
    fall.
    """
    boxes = vital_boxes(area, unit)
    size = scaled(BAR_NUMBER_SIZE, unit)
    # Both bars say their name or neither does, by the fullest they get.
    named = all(
        name_fits(text, f"{tr(VITAL_NAMES[name])} {top}", bar, size)
        for bar, (name, (_value, top)) in zip(
            boxes,
            (("health", health), ("hunger", hunger)),
            strict=True,
        )
    )
    for bar, (name, (value, top)) in zip(
        boxes,
        (("health", health), ("hunger", hunger)),
        strict=True,
    ):
        x, width = bar.x, bar.w
        box = (x, area.y, width, area.h)
        batch.shape(
            box, rgba(style.color("button_inner"), 0.95), radius=BAR_RADIUS
        )
        fill = width * max(0, min(value, top)) / max(1, top)
        if fill > 0:
            batch.shape(
                (x, area.y, fill, area.h),
                rgba(VITAL_COLORS[name]),
                radius=BAR_RADIUS,
            )
        low = value <= top * LOW_SHARE
        warn = pulse if low else 0.0
        batch.shape(
            box,
            rgba(_toward(style.color("button_border"), WARNING_COLOR, warn)),
            radius=BAR_RADIUS,
            border=1.5 + warn,
        )
        text.draw_shadowed(
            batch,
            f"{tr(VITAL_NAMES[name])} {value}" if named else f"{value}",
            (x + width / 2, area.y + area.h / 2),
            TextStyle(
                size=size,
                color=rgba(_toward(style.color("text"), WARNING_COLOR, warn)),
                anchor=Anchor.CENTER,
            ),
        )


def draw_breath(
    batch: SpriteBatch,
    area: Rect,
    share: float,
    unit: float,
    pulse: float = 0.0,
) -> None:
    """Draw a row of bubbles, a `share` of them lit, in `area`.

    Once the air is low (`LOW_SHARE`) the lit bubbles turn towards
    `WARNING_COLOR` by `pulse`, 0 to 1, like a low health bar.
    """
    lit = math.ceil(BUBBLES * share)
    color = BREATH_COLOR
    if share <= LOW_SHARE:
        color = _toward(BREATH_COLOR, WARNING_COLOR, pulse)
    size = scaled(BUBBLE_SIZE, unit)
    step = size + scaled(BUBBLE_GAP, unit)
    for index in range(BUBBLES):
        batch.shape(
            (area.x + index * step, area.y, size, size),
            rgba(color, 0.9 if index < lit else 0.15),
            radius=size / 2,
            pixel=0,
        )


def draw_boss(
    batch: SpriteBatch,
    text: TextRenderer,
    placed: tuple[Rect, float],
    boss: tuple[str, float],
    style: Style,
) -> None:
    """Draw the boss's name with its health bar under it.

    `placed` is the area and the UI pixel, `boss` the name and the share of
    its health left. The name sits on a dark plate: it is drawn straight
    over the sky, which is white in a desert or a snowfield at noon.
    """
    area, unit = placed
    name, share = boss
    bar = scaled(BOSS_BAR, unit)
    top = area.bottom - bar - 2 * BOSS_FRAME
    name_style = TextStyle(
        size=scaled(BOSS_NAME_SIZE, unit),
        color=rgba(style.color("text")),
        anchor=Anchor.BOTTOM_CENTER,
    )
    spot = (area.center[0], top - scaled(BOSS_NAME_GAP, unit))
    draw_plate(batch, plate_rect(text, name, spot, name_style, style), style)
    text.draw(batch, name, spot, name_style)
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
                duration_text(seconds),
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
        for index in layout.shown(hotbar_only=not full):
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
        tiers: Mapping[str, Color] | None = None,
    ) -> None:
        """Write the name of the held item under the hotbar.

        `where` is the area and the font size. With `tiers`, the name takes
        its material's colour, as in the item's tooltip.
        """
        held = inventory[inventory.selected]
        if held is not None:
            area, size = where
            label = stack_title(held)
            tier = held.item.spec.tier
            color = (
                tiers[tier]
                if tiers is not None and tier is not None and tier in tiers
                else self.style.color("text")
            )
            text_style = TextStyle(size=size, color=rgba(color))
            pos = (area.x, area.y)
            draw_plate(
                batch,
                plate_rect(self.text, label, pos, text_style, self.style),
                self.style,
            )
            self.text.draw(batch, label, pos, text_style)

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

    def draw_panel(
        self,
        batch: SpriteBatch,
        rect: Rect,
        title: str,
        *,
        title_lit: bool = False,
    ) -> None:
        """Frame an area on its own, with a title strip on top.

        The frame and title follow the GUI scale (`Style.px`). A title that
        can be clicked is underlined while `title_lit` is set.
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
        size = style.font(style.button.font_size)
        middle = rect.y + strip / 2 + px(2)
        self.text.draw(
            batch,
            title,
            (rect.x + pad, middle),
            TextStyle(
                size=size,
                color=rgba(style.color("accent")),
                anchor=Anchor.MIDDLE_LEFT,
            ),
        )
        if title_lit:
            width, height = self.text.measure(title, size)
            batch.shape(
                (rect.x + pad, middle + height / 2, width, px(1)),
                rgba(style.color("accent")),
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
        self.draw_panel(batch, layout.bounds(), tr("Crafting"))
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

    def draw_tooltip(
        self,
        batch: SpriteBatch,
        lines: list[TooltipLine],
        mouse: tuple[float, float],
        screen: tuple[float, float],
        avoid: Rect | None = None,
    ) -> None:
        """Draw a tooltip panel next to the mouse, off the slot `avoid`."""
        style = self.style
        layout = lay_out_tooltip(self.text, style, lines, mouse, screen, avoid)
        rect = layout.rect
        box = (rect.x, rect.y, rect.w, rect.h)
        radius = style.px(TOOLTIP_RADIUS)
        batch.shape(
            box,
            rgba(style.color("panel"), GAME_PANEL_ALPHA),
            radius=radius,
        )
        batch.shape(
            box,
            rgba(style.color("button_border")),
            radius=radius,
            border=style.px(1),
        )
        for row in layout.rows:
            self.text.draw(batch, row.text, row.pos, row.style)

    def draw_cursor_stack(
        self,
        batch: SpriteBatch,
        inventory: Inventory,
        mouse: tuple[float, float],
    ) -> None:
        """Draw the stack held by the cursor."""
        if inventory.cursor is not None:
            self.draw_stack(batch, inventory.cursor, mouse)
