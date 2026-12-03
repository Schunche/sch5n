# Copyright (c) 2026 Schunche
"""The recipe book: every recipe, with what it needs and what you have."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from sch5n.client.hud import SlotLook
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.ui import PANEL_PAD, PANEL_TITLE, wrap_to_width
from sch5n.game.config import GUI_PIXELS_AT_ONE
from sch5n.game.inventory import ItemStack
from sch5n.i18n import counted_name, tr
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from sch5n.client.hud import Hud
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.ui import InventoryLayout
    from sch5n.game.content import Content, ItemDef, RecipeSpec
    from sch5n.game.inventory import Inventory

COLUMNS = 9
"""Most recipes in a row of the book."""
MIN_COLUMNS = 4
"""Fewest recipes in a row: the details of one need that much room."""
MIN_LEVEL_ROWS = 4
"""Fewest rows for which the book stays level with the panels beside it,
rather than reaching further down."""
GAP = 4
"""Space between the details and the grid, at the 100% GUI scale."""
LINE_HEIGHT = 16
"""Height of the line naming the recipe, at the 100% GUI scale."""
SMALL_SIZE = 12
ARROW_STEPS = 0.35
"""Room for the arrow between a result and its ingredients, in slots."""
UNMADE_VEIL = 0.55
"""Opacity of the shade over recipes the inventory cannot make yet."""
SCROLLBAR_WIDTH = 4
HINT = "Point at a recipe"
HINT_FILTER = "Point at a recipe, or click the title to filter by workstation"
"""The hint of the book whose title narrows the list to a station."""
EMPTY = "No recipes yet. Pick up items to find out what they make."
"""Shown in place of the hint while no recipe is listed."""
Area = tuple[float, float, float, float]
"""Left, top, right and bottom of the free space on screen."""


@dataclass(frozen=True, slots=True)
class Need:
    """An ingredient: any of `choices`, `amount` of them."""

    choices: tuple[ItemDef, ...]
    amount: int


@dataclass(frozen=True, slots=True)
class Entry:
    """A recipe prepared for display."""

    result: ItemDef
    amount: int
    needs: tuple[Need, ...]
    grid: str
    """Smallest grid it fits, like `2x2`, empty for shapeless recipes."""
    station: str = ""
    """Station it needs, like `furnace`."""


def needs_of(recipe: RecipeSpec, content: Content) -> tuple[Need, ...]:
    """List what a recipe uses, each ingredient once with its amount.

    Returns:
        tuple[Need, ...]: The ingredients in order of first appearance.

    """
    counts: dict[tuple[str, ...], int] = {}
    if recipe.pattern:
        for symbol in "".join(recipe.pattern):
            if symbol != " ":
                key = recipe.choices(symbol)
                counts[key] = counts.get(key, 0) + 1
    else:
        for name in recipe.ingredients:
            counts[name,] = counts.get((name,), 0) + 1
    return tuple(
        Need(tuple(content.items[name] for name in names), amount)
        for names, amount in counts.items()
    )


def entries(content: Content) -> list[Entry]:
    """Prepare every crafting recipe.

    Returns:
        list[Entry]: One entry per recipe, in the order of the file.

    """
    return [
        Entry(
            content.items[recipe.result.item],
            recipe.result.amount,
            needs_of(recipe, content),
            f"{len(recipe.pattern[0])}x{len(recipe.pattern)}"
            if recipe.pattern
            else "",
            recipe.station or "",
        )
        for recipe in content.recipes
    ]


def smelting_entries(content: Content) -> list[Entry]:
    """Prepare what a furnace makes, with the ore of each as its need.

    Returns:
        list[Entry]: One entry per smelting recipe.

    """
    return [
        Entry(
            content.items[smelt.result.item],
            smelt.result.amount,
            (Need((content.items[smelt.input],), 1),),
            "",
            "furnace",
        )
        for smelt in content.smelting.values()
    ]


STATION_NAMES = {"bench": "Crafting Bench", "mason_table": "Mason's Table"}
"""Stations whose item is not named after the id."""


def station_label(station: str) -> str:
    """Write a station's name for people.

    Returns:
        str: `Cooking Pot` for `cooking_pot`, as its item is named; empty
            for hand crafting.

    """
    return STATION_NAMES.get(station) or station.replace("_", " ").title()


CATEGORIES = ("blocks", "tools", "weapons", "armor", "food", "misc")
"""Groups of the book, in the order they are listed."""
TOOL_KINDS = ("pickaxe", "axe", "shovel", "hammer", "lopper", "hoe")
SWORD = "sword"
ARMOR_ORDER = ("head", "chest", "legs", "feet", "accessory")
TIERS = (
    "wooden",
    "stone",
    "cloth",
    "leather",
    "copper",
    "tin",
    "lead",
    "iron",
    "silver",
    "tungsten",
    "gold",
    "platinum",
    "frost",
    "sun",
    "bog",
    "abyss",
)
"""Materials from the weakest to the best; names start with one. The last
four are the boss blades."""
LAST = 99


def category_of(item: ItemDef) -> str:
    """Tell which group of the book an item belongs to.

    Returns:
        str: One of `CATEGORIES`.

    """
    spec = item.spec
    if spec.armor:
        return "armor"
    if set(spec.tool_power) - {SWORD} or spec.tills:
        return "tools"
    if spec.damage or spec.ammo or spec.shot_damage:
        return "weapons"
    if spec.food:
        return "food"
    return "blocks" if spec.places or spec.places_wall else "misc"


def sort_key(entry: Entry) -> tuple[int, int, int, str]:
    """Order recipes by group, then kind, then material tier, then name.

    Armor goes head, chest, legs, feet; tools pickaxe, axe, shovel, hammer,
    lopper, hoe; swords come before bows and the like.

    Returns:
        tuple[int, int, int, str]: The key to sort by.

    """
    item = entry.result
    spec = item.spec
    category = category_of(item)
    group = CATEGORIES.index(category)
    kind = 0
    if spec.armor:
        kind = ARMOR_ORDER.index(spec.armor)
    elif category == "weapons":
        kind = 0 if SWORD in spec.tool_power else 1
    elif spec.tills:
        kind = TOOL_KINDS.index("hoe")
    elif spec.tool_power:
        first = next(iter(spec.tool_power))
        kind = TOOL_KINDS.index(first) if first in TOOL_KINDS else LAST
    # Blocks go by name: a "stone" or "wooden" prefix is no material rank.
    tier = next(
        (
            i
            for i, name in enumerate(TIERS)
            if item.name.startswith(f"{name}_") and category != "blocks"
        ),
        LAST,
    )
    return (group, kind, tier, item.name)


def display_order(book: list[Entry]) -> list[int]:
    """Give the order the recipes are listed in.

    Returns:
        list[int]: Indexes into `book`, sorted by `sort_key`.

    """
    return sorted(range(len(book)), key=lambda i: sort_key(book[i]))


def twin_entries(book: list[Entry]) -> frozenset[int]:
    """Find the recipes that only lay out an earlier recipe differently.

    Returns:
        frozenset[int]: Indexes into `book` of every entry after the first
        with the same result, amount, station and ingredients.

    """
    first: dict[tuple[object, ...], int] = {}
    twins: set[int] = set()
    for index, entry in enumerate(book):
        key = (
            entry.result.name,
            entry.amount,
            entry.station,
            tuple(
                sorted(
                    (tuple(item.name for item in need.choices), need.amount)
                    for need in entry.needs
                )
            ),
        )
        if first.setdefault(key, index) != index:
            twins.add(index)
    return frozenset(twins)


def have(inventory: Inventory) -> dict[str, int]:
    """Count the items in the inventory's slots and its crafting grid.

    Laying a recipe out puts the grid back into the inventory first, so
    what lies in the grid counts as held.

    Returns:
        dict[str, int]: Amount by item name.

    """
    totals: dict[str, int] = {}
    for slot in (*inventory, *inventory.crafting):
        if slot is not None:
            name = slot.item.name
            totals[name] = totals.get(name, 0) + slot.amount
    return totals


MISSING_SHOWN = 3
"""Most missing ingredients a refusal names; the rest are left out."""


def _name_of(need: Need, amount: int) -> str:
    """Name an amount of an ingredient; one that takes several items says so.

    Returns:
        str: The amount and the first choice's name, with a hint that
        others do as well.

    """
    name = counted_name(amount, need.choices[0].spec.name)
    if len(need.choices) > 1:
        return tr("{item} or similar", item=name)
    return name


def fill_refusal(
    entry: Entry, inventory: Inventory, *, station: bool = True
) -> str | None:
    """Say why laying a recipe out in the crafting grid does nothing.

    A smelting recipe is laid out in the furnace that is open, so it needs
    no `station` in reach.

    Returns:
        str | None: What is missing: the ingredients, else the station;
        `None` when the recipe can be laid out.

    """
    totals = have(inventory)
    lacking = [
        (need.amount - sum(totals.get(i.name, 0) for i in need.choices), need)
        for need in entry.needs
    ]
    lacking = [(short, need) for short, need in lacking if short > 0]
    if lacking:
        names = [
            _name_of(need, short) for short, need in lacking[:MISSING_SHOWN]
        ]
        if len(lacking) > MISSING_SHOWN:
            names.append("...")
        return tr("Missing: {items}", items=", ".join(names))
    if station and entry.station and entry.station not in inventory.stations:
        return tr(
            "Needs a workstation nearby: {station}",
            station=tr(station_label(entry.station)),
        )
    return None


def can_make(entry: Entry, totals: dict[str, int]) -> bool:
    """Whether the inventory holds everything a recipe uses.

    Choices share the stock, so this is exact for recipes whose symbols
    do not overlap in what they accept, and generous otherwise.

    Returns:
        bool: True if all ingredients are there.

    """
    return all(
        sum(totals.get(item.name, 0) for item in need.choices) >= need.amount
        for need in entry.needs
    )


def reachable(entry: Entry, seen: frozenset[str] | set[str]) -> bool:
    """Whether every ingredient was held at some time.

    Returns:
        bool: True if each need has a choice the player has had.

    """
    return all(
        any(item.name in seen for item in need.choices) for need in entry.needs
    )


def scaled(base: InventoryLayout, size: float) -> float:
    """Scale a size for the 100% GUI scale to the scale of the slots.

    Returns:
        float: Whole UI pixels.

    """
    return base.snap(size * base.unit / GUI_PIXELS_AT_ONE)


class RecipeBook:
    """A framed, scrolling grid of recipes beside the crafting grid.

    Each recipe shows as its result; the one pointed at, or last pointed at,
    is spelled out in a strip under the title: what it needs and where.
    """

    def __init__(self, content: Content, *, smelting: bool = False) -> None:
        """Prepare the recipes, or only what a furnace makes."""
        self.title = "Smelting" if smelting else "Recipes"
        self.smelting = smelting
        self.entries = (
            smelting_entries(content) if smelting else entries(content)
        )
        self.order = display_order(self.entries)
        """Indexes of `entries` in display order, whatever the filter."""
        self.twins = twin_entries(self.entries)
        """Indexes of recipes that repeat an earlier one in another layout,
        like the arrow that fits the grid in five ways; the book lists each
        once."""
        self.stations = tuple(
            dict.fromkeys(e.station for e in self.entries if e.station)
        )
        """Stations the recipes need, in order of first appearance."""
        self.seen: frozenset[str] | None = None
        """Items the player has ever held; recipes needing an ingredient
        never held are hidden. `None` lists every recipe."""
        self.filter: str | None = None
        """Station the list is narrowed to, `""` for hand crafting only,
        `None` for every recipe."""
        self.open = False
        self.scroll = 0
        """Rows scrolled past."""
        self.rect = Rect(0, 0, 0, 0)
        """The frame, title and details included."""
        self.grid: InventoryLayout | None = None
        """Where the recipes are, `None` while there is no room."""
        self.detail = Rect(0, 0, 0, 0)
        """The strip that spells out one recipe."""
        self.pointed: int | None = None
        """Recipe last pointed at, spelled out in the details."""
        self._base: InventoryLayout | None = None
        self._area: Area = (0, 0, 0, 0)
        self._level: float | None = None

    def place(
        self,
        base: InventoryLayout,
        area: Area,
        *,
        level: float | None = None,
    ) -> None:
        """Fit the book into the free area, top left to bottom right.

        `base` gives the size and spacing of the slots. The book is only as
        tall as its recipes need, and ends by `level`, the bottom of the
        panels beside it, if enough rows fit above that.
        """
        self._base, self._area, self._level = base, area, level
        left, top, right, bottom = area
        pad = scaled(base, PANEL_PAD)
        gap = scaled(base, GAP)
        step = base.slot_size + base.padding
        inside = 2 * (pad + base.border)
        columns = min(
            COLUMNS, int((right - left - inside + base.padding) // step)
        )
        detail = Rect(
            left + pad,
            top + scaled(base, PANEL_TITLE) + gap,
            0,
            base.slot_size + gap + scaled(base, LINE_HEIGHT),
        )
        grid_top = detail.bottom + 2 * gap + base.border
        rows = self._rows(base, grid_top, bottom)
        if columns < MIN_COLUMNS or rows < 1:
            self.grid = None
            return
        visible = min(rows, -(-len(self.entries) // columns))
        shown = -(-len(self.shown) // columns)
        self.scroll = max(0, min(self.scroll, shown - visible))
        self.grid = replace(
            base,
            columns=columns,
            slot_count=len(self.shown),
            cells=(),
            origin=(detail.x + base.border, grid_top),
            rows_shown=visible,
            scroll=self.scroll,
        )
        width = columns * step - base.padding + inside
        self.rect = Rect(
            left,
            top,
            width,
            grid_top - top + visible * step - base.padding + base.border + pad,
        )
        self.detail = Rect(detail.x, detail.y, width - 2 * pad, detail.h)

    def _rows(
        self, base: InventoryLayout, grid_top: float, bottom: float
    ) -> int:
        """Count the rows of recipes there is room for.

        Returns:
            int: The rows that fit above the level of the panels beside
            the book, if that is at least `MIN_LEVEL_ROWS`, else above
            `bottom`.

        """
        pad = scaled(base, PANEL_PAD)
        step = base.slot_size + base.padding

        def fit(floor: float) -> int:
            room = floor - grid_top - pad - base.border + base.padding
            return int(room // step)

        if self._level is not None:
            level = fit(min(self._level, bottom))
            if level >= MIN_LEVEL_ROWS:
                return level
        return fit(bottom)

    def _lay_out(self) -> None:
        """Place the book again where it was, after a change of contents."""
        if self._base is not None:
            self.place(self._base, self._area, level=self._level)

    @property
    def shown(self) -> list[int]:
        """Indexes of the recipes listed now, in display order."""
        return [
            i
            for i in self.order
            if i not in self.twins
            and (self.filter is None or self.entries[i].station == self.filter)
            and (self.seen is None or reachable(self.entries[i], self.seen))
        ]

    def know(self, seen: frozenset[str] | set[str]) -> None:
        """Take the items the player has held, relisting if that changed."""
        seen = frozenset(seen)
        if seen != self.seen:
            self.seen = seen
            self._lay_out()

    def cycle_filter(self) -> None:
        """Narrow the list to the next station: all, hand, then each one."""
        choices = (None, "", *self.stations)
        after = choices.index(self.filter) + 1 if self.filter in choices else 0
        self.filter = choices[after % len(choices)]
        self.scroll = 0
        self._lay_out()

    @property
    def heading(self) -> str:
        """The title, naming the station the list is narrowed to."""
        if self.filter is None or not self.stations:
            return tr(self.title)
        return tr(
            "{title}: {station}",
            title=tr(self.title),
            station=tr(station_label(self.filter) or "By hand"),
        )

    def on_title(self, pos: tuple[float, float]) -> bool:
        """Whether a screen position is on the title, which cycles filters.

        Returns:
            bool: True over the title of an open book with stations.

        """
        if not (self.open and self.usable and self.stations):
            return False
        rect = self.rect
        return Rect(
            rect.x, rect.y, rect.w, self.detail.y - rect.y
        ).contains_point(*pos)

    @property
    def usable(self) -> bool:
        """Whether there is room to draw it."""
        return self.grid is not None

    @property
    def visible_rows(self) -> int:
        """Rows of recipes that are shown at once."""
        return 0 if self.grid is None else self.grid.rows_shown

    @property
    def max_scroll(self) -> int:
        """Most rows that can be scrolled past."""
        return 0 if self.grid is None else self.grid.max_scroll

    def scroll_by(self, rows: int) -> None:
        """Move the grid by whole rows, keeping it within its bounds."""
        self.scroll = max(0, min(self.max_scroll, self.scroll + rows))
        self._lay_out()

    def contains(self, pos: tuple[float, float]) -> bool:
        """Whether a screen position is on the open book.

        Returns:
            bool: True if the book is open there.

        """
        return self.open and self.usable and self.rect.contains_point(*pos)

    def entry_at(self, pos: tuple[float, float]) -> int | None:
        """Find the recipe drawn at a screen position.

        Returns:
            int | None: Its index among the recipes, or `None`.

        """
        if not self.contains(pos) or self.grid is None:
            return None
        slot = self.grid.slot_at(pos, hotbar_only=False)
        return None if slot is None else self.shown[slot]

    def stack_at(self, pos: tuple[float, float]) -> ItemStack | None:
        """Find what the recipe or ingredient at a screen position is.

        Returns:
            ItemStack | None: A recipe's result, or the item an ingredient
            of the details calls for, for the tooltip; else `None`.

        """
        index = self.entry_at(pos)
        if index is None:
            found = self.need_at(pos)
            return None if found is None else found[0]
        entry = self.entries[index]
        return ItemStack(entry.result, entry.amount)

    def entry_rect(self, index: int) -> Rect | None:
        """Find where a recipe is drawn.

        Returns:
            Rect | None: The inside of its slot; `None` if it is scrolled
            out of sight or filtered out.

        """
        shown = self.shown
        if self.grid is None or index not in shown:
            return None
        slot = shown.index(index)
        if slot not in self.grid.shown(hotbar_only=False):
            return None
        return self.grid.slot_rect(slot)

    def draw(
        self,
        batch: SpriteBatch,
        hud: Hud,
        inventory: Inventory,
        mouse: tuple[float, float],
    ) -> None:
        """Draw the frame, the details and the visible recipes.

        Recipes that can be made now are outlined; the others are shaded.
        """
        grid = self.grid
        if not self.open or grid is None:
            return
        style = hud.style
        hud.draw_panel(
            batch, self.rect, self.heading, title_lit=self.on_title(mouse)
        )
        totals = have(inventory)
        shown = self.shown
        hovered = self.entry_at(mouse)
        if hovered is not None:
            self.pointed = hovered
        shade = rgba(style.color("button_inner"), UNMADE_VEIL)
        for slot in grid.shown(hotbar_only=False):
            index = shown[slot]
            entry = self.entries[index]
            inner = grid.slot_rect(slot)
            made = can_make(entry, totals)
            hud.draw_slot(
                batch,
                inner,
                ItemStack(entry.result, entry.amount),
                grid.border,
                SlotLook(hovered=index == hovered, selected=made),
            )
            if not made:
                batch.shape((inner.x, inner.y, inner.w, inner.h), shade)
        self._draw_detail(batch, hud)
        self._draw_scrollbar(batch, hud)

    def _draw_detail(self, batch: SpriteBatch, hud: Hud) -> None:
        """Spell out the recipe pointed at: result, ingredients, station.

        Its name is in the tooltip, as for every item.
        """
        grid = self.grid
        if grid is None:
            return
        style, text = hud.style, hud.text
        strip = self.detail
        line = strip.bottom - scaled(grid, LINE_HEIGHT) / 2
        dim = rgba(style.color("text_dim"))
        small = style.font(SMALL_SIZE)
        listed = bool(self.shown)
        if self.pointed is None or not listed:
            # A long hint (in another language) wraps instead of running out.
            hint = HINT_FILTER if self.stations and not self.smelting else HINT
            height = text.measure("Mg", small)[1]
            lines = wrap_to_width(
                text, tr(hint if listed else EMPTY), small, strip.w
            )
            if (
                listed
                and hint is HINT_FILTER
                and len(lines) * height > strip.h
            ):
                # Too long for the strip even wrapped: keep the short one.
                lines = wrap_to_width(text, tr(HINT), small, strip.w)
            lines = lines[: max(1, int(strip.h // height))]
            top = strip.center[1] - len(lines) * height / 2
            for index, part in enumerate(lines):
                text.draw(
                    batch,
                    text.fit(part, small, strip.w),
                    (strip.x, top + (index + 0.5) * height),
                    TextStyle(
                        size=small, color=dim, anchor=Anchor.MIDDLE_LEFT
                    ),
                )
            return
        entry = self.entries[self.pointed]
        self._draw_needs(batch, hud, entry)
        label = station_label(entry.station) or entry.grid
        if label:
            text.draw(
                batch,
                text.fit(tr(label), small, strip.w),
                (strip.x, line),
                TextStyle(size=small, color=dim, anchor=Anchor.MIDDLE_LEFT),
            )

    def _need_rects(self, entry: Entry) -> list[Rect]:
        """Place the ingredient icons of the details, as far as they fit.

        Returns:
            list[Rect]: A square for each ingredient, in order; the last
            ones are left out when the strip is too narrow.

        """
        grid = self.grid
        if grid is None:
            return []
        size = grid.slot_size
        step = size + grid.padding
        after = grid.snap(grid.origin[0] + step * (1 + ARROW_STEPS))
        rects: list[Rect] = []
        for number in range(len(entry.needs)):
            left = after + number * size
            if left + size > self.detail.right:
                break
            rects.append(Rect(left, self.detail.y, size, size))
        return rects

    def need_at(
        self, pos: tuple[float, float]
    ) -> tuple[ItemStack, Rect] | None:
        """Find the ingredient drawn in the details at a screen position.

        Returns:
            tuple[ItemStack, Rect] | None: What it takes, with the first of
            the items that fit, and where its icon is; `None` over no
            ingredient.

        """
        if (
            not self.open
            or self.grid is None
            or self.pointed is None
            or not self.shown
        ):
            return None
        entry = self.entries[self.pointed]
        for need, rect in zip(
            entry.needs, self._need_rects(entry), strict=False
        ):
            if rect.contains_point(*pos):
                return ItemStack(need.choices[0], need.amount), rect
        return None

    def _draw_needs(self, batch: SpriteBatch, hud: Hud, entry: Entry) -> None:
        """Draw a recipe's result, an arrow and what it uses, in a row."""
        grid = self.grid
        if grid is None:
            return
        size = grid.slot_size
        step = size + grid.padding
        x = grid.origin[0]
        cy = self.detail.y + size / 2
        hud.draw_stack(
            batch, ItemStack(entry.result, entry.amount), (x + size / 2, cy)
        )
        after = grid.snap(x + step * (1 + ARROW_STEPS))
        hud.text.draw(
            batch,
            "<",
            (grid.snap((x + size + after) / 2), cy),
            TextStyle(
                size=hud.style.font(hud.style.button.font_size),
                color=rgba(hud.style.color("text_dim")),
                anchor=Anchor.CENTER,
            ),
        )
        # Ingredients sit a slot apart, not a step: four columns hold three.
        for need, rect in zip(
            entry.needs, self._need_rects(entry), strict=False
        ):
            hud.draw_stack(
                batch,
                ItemStack(need.choices[0], need.amount),
                (rect.x + size / 2, cy),
            )

    def _draw_scrollbar(self, batch: SpriteBatch, hud: Hud) -> None:
        """Show how far the grid is scrolled, if it scrolls."""
        grid = self.grid
        if grid is None or grid.max_scroll <= 0:
            return
        style = hud.style
        slots = grid.bounds(hotbar_only=False)
        height = slots.h * grid.rows_shown / grid.rows
        top = slots.y + (slots.h - height) * grid.scroll / grid.max_scroll
        bar = style.px(SCROLLBAR_WIDTH)
        x = self.rect.right - (scaled(grid, PANEL_PAD) + bar) / 2
        batch.shape(
            (x, top, bar, height),
            rgba(style.color("text_dim"), 0.6),
            radius=bar / 2,
        )
