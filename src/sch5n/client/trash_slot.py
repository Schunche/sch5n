# Copyright (c) 2026 Schunche
"""The trash slots of the open inventory.

A stack put into one is destroyed for good. Only creative games have them:
one under the armor slots, and a second one beside the item palette, where
stacks are thrown away most. Survival has the trash can block instead.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from sch5n.client.hud import SlotLook
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.i18n import tr

if TYPE_CHECKING:
    from sch5n.client.hud import Hud
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.ui import InventoryLayout
    from sch5n.math.rect import Rect

HINT = "trash"
"""Silhouette of an empty trash slot, see `assets.SLOT_HINTS`."""
LABEL = "Trash"
LABEL_STYLE = TextStyle(
    size=14, color=rgba((220, 220, 230)), anchor=Anchor.BOTTOM_RIGHT
)
"""Style of the word left of the slot under the armor."""
LABEL_GAP = 6
"""Space between that word and the slot."""
LABEL_DROP = 8
"""How far the word's bottom edge lies below the middle of the slot."""


def _single(
    base: InventoryLayout, origin: tuple[float, float]
) -> InventoryLayout:
    """Lay out one slot like the slots of `base`.

    Returns:
        InventoryLayout: A layout of a single slot at `origin`.

    """
    return replace(
        base,
        columns=1,
        slot_count=1,
        cells=(),
        rows_shown=0,
        scroll=0,
        origin=origin,
    )


@dataclass(slots=True)
class TrashSlots:
    """Where the trash slots are, and how they are drawn."""

    main: InventoryLayout | None = None
    """The slot under the armor, in creative games."""
    beside: InventoryLayout | None = None
    """The one beside the creative palette, if it is drawn and has room."""

    def place_main(self, armor: InventoryLayout, gap: float) -> None:
        """Put the slot under the last armor slot, `gap` below the row."""
        last = armor.slot_rect(armor.slot_count - 1)
        first = armor.slot_rect(0)
        step = armor.slot_size + armor.padding
        self.main = _single(armor, (last.x, first.y + step + gap))

    def place_beside(
        self,
        base: InventoryLayout,
        frame: Rect | None,
        right: float,
        gap: float,
    ) -> None:
        """Put the slot right of the palette's frame, if there is room.

        `frame` is `None` while the palette is not shown; `right` is how far
        right a slot may reach, clear of the HUD's right column.
        """
        self.beside = None
        if frame is None:
            return
        layout = _single(base, (frame.right + gap + base.border, frame.y))
        if layout.bounds(hotbar_only=False).right <= right:
            self.beside = layout

    @property
    def layouts(self) -> list[InventoryLayout]:
        """Every trash slot that is shown."""
        return [m for m in (self.main, self.beside) if m is not None]

    def at(self, pos: tuple[float, float]) -> bool:
        """Whether a screen position is on a trash slot.

        Returns:
            bool: True if so.

        """
        return any(
            m.slot_at(pos, hotbar_only=False) is not None for m in self.layouts
        )

    def rect_at(self, pos: tuple[float, float]) -> Rect | None:
        """Find the trash slot under a screen position.

        Returns:
            Rect | None: Where the slot is, `None` if `pos` is on none.

        """
        return next(
            (m.slot_rect(0) for m in self.layouts if self.at_layout(m, pos)),
            None,
        )

    def draw(
        self, hud: Hud, batch: SpriteBatch, mouse: tuple[float, float]
    ) -> None:
        """Draw the slots, empty, with the silhouette of a bin."""
        for layout in self.layouts:
            hud.draw_slot(
                batch,
                layout.slot_rect(0),
                None,
                layout.border,
                SlotLook(hovered=self.at_layout(layout, mouse), hint=HINT),
            )
        main = self.main
        if main is not None:
            rect = main.slot_rect(0)
            px = hud.style.px
            hud.text.draw_shadowed(
                batch,
                tr(LABEL),
                (
                    rect.x - main.border - px(LABEL_GAP),
                    rect.center[1] + px(LABEL_DROP),
                ),
                replace(LABEL_STYLE, size=hud.style.font(LABEL_STYLE.size)),
            )

    @staticmethod
    def at_layout(layout: InventoryLayout, pos: tuple[float, float]) -> bool:
        """Whether a screen position is on the slot of one layout.

        Returns:
            bool: True if so.

        """
        return layout.slot_at(pos, hotbar_only=False) is not None
