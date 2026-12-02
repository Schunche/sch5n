# Copyright (c) 2026 Schunche
"""Item stacks, the inventory grid and the item held by the cursor."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.game.vitals import Vitals
lazy from sch5n.game.worldmap import Explored

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from sch5n.game.content import ItemDef
    from sch5n.game.worldmap import Waypoint

HOTBAR_SIZE = 10
CRAFTING_SIDE = 2
"""Slots along one side of the crafting grid a player carries."""
MAX_CRAFTING_SIDE = 3
"""The largest grid, like at a crafting bench."""
ARMOR_PARTS = ("head", "chest", "legs", "feet", "accessory")
"""What the armor slots hold, in order."""
DEFENSE_PERCENT = 6
"""Share of damage each defense point takes away."""
MAX_DEFENSE_PERCENT = 80


@dataclass(slots=True)
class ItemStack:
    """Some amount of one item."""

    item: ItemDef
    amount: int = 1
    wear: int = 0
    """Uses a tool has been through; it breaks at its item's `uses`."""

    @property
    def max_amount(self) -> int:
        """Largest amount allowed in one stack."""
        return self.item.spec.max_stack

    @property
    def room(self) -> int:
        """How many more fit in this stack."""
        return max(0, self.max_amount - self.amount)

    def can_merge(self, other: ItemStack) -> bool:
        """Whether `other` may be added onto this stack.

        Returns:
            bool: Same stackable item.

        """
        return self.item is other.item and self.item.is_stackable

    def split(self, amount: int) -> ItemStack:
        """Take `amount` off this stack into a new one.

        Returns:
            ItemStack: The taken part.

        """
        amount = min(amount, self.amount)
        self.amount -= amount
        return ItemStack(self.item, amount, self.wear)

    @property
    def display_name(self) -> str:
        """Name shown to the player."""
        if self.amount > 1:
            return f"{self.item.spec.name} (x{self.amount})"
        return self.item.spec.name


type Slot = ItemStack | None


