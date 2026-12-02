# Copyright (c) 2026 Schunche
"""Drive the real client with made up input, frame by frame.

A hidden window opens the app as in the other client tests. Its event
queue and its keyboard and mouse state are replaced by what the rig says,
and `Rig.frame` does what one pass of `App.run` does: the app hands the
queued events to the scene, the scene ticks, lays out and draws, and a
pending scene switch happens. So what a test sees is what a player would.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Self

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.window import (
    CharEvent,
    Event,
    FocusEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ResizeEvent,
    ScrollEvent,
    TouchEvent,
    TouchPhase,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from sch5n.client.scenes.base import Scene
    from sch5n.client.scenes.play import PlayScene
    from sch5n.client.ui import Button
    from sch5n.game.inventory import Inventory, ItemStack
    from sch5n.server.server import Server

EXTREME_SIZES = (
    (400, 300),
    (1000, 300),
    (400, 1200),
    (4000, 500),
    (4000, 2000),
)
"""The window minimum, and very wide or very tall windows."""
SIZES = (
    (1280, 720),
    (800, 600),
    (640, 480),
    (360, 640),
    (640, 360),
    (1920, 1080),
    (400, 300),
    (1000, 300),
    (400, 1200),
    (4000, 500),
)
"""Window sizes the fuzzing switches between: desktop, small, phone, and the
awkward extremes down to the window minimum."""
SHIFT_CTRL = keys.MOD_SHIFT | keys.MOD_CONTROL
MODIFIER_KEYS = (
    (keys.MOD_SHIFT, keys.KEY_LEFT_SHIFT),
    (keys.MOD_CONTROL, keys.KEY_LEFT_CONTROL),
)


SLACK = 0.5
"""Pixels of slack for sizes that are not whole."""


class LogWatch(logging.Handler):
    """Collects every warning or error the program logs while it is on.

    The game catches and logs what a handler of a message got wrong, so a
    run can look fine while exceptions go by in the log.
    """

    def __init__(self) -> None:
        """Start empty, not yet attached."""
        super().__init__(logging.WARNING)
        self.records: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Remember a record with its exception, if any."""
        text = f"{record.levelname} {record.name}: {record.getMessage()}"
        if record.exc_info is not None:
            error = record.exc_info[1]
            text += f" ({type(error).__name__}: {error})"
        self.records.append(text)

    def __enter__(self) -> Self:
        """Start listening.

        Returns:
            LogWatch: This handler.

        """
        logging.getLogger().addHandler(self)
        return self

    def __exit__(self, *_: object) -> None:
        """Stop listening."""
        logging.getLogger().removeHandler(self)


def shown_buttons(scene: Scene) -> list[Button]:
    """List the buttons a scene has laid out.

    Returns:
        list[Button]: Those with a size.

    """
    buttons: list[Button] = getattr(scene, "buttons", [])
    return [b for b in buttons if b.rect.w > 0]


def flaws(scene: Scene, screen: tuple[int, int]) -> list[str]:
    """Find buttons off the window or over each other.

    The page buttons of the settings count, and must end inside the panel.

    Returns:
        list[str]: What is wrong, if anything.

    """
    width, height = screen
    # The page buttons of the settings sit in a panel, above the footer.
    buttons = [*shown_buttons(scene), *getattr(scene, "sidebar", [])]
    found = [
        f"{b.id} off the window: {b.rect}"
        for b in buttons
        if b.rect.x < -SLACK
        or b.rect.y < -SLACK
        or b.rect.right > width + SLACK
        or b.rect.bottom > height + SLACK
    ]
    found += [
        f"{a.id} over {b.id}"
        for i, a in enumerate(buttons)
        for b in buttons[i + 1 :]
        if a.rect.collides(b.rect)
    ]
    panel = getattr(scene, "panel", None)
    found += [
        f"{b.id} past its panel: {b.rect}"
        for b in getattr(scene, "sidebar", [])
        if panel is not None and b.rect.bottom > panel.bottom + SLACK
    ]
    # A button is wholly inside the panel or wholly outside: the footer
    # never rests on the panel's edge.
    found += [
        f"{b.id} half over its panel: {b.rect}"
        for b in shown_buttons(scene)
        if panel is not None
        and b.rect.collides(panel)
        and not (
            b.rect.x >= panel.x - SLACK
            and b.rect.y >= panel.y - SLACK
            and b.rect.right <= panel.right + SLACK
            and b.rect.bottom <= panel.bottom + SLACK
        )
    ]
    return found


