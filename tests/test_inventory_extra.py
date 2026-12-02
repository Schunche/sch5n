# Copyright (c) 2026 Schunche
"""Armor, crafting grid, dragging, sorting and chest moves."""

import pytest

from sch5n.game.content import (
    BlockRegistry,
    ItemRegistry,
    ItemsFile,
)
from sch5n.game.inventory import (
    ARMOR_PARTS,
    HOTBAR_SIZE,
    Inventory,
    ItemStack,
)

SIZE = 14
ROCK_STACK = 10
HELMET_DEFENSE = 3
CAP_DEFENSE = 100
SHARE = 3
BLOW = 5
TWO = 2
THREE = 3
MIN_HIT = 1


@pytest.fixture
def gear(blocks: BlockRegistry) -> ItemRegistry:
    """Register armor and stackables.

    Returns:
        ItemRegistry: Two helmets, boots, a ring and two stackables.

    """
    return ItemRegistry(
        ItemsFile.model_validate({
            "items": {
                "helm": {
                    "name": "Helm",
                    "icon": "h",
                    "max_stack": 1,
                    "armor": "head",
                    "defense": HELMET_DEFENSE,
                },
                "helm2": {
                    "name": "Helm2",
                    "icon": "h",
                    "max_stack": 1,
                    "armor": "head",
                },
                "boots": {
                    "name": "Boots",
                    "icon": "b",
                    "max_stack": 1,
                    "armor": "feet",
                },
                "plate": {
                    "name": "Plate",
                    "icon": "p",
                    "max_stack": 1,
                    "armor": "chest",
                    "defense": CAP_DEFENSE,
                },
                "claws": {
                    "name": "Claws",
                    "icon": "c",
                    "max_stack": 1,
                    "armor": "accessory",
                    "wall_climb": True,
                },
                "rock": {
                    "name": "Rock",
                    "icon": "r",
                    "max_stack": ROCK_STACK,
                },
                "stick": {
                    "name": "Stick",
                    "icon": "s",
                    "max_stack": ROCK_STACK,
                },
            }
        }),
        blocks,
    )


@pytest.fixture
def inv() -> Inventory:
    """Create an empty inventory.

    Returns:
        Inventory: One with 14 slots.

    """
    return Inventory(SIZE)


def test_rejects_empty_size() -> None:
    """An inventory needs a slot."""
    with pytest.raises(ValueError, match="at least one"):
        Inventory(0)


def test_armor_goes_only_where_it_fits(
    inv: Inventory, gear: ItemRegistry
) -> None:
    """Armor clicks respect the body part and swap what is worn."""
    inv.cursor = ItemStack(gear["boots"])
    inv.armor_click(ARMOR_PARTS.index("head"))
    assert inv.armor[0] is None
    assert inv.cursor is not None
    inv.armor_click(ARMOR_PARTS.index("feet"))
    assert inv.armor[ARMOR_PARTS.index("feet")] is not None
    assert inv.cursor is None
    # Out of range does nothing.
    inv.armor_click(-1)
    inv.armor_click(len(ARMOR_PARTS))
    inv.armor_quick(len(ARMOR_PARTS))
    # Taking off with the cursor free puts it on the cursor.
    inv.armor_click(ARMOR_PARTS.index("feet"))
    assert inv.cursor is not None
    assert inv.cursor.item.name == "boots"


def test_armor_quick_off(inv: Inventory, gear: ItemRegistry) -> None:
    """Shift clicking worn armor moves it home when there is room."""
    inv.armor_quick(0)
    inv.armor[0] = ItemStack(gear["helm"])
    inv.armor_quick(0)
    assert inv.armor[0] is None
    assert inv.slots[0] is not None
    # With no room it stays on.
    full = Inventory(1, [ItemStack(gear["rock"], ROCK_STACK)])
    full.armor[0] = ItemStack(gear["helm"])
    full.armor_quick(0)
    assert full.armor[0] is not None


def test_defense_and_climb(inv: Inventory, gear: ItemRegistry) -> None:
    """Worn pieces give defense and abilities; blows never reach zero."""
    assert not inv.wall_climb
    assert inv.defense == 0
    assert inv.soften(BLOW) == BLOW
    inv.armor[0] = ItemStack(gear["helm"])
    inv.armor[ARMOR_PARTS.index("accessory")] = ItemStack(gear["claws"])
    assert inv.defense == HELMET_DEFENSE
    assert inv.wall_climb
    assert inv.soften(CAP_DEFENSE) < CAP_DEFENSE
    inv.armor[1] = ItemStack(gear["plate"])
    assert inv.soften(1) == MIN_HIT


