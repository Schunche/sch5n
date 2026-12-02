# Copyright (c) 2026 Schunche
"""Random input for the screens beyond the inventory, for `ui_fuzz.Fuzzer`.

The recipe books and the creative palette, the world map (drag, wheel,
pings, waypoints and their names), the F3 overlay, chat commands typed in
the real chat box, signs, and the pause menu with the settings behind it.
Each step takes the fuzzer and drives the scene only through input.
"""

# ruff: file-ignore[magic-value-comparison, private-member-access]

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.keybinds import Action, Binding, Context, Device
from sch5n.client.scenes.settings import SettingsScene
from tests.ui_rig import SIZES, flaws

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.client.app import App
    from tests.ui_fuzz import Fuzzer

COMMANDS = (
    "/help",
    "/help give",
    "/players",
    "/seed",
    "/pos",
    "/biome",
    "/pets",
    "/pets call",
    "/sort",
    "/me waves",
    "/msg fuzzer hello",
    "/msg nobody hi",
    "/recipes stick",
    "/recipes chest",
    "/recipes nothing",
    "/sign hello there",
    "/locate hut",
    "/locate biome",
    "/weather rain",
    "/weather clear",
    "/time query",
    "/time set night",
    "/time set day",
    "/time add 500",
    "/time speed 3",
    "/difficulty easy",
    "/difficulty",
    "/give stick 5",
    "/give fuzzer oak_planks 70",
    "/give iron_helmet",
    "/give nothing",
    "/effect speed 20",
    "/effect clear",
    "/clear",
    "/home",
    "/tp fuzzer",
    "/mute nobody",
    "/kick nobody",
    "/ban nobody",
    "/unban nobody",
    "/banlist",
    "/nothing",
    "/",
    "/give",
    "hello world",
    "ééé őőő",
)
"""Chat lines, commands for the host among them; those that need a cheat or
the host are answered with an error in other games."""
SIGN_TEXTS = ("", "hello", "a longer text on a sign", "é" * 40, "x" * 300)
WORDS = ("iron", "stone", "wood", "zzz", "é", "a", "")
BOOK_KEYS = (keys.KEY_BACKSPACE, keys.KEY_DELETE, keys.KEY_LEFT, keys.KEY_END)
TEXT_KEYS = (
    keys.KEY_BACKSPACE,
    keys.KEY_DELETE,
    keys.KEY_LEFT,
    keys.KEY_RIGHT,
    keys.KEY_HOME,
    keys.KEY_END,
    keys.KEY_ENTER,
    keys.KEY_ESCAPE,
    keys.KEY_TAB,
    keys.KEY_UP,
    keys.KEY_DOWN,
)
SETTINGS_KEYS = (
    keys.KEY_TAB,
    keys.KEY_ENTER,
    keys.KEY_ESCAPE,
    keys.KEY_UP,
    keys.KEY_DOWN,
    keys.KEY_LEFT,
    keys.KEY_RIGHT,
    keys.KEY_SPACE,
    keys.KEY_BACKSPACE,
    keys.KEY_DELETE,
    keys.KEY_F5,
    keys.KEY_A,
    keys.KEY_W,
    keys.KEY_F3,
)
MAP_MARGIN = 40
"""Pixels beyond the window where drags may go."""


def game_keys(app: App) -> list[int]:
    """Collect the keys the game's actions are bound to now.

    Returns:
        list[int]: Key codes of every keyboard binding of the game.

    """
    binds = app.keybinds[Context.GAME]
    found: list[int] = []
    for _, slots in binds:
        found.extend(
            b.code for b in slots if b is not None and b.device is Device.KEY
        )
    return sorted(set(found))


def open_inventory(f: Fuzzer) -> None:
    """Open the inventory with its key unless it is open."""
    if not f.play.inventory_open and not f.play.world_map.open:
        f.note("TAB")
        f.rig.tap_key(keys.KEY_TAB)
        f.rig.frame()


