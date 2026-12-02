# Copyright (c) 2026 Schunche
"""Random input on the real play scene, checked after each step.

`Fuzzer` gives a game scene seeded, random clicks, drags, double clicks,
wheel turns, keys, chat, right clicks on stations, window resizes and GUI
scale or language changes, through `tests.ui_rig.Rig`. After every step,
once the server has answered, it checks what must hold whatever the player
did:

- the client's inventory is the server's, slot for slot, wear included;
- no item appears or goes missing, over the inventory, the cursor, the
  crafting grid, armor, chests and thrown items (a step that crafted,
  trashed, threw or used items on the world only moves the baseline);
- with the inventory shut, no stack is on the cursor or in the grid, no
  chest is open, and no gesture is going on;
- a tooltip is on the screen and does not cover its own slot;
- the panels of the open inventory do not overlap;
- the world map's view and waypoints, an open text box and the keybinds
  are sound, and the debug overlay can be written;
- nothing was logged as a warning or an error.

Beyond the inventory the fuzzer also opens the recipe books and the
creative palette, the world map, the F3 overlay, signs, chat commands
typed in the chat box and the settings behind the pause menu (see
`tests/ui_fuzz_screens.py`).

The session must also stay joined: a message the server finds invalid
kicks the client.
"""

# ruff: file-ignore[magic-value-comparison, private-member-access, suspicious-non-cryptographic-random-usage]

from __future__ import annotations

import collections
import math
import random
from typing import TYPE_CHECKING
from unittest import mock

from sch5n.client import keys
from sch5n.client.hud import item_tooltip, lay_out_tooltip
from sch5n.client.keybinds import Device, Keybinds
from sch5n.client.scenes import settings as settings_scene
from sch5n.client.scenes.play import PlayScene
from sch5n.client.scenes.settings import SettingsScene
from sch5n.client.window import TouchPhase
from sch5n.game.inventory import ItemStack
from sch5n.net.client import SessionState
from tests import ui_fuzz_screens as screens
from tests.ui_rig import (
    SHIFT_CTRL,
    SIZES,
    LogWatch,
    Rig,
    hud_flaws,
    snap_inventory,
    snap_stack,
)

if TYPE_CHECKING:
    from sch5n.client.app import App
    from sch5n.game.player import Player
    from sch5n.math.rect import Rect
    from sch5n.net.protocol import InventoryAction
    from sch5n.server.server import Server

Position = tuple[float, float]
GAME_KEYS = (
    keys.KEY_TAB,
    keys.KEY_ESCAPE,
    keys.KEY_F3,
    keys.KEY_M,
    keys.KEY_N,
    keys.KEY_P,
    keys.KEY_Q,
    keys.KEY_SPACE,
    keys.KEY_A,
    keys.KEY_D,
    keys.KEY_EQUAL,
    keys.KEY_MINUS,
    keys.KEY_1,
    keys.KEY_5,
    keys.KEY_0,
)
STATIONS = (
    (2, "chest"),
    (-2, "furnace"),
    (4, "crafting_bench"),
    (-4, "trash_can"),
    (-3, "large_chest"),
    (1, "sign"),
)
"""Blocks put around the player, as columns away from the player."""
GIVEN = (
    "dirt_block",
    "oak_log",
    "stick",
    "charcoal",
    "stone_pickaxe",
    "iron_helmet",
    "oak_planks",
    "torch",
    "cobblestone",
    "iron_ore",
    "iron_ingot",
    "sign",
    "stone_block",
)
SCREEN_ACTIONS = 12
"""Actions before this one are the inventory's own."""
SETTLE = 4
"""Frames for the server's answer to reach the client."""
ITEMS_USED = frozenset({
    "CHEST_CLICK",
    "CRAFT",
    "CRAFT_ALL",
    "TRASH",
    "DROP",
    "DROP_SLOT",
    "DROP_SLOT_ALL",
    "DROP_CHEST",
    "DROP_CHEST_ALL",
    "TAKE_ITEM",
    "TAKE_ITEM_QUICK",
})
"""Actions that make or destroy items on purpose."""
WORLD_MADE = frozenset({"egg"})
"""Items the world makes or loses by itself (a chicken lays one, a thrown one
breaks), so a long run's count of them changes without any input."""
TOUCH_SHARE = 0.25
"""Share of the steps that put real fingers on the screen, in touch mode."""
FINGERS = (1, 2, 3)
"""Ids of the fingers; the mouse stands in for another one."""
SHORT_WINDOW = 400
"""Windows lower than this cannot show a container beside a bench."""
SCALES = (0.5, 1.0, 1.5, 2.0, 3.0, 0)
EDGE = 20


