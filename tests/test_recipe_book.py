# Copyright (c) 2026 Schunche
"""The recipe book: what recipes need and what the player can make."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest

from sch5n.client.recipe_book import (
    COLUMNS,
    MIN_COLUMNS,
    MIN_LEVEL_ROWS,
    RecipeBook,
    can_make,
    entries,
    fill_refusal,
    have,
    smelting_entries,
)
from sch5n.client.style import Style
from sch5n.client.ui import InventoryLayout
from sch5n.game.config import GUI_PIXELS_AT_ONE
from sch5n.game.content import load_ui
from sch5n.game.inventory import Inventory, ItemStack
from sch5n.i18n import set_language
from sch5n.utility import path

if TYPE_CHECKING:
    from sch5n.client.recipe_book import Entry
    from sch5n.game.content import Content

AREA = (96.0, 48.0, 892.0, 1000.0)
"""Left, top, right and bottom of a roomy free area, on every UI pixel."""
PIXELS = (2, 3, 4, 6)
"""UI pixel sizes to try: 67% to 200%."""
SEVERAL = 2
"""Ingredients that make a row worth pointing along."""


@pytest.fixture(scope="module")
def ui() -> Style:
    """Load the real GUI style.

    Returns:
        Style: The style from `ui.json` with its default theme.

    """
    config = load_ui(path.DATA_DIR)
    return Style(config, config.default_theme)


def slots(ui: Style, pixel: int) -> InventoryLayout:
    """Lay out the player's slots at a UI pixel size.

    Returns:
        InventoryLayout: Ten slots a row, as in the game.

    """
    return InventoryLayout.create(10, 50, ui, pixel)


def entry_for(content: Content, item: str) -> Entry:
    """Find the first entry that makes an item.

    Returns:
        Entry: The entry.

    """
    return next(e for e in entries(content) if e.result.name == item)


def test_every_recipe_has_an_entry(content: Content) -> None:
    """Entries cover the recipes, with their ingredient amounts."""
    book = entries(content)
    assert len(book) == len(content.recipes)
    pickaxe = entry_for(content, "stone_pickaxe")
    amounts = {n.choices[0].name: n.amount for n in pickaxe.needs}
    assert amounts == {"cobblestone": 3, "stick": 2}
    assert pickaxe.grid == "3x3"
    planks = next(e for e in book if not e.grid)
    assert planks.needs[0].amount == 1


def test_what_can_be_made(content: Content) -> None:
    """Recipes light up once every ingredient is in the inventory."""
    inventory = Inventory(content.game.inventory.size)
    entry = entry_for(content, "wooden_pickaxe")
    assert not can_make(entry, have(inventory))
    inventory.slots[0] = ItemStack(content.items["oak_planks"], 3)
    inventory.slots[1] = ItemStack(content.items["stick"], 1)
    assert not can_make(entry, have(inventory))
    inventory.slots[2] = ItemStack(content.items["stick"], 1)
    assert can_make(entry, have(inventory))


def test_a_refused_recipe_says_what_is_missing(content: Content) -> None:
    """Clicking a recipe that cannot be laid out names the shortfall."""
    inventory = Inventory(content.game.inventory.size)
    inventory.stations = frozenset({"bench"})
    entry = entry_for(content, "wooden_pickaxe")
    inventory.slots[0] = ItemStack(content.items["oak_planks"], 3)
    inventory.slots[1] = ItemStack(content.items["stick"], 1)
    assert fill_refusal(entry, inventory) == "Missing: 1 Stick"
    inventory.slots[2] = ItemStack(content.items["stick"], 1)
    assert fill_refusal(entry, inventory) is None


def test_a_recipe_of_a_station_out_of_reach_names_it(
    content: Content,
) -> None:
    """With the ingredients in hand, the missing station is named."""
    inventory = Inventory(content.game.inventory.size)
    entry = next(e for e in entries(content) if e.station == "smithy")
    for slot, need in enumerate(entry.needs):
        inventory.slots[slot] = ItemStack(need.choices[0], need.amount)
    assert fill_refusal(entry, inventory) == (
        "Needs a workstation nearby: Smithy"
    )
    inventory.stations = frozenset({"smithy"})
    assert fill_refusal(entry, inventory) is None


def test_an_ingredient_with_several_choices_says_so(content: Content) -> None:
    """Any plank will do, so the refusal does not insist on one kind."""
    inventory = Inventory(content.game.inventory.size)
    entry = entry_for(content, "chest")
    inventory.stations = frozenset({"bench"})
    refusal = fill_refusal(entry, inventory)
    assert refusal is not None
    assert "or similar" in refusal


def test_the_missing_amounts_are_counted_in_the_language(
    content: Content,
) -> None:
    """Several of a missing item are in the plural; Hungarian keeps one."""
    inventory = Inventory(content.game.inventory.size)
    inventory.stations = frozenset({"bench"})
    entry = entry_for(content, "wooden_pickaxe")
    assert fill_refusal(entry, inventory) == (
        "Missing: 3 Oak Planks or similar, 2 Sticks"
    )
    set_language("hu")
    assert fill_refusal(entry, inventory) == (
        "Hiányzik: 3 Tölgy deszka vagy hasonló, 2 Bot"
    )


def test_a_smelting_recipe_needs_the_ore_but_no_station(
    content: Content,
) -> None:
    """The open furnace is the station: only a missing ore is refused."""
    inventory = Inventory(content.game.inventory.size)
    entry = next(
        e
        for e in smelting_entries(content)
        if e.needs[0].choices[0].name == "iron_ore"
    )
    assert fill_refusal(entry, inventory, station=False) == (
        "Missing: 1 Iron Ore"
    )
    inventory.slots[0] = ItemStack(content.items["iron_ore"], 1)
    assert fill_refusal(entry, inventory, station=False) is None


def test_items_in_the_crafting_grid_count_as_held(content: Content) -> None:
    """A recipe is laid out after the grid is cleared, so the grid counts."""
    inventory = Inventory(content.game.inventory.size)
    inventory.crafting[0] = ItemStack(content.items["oak_planks"], 3)
    assert have(inventory) == {"oak_planks": 3}


def test_scrolling_stays_in_bounds(content: Content, ui: Style) -> None:
    """The grid scrolls by whole rows, only as far as it has recipes."""
    book = RecipeBook(content)
    book.place(slots(ui, 3), (100, 50, 892, 420))
    assert book.usable
    book.open = True
    assert book.contains((120, 80))
    assert not book.contains((5, 5))
    book.scroll_by(-5)
    assert book.scroll == 0
    book.scroll_by(1000)
    assert book.scroll == book.max_scroll > 0
    grid = book.grid
    assert grid is not None
    assert grid.scroll == book.scroll
    assert book.visible_rows * grid.columns < len(book.entries)
    book.place(slots(ui, 3), (10, 50, 192, 500))
    assert not book.usable


@pytest.mark.parametrize("pixel", PIXELS)
def test_the_book_is_a_grid_sized_to_its_recipes(
    content: Content, ui: Style, pixel: int
) -> None:
    """Recipes sit in slots like the inventory's, in a frame that fits.

    The frame is no wider or taller than the free area, and no taller
    than its recipes need: the smelting list is short.
    """
    base = slots(ui, pixel)
    for book in (RecipeBook(content), RecipeBook(content, smelting=True)):
        book.place(base, AREA)
        grid = book.grid
        assert grid is not None
        assert MIN_COLUMNS <= grid.columns <= COLUMNS
        assert grid.slot_size == base.slot_size
        assert grid.padding == base.padding
        rect = book.rect
        assert rect.right <= AREA[2]
        assert rect.bottom <= AREA[3]
        cells = grid.bounds(hotbar_only=False)
        assert rect.x < cells.x
        assert cells.right < rect.right
        assert book.detail.bottom < cells.y
        assert cells.bottom < rect.bottom
        assert book.visible_rows <= -(-len(book.entries) // grid.columns)
        for value in (rect.x, rect.y, rect.w, rect.h, *grid.origin):
            assert value % pixel == 0, value
    smelting = RecipeBook(content, smelting=True)
    smelting.place(base, AREA)
    assert smelting.max_scroll == 0


def test_a_long_hint_stays_in_the_strip_under_the_title(
    content: Content, ui: Style
) -> None:
    """A filter hint too long for a narrow book falls back to the short one."""
    book = RecipeBook(content)
    book.place(slots(ui, 2), (0.0, 0.0, 330.0, 1000.0))
    text = MagicMock()
    text.measure.side_effect = lambda s, _size: (len(s) * 8, 16)
    text.fit.side_effect = lambda s, *_a: s
    hud = MagicMock(style=ui, text=text)
    with patch(
        "sch5n.client.recipe_book.tr",
        lambda s: "x " * 40 if s.startswith("Point at a recipe,") else s,
    ):
        book._draw_detail(MagicMock(), hud)  # ruff: ignore[private-member-access]
    drawn = [call.args[1] for call in text.draw.call_args_list]
    assert drawn
    assert len(drawn) * 16 <= book.detail.h
    assert "x" not in "".join(drawn)


@pytest.mark.parametrize("pixel", PIXELS)
def test_the_book_stays_level_with_the_panels_beside_it(
    content: Content, ui: Style, pixel: int
) -> None:
    """It ends by the bottom of its neighbours when enough rows fit there."""
    base = slots(ui, pixel)
    book = RecipeBook(content)
    book.place(base, AREA)
    tallest = book.rect.bottom
    level = AREA[1] + (tallest - AREA[1]) / 2
    book.place(base, AREA, level=level)
    if book.rect.bottom <= level:
        assert book.visible_rows >= MIN_LEVEL_ROWS
    else:
        assert book.rect.bottom == tallest
    if pixel <= GUI_PIXELS_AT_ONE:
        assert book.rect.bottom <= level
    book.place(base, AREA, level=AREA[1] + 1)
    assert book.rect.bottom == tallest


@pytest.mark.parametrize("pixel", PIXELS)
def test_clicks_find_the_recipe_drawn_there(
    content: Content, ui: Style, pixel: int
) -> None:
    """Each slot, and the gap around it, is its own recipe; nothing else.

    That holds scrolled and narrowed to a station too.
    """
    book = RecipeBook(content)
    book.open = True
    book.place(slots(ui, pixel), (100, 50, 892, 600))
    for step in (0, 1, book.max_scroll):
        book.scroll_by(step - book.scroll)
        grid = book.grid
        assert grid is not None
        for slot in grid.shown(hotbar_only=False):
            index = book.shown[slot]
            inner = book.entry_rect(index)
            assert inner is not None
            assert book.entry_at(inner.center) == index
            corner = (inner.x - grid.border, inner.y - grid.border)
            assert book.entry_at(corner) == index
            stack = book.stack_at(inner.center)
            assert stack is not None
            assert stack.item is book.entries[index].result
        assert book.entry_at(book.detail.center) is None
        assert book.entry_at((book.rect.x + 1, book.rect.y + 1)) is None
        first = grid.shown(hotbar_only=False)[0]
        if first > 0:
            assert book.entry_rect(book.shown[first - 1]) is None
    book.cycle_filter()
    book.cycle_filter()
    assert book.filter == book.stations[0]
    grid = book.grid
    assert grid is not None
    assert grid.slot_count == len(book.shown)
    for slot in grid.shown(hotbar_only=False):
        index = book.shown[slot]
        inner = book.entry_rect(index)
        assert inner is not None
        assert book.entry_at(inner.center) == index
        assert book.entries[index].station == book.filter


def test_an_ingredient_of_the_details_names_itself(
    content: Content, ui: Style
) -> None:
    """Pointing at an ingredient icon gives its item, with its amount."""
    book = RecipeBook(content)
    book.open = True
    book.place(slots(ui, 3), (100, 50, 892, 600))
    grid = book.grid
    assert grid is not None
    row = book.detail.y + grid.slot_size / 2
    assert book.need_at((book.detail.right - 1, row)) is None
    index = next(
        i for i in book.shown if len(book.entries[i].needs) >= SEVERAL
    )
    book.pointed = index
    found: list[tuple[str, int]] = []
    for x in range(int(book.detail.x), int(book.detail.right)):
        hit = book.need_at((x, row))
        if hit is not None:
            need, rect = hit
            assert rect.contains_point(x, row)
            stack = book.stack_at((x, row))
            assert stack is not None
            assert (stack.item, stack.amount) == (need.choices[0], need.amount)
            if not found or found[-1][0] != stack.item.name:
                found.append((stack.item.name, stack.amount))
    needs = book.entries[index].needs
    assert found == [
        (n.choices[0].name, n.amount) for n in needs[: len(found)]
    ]
    assert len(found) >= SEVERAL
    assert book.need_at((book.rect.x + 1, book.rect.y + 1)) is None


def test_the_title_cycles_the_filter(content: Content, ui: Style) -> None:
    """The title strip, not the details or the grid, narrows the list."""
    book = RecipeBook(content)
    book.open = True
    book.place(slots(ui, 3), AREA)
    rect = book.rect
    assert book.on_title((rect.x + 4, rect.y + 4))
    assert not book.on_title(book.detail.center)
    grid = book.grid
    assert grid is not None
    assert not book.on_title(grid.slot_rect(0).center)
    size = book.rect
    book.cycle_filter()
    assert book.heading == "Recipes: By hand"
    assert book.rect == size


def test_the_book_is_sorted_by_group_kind_and_tier(content: Content) -> None:
    """Groups come in order; armor runs head to feet, weaker tiers first."""
    from sch5n.client.recipe_book import (  # ruff: ignore[import-outside-top-level]
        CATEGORIES,
        category_of,
    )

    book = RecipeBook(content)
    assert sorted(book.order) == list(range(len(book.entries)))
    groups = [
        CATEGORIES.index(category_of(book.entries[i].result))
        for i in book.order
    ]
    assert groups == sorted(groups)
    names = [book.entries[i].result.name for i in book.order]
    armor = [
        n for n in names if content.items[n].spec.armor and n.endswith("boots")
    ]
    assert armor[0] == "cloth_boots"
    assert names.index("copper_helmet") < names.index("copper_chestplate")
    assert names.index("copper_chestplate") < names.index("copper_leggings")
    assert names.index("copper_leggings") < names.index("copper_boots")
    assert names.index("wooden_pickaxe") < names.index("stone_pickaxe")
    assert names.index("stone_pickaxe") < names.index("iron_pickaxe")
    assert names.index("stone_pickaxe") < names.index("stone_axe")
    assert names.index("wooden_sword") < names.index("copper_helmet")


def test_book_lists_only_recipes_made_of_items_once_held(
    content: Content,
) -> None:
    """Recipes with an ingredient never held stay out of the list."""
    book = RecipeBook(content)
    everything = len(book.shown)
    book.know(frozenset())
    assert book.shown == []
    names = {
        item.name for e in book.entries for n in e.needs for item in n.choices
    }
    book.know(frozenset(names))
    assert len(book.shown) == everything
    wood = book.entries[book.shown[0]]
    book.know(frozenset({c.name for n in wood.needs for c in n.choices[:1]}))
    assert book.seen is not None
    assert all(
        any(c.name in book.seen for c in n.choices)
        for i in book.shown
        for n in book.entries[i].needs
    )
    assert 0 < len(book.shown) < everything


def test_the_book_groups_swords_hoes_and_boss_gear_sensibly(
    content: Content,
) -> None:
    """Swords are weapons, hoes tools; leather follows cloth."""
    from sch5n.client.recipe_book import (  # ruff: ignore[import-outside-top-level]
        category_of,
    )

    for name in ("wooden_sword", "platinum_sword", "frost_blade", "bow"):
        assert category_of(content.items[name]) == "weapons", name
    for name in ("wooden_hoe", "iron_hoe", "stone_hammer"):
        assert category_of(content.items[name]) == "tools", name
    book = RecipeBook(content)
    names = [book.entries[i].result.name for i in book.order]
    for before, after in (
        ("cloth_boots", "leather_boots"),
        ("leather_boots", "copper_boots"),
        ("wooden_lopper", "wooden_hoe"),
        ("platinum_sword", "frost_blade"),
        ("frost_blade", "sun_blade"),
        ("sun_blade", "bog_blade"),
        ("bog_blade", "abyss_blade"),
        ("abyss_blade", "bow"),
    ):
        assert names.index(before) < names.index(after), (before, after)


def test_the_book_lists_a_recipe_once_however_it_is_laid_out(
    content: Content,
) -> None:
    """The arrow fits the grid five ways but is one tile."""
    book = RecipeBook(content)
    listed = [book.entries[i].result.name for i in book.shown]
    assert listed.count("arrow") == 1
    # Different ingredients are different recipes: they all stay.
    assert listed.count("stew") == len([
        r for r in content.recipes if r.result.item == "stew"
    ])
    seen = set()
    for i in book.shown:
        entry = book.entries[i]
        key = (
            entry.result.name,
            entry.amount,
            entry.station,
            tuple(sorted((n.choices[0].name, n.amount) for n in entry.needs)),
        )
        assert key not in seen, key
        seen.add(key)