def test_crafting_resize_keeps_positions(
    inv: Inventory, gear: ItemRegistry
) -> None:
    """Shrinking the grid returns stacks that fall outside it."""
    inv.resize_crafting(3)
    assert inv.crafting_side == THREE
    inv.crafting[0] = ItemStack(gear["rock"])
    inv.crafting[8] = ItemStack(gear["stick"])
    outside = inv.resize_crafting(2)
    assert [s.item.name for s in outside] == ["stick"]
    assert inv.crafting[0] is not None
    assert len(inv.crafting) == TWO * TWO


def test_selection_wraps_and_copy_is_deep(
    inv: Inventory, gear: ItemRegistry
) -> None:
    """The hotbar wraps; a copy shares no stacks."""
    inv.scroll(-1)
    assert inv.selected == HOTBAR_SIZE - 1
    inv.select(HOTBAR_SIZE)
    assert inv.selected == 0
    inv.slots[0] = ItemStack(gear["rock"], 3)
    inv.cursor = ItemStack(gear["stick"], 2)
    inv.crafting[0] = ItemStack(gear["rock"])
    inv.armor[0] = ItemStack(gear["helm"])
    copied = inv.copy()
    assert copied.cursor is not None
    copied.cursor.amount = 9
    assert copied.slots[0] is not inv.slots[0]
    assert inv.cursor.amount == TWO
    assert copied.armor[0] is not None
    assert copied.held is copied.cursor
    assert inv.held is inv.cursor
    assert not inv.is_full


def test_locate(inv: Inventory) -> None:
    """Indices run through the slots, then the crafting grid."""
    assert inv.locate(0) == (inv.slots, 0)
    assert inv.locate(SIZE) == (inv.crafting, 0)
    assert inv.locate(-1) is None
    assert inv.locate(SIZE + len(inv.crafting)) is None


def test_spread(inv: Inventory, gear: ItemRegistry) -> None:
    """Dragging shares the cursor among empty and matching slots."""
    inv.spread([0, 1], single=False)
    inv.cursor = ItemStack(gear["rock"], 6)
    inv.slots[2] = ItemStack(gear["stick"])
    inv.spread([0, 1, 2, 0, 999], single=False)
    assert inv.slots[0] is not None
    assert inv.slots[0].amount == SHARE
    assert inv.slots[2] is not None
    assert inv.slots[2].item.name == "stick"
    assert inv.cursor is None
    inv.cursor = ItemStack(gear["rock"], 5)
    inv.spread([3, 4], single=True)
    assert inv.cursor is not None
    assert inv.cursor.amount == THREE
    # No valid target leaves the cursor alone.
    inv.spread([2], single=False)
    assert inv.cursor.amount == THREE
    # Merging into a partly full stack, with the rest on the cursor.
    inv.slots[5] = ItemStack(gear["rock"], ROCK_STACK - 1)
    inv.spread([5], single=False)
    assert inv.slots[5].amount == ROCK_STACK
    assert inv.cursor.amount == TWO


def test_gather(inv: Inventory, gear: ItemRegistry) -> None:
    """A double click pulls matching items into one slot."""
    inv.slots[0] = ItemStack(gear["rock"], 4)
    inv.slots[3] = ItemStack(gear["rock"], 4)
    inv.crafting[0] = ItemStack(gear["rock"], 4)
    inv.cursor = ItemStack(gear["rock"], 1)
    inv.gather(0)
    assert inv.cursor is None
    assert inv.slots[0] is not None
    assert inv.slots[0].amount == ROCK_STACK
    assert inv.slots[3] is None
    assert inv.crafting[0] is not None
    assert inv.crafting[0].amount == THREE
    inv.gather(999)
    # An empty target takes the cursor.
    inv.cursor = ItemStack(gear["stick"])
    inv.gather(7)
    assert inv.slots[7] is not None
    assert inv.cursor is None
    # Empty target and empty cursor stays empty.
    inv.gather(9)
    assert inv.slots[9] is None


def test_room_and_stow(inv: Inventory, gear: ItemRegistry) -> None:
    """Room counts free space; the grid stows what fits."""
    assert inv.room_for(gear["rock"]) == SIZE * ROCK_STACK
    inv.slots[0] = ItemStack(gear["rock"], ROCK_STACK)
    inv.slots[1] = ItemStack(gear["stick"])
    assert inv.room_for(gear["rock"]) == (SIZE - 2) * ROCK_STACK
    inv.crafting[0] = ItemStack(gear["rock"], 2)
    inv.stow_crafting(0)
    assert inv.crafting[0] is None
    inv.stow_crafting(-1)
    inv.stow_crafting(1)


def test_add_between_and_tidy(inv: Inventory, gear: ItemRegistry) -> None:
    """Tidy merges and sorts the backpack, leaving the hotbar."""
    inv.slots[0] = ItemStack(gear["stick"])
    inv.slots[HOTBAR_SIZE] = ItemStack(gear["stick"], 8)
    inv.slots[HOTBAR_SIZE + 1] = ItemStack(gear["rock"], 7)
    inv.slots[HOTBAR_SIZE + 2] = ItemStack(gear["stick"], 8)
    inv.tidy()
    names = [(s.item.name, s.amount) if s else None for s in inv.slots]
    assert names[0] == ("stick", 1)
    assert [n for n in names[HOTBAR_SIZE:] if n] == [
        ("rock", 7),
        ("stick", ROCK_STACK),
        ("stick", ROCK_STACK - TWO - TWO),
    ]
    stack = ItemStack(gear["rock"], 20)
    inv.add_between(stack, 0, SIZE + 5)
    assert stack.amount >= 0


