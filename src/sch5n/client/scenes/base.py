# Copyright (c) 2026 Schunche
"""Base class of every screen."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from sch5n.client.keybinds import Context
from sch5n.i18n import language

if TYPE_CHECKING:
    from sch5n.client.app import App
    from sch5n.client.window import Event
    from sch5n.math.rect import Rect


class Scene:
    """A screen. The app forwards input to it, ticks it and draws it.

    `tick` runs at the fixed game tick rate, `render` once per frame.
    """

    controls: Context = Context.GAME
    """Controls the settings opened here may change: the game's or the
    map viewer's."""
    has_backdrop: ClassVar[bool] = False
    """Whether `draw_backdrop` draws something."""

    presence: ClassVar[str] = "In the menus"
    """Status shown to Steam friends while the scene is active."""

    reloads_packs: ClassVar[bool] = False
    """Whether the scene reloads resource packs on F5 itself; otherwise the
    app does."""

    @property
    def takes_function_keys(self) -> bool:
        """Tell whether the scene wants F5 and F11 itself right now.

        A controls page waiting for a key to bind does; otherwise the app
        takes them.

        Returns:
            bool: True to leave F5 and F11 to the scene.

        """
        return False

    drag_scrolls: ClassVar[bool] = False
    """Whether a finger dragging up or down scrolls, like the mouse wheel:
    for scenes with lists."""

    keyboard_on_tap: ClassVar[bool] = False
    """Whether the on-screen keyboard waits for a tap on the field, in a
    form whose field always has the focus; otherwise it shows as soon as
    `text_field` gives a field."""

    def __init__(self, app: App) -> None:
        """Create the scene."""
        self.app = app
        self._layout_size: tuple[tuple[int, int], float, str] | None = None
        """Window size `layout` last ran for."""
        self._wheel_carry = 0.0
        """Wheel steps not yet spent on a whole row of a list."""

    def wheel_rows(self, dy: float) -> int:
        """Turn a scroll into whole rows of a list, keeping the rest.

        A wheel notch is a whole step, but a finger dragging sends many small
        ones, each of which must not move the list a full row.

        Returns:
            int: Rows to move down; negative for up.

        """
        self._wheel_carry -= dy
        rows = int(self._wheel_carry)
        self._wheel_carry -= rows
        return rows

    def layout(self) -> None:
        """Place everything that depends on the window size."""

    def update_layout(self) -> None:
        """Run `layout` if the window size or GUI scale changed since.

        The app calls this before the scene handles input or draws, so a
        scene that was hidden behind another while the window changed
        size is laid out again when it comes back.
        """
        shape = (self.app.screen, self.app.ui.scale, language())
        if self._layout_size != shape:
            self._layout_size = shape
            self.layout()

    def on_enter(self) -> None:
        """Prepare for becoming the active scene."""

    def on_exit(self) -> None:
        """Clean up when no longer the active scene."""

    def on_event(self, event: Event) -> None:
        """Handle an input event."""

    @property
    def text_field(self) -> Rect | None:
        """Where the field is that typed characters go to, if any.

        For the on-screen keyboard: `None` while typing goes nowhere lets
        it go.
        """
        return None

    def tick(self) -> None:
        """Advance one fixed tick."""

    def render(self) -> None:
        """Draw a frame."""

    def leave(self, *, save: bool = True) -> None:
        """End what the scene runs, like a game, before the main menu.

        `save` keeps what changed, like a world; off throws it away.
        """

    def notify(self, text: str) -> None:
        """Show a message from elsewhere, like why loading a world failed."""

    def tick_backdrop(self) -> None:
        """Advance while a menu opened from this scene is shown."""

    def draw_backdrop(self) -> None:
        """Draw what this scene shows behind menus opened from it.

        Only called when `has_backdrop` is set.
        """