class Inventory:  # ruff: ignore[too-many-public-methods]
    """A fixed number of slots plus the stack held by the cursor.

    The first `HOTBAR_SIZE` slots form the hotbar.
    """

    def __init__(self, size: int, items: Iterable[ItemStack] = ()) -> None:
        """Create an inventory, filling `items` into the first slots.

        Raises:
            ValueError: `size` is less than one.

        """
        if size < 1:
            msg = "Inventory needs at least one slot"
            raise ValueError(msg)
        self.slots: list[Slot] = [None] * size
        self.cursor: Slot = None
        self.crafting: list[Slot] = [None] * CRAFTING_SIDE**2
        """The square crafting grid, row by row."""
        self.home: tuple[int, int] | None = None
        """Tile of the bed that sets where the owner respawns."""
        self.death: tuple[int, int] | None = None
        """Tile where the owner last died, shown on the world map."""
        self.explored = Explored()
        """Land the owner has seen, for the world map. Like the bed, it
        travels with the inventory, so saved worlds keep it by name."""
        self.waypoints: list[Waypoint] = []
        """The owner's own named spots on the world map."""
        self.armor: list[Slot] = [None] * len(ARMOR_PARTS)
        """What is worn, one slot for each of `ARMOR_PARTS`."""
        self.selected: int = 0
        self.vitals = Vitals()
        self.stations: frozenset[str] = frozenset()
        """Names of the crafting stations in reach, set by the server."""
        self.achievements: set[str] = set()
        """Ids of the achievements the owner unlocked. Like the vitals, they
        travel with the inventory, so saved worlds keep them."""
        self.seen: set[str] = set()
        """Names of every item the owner has ever held, for the recipe book."""
        self.seen_fresh = False
        """Whether `seen` grew since the server last told the owner."""
        self.crafted: set[str] = set()
        """Items the owner made in the crafting grid since the session last
        looked; it hands them to the achievements."""
        """Health and hunger of the owner. They travel with the inventory,
        so saved worlds keep them."""
        """Index of the active hotbar slot."""
        self.endless = False
        """Using up the held stack takes nothing, as in creative."""
        for index, stack in enumerate(items):
            self.slots[index] = stack

    def __len__(self) -> int:
        """Count slots.

        Returns:
            int: Number of slots.

        """
        return len(self.slots)

    def __iter__(self) -> Iterator[Slot]:
        """Iterate over slots.

        Returns:
            Iterator: The iterator.

        """
        return iter(self.slots)

    def __getitem__(self, index: int) -> Slot:
        """Get a slot by index.

        Returns:
            Slot: The stack in the slot, `None` if empty.

        """
        return self.slots[index]

    @property
    def crafting_side(self) -> int:
        """Slots along one side of the crafting grid."""
        return math.isqrt(len(self.crafting))

    def resize_crafting(self, side: int) -> list[ItemStack]:
        """Change the size of the crafting grid.

        Stacks keep their row and column.

        Returns:
            list[ItemStack]: The stacks outside the new grid, which are
            no longer in it.

        """
        old = self.crafting_side
        grid: list[Slot] = [None] * side**2
        outside: list[ItemStack] = []
        for index, stack in enumerate(self.crafting):
            row, column = divmod(index, old)
            if row < side and column < side:
                grid[row * side + column] = stack
            elif stack is not None:
                outside.append(stack)
        self.crafting = grid
        return outside

    @property
    def is_full(self) -> bool:
        """No empty slot left."""
        return None not in self.slots

    @property
    def held(self) -> Slot:
        """The stack in use: the cursor's, otherwise the selected one."""
        return (
            self.cursor
            if self.cursor is not None
            else self.slots[self.selected]
        )

    def select(self, index: int) -> None:
        """Select a hotbar slot, wrapping around."""
        self.selected = index % HOTBAR_SIZE

    def scroll(self, steps: int) -> None:
        """Move the hotbar selection."""
        self.select(self.selected + steps)

    def copy(self, *, share_land: bool = False) -> Inventory:
        """Copy the inventory and every stack in it.

        Args:
            share_land: Give the copy this inventory's explored land itself,
                not a copy of it. For a copy that only shows or compares
                stacks: a long walked world has thousands of chunks of it.

        Returns:
            Inventory: An independent copy.

        """

        def stack_copy(stack: Slot) -> Slot:
            return (
                None
                if stack is None
                else ItemStack(stack.item, stack.amount, stack.wear)
            )

        copied = Inventory(len(self))
        copied.slots = [stack_copy(s) for s in self.slots]
        copied.crafting = [stack_copy(s) for s in self.crafting]
        copied.armor = [stack_copy(s) for s in self.armor]
        copied.home = self.home
        copied.death = self.death
        copied.explored = self.explored if share_land else self.explored.copy()
        copied.waypoints = list(self.waypoints)
        copied.achievements = set(self.achievements)
        copied.seen = set(self.seen)
        copied.cursor = stack_copy(self.cursor)
        copied.selected = self.selected
        return copied

    @property
    def defense(self) -> int:
        """Defense points of everything worn."""
        return sum(s.item.spec.defense for s in self.armor if s is not None)

    @property
    def wall_climb(self) -> bool:
        """Whether something worn lets the player cling to walls."""
        return any(s.item.spec.wall_climb for s in self.armor if s is not None)

    def soften(self, damage: int) -> int:
        """Take the worn armor into account for a blow.

        Returns:
            int: The damage that gets through, at least 1.

        """
        percent = min(self.defense * DEFENSE_PERCENT, MAX_DEFENSE_PERCENT)
        return max(1, round(damage * (100 - percent) / 100))

    def armor_click(self, index: int) -> None:
        """Wear or take off a piece of armor with the cursor.

        A piece goes only into the slot of its body part. The piece worn
        there comes onto the cursor.
        """
        if not 0 <= index < len(self.armor):
            return
        cursor = self.cursor
        if cursor is not None and cursor.item.spec.armor != ARMOR_PARTS[index]:
            return
        self._swap(self.armor, index)

    def armor_quick(self, index: int) -> None:
        """Take off a piece of armor into the inventory, like a shift click.

        The piece stays on if the inventory has no room for it.
        """
        if not 0 <= index < len(self.armor):
            return
        piece = self.armor[index]
        if piece is None:
            return
        if self.add(piece) is None:
            self.armor[index] = None

    def locate(self, index: int) -> tuple[list[Slot], int] | None:
        """Find a slot numbered through the inventory, then the grid.

        Index `len(self)` is the first slot of the crafting grid.

        Returns:
            tuple[list[Slot], int] | None: The list holding the slot and
            its place there, `None` if there is no such slot.

        """
        if 0 <= index < len(self.slots):
            return self.slots, index
        index -= len(self.slots)
        if 0 <= index < len(self.crafting):
            return self.crafting, index
        return None

    def spread(self, indices: Iterable[int], *, single: bool) -> None:
        """Share the cursor stack among slots, like dragging over them.

        Only empty slots and ones with room for the same item take part.
        Each gets an equal share, or one item if `single`; with more slots
        than items, the first ones get one each. The rest stays on the
        cursor.

        Args:
            indices: Slots as numbered by `locate`, in the order visited.
            single: Place one item in each.

        """
        cursor = self.cursor
        if cursor is None:
            return
        targets: list[tuple[list[Slot], int]] = []
        for index in dict.fromkeys(indices):
            found = self.locate(index)
            if found is None:
                continue
            slot = found[0][found[1]]
            if slot is None or (slot.can_merge(cursor) and slot.room > 0):
                targets.append(found)
        if not targets:
            return
        targets = targets[: cursor.amount]
        share = 1 if single else cursor.amount // len(targets)
        for slots, place in targets:
            slot = slots[place]
            if slot is None:
                slots[place] = cursor.split(min(share, cursor.max_amount))
            else:
                moved = min(share, slot.room)
                slot.amount += moved
                cursor.amount -= moved
        if cursor.amount == 0:
            self.cursor = None

    def gather(self, index: int) -> None:
        """Collect every matching item of the inventory into one slot.

        The cursor stack, as picked up by the first click of a double click,
        goes back into the slot first.
        """
        found = self.locate(index)
        if found is None:
            return
        slots, place = found
        target, cursor = slots[place], self.cursor
        if target is None:
            slots[place], self.cursor = cursor, None
        elif cursor is not None and target.can_merge(cursor):
            moved = min(target.room, cursor.amount)
            target.amount += moved
            cursor.amount -= moved
            if cursor.amount == 0:
                self.cursor = None
        target = slots[place]
        if target is None:
            return
        for pile in (self.slots, self.crafting):
            for other, stack in enumerate(pile):
                if (
                    stack is None
                    or stack is target
                    or not target.can_merge(stack)
                ):
                    continue
                moved = min(target.room, stack.amount)
                target.amount += moved
                stack.amount -= moved
                if stack.amount == 0:
                    pile[other] = None

    def room_for(self, item: ItemDef) -> int:
        """Count how many more of an item the slots can take.

        Returns:
            int: Free space, in items.

        """
        probe = ItemStack(item)
        return sum(
            item.spec.max_stack
            if slot is None
            else (slot.room if slot.can_merge(probe) else 0)
            for slot in self.slots
        )

    def stow_crafting(self, index: int) -> None:
        """Move a stack of the crafting grid into the inventory.

        What does not fit stays in the grid.
        """
        if not 0 <= index < len(self.crafting):
            return
        stack = self.crafting[index]
        if stack is not None:
            self.crafting[index] = self.add(stack)

    def add(self, stack: ItemStack) -> ItemStack | None:
        """Put a stack in, topping up existing stacks first.

        `stack` is consumed (its amount is reduced).

        Returns:
            ItemStack | None: What did not fit, `None` if everything fit.

        """
        for slot in self.slots:
            if stack.amount == 0:
                return None
            if slot is not None and slot.can_merge(stack):
                moved = min(slot.room, stack.amount)
                slot.amount += moved
                stack.amount -= moved

        if stack.amount == 0:
            return None

        for index, slot in enumerate(self.slots):
            if slot is None:
                # A stack bigger than a slot holds (a big `/give`) fills as
                # many slots as it needs, each at most full.
                part = min(stack.amount, stack.max_amount)
                self.slots[index] = ItemStack(stack.item, part, stack.wear)
                stack.amount -= part
                if stack.amount == 0:
                    return None

        return stack

    def tidy(self, first: int = HOTBAR_SIZE) -> None:
        """Merge and order the stacks from slot `first` on, by item name.

        The backpack is sorted without the hotbar, which is the default.
        Pass 0 for storage that has none.
        """
        rest = [s for s in self.slots[first:] if s is not None]
        merged: list[ItemStack] = []
        for stack in sorted(rest, key=lambda s: s.item.name):
            same = next((m for m in merged if m.can_merge(stack)), None)
            while same is not None and stack.amount and same.room:
                moved = min(same.room, stack.amount)
                same.amount += moved
                stack.amount -= moved
                same = next(
                    (m for m in merged if m.can_merge(stack) and m.room), None
                )
            if stack.amount:
                merged.append(ItemStack(stack.item, stack.amount, stack.wear))
        for index in range(first, len(self.slots)):
            position = index - first
            self.slots[index] = (
                merged[position] if position < len(merged) else None
            )

    def add_between(self, stack: ItemStack, start: int, stop: int) -> None:
        """Put as much of a stack as fits into slots `[start, stop)`."""
        places = range(start, min(stop, len(self.slots)))
        for index in places:
            slot = self.slots[index]
            if stack.amount and slot is not None and slot.can_merge(stack):
                moved = min(slot.room, stack.amount)
                slot.amount += moved
                stack.amount -= moved
        for index in places:
            if stack.amount and self.slots[index] is None:
                part = min(stack.amount, stack.max_amount)
                self.slots[index] = ItemStack(stack.item, part, stack.wear)
                stack.amount -= part

    def quick_move(
        self,
        index: int,
        chest: Inventory | None = None,
        span: tuple[int, int] | None = None,
    ) -> None:
        """Send a stack where it most likely goes, like a shift click.

        Into the open chest if there is one, within the slots `[start,
        stop)` of `span` if given. Otherwise armor goes on if its
        place is free, and anything else swaps between the hotbar and the
        rest of the inventory.
        """
        if not 0 <= index < len(self.slots):
            return
        stack = self.slots[index]
        if stack is None:
            return
        part = stack.item.spec.armor
        if chest is not None and span is not None:
            chest.add_between(stack, *span)
        elif chest is not None:
            chest.add(stack)
        elif part is not None and self.armor[ARMOR_PARTS.index(part)] is None:
            # One piece goes on, as a stack of its own: the slot's stack
            # empties, and a worn stack must never be left with 0 items.
            self.armor[ARMOR_PARTS.index(part)] = ItemStack(
                stack.item, 1, stack.wear
            )
            stack.amount -= 1
        elif index < HOTBAR_SIZE:
            self.add_between(stack, HOTBAR_SIZE, len(self.slots))
        else:
            self.add_between(stack, 0, HOTBAR_SIZE)
        if stack.amount == 0:
            self.slots[index] = None

    def take_from(self, other: Inventory, index: int) -> None:
        """Move a stack of another inventory, like a chest, into this one."""
        if not 0 <= index < len(other.slots):
            return
        stack = other.slots[index]
        if stack is None:
            return
        self.add(stack)
        if stack.amount == 0:
            other.slots[index] = None

    def consume_held(self, amount: int = 1) -> None:
        """Remove items from the held stack, unless it is `endless`."""
        if self.endless:
            return
        if self.cursor is not None:
            self.cursor.amount -= amount
            if self.cursor.amount <= 0:
                self.cursor = None
            return
        slot = self.slots[self.selected]
        if slot is not None:
            slot.amount -= amount
            if slot.amount <= 0:
                self.slots[self.selected] = None

    def _swap(self, slots: list[Slot], index: int) -> None:
        slots[index], self.cursor = self.cursor, slots[index]

    def left_click(self, index: int, *, crafting: bool = False) -> None:
        """Pick up, put down, swap, or merge the cursor stack into a slot.

        `index` is a slot of the crafting grid if `crafting` is set.
        """
        slots = self.crafting if crafting else self.slots
        slot, cursor = slots[index], self.cursor
        if slot is not None and cursor is not None and slot.can_merge(cursor):
            moved = min(slot.room, cursor.amount)
            slot.amount += moved
            cursor.amount -= moved
            if cursor.amount == 0:
                self.cursor = None
            return
        self._swap(slots, index)

    def right_click(self, index: int, *, crafting: bool = False) -> None:
        """Take half of a stack, or put a single item down.

        `index` is a slot of the crafting grid if `crafting` is set.
        """
        slots = self.crafting if crafting else self.slots
        slot, cursor = slots[index], self.cursor

        if cursor is None:
            if slot is None:
                return
            if not slot.item.is_stackable:
                self._swap(slots, index)
                return
            taken = slot.split(slot.amount // 2)
            if taken.amount:
                self.cursor = taken
            return

        if not cursor.item.is_stackable:
            self._swap(slots, index)
            return

        if slot is None:
            slots[index] = cursor.split(1)
        elif not slot.can_merge(cursor):
            self._swap(slots, index)
            return
        elif slot.room > 0:
            slot.amount += 1
            cursor.amount -= 1

        if cursor.amount == 0:
            self.cursor = None
