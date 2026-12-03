# Copyright (c) 2026 Schunche
"""Small inventory conveniences: number keys over a slot, refusal notices."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.inventory_mouse import (
    Spot,
    SpotKind,
    craft_refusal,
    furnace_click_refusal,
    quick_move_outcome,
)
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import KeyEvent, WindowError
from sch5n.game.inventory import HOTBAR_SIZE, Inventory, ItemStack

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.window import Window
    from sch5n.game.content import Content
    from sch5n.game.player import Player
    from sch5n.math.rect import Rect

TICKS = 4
BACKPACK = HOTBAR_SIZE + 2
THIRD = 2
"""Hotbar index of the number key 3."""
LOGS, STONES = 5, 9


def quick_move_refusal(
    inventory: Inventory,
    spot: Spot,
    chest: Inventory | None = None,
    *,
    span: tuple[int, int] | None = None,
    furnace: bool = False,
) -> str | None:
    """Give the reason a shift click moves nothing, `None` if it does.

    Returns:
        str | None: The reason from `quick_move_outcome`.

    """
    return quick_move_outcome(
        inventory, spot, chest, span=span, furnace=furnace
    )[1]


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with its own settings file.

    Yields:
        App: The application.

    """
    user = tmp_path_factory.mktemp("user")
    try:
        application = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


def started(app: App) -> tuple[PlayScene, Player]:
    """Start a game and let the world arrive.

    Returns:
        tuple[PlayScene, Player]: The scene, and its player on the server.

    """
    play = PlayScene.singleplayer(app)
    for _ in range(TICKS):
        play.tick()
    server = play.server
    assert server is not None
    return play, server.game.players[play.world.local_id]


def wait(play: PlayScene) -> None:
    """Let the server answer."""
    for _ in range(TICKS):
        play.tick()


def press(
    play: PlayScene,
    monkeypatch: pytest.MonkeyPatch,
    key: int,
    rect: Rect | None,
) -> None:
    """Press a key with the mouse over a rectangle, or away, and wait."""
    window: type[Window] = type(play.app.window)
    pos = (1.0, 1.0) if rect is None else rect.center
    monkeypatch.setattr(window, "mouse_pos", property(lambda _: pos))
    monkeypatch.setattr(window, "held_mods", lambda _self: 0)
    play.on_event(KeyEvent(key, keys.PRESS, 0))
    play.on_event(KeyEvent(key, keys.RELEASE, 0))
    wait(play)