def hud_flaws(play: PlayScene, screen: tuple[int, int]) -> list[str]:
    """Find parts of the HUD off the window or over what they must stay off.

    What the planner places must lie on the window and touch no panel, no
    touch control, the hotbar or the player's figure. The touch controls
    and the panels must lie on the window too.

    Returns:
        list[str]: What is wrong, if anything.

    """
    width, height = screen
    plan = play.hud_plan()
    placed = plan.rects()
    given = {"hotbar": play.inventory_layout.bounds(hotbar_only=True)}
    given.update({f"panel {i}": r for i, r in enumerate(play.panels())})
    given.update({
        f"touch {i}": r
        for i, r in enumerate(play._touch_rects())  # ruff: ignore[private-member-access]
    })
    figure = play._figure()  # ruff: ignore[private-member-access]
    if figure is not None:
        given["figure"] = figure
    found = [
        f"{name} off the window: {rect}"
        for name, rect in {**placed, **given}.items()
        if name != "figure"
        and (
            rect.x < -SLACK
            or rect.y < -SLACK
            or rect.right > width + SLACK
            or rect.bottom > height + SLACK
        )
    ]
    names = list(placed)
    found += [
        f"{name} over {other}"
        for i, name in enumerate(names)
        for other in [*names[i + 1 :], *given]
        if placed[name].collides({**placed, **given}[other])
        # The F3 lines are a tool for the developer, over the world, and
        # a chat being typed in is shown over the panels if it has no room.
        and not (name == "debug" and other == "figure")
        and not (name == "chat" and play.chat.open)
    ]
    return found


def open_app(
    folder: Path, *, touch: bool = False, size: tuple[int, int] = SIZES[0]
) -> App:
    """Open a hidden window with settings and worlds kept in `folder`.

    Returns:
        App: The application, at window size `size`.

    """
    app = App(
        Options(
            hidden=True,
            seed=0,
            settings_file=folder / "settings.json",
            worlds_dir=folder / "worlds",
            touch=touch,
        )
    )
    app.window.set_size(size)
    app._update_viewport()  # ruff: ignore[private-member-access]
    return app