def _with_modifiers(f: Fuzzer, mods: int, act: Callable[[], None]) -> None:
    """Hold modifiers for one action, then put the old ones back."""
    before = f.rig.mods
    f.rig.hold_modifiers(mods)
    act()
    f.rig.hold_modifiers(before)


def book(f: Fuzzer) -> None:
    """Open, fill from, filter and scroll the recipe books."""
    play, rig, rng = f.play, f.rig, f.rng
    if play.inventory_open and rng.random() < 0.2:
        # Cycle between nothing, recipes and smelting with the arrows.
        arrow = play._arrow_rect()
        furnace = play._furnace_arrow_rect()
        target = (
            furnace if furnace is not None and rng.random() < 0.5 else arrow
        )
        f.note("arrow")
        rig.click(target.center, rng.choice([0, 0, 0, 1]))
        return
    open_inventory(f)
    if not play.inventory_open:
        return
    books = [b for b in (play.book, play.furnace_book) if b.open and b.usable]
    if not books:
        f.note("open the book")
        rig.click(play._arrow_rect().center)
        return
    chosen = rng.choice(books)
    roll = rng.random()
    if roll < 0.5 and chosen.entries:
        index = rng.randrange(len(chosen.entries))
        rect = chosen.entry_rect(index)
        if rect is None:
            chosen.scroll_by(rng.choice([-1, 1]) * rng.randrange(1, 4))
            return
        shift = keys.MOD_SHIFT if rng.random() < 0.5 else 0
        f.note(f"book entry {index} shift {shift}")
        f.rebase = True
        _with_modifiers(
            f,
            shift,
            lambda: rig.click(rect.center, rng.choice([0, 0, 0, 1])),
        )
    elif roll < 0.65:
        f.note("book title")
        rig.click((chosen.rect.center[0], chosen.rect.y + 3))
    else:
        f.note("book wheel")
        rig.scroll(rng.choice([-3, -1, 1, 3]), chosen.rect.center)


def palette(f: Fuzzer) -> None:
    """Search the creative palette, scroll it and take stacks from it."""
    play, rig, rng = f.play, f.rig, f.rng
    open_inventory(f)
    if not play.inventory_open or not play._palette_shown:
        return
    pal = play.palette
    if not pal.usable:
        return
    roll = rng.random()
    if roll < 0.25:
        f.note("palette search")
        rig.click(pal.search.rect.center)
    elif roll < 0.5 and pal.focused:
        f.note("palette type")
        rig.type_text(rng.choice(WORDS))
        if rng.random() < 0.5:
            rig.tap_key(rng.choice(BOOK_KEYS))
    elif roll < 0.6:
        f.note("palette wheel")
        rig.scroll(rng.choice([-3, -1, 1, 3]), pal.frame.center)
    elif pal.grid is not None and pal.shown:
        rows = pal.grid.shown(hotbar_only=False)
        slot = rng.choice(list(rows)) if rows else 0
        rect = pal.grid.slot_rect(slot)
        shift = keys.MOD_SHIFT if rng.random() < 0.3 else 0
        f.note(f"palette item {slot} shift {shift}")
        f.rebase = True
        _with_modifiers(f, shift, lambda: rig.click(rect.center))