def totals(server: Server) -> tuple[collections.Counter[str], ...]:
    """Count every item and every worn tool the game holds.

    Returns:
        tuple[collections.Counter[str], ...]: Amounts by item name, then
        tools by name and wear.

    """
    amounts: collections.Counter[str] = collections.Counter()
    worn: collections.Counter[str] = collections.Counter()

    def add(stack: ItemStack | None) -> None:
        if (
            stack is not None
            and stack.amount > 0
            and stack.item.name not in WORLD_MADE
        ):
            amounts[stack.item.name] += stack.amount
            if stack.wear:
                worn[f"{stack.item.name}:{stack.wear}"] += 1

    game = server.game
    for player in game.players.values():
        inventory = player.inventory
        for stack in (
            *inventory.slots,
            inventory.cursor,
            *inventory.crafting,
            *inventory.armor,
        ):
            add(stack)
    for chest in game.chests.values():
        for stack in (*chest.slots, chest.cursor):
            add(stack)
    for floating in game.floating_items:
        add(floating.stack)
    return amounts, worn


class Fuzzer:
    """Random input and the checks after it."""

    def __init__(
        self,
        rig: Rig,
        play: PlayScene,
        server: Server,
        seed: int,
        screens_weight: int = 1,
    ) -> None:
        """Watch the game, and put stations around the player.

        Args:
            rig: The rig that drives the app, with `play` active.
            play: The game scene.
            server: The server of the game, joined locally or over TCP.
            seed: Seed of the random choices.
            screens_weight: How much more often the map, books, palette,
                chat commands, signs and the pause menu are used than the
                inventory's own clicks.

        """
        self.rig = rig
        self.play = play
        self.app: App = rig.app
        self.server = server
        self.rng = random.Random(seed)
        self.screens_weight = screens_weight
        self.log: list[str] = []
        self.seen: collections.Counter[str] = collections.Counter()
        """How often each kind of step ran, to see what the run reached."""
        self.problems: list[str] = []
        self.sent: list[str] = []
        self.baseline: tuple[collections.Counter[str], ...] | None = None
        self.rebase = True
        self.stations: list[tuple[int, int]] = []
        self.sign_tile: tuple[int, int] | None = None
        self.placed: dict[tuple[int, int], int] = {}
        """The blocks put around the player, and where."""
        self.logs = LogWatch()
        session = play.session
        inventory, click_chest = session.inventory, session.click_chest

        def spy_inventory(
            action: InventoryAction, *args: object, **kw: object
        ) -> None:
            self.sent.append(getattr(action, "name", str(action)))
            inventory(action, *args, **kw)  # pyright: ignore[reportArgumentType]

        def spy_click(*args: object, **kw: object) -> None:
            self.sent.append("CHEST_CLICK")
            click_chest(*args, **kw)  # pyright: ignore[reportArgumentType]

        session.inventory = spy_inventory  # ty: ignore[invalid-assignment]
        session.click_chest = spy_click  # ty: ignore[invalid-assignment]
        rig.before_frame = self._watch_world
        self._put_stations()

    @property
    def player(self) -> Player:
        """The player the scene plays."""
        return self.server.game.players[self.play.world.local_id]

    def _put_stations(self) -> None:
        body = self.player.body
        size = self.play.tile_size
        column = math.floor(body.center[0] / size)
        row = math.floor((body.y + body.h + 1) / size) - 1
        tiles = self.server.game.tilemap
        for offset, name in STATIONS:
            block = self.app.content.blocks.id_of(name)
            tiles.set(column + offset, row, block)
            self.placed[column + offset, row] = block
            if name == "sign":
                self.sign_tile = (column + offset, row)
            else:
                self.stations.append((column + offset, row))

    def _mend_stations(self) -> None:
        """Put back a station the input broke, which made its item.

        A player who holds a button on a block takes it apart (at once in
        creative), and its drop is new items, so the ledger starts again.
        """
        tiles = self.server.game.tilemap
        for tile, block in self.placed.items():
            if tiles.get(*tile) != block:
                self.note(f"(a station at {tile} was broken)")
                self.rebase = True
                tiles.set(*tile, block)

    def screen_of(self, tile: tuple[int, int]) -> Position:
        """Find where a tile is drawn, in window coordinates.

        Returns:
            Position: The middle of the tile.

        """
        play = self.play
        size = play.tile_size
        left, top = play.camera.top_left(self.app.screen)
        zoom = play.camera.zoom
        return (
            ((tile[0] + 0.5) * size - left) * zoom,
            ((tile[1] + 0.5) * size - top) * zoom,
        )

    def _watch_world(self) -> None:
        """Note when input may use up items: a button held on the world.

        A tool lands its blow some ticks after the swing starts, so while a
        swing waits to land (the button may be up and the step over by
        then) the ledger is not steady either.
        """
        play = self.play
        if self.rig.down_buttons and not play._over_gui(self.rig.mouse):
            self.rebase = True
        if any(
            p.swing is not None and p.swing.target is not None
            for p in self.server.game.players.values()
        ):
            self.rebase = True
        chest = play.world.chest_tile
        if chest is not None and play._chest_voids():
            self.rebase = True

    # Random input

    def note(self, text: str) -> None:
        """Keep a line of what was done, for a failure to show."""
        self.log.append(text)
        self.seen[" ".join(text.split(" ")[:2])] += 1
        del self.log[:-15]

    def position(self) -> Position:
        """Pick a mouse position: on a slot or button, anywhere, or outside.

        Returns:
            Position: Window coordinates, sometimes off the window.

        """
        rng = self.rng
        width, height = self.app.screen
        roll = rng.random()
        if roll < 0.55:
            spots = self._spots()
            if spots:
                x, y = rng.choice(spots)
                return (x + rng.uniform(-3, 3), y + rng.uniform(-3, 3))
        if roll < 0.8:
            return (rng.uniform(0, width), rng.uniform(0, height))
        if roll < 1 - 0.1:
            return (
                rng.choice([0, width - 1, -5, width + EDGE]),
                rng.uniform(-10, height + 10),
            )
        return (
            rng.uniform(-50, width + 50),
            rng.choice([0, height - 1, -5, height + EDGE]),
        )

    def _spots(self) -> list[Position]:
        """Find the middle of every slot, button and recipe on show.

        Returns:
            list[Position]: Window coordinates.

        """
        play = self.play
        inventory = play.world.inventory
        spots = [
            play.inventory_layout.slot_rect(i).center
            for i in range(len(inventory))
        ]
        spots += [
            play.crafting_layout.slot_rect(i).center
            for i in range(len(inventory.crafting))
        ]
        spots.append(play.crafting_layout.result_rect.center)
        spots += [
            play.armor_layout.slot_rect(i).center
            for i in range(len(inventory.armor))
        ]
        if play.world.chest is not None:
            spots += [
                play.chest_layout.slot_rect(i).center
                for i in range(len(play.world.chest))
                if i in play.chest_layout.shown(hotbar_only=False)
            ]
        spots += [button.rect.center for button in play.buttons]
        for book in (play.book, play.furnace_book):
            if book.open and book.usable:
                rects = (book.entry_rect(i) for i in range(len(book.entries)))
                spots += [r.center for r in rects if r is not None]
        return spots

    def step(self) -> None:
        """Do one random thing."""
        rng = self.rng
        play = self.play
        if play.world_map.open and rng.random() < 0.7:
            # The map takes every input; spend most steps on it, then leave.
            if rng.random() < 0.8:
                screens.map_step(self)
            else:
                self.note("close the map")
                self.rig.tap_key(keys.KEY_ESCAPE)
            return
        if (
            not play.inventory_open
            and rng.random() < 0.3 / self.screens_weight
        ):
            if rng.random() < 0.5:
                self.note("TAB")
                self.rig.tap_key(keys.KEY_TAB)
            else:
                self._use_station()
            return
        actions = (
            (3, self._give),
            (15, self._key),
            (37, self._click),
            (13, self._drag),
            (6, self._double_click),
            (6, self._wheel),
            (6, self._move),
            (4, self._modifiers),
            (3, self._window),
            (2, self._focus),
            (2, self._chat),
            (3, self._type),
            (6, lambda: screens.book(self)),
            (4, lambda: screens.palette(self)),
            (5, lambda: screens.map_step(self)),
            (2, lambda: screens.overlay(self)),
            (4, lambda: screens.command(self)),
            (4, lambda: screens.sign(self)),
            (2, self._pause),
        )
        more = self.screens_weight
        weights = [
            weight * (more if index >= SCREEN_ACTIONS else 1)
            for index, (weight, _) in enumerate(actions)
        ]
        if self.app.touch.enabled and rng.random() < TOUCH_SHARE:
            self._fingers()
            return
        rng.choices([act for _, act in actions], weights)[0]()

    def _touch_spots(self) -> list[Position]:
        """Find the middle of every touch control that is shown.

        Returns:
            list[Position]: Window coordinates.

        """
        touch = self.play.touch
        spots = [rect.center for rect in touch.shown_rects()]
        return [*spots, *self._spots()]

    def _finger_position(self) -> Position:
        """Pick where a finger goes: on a control, or anywhere.

        Returns:
            Position: Window coordinates, sometimes off the window.

        """
        if self.rng.random() < 0.5:
            spots = self._touch_spots()
            if spots:
                x, y = self.rng.choice(spots)
                return (
                    x + self.rng.uniform(-4, 4),
                    y + self.rng.uniform(-4, 4),
                )
        return self.position()

    def _fingers(self) -> None:
        """Put one to three fingers on the screen: taps, holds and drags."""
        rng = self.rng
        rig = self.rig
        count = rng.choice((1, 1, 1, 2, 3))
        down = rng.sample(FINGERS, count)
        self.note(f"fingers {count}")
        # A finger on the world mines, places or throws, and one on the
        # Drop button throws: items are made or lost on purpose.
        self.rebase = True
        where = {}
        for finger in down:
            where[finger] = self._finger_position()
            rig.finger(finger, TouchPhase.DOWN, where[finger])
        for _ in range(rng.choice((0, 0, 1, 3, 12))):
            if rng.random() < 0.7:
                finger = rng.choice(down)
                where[finger] = self._finger_position()
                rig.finger(finger, TouchPhase.MOVE, where[finger])
            rig.frame()
        # A finger that never lifts is a lost one: the next touch of its
        # number must still be taken as a new finger.
        for finger in down:
            if rng.random() < 0.05:
                self.note("(finger lost)")
                continue
            rig.finger(finger, TouchPhase.UP, where[finger])
        rig.now += rng.choice([0.01, 0.1, 0.5])

    def _pause(self) -> None:
        """Open the pause menu with Esc, when no panel is in the way."""
        self.note("pause")
        self.rig.tap_key(keys.KEY_ESCAPE)

    def _give(self) -> None:
        item = self.app.content.items[self.rng.choice(GIVEN)]
        wear = self.rng.randrange(1, 5) if item.is_tool else 0
        amount = self.rng.randrange(1, 40) if item.is_stackable else 1
        self.player.inventory.add(ItemStack(item, amount, wear))
        self.rebase = True
        self.note(f"give {item.name} x{amount}")

    def _key(self) -> None:
        key = self.rng.choice((*GAME_KEYS, *screens.game_keys(self.app)))
        self.note(f"key {key}")
        self.rig.tap_key(key, repeats=self.rng.choice([0, 0, 0, 3]))
        if key == keys.KEY_Q:
            self.rebase = True

    def _click(self) -> None:
        pos = self.position()
        button = self.rng.choice([0, 0, 0, 1, 1, 2])
        self.note(f"click {button} at {pos[0]:.0f},{pos[1]:.0f}")
        if button == keys.MOUSE_BUTTON_MIDDLE:
            self.rebase = True
        rig = self.rig
        rig.move(pos)
        rig.button(button, down=True, pos=pos)
        if self.rng.random() < 0.9:
            rig.frame()
        rig.button(button, down=False, pos=pos)
        rig.now += self.rng.choice([0.01, 0.1, 0.5, 1.0])

    def _double_click(self) -> None:
        pos = self.position()
        self.note(f"double click at {pos[0]:.0f},{pos[1]:.0f}")
        self.rig.move(pos)
        for _ in range(2):
            self.rig.button(keys.MOUSE_BUTTON_LEFT, down=True, pos=pos)
            self.rig.button(keys.MOUSE_BUTTON_LEFT, down=False, pos=pos)
            self.rig.now += 0.1

    def _drag(self) -> None:
        rng = self.rng
        rig = self.rig
        button = rng.choice([0, 0, 1])
        pos = self.position()
        self.note(f"drag {button} from {pos[0]:.0f},{pos[1]:.0f}")
        rig.move(pos)
        rig.button(button, down=True, pos=pos)
        for _ in range(rng.randrange(1, 6)):
            pos = self.position()
            rig.move(pos)
            if rng.random() < 0.5:
                rig.frame()
        # Now and then the release goes to another window and is lost.
        lost = rng.random() < 0.05
        if lost:
            self.note("(release lost)")
        rig.button(button, down=False, pos=pos)
        if lost:
            rig.queue.pop()

    def _wheel(self) -> None:
        pos = self.position()
        self.note(f"wheel at {pos[0]:.0f},{pos[1]:.0f}")
        self.rig.scroll(self.rng.choice([-3, -1, 0.5, 1, 3]), pos)

    def _move(self) -> None:
        self.rig.move(self.position())

    def _modifiers(self) -> None:
        mods = self.rng.choice([
            0,
            0,
            keys.MOD_SHIFT,
            keys.MOD_CONTROL,
            SHIFT_CTRL,
        ])
        self.note(f"modifiers {mods}")
        self.rig.hold_modifiers(mods)

    def _window(self) -> None:
        rng = self.rng
        roll = rng.random()
        if roll < 0.5:
            size = rng.choice(SIZES)
            self.note(f"resize {size}")
            self.rig.resize(size)
        elif roll < 0.8:
            scale = rng.choice(SCALES)
            self.note(f"gui scale {scale}")
            self.app.update_settings(gui_scale=scale)
        else:
            language = rng.choice(["en", "hu"])
            self.note(f"language {language}")
            self.app.update_settings(language=language)

    def _focus(self) -> None:
        self.note("focus lost")
        self.rig.focus(focused=False)
        self.rig.frame()
        if self.rng.random() < 0.7:
            self.rig.focus(focused=True)

    def _chat(self) -> None:
        self.note("chat")
        self.rebase = True
        self.rig.tap_key(keys.KEY_T)
        self.rig.frame()
        self.rig.type_text("".join(self.rng.choices("abc/ éő", k=3)))
        self.rig.tap_key(
            self.rng.choice([keys.KEY_ESCAPE, keys.KEY_ENTER, keys.KEY_TAB])
        )

    def _type(self) -> None:
        self.note("type")
        self.rig.type_text("".join(self.rng.choices("abcde é/", k=3)))
        if self.rng.random() < 0.4:
            self.rig.tap_key(keys.KEY_BACKSPACE)

    def _use_station(self) -> None:
        """Right click a chest, furnace, bench or can in the world."""
        tile = self.rng.choice(self.stations)
        pos = self.screen_of(tile)
        self.note(f"use station {tile}")
        self.rebase = True
        self.rig.click(pos, keys.MOUSE_BUTTON_RIGHT)

    # Checks

    def settle(self, frames: int = SETTLE) -> None:
        """Run frames for the server's answer to arrive."""
        self.rig.frames(frames)

    def problem(self, text: str) -> None:
        """Record a broken invariant with the last things done."""
        width, height = self.app.screen
        scale = self.app.settings.gui_scale
        self.problems.append(
            f"{text} ({width}x{height}, GUI scale {scale})\n"
            f"  after: {" | ".join(self.log[-8:])}"
        )

    def check(self) -> None:
        """Check the invariants, with the game scene active."""
        play = self.play
        self.settle()
        session = play.session
        if session.state is not SessionState.PLAYING:
            self.problem(f"session {session.state}: {session.error}")
            return
        self._check_sync()
        self._check_items()
        self._check_panels()
        self._check_map()
        self._check_text()
        self._check_signs()
        self.check_keybinds()
        self._check_logs()
        if self.app.touch.enabled:
            self._check_touch_hud()
        if play.inventory_open:
            self._check_tooltip()
        else:
            self._check_closed()
        self.sent.clear()

    def _check_touch_hud(self) -> None:
        """Check the HUD on a phone: placed apart, on the window."""
        play = self.play
        # A chest or furnace beside a bench has no room in a window 360
        # pixels high: the frame is cut by the bottom of the window.
        short = self.app.screen[1] < SHORT_WINDOW and (
            play.world.chest is not None
        )
        for flaw in hud_flaws(play, self.app.screen, panels_fit=not short):
            self.problem(f"touch HUD: {flaw}")

    def _check_sync(self) -> None:
        for _ in range(2):
            ours = snap_inventory(self.play.world.inventory)
            if ours == snap_inventory(self.player.inventory):
                return
            self.settle(SETTLE + 2)
        self.problem("the client's inventory differs from the server's")

    def _check_items(self) -> None:
        self._mend_stations()
        now = totals(self.server)
        used = ITEMS_USED.intersection(self.sent)
        steady = self.baseline is not None and not self.rebase and not used
        if steady and now != self.baseline:
            self.problem(f"items changed without a cause: {now}")
        self.baseline, self.rebase = now, False

    def _check_logs(self) -> None:
        if self.logs.records:
            self.problem(f"logged: {self.logs.records[:3]}")
            self.logs.records.clear()

    def _check_map(self) -> None:
        play = self.play
        world_map = play.world_map
        view = world_map.view
        if not all(map(math.isfinite, (view.center_x, view.center_y))):
            self.problem(f"the map looks at {view.center_x}, {view.center_y}")
        if not world_map.open and (
            world_map.box.open or world_map._drag is not None
        ):
            self.problem("a closed map still has a name box or a drag")
        waypoints = play.world.inventory.waypoints
        if waypoints != self.player.inventory.waypoints:
            self.settle(SETTLE + 2)
            if waypoints != self.player.inventory.waypoints:
                self.problem("the client's waypoints differ from the server's")
        if play.debug:
            lines = play.debug_lines()
            bad = [x for x in lines if "{" in x or "nan" in x.lower()]
            if not lines or bad:
                self.problem(f"debug overlay lines: {bad or lines}")

    def _check_text(self) -> None:
        """Check that an open text box lies inside the window."""
        play = self.play
        open_boxes = [
            play.sign_box.open,
            play.chat.open,
            play.world_map.box.open,
            play.palette.focused,
        ]
        if play.sign_box.open and play.chat.open:
            self.problem("the sign box and the chat are both open")
        field = play.text_field
        if any(open_boxes) and field is not None:
            width, height = self.app.screen
            if (
                field.x < -1
                or field.y < -1
                or field.right > width + 1
                or field.bottom > height + 1
            ):
                owner = [
                    name
                    for name, on in zip(
                        ("sign", "chat", "map name", "palette search"),
                        open_boxes,
                        strict=True,
                    )
                    if on
                ]
                self.problem(f"text field off the window: {field} of {owner}")

    def _check_signs(self) -> None:
        tile = self.sign_tile
        if tile is None:
            return
        game = self.server.game
        if game.sign_text(tile) is None:
            return
        for _ in range(2):
            if self.play.world.signs.get(tile, "") == game.signs.get(tile, ""):
                return
            self.settle(SETTLE + 2)
        self.problem("the client's sign text differs from the server's")

    def check_keybinds(self) -> None:
        """Check that no input is bound to two actions of a context."""
        for binds in self.app.keybinds:
            owner: dict[object, str] = {}
            for action, slots in binds:
                for binding in slots:
                    if binding is None:
                        continue
                    other = owner.setdefault(binding, action.value)
                    if other != action.value:
                        self.problem(
                            f"{binding} is bound to {other} and {action.value}"
                            f" in {binds.context.value}"
                        )
                    if binding.device is Device.KEY and binding.code < 0:
                        self.problem(f"unreadable binding {binding}")

    def _check_closed(self) -> None:
        play = self.play
        inventory = play.world.inventory
        if play.mouse.dragging:
            self.problem("a drag is going with the inventory shut")
        if play.world.chest is not None:
            self.problem("a chest is open with the inventory shut")
        if inventory.cursor is not None:
            self.problem(
                f"stack stuck on the cursor: {snap_stack(inventory.cursor)}"
            )
        if any(stack is not None for stack in inventory.crafting):
            self.problem("the crafting grid was not given back")

    def _check_tooltip(self) -> None:
        play = self.play
        app = self.app
        mouse = self.rig.mouse
        stack = play.hovered_stack(mouse)
        if stack is None:
            return
        width, height = app.screen
        slot = play.hovered_slot_rect(mouse)
        lines = item_tooltip(stack, app.tick_rate, app.content)
        rect = lay_out_tooltip(
            app.text, app.ui, lines, mouse, (width, height), slot
        ).rect
        fits = rect.w <= width and rect.h <= height
        if fits and (
            rect.x < 0
            or rect.y < 0
            or rect.right > width
            or rect.bottom > height
        ):
            self.problem(f"tooltip off the screen: {rect} in {width}x{height}")
        roomy = slot is not None and self._room_beside(rect, slot)
        if roomy and slot is not None and rect.collides(slot):
            self.problem(f"tooltip over its slot: {rect} on {slot}")

    def _room_beside(self, rect: Rect, slot: Rect) -> bool:
        """Whether the screen has room for the tooltip beside the slot.

        Returns:
            bool: False when it is too big to go anywhere without covering.

        """
        width, height = self.app.screen
        return (
            max(slot.x, width - slot.right) >= rect.w + 2 * EDGE / 5
            or max(slot.y, height - slot.bottom) >= rect.h + 2 * EDGE / 5
        )

    def _check_panels(self) -> None:
        play = self.play
        if not play.inventory_open:
            return
        named = {
            "bag": play.inventory_layout.bounds(hotbar_only=False),
            "crafting": play.crafting_layout.bounds(),
            "armor": play.armor_layout.bounds(hotbar_only=False),
        }
        if play.world.chest is not None:
            named["chest"] = play._chest_area()
        for index, button in enumerate(play.buttons):
            named[f"button {index}"] = button.rect
        for name, book in (
            ("book", play.book),
            ("smelting", play.furnace_book),
        ):
            if book.open and book.usable:
                named[name] = book.rect
        names = list(named)
        for index, first in enumerate(names):
            for second in names[index + 1 :]:
                if named[first].collides(named[second]):
                    width, height = self.app.screen
                    self.problem(
                        f"{first} {named[first]} overlaps {second} "
                        f"{named[second]} in {width}x{height}"
                    )


