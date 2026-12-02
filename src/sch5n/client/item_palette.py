# Copyright (c) 2026 Schunche
"""The creative palette: every item, to take a full stack of."""

from __future__ import annotations

import unicodedata
from dataclasses import replace
from typing import TYPE_CHECKING

from sch5n.client.hud import SlotLook
from sch5n.client.recipe_book import Entry, scaled, sort_key
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.ui import PANEL_PAD, PANEL_TITLE, TextField
from sch5n.game.inventory import ItemStack
from sch5n.i18n import tr
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from sch5n.client.hud import Hud
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.ui import InventoryLayout
    from sch5n.game.content import Content, ItemDef

COLUMNS = 8
"""Most slots in a row of the palette."""
MIN_COLUMNS = 3
"""Fewest slots in a row worth showing."""
SEARCH_HEIGHT = 28
SEARCH_GAP = 4
MAX_SEARCH = 32
SCROLLBAR_WIDTH = 4
HINT_SIZE = 12
HINT_INDENT = 8
"""Pixels between the search field's edge and its placeholder."""
Area = tuple[float, float, float, float]
"""Left, top, right and bottom of the free space on screen."""


def _plain(text: str) -> str:
    """Lower the case and drop the accents, so "tolgy" finds "Tölgy".

    Returns:
        str: The text to compare.

    """
    return "".join(
        char
        for char in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(char)
    )


def _words(item: ItemDef) -> str:
    """Everything a search may match in an item.

    Returns:
        str: Its name, its title and the title in the language in use,
        without accents and in lower case.

    """
    return _plain(
        f"{item.name.replace("_", " ")} {item.spec.name} {tr(item.spec.name)}"
    )


class ItemPalette:
    """A framed, scrolling grid of all items with a search field."""

    def __init__(self, content: Content) -> None:
        """List the items by group, then kind, then material."""
        self.items = sorted(
            content.items, key=lambda item: sort_key(Entry(item, 1, (), ""))
        )
        self.shown = self.items
        """The items that match the search, in order."""
        self.search = TextField(
            "palette", "", Rect(0, 0, 0, 0), "", MAX_SEARCH
        )
        self.focused = False
        """Whether keys go to the search field."""
        self.scroll = 0
        """Rows scrolled past."""
        self.frame = Rect(0, 0, 0, 0)
        self.grid: InventoryLayout | None = None
        """Where the slots are, `None` while there is no room."""
        self._query = ""
        self._base: InventoryLayout | None = None
        self._area: Area = (0, 0, 0, 0)

    @property
    def usable(self) -> bool:
        """Whether there is room to draw it."""
        return self.grid is not None

    def place(self, base: InventoryLayout, area: Area) -> None:
        """Fit the palette into the free area, top left to bottom right.

        `base` gives the size and spacing of the slots.
        """
        self._base, self._area = base, area
        left, top, right, bottom = area
        pad = scaled(base, PANEL_PAD)
        field_top = top + scaled(base, PANEL_TITLE) + scaled(base, SEARCH_GAP)
        border = base.border
        step = base.slot_size + base.padding
        inside = 2 * (pad + border)
        columns = min(
            COLUMNS, int((right - left - inside + base.padding) // step)
        )
        grid_top = field_top + scaled(base, SEARCH_HEIGHT) + pad
        fit = int(
            (bottom - grid_top - pad - 2 * border + base.padding) // step
        )
        if columns < MIN_COLUMNS or fit < 1:
            self.grid = None
            return
        rows = -(-len(self.shown) // columns)
        every = -(-len(self.items) // columns)
        visible = min(fit, every)
        self.scroll = max(0, min(self.scroll, rows - visible))
        self.grid = replace(
            base,
            columns=columns,
            slot_count=len(self.shown),
            cells=(),
            origin=(left + pad + border, grid_top + border),
            rows_shown=visible,
            scroll=self.scroll,
        )
        self.frame = Rect(
            left,
            top,
            columns * step - base.padding + inside,
            grid_top - top + visible * step - base.padding + 2 * border + pad,
        )
        self.search.rect = Rect(
            left + pad,
            field_top,
            self.frame.w - 2 * pad,
            grid_top - pad - field_top,
        )

    def refresh(self) -> None:
        """Filter the items again if the search text changed."""
        query = _plain(self.search.text.strip())
        if query == self._query:
            return
        self._query = query
        words = query.split()
        self.shown = [
            item
            for item in self.items
            if all(word in _words(item) for word in words)
        ]
        self.scroll = 0
        if self._base is not None:
            self.place(self._base, self._area)

    def contains(self, pos: tuple[float, float]) -> bool:
        """Whether a screen position is on the palette.

        Returns:
            bool: True if it is drawn there.

        """
        return self.usable and self.frame.contains_point(*pos)

    def on_search(self, pos: tuple[float, float]) -> bool:
        """Whether a screen position is on the search field.

        Returns:
            bool: True if so.

        """
        return self.usable and self.search.contains(pos)

    def item_at(self, pos: tuple[float, float]) -> ItemDef | None:
        """Find the item drawn at a screen position.

        Returns:
            ItemDef | None: The item, or `None`.

        """
        if self.grid is None:
            return None
        index = self.grid.slot_at(pos, hotbar_only=False)
        return None if index is None else self.shown[index]

    def scroll_by(self, rows: int) -> None:
        """Move the grid by rows, keeping it within its bounds."""
        grid = self.grid
        if grid is None:
            return
        self.scroll = max(0, min(grid.max_scroll, self.scroll + rows))
        if self._base is not None:
            self.place(self._base, self._area)

    def draw(
        self,
        batch: SpriteBatch,
        hud: Hud,
        mouse: tuple[float, float],
        *,
        caret: bool,
    ) -> None:
        """Draw the frame, the search field and the visible slots."""
        text, style = hud.text, hud.style
        grid = self.grid
        if grid is None:
            return
        hud.draw_panel(batch, self.frame, tr("Items"))
        self.search.track_mouse(mouse)
        self.search.draw(batch, text, style, focused=self.focused, caret=caret)
        px = style.px
        dim = TextStyle(
            size=style.font(HINT_SIZE),
            color=rgba(style.color("text_dim")),
            anchor=Anchor.MIDDLE_LEFT,
        )
        rect = self.search.rect
        if not self.search.text and not self.focused:
            text.draw(
                batch,
                tr("Search"),
                (rect.x + px(HINT_INDENT), rect.center[1]),
                dim,
            )
        if not self.shown:
            text.draw(
                batch,
                tr("No items"),
                (grid.origin[0], grid.origin[1] + grid.slot_size / 2),
                dim,
            )
        hovered = grid.slot_at(mouse, hotbar_only=False)
        for index in grid.shown(hotbar_only=False):
            hud.draw_slot(
                batch,
                grid.slot_rect(index),
                ItemStack(self.shown[index]),
                grid.border,
                SlotLook(hovered=index == hovered),
            )
        if grid.max_scroll > 0:
            slots = grid.bounds(hotbar_only=False)
            height = slots.h * grid.rows_shown / grid.rows
            top = slots.y + (slots.h - height) * grid.scroll / grid.max_scroll
            bar = px(SCROLLBAR_WIDTH)
            x = self.frame.right - (px(PANEL_PAD) + bar) / 2
            batch.shape(
                (x, top, bar, height),
                rgba(style.color("text_dim"), 0.6),
                radius=bar / 2,
            )