def map_step(f: Fuzzer) -> None:  # ruff: ignore[complex-structure, too-many-branches]
    """Open the world map, pan, zoom, ping, name and remove waypoints."""
    play, rig, rng = f.play, f.rig, f.rng
    world_map = play.world_map
    if not world_map.open:
        f.note("open the map")
        rig.tap_key(_key_of(f, Action.WORLD_MAP))
        return
    if world_map.box.open:
        f.note("waypoint name")
        roll = rng.random()
        if roll < 0.4:
            rig.type_text(rng.choice(WORDS))
        elif roll < 0.6:
            rig.tap_key(rng.choice(TEXT_KEYS))
        elif roll < 0.9:
            rig.tap_key(rng.choice([keys.KEY_ENTER, keys.KEY_ESCAPE]))
        else:
            rig.click(f.position())
        return
    roll = rng.random()
    pos = f.position()
    if roll < 0.3:
        f.note("map drag")
        rig.move(pos)
        rig.button(0, down=True, pos=pos)
        for _ in range(rng.randrange(1, 5)):
            pos = f.position()
            rig.move(pos)
            if rng.random() < 0.5:
                rig.frame()
        rig.button(0, down=False, pos=pos)
    elif roll < 0.45:
        f.note("map zoom")
        rig.scroll(rng.choice([-3, -1, 1, 3]), pos)
    elif roll < 0.55:
        f.note("map ping")
        rig.click(pos)
    elif roll < 0.7:
        f.note("map waypoint")
        rig.click(pos, keys.MOUSE_BUTTON_RIGHT)
    elif roll < 0.8:
        action = rng.choice([
            Action.MAP_RECENTER,
            Action.MAP_PING,
            Action.ZOOM_IN,
            Action.ZOOM_OUT,
        ])
        f.note(f"map key {action}")
        rig.move(pos)
        rig.tap_key(_key_of(f, action))
    elif roll < 0.9:
        f.note("close the map")
        rig.tap_key(
            rng.choice([keys.KEY_ESCAPE, _key_of(f, Action.WORLD_MAP)])
        )
    else:
        f.note("map type")
        rig.type_text(rng.choice(WORDS))
        rig.tap_key(rng.choice(TEXT_KEYS))


def _key_of(f: Fuzzer, action: Action) -> int:
    """Find the first key the game binds to an action.

    Returns:
        int: A key code; Escape when the action has no key.

    """
    for binding in f.app.keybinds[Context.GAME].slots(action):
        if isinstance(binding, Binding) and binding.device is Device.KEY:
            return binding.code
    return keys.KEY_ESCAPE


def overlay(f: Fuzzer) -> None:
    """Toggle the F3 overlay and the player list."""
    f.note("F3")
    f.rig.tap_key(_key_of(f, Action.DEBUG))
    if f.rng.random() < 0.3:
        f.rig.tap_key(_key_of(f, Action.PLAYER_LIST))
    if f.rng.random() < 0.3:
        f.rig.tap_key(_key_of(f, Action.MINIMAP))


