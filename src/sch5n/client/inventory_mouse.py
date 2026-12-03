# Copyright (c) 2026 Schunche
"""Mouse gestures on the open inventory: clicks, drags and double clicks.

The server makes every change. Here a gesture becomes the action to ask it
for.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.game.crafting import crafted
from sch5n.game.inventory import HOTBAR_SIZE
from sch5n.game.smelting import FUEL, OUTPUT
from sch5n.i18n import tr
from sch5n.net.protocol import InventoryAction

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.client.window import MouseButtonEvent
    from sch5n.game.content import Content
    from sch5n.game.inventory import Inventory, ItemStack
    from sch5n.net.client import ClientSession

DOUBLE_CLICK_SECONDS = 0.35
"""Longest pause between the two clicks of a double click."""
BUTTONS = (keys.MOUSE_BUTTON_LEFT, keys.MOUSE_BUTTON_RIGHT)
TRAIL_STEP = 6.0
"""Pixels between the points checked along a fast mouse move, so a sweep
skips no slot."""


class SpotKind(Enum):
    """Where a slot is: what a shift click on it does depends on it."""

    BAG = auto()
    """The inventory, numbered like `Inventory.locate`; the crafting grid
    follows it."""
    CHEST = auto()
    """The open chest or furnace."""
    ARMOR = auto()
    """The armor slots."""
    PALETTE = auto()
    """The creative item palette."""


@dataclass(frozen=True, slots=True)
class Spot:
    """One slot, or palette item, a gesture can pass over."""

    kind: SpotKind
    key: int | str
    """Slot number, or the item's name on the palette."""


def _contents(*stores: Inventory | None) -> list[tuple[str, int] | None]:
    """List what slots hold, to tell whether a move changed anything.

    Returns:
        list[tuple[str, int] | None]: Item name and amount of each slot,
        the crafting grid and the armor of every inventory given.

    """
    return [
        None if stack is None else (stack.item.name, stack.amount)
        for store in stores
        if store is not None
        for stack in (*store.slots, *store.crafting, *store.armor)
    ]


def _bag_full(key: int, chest: Inventory | None, *, furnace: bool) -> str:
    """Name what is full when a shift click on a slot of the bag fails.

    Returns:
        str: The notice.

    """
    if furnace:
        return tr("The furnace slot is full")
    if chest is not None:
        return tr("The chest is full")
    return (
        tr("The backpack is full")
        if key < HOTBAR_SIZE
        else tr("The hotbar is full")
    )


def quick_move_outcome(
    inventory: Inventory,
    spot: Spot,
    chest: Inventory | None = None,
    *,
    span: tuple[int, int] | None = None,
    furnace: bool = False,
) -> tuple[bool, str | None]:
    """Try a shift click on a slot, as the server will do it.

    The move is tried on copies. `span` is where a furnace takes the slot's
    stack, `None` if it takes it nowhere.

    Returns:
        tuple[bool, str | None]: Whether the click would change anything
        (a spot not known to be empty counts, as does one this cannot
        judge) and the reason it moves nothing, `None` when something moves
        or the slot is empty and has nothing to say.

    """
    key = spot.key
    if not isinstance(key, int):
        return True, None
    size = len(inventory)
    mine = inventory.copy(share_land=True)
    theirs = None if chest is None else chest.copy(share_land=True)
    full = tr("Your inventory is full")
    match spot.kind:
        case SpotKind.BAG if 0 <= key < size:
            held = inventory[key] is not None
            if held and furnace and span is None:
                return False, tr("The furnace takes only ore and fuel")
            mine.quick_move(key, theirs, span)
            full = _bag_full(key, chest, furnace=furnace)
        case SpotKind.BAG if 0 <= key - size < len(inventory.crafting):
            held = inventory.crafting[key - size] is not None
            mine.stow_crafting(key - size)
        case SpotKind.CHEST if theirs is not None and 0 <= key < len(theirs):
            held = theirs[key] is not None
            mine.take_from(theirs, key)
        case SpotKind.ARMOR if 0 <= key < len(inventory.armor):
            held = inventory.armor[key] is not None
            mine.armor_quick(key)
        case _:
            return True, None
    unmoved = _contents(mine, theirs) == _contents(inventory, chest)
    if held and unmoved:
        return False, full
    return held, None