def test_a_number_key_over_a_slot_swaps_it_into_the_hotbar(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The slot and the hotbar slot trade places; the selection stays."""
    play, player = started(app)
    inventory = player.inventory
    inventory.slots[BACKPACK] = ItemStack(app.content.items["oak_log"], LOGS)
    inventory.slots[THIRD] = ItemStack(
        app.content.items["cobblestone"], STONES
    )
    selected = inventory.selected
    assert selected != THIRD
    play.inventory_open = True
    wait(play)
    slot = play.inventory_layout.slot_rect(BACKPACK)
    press(play, monkeypatch, keys.KEY_3, slot)
    assert inventory.cursor is None
    log, stone = inventory.slots[THIRD], inventory.slots[BACKPACK]
    assert log is not None
    assert log.item.name == "oak_log"
    assert log.amount == LOGS
    assert stone is not None
    assert stone.item.name == "cobblestone"
    assert inventory.selected == selected
    # Away from the slots the key selects, as before.
    press(play, monkeypatch, keys.KEY_3, None)
    assert inventory.selected == THIRD
    # Two empty slots have nothing to swap: the key selects.
    inventory.slots[BACKPACK] = inventory.slots[THIRD] = None
    inventory.selected = 0
    wait(play)
    press(play, monkeypatch, keys.KEY_3, slot)
    assert inventory.selected == THIRD
    play.leave()


SIZE = HOTBAR_SIZE + 6


def packed(content: Content, start: int, size: int = SIZE) -> Inventory:
    """Make an inventory whose slots from `start` hold full stacks of stone.

    Returns:
        Inventory: The inventory.

    """
    inventory = Inventory(size)
    stone = content.items["cobblestone"]
    for index in range(start, size):
        inventory.slots[index] = ItemStack(stone, stone.spec.max_stack)
    return inventory


def test_a_shift_click_that_cannot_move_says_why(content: Content) -> None:
    """The notice names what is full; a move that works says nothing."""
    log = ItemStack(content.items["oak_log"], LOGS)
    inventory = packed(content, HOTBAR_SIZE)
    inventory.slots[0] = log
    here = Spot(SpotKind.BAG, 0)
    assert quick_move_refusal(inventory, here) == "The backpack is full"
    inventory.slots[HOTBAR_SIZE] = None
    assert quick_move_refusal(inventory, here) is None
    # From the backpack to a full hotbar.
    inventory = packed(content, 0)
    inventory.slots[HOTBAR_SIZE] = log
    there = Spot(SpotKind.BAG, HOTBAR_SIZE)
    assert quick_move_refusal(inventory, there) == "The hotbar is full"
    # An empty slot has nothing to explain.
    inventory.slots[SIZE - 1] = None
    assert quick_move_refusal(inventory, Spot(SpotKind.BAG, SIZE - 1)) is None


def test_a_full_chest_or_inventory_is_named(content: Content) -> None:
    """Into a full chest, out of one into a full inventory, off the body."""
    log = ItemStack(content.items["oak_log"], LOGS)
    inventory = Inventory(SIZE)
    inventory.slots[0] = log
    chest = packed(content, 0, 4)
    assert (
        quick_move_refusal(inventory, Spot(SpotKind.BAG, 0), chest)
        == "The chest is full"
    )
    chest.slots[1] = log
    full = packed(content, 0)
    assert (
        quick_move_refusal(full, Spot(SpotKind.CHEST, 1), chest)
        == "Your inventory is full"
    )
    assert (
        quick_move_refusal(inventory, Spot(SpotKind.CHEST, 1), chest) is None
    )
    full.armor[0] = ItemStack(content.items["leather_cap"], 1)
    assert (
        quick_move_refusal(full, Spot(SpotKind.ARMOR, 0))
        == "Your inventory is full"
    )
    assert quick_move_refusal(inventory, Spot(SpotKind.ARMOR, 0)) is None


def test_a_craft_that_cannot_be_taken_says_why(content: Content) -> None:
    """A stack in hand refuses the result; a full pack the shift click."""
    inventory = Inventory(SIZE)
    assert craft_refusal(inventory, content) is None
    inventory.crafting[0] = ItemStack(content.items["oak_log"], 1)
    assert craft_refusal(inventory, content) is None
    inventory.cursor = ItemStack(content.items["cobblestone"], 1)
    assert craft_refusal(inventory, content) == (
        "Put down the stack in hand first"
    )
    inventory.cursor = ItemStack(content.items["oak_planks"], 1)
    assert craft_refusal(inventory, content) is None
    inventory.cursor = None
    full = packed(content, 0)
    full.crafting[0] = ItemStack(content.items["oak_log"], 1)
    assert craft_refusal(full, content, everything=True) == (
        "Your inventory is full"
    )
    assert craft_refusal(inventory, content, everything=True) is None


def test_a_furnace_says_what_it_does_not_take(content: Content) -> None:
    """With no slot for the stack, or a full one, the furnace says so."""
    inventory = Inventory(SIZE)
    inventory.slots[0] = ItemStack(content.items["leather_cap"], 1)
    furnace = Inventory(3)
    spot = Spot(SpotKind.BAG, 0)
    assert (
        quick_move_refusal(inventory, spot, furnace, furnace=True)
        == "The furnace takes only ore and fuel"
    )
    log = ItemStack(content.items["oak_log"], LOGS)
    inventory.slots[0] = log
    span = (1, 2)
    assert (
        quick_move_refusal(inventory, spot, furnace, span=span, furnace=True)
        is None
    )
    furnace.slots[1] = ItemStack(content.items["oak_log"], 64)
    assert (
        quick_move_refusal(inventory, spot, furnace, span=span, furnace=True)
        == "The furnace slot is full"
    )


def test_the_death_screen_names_the_cause(app: App) -> None:
    """The chat line about the death is on the screen, then gone."""
    play, player = started(app)
    server = play.server
    assert server is not None
    server.game.hurt_player(player, 1000, "fell from a high place")
    wait(play)
    assert play.death_ticks > 0
    texts = [text for text, _ in play._death_lines()]  # ruff: ignore[private-member-access]
    assert texts[0] == "You died"
    assert texts[1] == f"{play.player_name} fell from a high place"
    assert len(set(texts)) == len(texts)
    play.leave()


def test_a_furnace_slot_says_why_a_click_with_a_stack_does_nothing(
    content: Content,
) -> None:
    """The fuel slot takes only fuel, and the result slot only gives."""
    ore = ItemStack(content.items["iron_ore"], 1)
    log = ItemStack(content.items["oak_log"], 1)
    ingot = ItemStack(content.items["iron_ingot"], 1)
    assert furnace_click_refusal(None, 1, None) is None
    assert furnace_click_refusal(ore, 0, None) is None
    assert furnace_click_refusal(ore, 1, None) == (
        "The fuel slot takes only fuel"
    )
    assert furnace_click_refusal(log, 1, None) is None
    assert furnace_click_refusal(log, 2, None) == (
        "The result slot only gives: take it out"
    )
    assert furnace_click_refusal(ingot, 2, ingot) is None