def command(f: Fuzzer) -> None:
    """Type a chat line or a command in the chat box, as a player does."""
    rig, rng = f.rig, f.rng
    line = rng.choice(COMMANDS)
    f.note(f"chat {line!r}")
    f.rebase = True
    rig.tap_key(_key_of(f, Action.CHAT))
    rig.frame()
    typed = line[: rng.choice([len(line), len(line), len(line) // 2])]
    rig.type_text(typed)
    if rng.random() < 0.3:
        rig.tap_key(keys.KEY_TAB)
    if rng.random() < 0.2:
        rig.tap_key(rng.choice([keys.KEY_UP, keys.KEY_DOWN]))
    rig.frame()
    rig.tap_key(rng.choice([keys.KEY_ENTER] * 5 + [keys.KEY_ESCAPE]))


def sign(f: Fuzzer) -> None:
    """Right click the sign by the player, write on it, and save or cancel."""
    rig, rng = f.rig, f.rng
    box = f.play.sign_box
    if not box.open:
        tile = f.sign_tile
        if tile is None:
            return
        f.note("use the sign")
        rig.click(f.screen_of(tile), keys.MOUSE_BUTTON_RIGHT)
        rig.frame()
        if not box.open:
            return
    f.note("sign text")
    for _ in range(rng.randrange(1, 4)):
        roll = rng.random()
        if roll < 0.5:
            rig.type_text(rng.choice(SIGN_TEXTS))
        elif roll < 0.8:
            rig.tap_key(rng.choice(TEXT_KEYS[:6]))
        else:
            rig.hold_modifiers(keys.MOD_CONTROL)
            rig.tap_key(
                rng.choice([keys.KEY_A, keys.KEY_C, keys.KEY_V, keys.KEY_X])
            )
            rig.hold_modifiers(0)
        rig.frame()
    if rng.random() < 0.8:
        rig.tap_key(
            rng.choice([keys.KEY_ENTER, keys.KEY_ENTER, keys.KEY_ESCAPE])
        )


# Pause menu and settings


def settings_step(f: Fuzzer, rounds: int) -> None:  # ruff: ignore[complex-structure]
    """Drive the open settings scene (the pause menu) with random input.

    The scene behind keeps its game; buttons that leave it are stubbed by
    the fuzzer. At the end Escape is pressed until the game is back.
    """
    rig, rng = f.rig, f.rng
    app = f.app
    for _ in range(rounds):
        scene = rig.scene
        if not isinstance(scene, SettingsScene):
            return
        roll = rng.random()
        if roll < 0.45:
            pos = _settings_spot(f, scene)
            f.note(f"settings click at {pos[0]:.0f},{pos[1]:.0f}")
            rig.click(pos, rng.choice([0, 0, 0, 1, 2]))
        elif roll < 0.6:
            key = rng.choice(
                SETTINGS_KEYS[:-3] if scene.capturing else SETTINGS_KEYS
            )
            f.note(f"settings key {key}")
            rig.tap_key(key, rng.choice([0, 0, 2]))
        elif roll < 0.7:
            f.note("settings type")
            rig.type_text("".join(rng.choices("abc é/.1-:", k=3)))
        elif roll < 0.8:
            f.note("settings wheel")
            rig.scroll(rng.choice([-3, -1, 1, 3]), _settings_spot(f, scene))
        elif roll < 0.88:
            pos = _settings_spot(f, scene)
            f.note("settings drag")
            rig.move(pos)
            rig.button(0, down=True, pos=pos)
            for _ in range(rng.randrange(1, 4)):
                pos = _settings_spot(f, scene)
                rig.move(pos)
                rig.frame()
            rig.button(0, down=False, pos=pos)
        elif roll < 0.94:
            f.note("settings resize")
            rig.resize(rng.choice(SIZES))
        elif roll < 0.97:
            f.note("settings gui scale")
            app.update_settings(gui_scale=rng.choice((0.5, 1.0, 2.0, 3.0, 0)))
        else:
            f.note("settings language")
            app.update_settings(language=rng.choice(["en", "hu"]))
        rig.frame(rng.choice([1, 1, 3]))
        scene = rig.scene
        if isinstance(scene, SettingsScene):
            _check_settings(f, scene)
    f.note("leave the settings")


def _settings_spot(f: Fuzzer, scene: SettingsScene) -> tuple[float, float]:
    """Pick a position in the settings: on a button or row, or anywhere.

    Returns:
        tuple[float, float]: Window coordinates.

    """
    rng = f.rng
    width, height = f.app.screen
    spots = [b.rect.center for b in [*scene.sidebar, *scene.buttons]]
    if scene.table.area.w:
        area = scene.table.area
        spots += [
            (area.x + rng.uniform(0, area.w), area.y + rng.uniform(0, area.h))
            for _ in range(6)
        ]
    if spots and rng.random() < 0.7:
        x, y = rng.choice(spots)
        return (x + rng.uniform(-3, 3), y + rng.uniform(-3, 3))
    return (rng.uniform(-10, width + 10), rng.uniform(-10, height + 10))


def _check_settings(f: Fuzzer, scene: SettingsScene) -> None:
    """Check what must hold on the settings screen after any input."""
    width, height = f.app.screen
    for flaw in flaws(scene, (width, height)):
        f.problem(f"settings {scene.page}: {flaw} in {width}x{height}")
    if not math.isfinite(scene.scroll) or scene.scroll < 0:
        f.problem(f"settings scroll is {scene.scroll}")
    f.check_keybinds()
    field = scene.text_field
    if field is not None and (
        field.x < 0
        or field.y < 0
        or field.right > width
        or field.bottom > height
    ):
        f.problem(f"settings text field off the window: {field}")