def test_quick_move(inv: Inventory, gear: ItemRegistry) -> None:
    """Shift click goes to armor, chests or the other half."""
    inv.quick_move(-1)
    inv.quick_move(0)
    inv.slots[0] = ItemStack(gear["helm"])
    inv.quick_move(0)
    assert inv.armor[0] is not None
    assert inv.slots[0] is None
    # Armor already worn falls back to the backpack.
    inv.slots[1] = ItemStack(gear["helm2"])
    inv.quick_move(1)
    assert inv.slots[HOTBAR_SIZE] is not None
    inv.quick_move(HOTBAR_SIZE)
    assert inv.slots[0] is not None
    # Into a chest, whole or within a span.
    chest = Inventory(SIZE)
    inv.slots[2] = ItemStack(gear["rock"], 3)
    inv.quick_move(2, chest)
    assert chest.slots[0] is not None
    assert inv.slots[2] is None
    inv.slots[3] = ItemStack(gear["stick"], 3)
    inv.quick_move(3, chest, (5, 7))
    assert chest.slots[5] is not None


def test_take_from_chest(inv: Inventory, gear: ItemRegistry) -> None:
    """Taking from a chest moves what fits."""
    chest = Inventory(2, [ItemStack(gear["rock"], 4)])
    inv.take_from(chest, 5)
    inv.take_from(chest, 1)
    inv.take_from(chest, 0)
    assert chest.slots[0] is None
    assert inv.slots[0] is not None


def test_consume_held(inv: Inventory, gear: ItemRegistry) -> None:
    """Using items shrinks the stack, except when endless."""
    inv.slots[0] = ItemStack(gear["rock"], 2)
    inv.consume_held()
    assert inv.slots[0] is not None
    assert inv.slots[0].amount == 1
    inv.consume_held(5)
    assert inv.slots[0] is None
    inv.consume_held()
    inv.cursor = ItemStack(gear["rock"], 2)
    inv.consume_held()
    assert inv.cursor is not None
    inv.consume_held()
    assert inv.cursor is None
    inv.endless = True
    inv.slots[0] = ItemStack(gear["rock"])
    inv.consume_held()
    assert inv.slots[0] is not None


def test_clicks(inv: Inventory, gear: ItemRegistry) -> None:
    """Left and right clicks pick up, split, merge and swap."""
    inv.slots[0] = ItemStack(gear["rock"], 5)
    inv.right_click(1)
    assert inv.cursor is None
    inv.right_click(0)
    assert inv.cursor is not None
    assert inv.cursor.amount == TWO
    inv.right_click(1)
    assert inv.slots[1] is not None
    assert inv.slots[1].amount == 1
    inv.right_click(1)
    assert inv.slots[1].amount == TWO
    inv.cursor = ItemStack(gear["rock"], THREE)
    inv.slots[2] = ItemStack(gear["stick"])
    inv.right_click(2)
    assert inv.slots[2].item.name == "rock"
    assert inv.cursor.item.name == "stick"
    # A full stack takes nothing.
    inv.slots[3] = ItemStack(gear["stick"], ROCK_STACK)
    inv.right_click(3)
    assert inv.slots[3].amount == ROCK_STACK
    # Unstackable items swap.
    inv.cursor = ItemStack(gear["helm"])
    inv.right_click(4)
    assert inv.slots[4] is not None
    assert inv.cursor is None
    inv.right_click(4)
    assert inv.cursor is not None
    inv.left_click(5)
    assert inv.slots[5] is not None
    inv.slots[6] = ItemStack(gear["rock"], 8)
    inv.cursor = ItemStack(gear["rock"], 5)
    inv.left_click(6)
    assert inv.slots[6].amount == ROCK_STACK
    assert inv.cursor.amount == THREE
    inv.left_click(0, crafting=True)
    inv.right_click(0, crafting=True)
    assert inv.crafting[0] is not None
    # A single item left cannot be halved.
    inv.cursor = None
    inv.slots[7] = ItemStack(gear["rock"])
    inv.right_click(7)
    assert inv.cursor is None


def test_a_copy_for_showing_shares_the_explored_land(inv: Inventory) -> None:
    """Copying thousands of chunks of land each frame was slow."""
    inv.explored.mark(0, 0, 64, 64)
    assert inv.copy().explored is not inv.explored
    shown = inv.copy(share_land=True)
    assert shown.explored is inv.explored
    assert shown.slots is not inv.slots