def quick_move_refusal(
    inventory: Inventory,
    spot: Spot,
    chest: Inventory | None = None,
    *,
    span: tuple[int, int] | None = None,
    furnace: bool = False,
) -> str | None:
    """Say why a shift click on a slot moves nothing.

    Returns:
        str | None: The reason; `None` when something moves, or the slot is
        empty and has nothing to say.

    """
    return quick_move_outcome(
        inventory, spot, chest, span=span, furnace=furnace
    )[1]


def furnace_click_refusal(
    cursor: ItemStack | None, slot: int, stack: ItemStack | None
) -> str | None:
    """Say why a click on a furnace slot with a stack in hand does nothing.

    The rules of `smelting.click_slot`: the fuel slot takes only fuel, and the
    result slot only gives.

    Returns:
        str | None: The reason; `None` when the click works, or nothing is in
        hand.

    """
    if cursor is None:
        return None
    if slot == FUEL and cursor.item.spec.fuel <= 0:
        return tr("The fuel slot takes only fuel")
    if slot == OUTPUT and not (stack is not None and cursor.can_merge(stack)):
        return tr("The result slot only gives: take it out")
    return None


def craft_refusal(
    inventory: Inventory, content: Content, *, everything: bool = False
) -> str | None:
    """Say why a click on the result slot of the crafting grid takes nothing.

    A plain click puts the whole result on the cursor, so a different stack
    in hand (or a full one) refuses it; a shift click, which crafts as many
    as fit, needs room in the inventory for one.

    Returns:
        str | None: The reason; `None` when something is made, or the grid
        makes nothing and there is nothing to say.

    """
    result = crafted(inventory, content)
    if result is None:
        return None
    if everything:
        if inventory.room_for(result.item) < result.amount:
            return tr("Your inventory is full")
        return None
    cursor = inventory.cursor
    if cursor is not None and not (
        cursor.can_merge(result) and cursor.room >= result.amount
    ):
        return tr("Put down the stack in hand first")
    return None


