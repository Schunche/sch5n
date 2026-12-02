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
- the panels of the open inventory do not overlap.

The session must also stay joined: a message the server finds invalid
kicks the client.
"""

# ruff: file-ignore[magic-value-comparison, private-member-access, suspicious-non-cryptographic-random-usage]

from __future__ import annotations

import collections
import math
import random
from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.hud import item_tooltip, lay_out_tooltip
from sch5n.game.inventory import ItemStack
from sch5n.net.client import SessionState
from tests.ui_rig import SHIFT_CTRL, SIZES, Rig, snap_inventory, snap_stack

if TYPE_CHECKING:
    from sch5n.client.app import App
    from sch5n.client.scenes.play import PlayScene
    from sch5n.game.player import Player
    from sch5n.math.rect import Rect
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
)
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
SCALES = (0.5, 1.0, 1.5, 2.0, 3.0, 0)
EDGE = 20
CRAMPED_HEIGHT = 360


def totals(server: Server) -> tuple[collections.Counter[str], ...]:
    """Count every item and every worn tool the game holds.

    Returns:
        tuple[collections.Counter[str], ...]: Amounts by item name, then
        tools by name and wear.

    """
    amounts: collections.Counter[str] = collections.Counter()
    worn: collections.Counter[str] = collections.Counter()

    def add(stack: ItemStack | None) -> None:
        if stack is not None and stack.amount > 0:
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
        self, rig: Rig, play: PlayScene, server: Server, seed: int
    ) -> None:
        """Watch the game, and put stations around the player.

        Args:
            rig: The rig that drives the app, with `play` active.
            play: The game scene.
            server: The server of the game, joined locally or over TCP.
            seed: Seed of the random choices.

        """
        self.rig = rig
        self.play = play
        self.app: App = rig.app
        self.server = server
        self.rng = random.Random(seed)
        self.log: list[str] = []
        self.problems: list[str] = []
        self.sent: list[str] = []
        self.baseline: tuple[collections.Counter[str], ...] | None = None
        self.rebase = True
        self.stations: list[tuple[int, int]] = []
        session = play.session
        inventory, click_chest = session.inventory, session.click_chest

        def spy_inventory(action: object, *args: object, **kw: object) -> None:
            self.sent.append(getattr(action, "name", str(action)))
            inventory(action, *args, **kw)  # ty: ignore[invalid-argument-type]

        def spy_click(*args: object, **kw: object) -> None:
            self.sent.append("CHEST_CLICK")
            click_chest(*args, **kw)  # ty: ignore[invalid-argument-type]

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
            tiles.set(
                column + offset, row, self.app.content.blocks.id_of(name)
            )
            self.stations.append((column + offset, row))

    def _watch_world(self) -> None:
        """Note when input may use up items: a button held on the world."""
        play = self.play
        if self.rig.down_buttons and not play._over_gui(self.rig.mouse):
            self.rebase = True
        chest = play.world.chest_tile
        if chest is not None and play._chest_voids():
            self.rebase = True

    # Random input

    def note(self, text: str) -> None:
        """Keep a line of what was done, for a failure to show."""
        self.log.append(text)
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
        if not play.inventory_open and rng.random() < 0.3:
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
        )
        weights = [weight for weight, _ in actions]
        rng.choices([act for _, act in actions], weights)[0]()

    def _give(self) -> None:
        item = self.app.content.items[self.rng.choice(GIVEN)]
        wear = self.rng.randrange(1, 5) if item.is_tool else 0
        amount = self.rng.randrange(1, 40) if item.is_stackable else 1
        self.player.inventory.add(ItemStack(item, amount, wear))
        self.rebase = True
        self.note(f"give {item.name} x{amount}")

    def _key(self) -> None:
        key = self.rng.choice(GAME_KEYS)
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
        play = self.play
        tile = self.rng.choice(self.stations)
        size = play.tile_size
        left, top = play.camera.top_left(self.app.screen)
        zoom = play.camera.zoom
        pos = (
            ((tile[0] + 0.5) * size - left) * zoom,
            ((tile[1] + 0.5) * size - top) * zoom,
        )
        self.note(f"use station {tile}")
        self.rebase = True
        self.rig.click(pos, keys.MOUSE_BUTTON_RIGHT)

    # Checks

    def settle(self, frames: int = SETTLE) -> None:
        """Run frames for the server's answer to arrive."""
        self.rig.frames(frames)

    def problem(self, text: str) -> None:
        """Record a broken invariant with the last things done."""
        self.problems.append(f"{text}\n  after: {" | ".join(self.log[-8:])}")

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
        if play.inventory_open:
            self._check_tooltip()
        else:
            self._check_closed()
        self.sent.clear()

    def _check_sync(self) -> None:
        for _ in range(2):
            ours = snap_inventory(self.play.world.inventory)
            if ours == snap_inventory(self.player.inventory):
                return
            self.settle(SETTLE + 2)
        self.problem("the client's inventory differs from the server's")

    def _check_items(self) -> None:
        now = totals(self.server)
        used = ITEMS_USED.intersection(self.sent)
        steady = self.baseline is not None and not self.rebase and not used
        if steady and now != self.baseline:
            self.problem(f"items changed without a cause: {now}")
        self.baseline, self.rebase = now, False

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

    def _cramped(self, first: str, second: str) -> bool:
        """Whether an overlap is one a landscape phone cannot avoid.

        A chest beside a crafting bench needs more of the height than 360
        pixels give, and even one row of it meets the corner button. Left
        as it is (listed in the log).

        Returns:
            bool: True for the chest and the button in a window that low.

        """
        return self.app.screen[1] <= CRAMPED_HEIGHT and {
            first,
            second,
        } == {"chest", "button 0"}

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
                if named[first].collides(named[second]) and not self._cramped(
                    first, second
                ):
                    width, height = self.app.screen
                    self.problem(
                        f"{first} {named[first]} overlaps {second} "
                        f"{named[second]} in {width}x{height}"
                    )


def run(
    rig: Rig,
    play: PlayScene,
    server: Server,
    *,
    seed: int,
    steps: int,
) -> list[str]:
    """Fuzz a game for `steps` steps.

    Menus the input opened (the pause menu, with Esc) are left again with
    Esc, which is what a player does.

    Returns:
        list[str]: One entry for each broken invariant, with what led to it.

    """
    fuzzer = Fuzzer(rig, play, server, seed)
    rig.frames(SETTLE)
    for _ in range(steps):
        if rig.scene is not play:
            rig.tap_key(keys.KEY_ESCAPE)
            rig.frames(2)
            if rig.scene is not play:
                rig.app.switch(play)
                rig.frame()
            continue
        fuzzer.step()
        rig.frame()
        fuzzer.check()
    return fuzzer.problems