def run(  # ruff: ignore[too-many-arguments]
    rig: Rig,
    play: PlayScene,
    server: Server,
    *,
    seed: int,
    steps: int,
    screens_weight: int = 1,
) -> list[str]:
    """Fuzz a game for `steps` steps.

    The pause menu (Esc) is fuzzed as the settings screen for a few steps,
    then left again with Esc, which is what a player does. Buttons that
    would leave the game, open a port or a folder do nothing there, and
    the settings are put back at the end.

    Returns:
        list[str]: One entry for each broken invariant, with what led to it.

    """
    app = rig.app
    saved = app.settings.model_dump()
    saved_binds = saved.pop("keybinds")
    fuzzer = Fuzzer(rig, play, server, seed, screens_weight)
    # Leaving the game from the menu would end the run.
    play.leave = lambda **_: fuzzer.note("(leave the game)")  # ty: ignore[invalid-assignment]
    try:
        with (
            fuzzer.logs,
            mock.patch.object(
                settings_scene, "open_folder", return_value=False
            ),
            mock.patch.object(
                PlayScene,
                "can_open_to_lan",
                new_callable=mock.PropertyMock,
                return_value=False,
            ),
        ):
            rig.frames(SETTLE)
            for _ in range(steps):
                if rig.scene is not play:
                    _leave_menu(fuzzer, play)
                    continue
                fuzzer.step()
                rig.frame()
                fuzzer.check()
    finally:
        del play.leave
        rig.hold_modifiers(0)
        app.keybinds = Keybinds(saved_binds)
        app.update_settings(**saved)
    return fuzzer.problems


def _leave_menu(fuzzer: Fuzzer, play: PlayScene) -> None:
    """Fuzz the settings if that is what the input opened, then close them."""
    rig = fuzzer.rig
    if isinstance(rig.scene, SettingsScene):
        screens.settings_step(fuzzer, fuzzer.rng.randrange(0, 25))
    for _ in range(4):
        if rig.scene is play:
            return
        rig.tap_key(keys.KEY_ESCAPE)
        rig.frames(2)
    if rig.scene is not play:
        rig.app.switch(play)
        rig.frame()