@dataclass(slots=True)
class QuickSweep:
    """Shift and drag with the left button: a shift click on every slot passed.

    Each slot is acted on once per sweep, however often the mouse crosses it.
    """

    act: Callable[[Spot], None]
    """Does the shift click of a spot."""
    _seen: set[Spot] | None = field(default=None, init=False)
    """Spots already moved in the sweep going on, `None` when there is none."""
    _pos: tuple[float, float] = field(default=(0.0, 0.0), init=False)
    """Where the mouse was last seen in the sweep."""
    explained: bool = field(default=False, init=False)
    """Whether the sweep has said why a slot would not move, or has already
    moved a slot. Either way the client's inventory is no longer what the
    server will act on, and one notice is all a gesture gets."""

    @property
    def active(self) -> bool:
        """Whether a sweep is going on."""
        return self._seen is not None

    def start(self, spot: Spot, pos: tuple[float, float]) -> None:
        """Begin a sweep on the slot that was pressed at `pos`."""
        self._seen = set()
        self._pos = pos
        self.explained = False
        self.visit(spot)

    def trail(self, pos: tuple[float, float]) -> list[tuple[float, float]]:
        """List the points a mouse move to `pos` passed over.

        A quick move can jump over slots between two events, so the line
        from the last position is sampled every `TRAIL_STEP` pixels.

        Returns:
            list[tuple[float, float]]: Points ending at `pos`.

        """
        (x0, y0), (x1, y1) = self._pos, pos
        self._pos = pos
        steps = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / TRAIL_STEP))
        return [
            (x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
            for i in range(1, steps + 1)
        ]

    def visit(self, spot: Spot | None) -> None:
        """Shift click a slot the mouse is over, unless it was already."""
        seen = self._seen
        if seen is None or spot is None or spot in seen:
            return
        seen.add(spot)
        self.act(spot)

    def stop(self) -> None:
        """End the sweep."""
        self._seen = None


@dataclass(slots=True)
class _Drag:
    button: int
    slots: list[int]
    """Slots visited, numbered like `Inventory.locate`."""

    @property
    def action(self) -> InventoryAction:
        if self.button == keys.MOUSE_BUTTON_LEFT:
            return InventoryAction.SPREAD
        return InventoryAction.SPREAD_SINGLE


def acts_on_world(
    *, inventory_open: bool, target: object | None, dragging: bool
) -> bool:
    """Whether a held mouse button should use the held item on the world.

    With the inventory shut it always does. With it open, clicks over the
    panel (no `target`) or while a stack is being dragged move stacks, and
    clicks on the world outside the panel still place and break blocks.

    Returns:
        bool: `True` if the world click goes through.

    """
    return not inventory_open or (target is not None and not dragging)


@dataclass(slots=True)
class InventoryMouse:
    """Turns mouse buttons on inventory slots into inventory actions.

    A stack on the cursor is put down when the button is let go, as the
    mouse may be dragged over more slots until then.
    """

    session: ClientSession
    quick: Callable[[Spot], None] = field(default=lambda _spot: None)
    """What a shift click does on a spot, for the sweep."""
    clock: Callable[[], float] = time.monotonic
    sweep: QuickSweep = field(init=False)
    _drag: _Drag | None = field(default=None, init=False)
    _last: tuple[int, float] | None = field(default=None, init=False)
    """Slot and time of the last left click."""
    _picked: int | None = field(default=None, init=False)
    """Slot a left click lifted a stack from, until the button is let go."""
    _picked_chest: int | None = field(default=None, init=False)
    """The same for a slot of the open chest."""

    def __post_init__(self) -> None:
        """Tie the sweep to `quick`."""
        self.sweep = QuickSweep(self.quick)

    @property
    def dragging(self) -> bool:
        """Whether a stack is dragged on the cursor or a shift sweep is on."""
        return self._drag is not None or self.sweep.active

    def begin_sweep(self, spot: Spot, pos: tuple[float, float]) -> None:
        """Start moving slots with a shift click, dragged over more."""
        self._drag = self._last = None
        self.sweep.start(spot, pos)

    def sweep_over(
        self,
        pos: tuple[float, float],
        find: Callable[[tuple[float, float]], Spot | None],
        *,
        shift: bool,
    ) -> None:
        """Shift click the slots the mouse moved over during a sweep.

        `find` tells the slot at a position. Letting go of Shift ends the
        sweep.
        """
        points = self.sweep.trail(pos)
        if not shift:
            self.sweep.stop()
        for point in points:
            self.sweep.visit(find(point))

    def press(
        self, event: MouseButtonEvent, slot: int, inventory: Inventory
    ) -> None:
        """Handle a button pressed on a slot."""
        if event.button not in BUTTONS or self.dragging:
            return
        left = event.button == keys.MOUSE_BUTTON_LEFT
        size = len(inventory)
        shift = event.mods & keys.MOD_SHIFT
        if shift and left:
            self.begin_sweep(Spot(SpotKind.BAG, slot), event.pos)
            return
        if shift and slot >= size:
            self._last = None
            self.session.inventory(InventoryAction.STOW_CRAFTING, slot - size)
            return
        now = self.clock()
        last, self._last = self._last, (slot, now) if left else None
        if (
            left
            and last is not None
            and last[0] == slot
            and now - last[1] <= DOUBLE_CLICK_SECONDS
        ):
            self._last = None
            self.session.inventory(InventoryAction.GATHER, slot)
            return
        cursor = inventory.cursor
        if cursor is not None and cursor.item.is_stackable:
            self._drag = _Drag(event.button, [slot])
        else:
            self._click(event.button, slot, size)
            stack = (
                inventory[slot]
                if slot < size
                else inventory.crafting[slot - size]
            )
            lifts = left and cursor is None and stack is not None
            self._picked = slot if lifts else None

    def lift_chest(self, slot: int) -> None:
        """Note that a left click lifted the stack of a chest slot."""
        self._picked_chest = slot

    def hold_chest(self, slot: int) -> bool:
        """Turn a left press on a chest slot, held in place, into a right one.

        Returns:
            bool: Whether the stack it lifted is to be put back and half of
            it lifted instead.

        """
        lifted, self._picked_chest = self._picked_chest == slot, None
        return lifted

    def hold(self, slot: int, inventory: Inventory) -> None:
        """Turn a left press held in place into the right click.

        A touch screen has no right button, so a finger resting on a stack
        does what one does: lifts half of the stack it came down on, or,
        with a stack in hand, puts one of it down. The left press has
        started either already, so it is taken back first.
        """
        size = len(inventory)
        drag, self._drag = self._drag, None
        if drag is not None:
            if drag.slots == [slot]:
                self._click(keys.MOUSE_BUTTON_RIGHT, slot, size)
        elif self._picked == slot:
            self._click(keys.MOUSE_BUTTON_LEFT, slot, size)
            self._click(keys.MOUSE_BUTTON_RIGHT, slot, size)
        self._picked = None

    def move(self, slot: int | None) -> None:
        """Note the slot under the mouse while dragging."""
        drag = self._drag
        if drag is not None and slot is not None and slot not in drag.slots:
            drag.slots.append(slot)
            self._last = None

    def release(self, button: int, inventory: Inventory) -> None:
        """Finish a drag: spread over its slots, or just click the one."""
        if button == keys.MOUSE_BUTTON_LEFT:
            self.sweep.stop()
            self._picked = self._picked_chest = None
        drag = self._drag
        if drag is None or drag.button != button:
            return
        self._drag = None
        if len(drag.slots) == 1:
            self._click(button, drag.slots[0], len(inventory))
        else:
            self.session.inventory(drag.action, slots=tuple(drag.slots))

    def swap_hotbar(
        self, slot: int, target: int, inventory: Inventory
    ) -> bool:
        """Swap a slot with a hotbar slot, as a number key over it does.

        Done with plain clicks (pick up, swap with the hotbar slot, put the
        rest back), so the server needs nothing new. It only works with an
        empty cursor, between two slots that differ and hold something.

        Returns:
            bool: Whether the swap was asked for.

        """
        if inventory.cursor is not None or slot == target:
            return False
        if not (0 <= slot < len(inventory) and 0 <= target < HOTBAR_SIZE):
            return False
        if inventory[slot] is None and inventory[target] is None:
            return False
        self._drag = self._last = None
        for index in (slot, target, slot):
            self.session.inventory(InventoryAction.LEFT_CLICK, index)
        return True

    def cancel(self) -> None:
        """Forget any gesture, like when the inventory closes."""
        self._drag = self._last = self._picked = self._picked_chest = None
        self.sweep.stop()

    def preview(self, inventory: Inventory) -> Inventory:
        """Show what letting go of the button now would give.

        Returns:
            Inventory: The inventory itself unless dragging over several
            slots.

        """
        drag = self._drag
        if drag is None or len(drag.slots) == 1:
            return inventory
        shown = inventory.copy(share_land=True)
        single = drag.action is InventoryAction.SPREAD_SINGLE
        shown.spread(drag.slots, single=single)
        return shown

    def _click(self, button: int, slot: int, size: int) -> None:
        left = button == keys.MOUSE_BUTTON_LEFT
        if slot < size:
            action = (
                InventoryAction.LEFT_CLICK
                if left
                else InventoryAction.RIGHT_CLICK
            )
            self.session.inventory(action, slot)
        else:
            action = (
                InventoryAction.CRAFTING_LEFT_CLICK
                if left
                else InventoryAction.CRAFTING_RIGHT_CLICK
            )
            self.session.inventory(action, slot - size)