class Rig:
    """Feeds events to the app's scene and runs its frames."""

    def __init__(self, app: App, server: Server | None = None) -> None:
        """Take over the window's input.

        Args:
            app: The application, with a scene already active.
            server: A server running apart from the scene (one the game
                joined over TCP) to run along with every tick.

        """
        self.app = app
        self.server = server
        self.queue: list[Event] = []
        self.down_keys: set[int] = set()
        self.down_buttons: set[int] = set()
        self.mods = 0
        self.mouse: tuple[float, float] = (0.0, 0.0)
        self.now = 1000.0
        """The clock of double clicks, which the test moves by hand."""
        self.before_frame: Callable[[], None] | None = None
        """Called after the app took the events, before the ticks."""
        window = app.window
        window.poll = self._poll  # ty: ignore[invalid-assignment]
        window.is_key_down = self._key_down
        window.is_mouse_down = self._button_down
        window.held_mods = lambda: self.mods  # ty: ignore[invalid-assignment]

    def _key_down(self, key: int) -> bool:
        return key in self.down_keys

    def _button_down(self, button: int) -> bool:
        return button in self.down_buttons

    def _poll(self) -> list[Event]:
        events, self.queue = self.queue, []
        for event in events:
            if isinstance(event, MouseMoveEvent | MouseButtonEvent):
                self.mouse = event.pos
        self.app.window._mouse = self.mouse  # ruff: ignore[private-member-access]
        return events

    @property
    def scene(self) -> Scene:
        """The scene that is active now."""
        scene = self.app.scene
        assert scene is not None
        return scene

    def frame(self, ticks: int = 1) -> Scene:
        """Run one pass of the main loop with `ticks` ticks.

        Returns:
            Scene: The scene that is active after it.

        """
        app = self.app
        scene = self.scene
        app._dispatch(scene)  # ruff: ignore[private-member-access]
        scene = self.scene
        if self.before_frame is not None:
            self.before_frame()
        for _ in range(ticks):
            if self.server is not None:
                self.server.step()
                time.sleep(0.0005)
            (scene.tick_backdrop if app.paused else scene.tick)()
        scene.update_layout()
        app.batch.draw_calls = 0
        scene.render()
        app.batch.flush()
        app.ui_sounds.frame(app.settings)
        scene = app._apply_scene_switch(scene)  # ruff: ignore[private-member-access]
        app.keyboard.follow(scene)
        return scene

    def frames(self, count: int) -> Scene:
        """Run `count` frames of one tick each.

        Returns:
            Scene: The scene that is active after them.

        """
        for _ in range(count):
            self.frame()
        return self.scene

    # Input

    def press(self, key: int, action: int = keys.PRESS) -> None:
        """Send a key event, keeping the held keys in step."""
        if action == keys.PRESS:
            self.down_keys.add(key)
        elif action == keys.RELEASE:
            self.down_keys.discard(key)
        self.queue.append(KeyEvent(key, action, self.mods))

    def tap_key(self, key: int, repeats: int = 0) -> None:
        """Press a key, let it repeat, and let go."""
        self.press(key)
        for _ in range(repeats):
            self.press(key, keys.REPEAT)
        self.press(key, keys.RELEASE)

    def type_text(self, text: str) -> None:
        """Send typed characters."""
        self.queue.extend(CharEvent(char) for char in text)

    def move(self, pos: tuple[float, float]) -> None:
        """Move the mouse."""
        self.queue.append(MouseMoveEvent(pos))

    def button(
        self,
        button: int,
        *,
        down: bool,
        pos: tuple[float, float] | None = None,
    ) -> None:
        """Press or release a mouse button, where the mouse is by default."""
        where = pos or self.mouse
        if down:
            self.down_buttons.add(button)
        else:
            self.down_buttons.discard(button)
        self.queue.append(
            MouseButtonEvent(
                button,
                keys.PRESS if down else keys.RELEASE,
                self.mods,
                where,
            )
        )

    def click(
        self, pos: tuple[float, float], button: int = keys.MOUSE_BUTTON_LEFT
    ) -> None:
        """Move to `pos`, press and release a button there."""
        self.move(pos)
        self.button(button, down=True, pos=pos)
        self.button(button, down=False, pos=pos)

    def finger(
        self, finger: int, phase: TouchPhase, pos: tuple[float, float]
    ) -> None:
        """Put a finger on the screen, move it or lift it."""
        self.queue.append(TouchEvent(finger, phase, pos))

    def scroll(
        self, dy: float, pos: tuple[float, float] | None = None
    ) -> None:
        """Turn the wheel, over `pos` if given."""
        if pos is not None:
            self.move(pos)
        self.queue.append(ScrollEvent(0.0, dy, self.mods))

    def hold_modifiers(self, mods: int) -> None:
        """Hold exactly these modifier keys."""
        for flag, key in MODIFIER_KEYS:
            if mods & flag and not self.mods & flag:
                self.press(key)
            if not mods & flag and self.mods & flag:
                self.press(key, keys.RELEASE)
        self.mods = mods

    def resize(self, size: tuple[int, int]) -> None:
        """Resize the window, as the user dragging its edge does."""
        self.app.window.set_size(size)
        self.app._update_viewport()  # ruff: ignore[private-member-access]
        self.queue.append(ResizeEvent(*size))

    def focus(self, *, focused: bool) -> None:
        """Tell the window lost or got the focus."""
        self.queue.append(FocusEvent(focused))


def snap_stack(stack: ItemStack | None) -> tuple[str, int, int] | None:
    """Describe a stack to compare with another.

    Returns:
        tuple[str, int, int] | None: Item name, amount and wear.

    """
    return (
        None if stack is None else (stack.item.name, stack.amount, stack.wear)
    )


def snap_inventory(inventory: Inventory) -> tuple[object, ...]:
    """Describe everything an inventory holds, to compare two of them.

    Returns:
        tuple[object, ...]: Every slot, the cursor, the crafting grid, the
        armor and the selected slot.

    """
    return (
        tuple(map(snap_stack, inventory.slots)),
        snap_stack(inventory.cursor),
        tuple(map(snap_stack, inventory.crafting)),
        tuple(map(snap_stack, inventory.armor)),
        inventory.selected,
    )
