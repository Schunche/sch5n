# Copyright (c) 2026 Schunche
"""Single player: pick a saved world, or start a new one."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.button_focus import (
    HELD,
    ONCE_KEYS,
    ButtonFocus,
    field_stop,
)
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import ELLIPSIS, Anchor, TextStyle, short
from sch5n.client.scenes.base import Scene
from sch5n.client.ui import (
    GAP,
    PANEL_PADDING,
    SIDE_BUTTON_WIDTH,
    Button,
    ButtonSpec,
    RowArea,
    TextField,
    button_row,
    draw_panel,
    fitted_width,
    footer_buttons,
    group_width,
    hit_button,
    label_gap,
    lock_to_steam,
    wrap_to_width,
)
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ScrollEvent,
)
from sch5n.client.world_start import plan_for, read_source
from sch5n.game.config import MAX_NAME_LENGTH as MAX_PLAYER_NAME_LENGTH
from sch5n.game.config import Difficulty, GameMode
from sch5n.i18n import tr
from sch5n.log.logger import LOGGER
from sch5n.math.rect import Rect
from sch5n.world.save import (
    delete_world,
    list_worlds,
    set_favorite,
)
lazy from sch5n.client.scenes.loading import loading_world
lazy from sch5n.client.scenes.menu import draw_menu_background
lazy from sch5n.client.scenes.newworld import NewWorldScene

if TYPE_CHECKING:
    from sch5n.client.app import App
    from sch5n.client.window import Event
    from sch5n.world.save import WorldInfo


def side_specs() -> list[ButtonSpec]:
    """Make the buttons beside each world, sized for every label they show.

    Returns:
        list[ButtonSpec]: Favorite and delete, in the language in use.

    """
    return [
        ButtonSpec("fav", tr("Fav"), (tr("Unfav"),)),
        ButtonSpec("del", tr("Delete"), (tr("Sure?"),)),
    ]


TITLE_Y = 60
WORLDS_PANEL_WIDTH = 720
"""Width of the panel at the 100% GUI scale: wider than the other menus', so
a row has room for the mode, difficulty, cheats and time of its world."""
MAX_LISTED_WORLDS = 6
DIM = 0.55
TEXT_SIZE = 14
EMPTY_SIZE = 16
"""Size of the text shown instead of an empty list."""
MESSAGE_LINES = 2
"""Lines the message at the bottom of the panel may take."""
LOW_WINDOW = 480
"""Height under which the message has a single line, to keep rows."""
MESSAGE_GAPS = 2 * GAP
"""Room for the message at the bottom of the panel: its lines and this."""
JUMP_KEYS = frozenset({
    keys.KEY_HOME,
    keys.KEY_END,
    keys.KEY_PAGE_UP,
    keys.KEY_PAGE_DOWN,
})
"""Keys that move the focus a page or to an end of the list of worlds."""
CARET_BLINK_TICKS = 30
HEART_ROWS = (
    ".##.##.",
    "#oo####",
    "#o#####",
    ".#####.",
    "..###..",
    "...#...",
)
"""Pixels of the heart marking a favorite world: `#` is the body and
`o` the light reflected on its upper left."""
HEART_PIXEL = 2
HEART_COLORS = {"#": (255, 82, 122), "o": (255, 214, 224)}
MIN_NAME = "WWWWWW"
"""The least of a world's name worth showing beside its details."""
MIN_NAME_WITH_MODE = "WWW"
"""The least of it beside the mode or Damaged, which are cut last."""
USUAL_LAST = 3
"""How many of a row's `label_suffixes`, the ones that only drop the time
and the usual difficulty, give way before a name is cut."""
MESSAGE_NAME = 22
"""Most characters of a world's name in a message, which has one line."""
HEART_GAP = 8
"""Space between the heart and the world name."""


def last_played(modified: float, now: float) -> str:
    """Describe when a world was saved, roughly.

    Returns:
        str: Like "just now", "5 minutes ago" or "3 days ago".

    """
    seconds = max(0.0, now - modified)
    units = (
        ("{count} day ago", "{count} days ago", 86400),
        ("{count} hour ago", "{count} hours ago", 3600),
        ("{count} minute ago", "{count} minutes ago", 60),
    )
    for one, many, length in units:
        count = int(seconds // length)
        if count:
            return tr(many if count > 1 else one, count=count)
    return tr("just now")


def label_suffixes(world: WorldInfo, now: float) -> list[str]:
    """Word what follows a world's name in its row, from most to least.

    The usual difficulty is the first to go, then what is left of the rest
    but the mode (or "Damaged"), which is the last to give way.

    Returns:
        list[str]: Each shorter than the one before; the last is empty.

    """
    difficulty = tr(world.difficulty.label)
    parts = [difficulty]
    if world.damaged:
        parts = [tr("Damaged")]
    elif world.mode is not GameMode.SURVIVAL:
        parts.insert(0, tr(world.mode.label))
    if world.cheats:
        parts.append(tr("Cheats"))
    extras = [part for part in parts if part != difficulty]
    usual = tr(Difficulty.NORMAL.label)
    plain = [part for part in parts if part != usual]
    return [
        f"  ({", ".join([*parts, last_played(world.modified, now)])})",
        f"  ({", ".join(parts)})",
        f"  ({", ".join(plain)})" if plain else "",
        f"  ({", ".join(extras)})" if extras else "",
        f"  ({extras[0]})" if extras else "",
        "",
    ]


def world_details(world: WorldInfo, now: float) -> str:
    """List everything the list knows of a world, in full.

    The row drops what does not fit; this is what the line under the list
    shows for the world under the pointer or the keyboard.

    Returns:
        str: Like "Creative, Easy, Cheats, 3 days ago".

    """
    parts = (
        [tr("Damaged")]
        if world.damaged
        else [
            tr(world.mode.label),
            tr(world.difficulty.label),
        ]
    )
    if world.cheats:
        parts.append(tr("Cheats"))
    return ", ".join([*parts, last_played(world.modified, now)])


class WorldsScene(Scene):
    """Lists saved worlds to play; new ones are made on their own screen."""

    keyboard_on_tap = True
    drag_scrolls = True

    def __init__(self, app: App, back: Scene) -> None:
        """Create the screen. `back` is shown again when leaving."""
        super().__init__(app)
        self.back = back
        self._tap: tuple[float, float] | None = None
        """Where a finger went down, to act on once it lifts."""
        self.worlds: list[WorldInfo] = list_worlds(app.worlds_dir)
        settings = app.settings
        self.player_name = TextField(
            "player",
            tr("Your name"),
            Rect(0, 0, 0, 0),
            settings.player_name,
            MAX_PLAYER_NAME_LENGTH,
        )
        lock_to_steam(self.player_name, app)
        self.focused = self.player_name
        """The field typing goes to."""
        self.panel = Rect(0, 0, 0, 0)
        self.list_top = 0.0
        self.first = 0
        self.capacity = MAX_LISTED_WORLDS
        """Worlds listed at once: fewer in a window too short for them all."""
        """Index of the first world listed, when there are more than fit."""
        self.world_buttons: list[Button] = []
        self.side_buttons: list[Button] = []
        """Favorite and delete buttons of the listed worlds."""
        self.confirming: int | None = None
        """The world whose deletion awaits a second click."""
        self.buttons: list[Button] = []
        self.focus = ButtonFocus()
        """Where the keyboard is: the name field, a world or its buttons, or
        the footer."""
        self.message = ""
        self.ticks = 0
        self.update_layout()

    def _stops(self) -> list[Button]:
        """Everything the keyboard can be on, in reading order.

        Returns:
            list[Button]: The name field, each world with its buttons, then
            the footer.

        """
        rows = zip(
            self.world_buttons,
            self.side_buttons[::2],
            self.side_buttons[1::2],
            strict=False,
        )
        return [
            field_stop(self.player_name),
            *(button for row in rows for button in row),
            *self.buttons,
        ]

    def _type(self, text: str) -> None:
        self.message = ""
        self.focused.type(text)

    def _take_player_name(self) -> bool:
        """Save the typed player name to the settings.

        Returns:
            bool: False, with a message, if no name was typed.

        """
        name = " ".join(self.player_name.text.split())
        if not name:
            self.message = tr("Type your name first")
            self.focused = self.player_name
            return False
        if name != self.app.settings.player_name:
            self.app.update_settings(player_name=name)
        return True

    @property
    def _message_lines(self) -> int:
        """Lines the message may take: one in a low window."""
        return 1 if self.app.screen[1] < LOW_WINDOW else MESSAGE_LINES

    def _message_room(self) -> int:
        """Height kept for the message at the bottom of the panel.

        The lines count at the size the text is drawn in, which a pixel font
        keeps from shrinking as far as the rest does. A low window has no
        height to give: there the text is as high as the buttons allow.

        Returns:
            int: Pixels.

        """
        style = self.app.ui
        if self.app.screen[1] < LOW_WINDOW:
            return style.px(MESSAGE_GAPS + TEXT_SIZE)
        return round(
            style.px(MESSAGE_GAPS)
            + self._message_lines * style.font(TEXT_SIZE)
        )

    def _panel_width(self) -> float:
        """Width of the panel: as wide as the window allows, up to a limit.

        Returns:
            float: Pixels.

        """
        style = self.app.ui
        return min(
            style.px(WORLDS_PANEL_WIDTH),
            self.app.screen[0] - 2 * style.px(style.outer_padding),
        )

    def _place_panel(self) -> None:
        """Size the panel for the worlds listed, and center it."""
        w = self.app.screen[0]
        style = self.app.ui
        px = style.px
        gap = px(GAP)
        self.capacity = self._room_for_worlds()
        listed = min(len(self.worlds), self.capacity)
        lines = self._empty_lines()
        # An empty list is a few lines of text.
        list_height = (
            listed * (style.field_height() + gap) - gap
            if listed
            else len(lines) * self._empty_line_height()
        )
        height = (
            2 * px(PANEL_PADDING)
            + 2 * label_gap(self.app.text, style)
            + style.field_height()
            + list_height
            + self._message_room()
        )
        width = self._panel_width()
        self.panel = Rect((w - width) / 2, px(TITLE_Y) + px(40), width, height)

    def _draw_message(self, size: int, pad: float) -> None:
        """Draw the message at the bottom of the panel, wrapped to its width.

        What does not fit in the lines allowed is cut with dots.
        """
        text = self.message or self._hint()
        if not text:
            return
        app, style = self.app, self.app.ui
        width = self.panel.w - 2 * pad
        lines = wrap_to_width(app.text, text, size, width)
        if len(lines) > self._message_lines:
            rest = " ".join(lines[self._message_lines - 1 :])
            lines = [
                *lines[: self._message_lines - 1],
                app.text.fit(rest, size, width),
            ]
        bottom = self.panel.bottom - pad - size / 2
        for number, line in enumerate(reversed(lines)):
            self._text(
                line,
                (self.panel.x + pad, bottom - number * size),
                TextStyle(
                    size,
                    rgba(
                        style.color("accent" if self.message else "text_dim")
                    ),
                    Anchor.MIDDLE_LEFT,
                ),
            )

    def _pointed_world(self) -> int | None:
        """Find the world the pointer or the keyboard is on.

        Returns:
            int | None: Its index in the list; `None` if neither is on one.

        """
        active = self.focus.focused(self._stops())
        if active is not None:
            kind, _, number = active.partition(":")
            return int(number) if kind in {"world", "fav", "del"} else None
        mouse = self.app.window.mouse_pos
        for button in self.world_buttons + self.side_buttons:
            if button.contains(mouse):
                return int(button.id.partition(":")[2])
        return None

    def _hint(self) -> str:
        """Tell all about the world the pointer is on.

        The row drops what does not fit; this line has the rest.

        Returns:
            str: The details, with the name if the row cut it; empty if
            the pointer is on no world.

        """
        index = self._pointed_world()
        if index is None or not self.first <= index < self.first + len(
            self.world_buttons
        ):
            return ""
        world = self.worlds[index]
        details = world_details(world, time.time())
        label = self.world_buttons[index - self.first].label
        # A low window has one line, which the details need more.
        if label.startswith(world.name) or self._message_lines < MESSAGE_LINES:
            return details
        return f"{world.name}: {details}"

    def _room_for_worlds(self) -> int:
        """Count the worlds that fit between the title and the Back button.

        Returns:
            int: From 1 to `MAX_LISTED_WORLDS`; the list scrolls for the rest.

        """
        style = self.app.ui
        px = style.px
        gap, row = px(GAP), style.field_height()
        fixed = (
            2 * px(PANEL_PADDING)
            + 2 * label_gap(self.app.text, style)
            + row
            + self._message_room()
        )
        footer = px(PANEL_PADDING) + style.button_height() + gap
        free = self.app.screen[1] - px(TITLE_Y) - px(40) - fixed - footer
        fits = int((free + gap) // (row + gap))
        return max(1, min(MAX_LISTED_WORLDS, fits))

    def _empty_lines(self) -> list[str]:
        """Word the text shown instead of an empty list to fit the panel.

        Returns:
            list[str]: Its lines.

        """
        style = self.app.ui
        return wrap_to_width(
            self.app.text,
            tr("No saved worlds yet. Press New World."),
            style.font(EMPTY_SIZE),
            self._panel_width() - 2 * style.px(PANEL_PADDING),
        )

    def _empty_line_height(self) -> int:
        """Height of a line of the text shown instead of an empty list.

        Returns:
            int: Pixels.

        """
        return self.app.text.measure("Mg", self.app.ui.font(EMPTY_SIZE))[1]

    def layout(self) -> None:
        """Place everything for the window size."""
        w, h = self.app.screen
        text, style = self.app.text, self.app.ui
        px = style.px
        pad, gap, field = px(PANEL_PADDING), px(GAP), style.field_height()
        self._place_panel()
        left = self.panel.x + pad
        inner = self.panel.w - 2 * pad
        y = self.panel.y + pad + label_gap(text, style)
        new_width = fitted_width(text, [tr("New World")], style)
        self.player_name.rect = Rect(left, y, inner - new_width - gap, field)
        new = Button(
            "new",
            tr("New World"),
            Rect(left + inner - new_width, y, new_width, field),
        )
        self.list_top = y + field + label_gap(text, style)
        side = group_width(text, side_specs(), style, px(SIDE_BUTTON_WIDTH))
        self._place_worlds(left, inner - 2 * side - 2 * gap, side)
        footer_y = min(
            self.panel.bottom + pad, h - style.button_height() - gap
        )
        self.buttons = [
            new,
            *footer_buttons(
                [ButtonSpec("back", tr("Back"))], text, style, w, footer_y
            ),
        ]

    def _place_worlds(
        self, left: float, row_width: float, side: float
    ) -> None:
        """Place a button for each world, with its favorite and delete ones."""
        now = time.time()
        px = self.app.ui.px
        gap, row = px(GAP), self.app.ui.field_height()
        self.world_buttons = []
        self.side_buttons = []
        self.first = max(0, min(self.first, len(self.worlds) - self.capacity))
        shown = self.worlds[self.first : self.first + self.capacity]
        for index, world in enumerate(shown, start=self.first):
            row_y = self.list_top + (index - self.first) * (row + gap)
            self.world_buttons.append(
                Button(
                    f"world:{index}",
                    self.world_label(world, now, row_width),
                    Rect(left, row_y, row_width, row),
                )
            )
            favorite = tr("Unfav") if world.favorite else tr("Fav")
            delete = tr("Sure?") if self.confirming == index else tr("Delete")
            self.side_buttons += button_row(
                [
                    ButtonSpec(f"fav:{index}", favorite),
                    ButtonSpec(f"del:{index}", delete),
                ],
                self.app.text,
                self.app.ui,
                RowArea(
                    left + row_width + gap,
                    row_y,
                    2 * side + gap,
                    stretch=True,
                    minimum=px(SIDE_BUTTON_WIDTH),
                    height=row,
                ),
            )

    def world_label(
        self, world: WorldInfo, now: float, row_width: float
    ) -> str:
        """Name, difficulty, mode, cheats and last played time, name shortened.

        The mode is left out for survival and cheats when off. What does not
        fit goes in the order of `label_suffixes`, the time first; the line
        under the list (`world_details`) always has all of it.

        A favorite keeps room for its heart on either side, so the label
        stays centered. A long name is cut before the mode and cheats are.

        Returns:
            str: The label.

        """
        suffixes = label_suffixes(world, now)
        px = self.app.ui.px
        font = self.app.ui.font(self.app.ui.button.font_size)
        cell = max(HEART_PIXEL, round(self.app.batch.ui_pixel))
        heart = len(HEART_ROWS[0]) * cell
        room = row_width - 2 * self.app.ui.button_padding()
        if world.favorite:
            room -= 2 * (px(HEART_GAP) + heart)
        measure = self.app.text.measure
        name = measure(world.name, font)[0]
        enough = measure(MIN_NAME + ELLIPSIS, font)[0]
        least = measure(MIN_NAME_WITH_MODE + ELLIPSIS, font)[0]
        left, suffix = room, ""
        for suffix in suffixes[:USUAL_LAST]:
            # The time and the usual difficulty give way to the whole name.
            if name <= room - measure(suffix, font)[0]:
                return world.name + suffix
        for number, suffix in enumerate(suffixes):
            left = room - measure(suffix, font)[0]
            floor = least if number == len(suffixes) - 2 else enough
            if name <= left or (number and left >= floor):
                break
        return self.app.text.fit(world.name, font, left) + suffix

    def play(self, world: WorldInfo) -> None:
        """Load a saved world and play it."""
        if not self._take_player_name():
            return
        app = self.app
        plan = plan_for(
            app,
            world.name,
            read_source(world.path, app.content),
            world.path,
        )
        app.switch(loading_world(app, plan, behind=self, backdrop=self.back))

    def notify(self, text: str) -> None:
        """Show a message, like why a world could not be opened."""
        self.message = text

    def new_world(self) -> None:
        """Open the screen that sets up a new world."""
        if self._take_player_name():
            self.app.switch(NewWorldScene(self.app, self, self.back))

    def toggle_favorite(self, world: WorldInfo) -> None:
        """Pin a world to the top of the list, or unpin it."""
        keyboard = self.focus.index is not None
        try:
            changed = set_favorite(world.path, favorite=not world.favorite)
        except OSError:
            LOGGER.exception("Cannot write the favorites")
            changed = False
        if not changed:
            self.message = tr(
                "Could not change the favorites. Check that the worlds "
                "folder can be written to."
            )
            return
        self._refresh()
        # The world moved in the list: bring it into view, and keep the
        # keyboard on its Fav button.
        index = next(
            (i for i, w in enumerate(self.worlds) if w.path == world.path),
            None,
        )
        if index is None:
            return
        if not self.first <= index < self.first + self.capacity:
            self.first = index
            self.layout()
        if keyboard:
            self.focus.follow(f"fav:{index}", self._stops())

    def delete(self, index: int) -> None:
        """Delete a world, after a second click on its button.

        A favorite is kept: it must be unfavorited first.
        """
        world = self.worlds[index]
        if world.favorite:
            self.message = tr(
                "Unfavorite {name} before deleting it",
                name=short(world.name, MESSAGE_NAME),
            )
            return
        if self.confirming != index:
            self.confirming = index
            self.message = tr(
                "Delete {name} for good?",
                name=short(world.name, MESSAGE_NAME),
            )
            self.layout()
            return
        try:
            delete_world(world.path)
        except OSError as error:
            self.message = tr(
                "Could not delete {name}: {error}",
                name=short(world.name, MESSAGE_NAME),
                error=error.strerror or error,
            )
        else:
            self.message = tr(
                "Deleted {name}", name=short(world.name, MESSAGE_NAME)
            )
        keyboard = self.focus.index is not None
        self._refresh(keep_message=True)
        if keyboard:
            # The Delete button now under the focus belongs to the next
            # world, and past the last one the focus would be lost: land on
            # a world, or on New World when none is left.
            last = len(self.worlds) - 1
            self.focus.follow(
                f"world:{min(index, last)}" if last >= 0 else "new",
                self._stops(),
            )

    def _cancel_deleting(self) -> None:
        """Drop a deletion that awaited its second click, and its question."""
        self.confirming = None
        self.message = ""
        self.layout()

    def _refresh(self, *, keep_message: bool = False) -> None:
        self.worlds = list_worlds(self.app.worlds_dir)
        self.confirming = None
        if not keep_message:
            self.message = ""
        self.layout()

    def _on_key(self, event: KeyEvent) -> None:
        if event.action not in {keys.PRESS, keys.REPEAT} or (
            event.key in ONCE_KEYS and not event.pressed
        ):
            return
        match event.key:
            case keys.KEY_ESCAPE if self.confirming is not None:
                self._cancel_deleting()
            case keys.KEY_ESCAPE:
                self.app.switch(self.back)
            case _ if self._on_focus_key(event):
                pass
            case keys.KEY_ENTER | keys.KEY_KP_ENTER:
                self.new_world()
            case _:
                self.focused.handle_window_key(
                    event.key, event.mods, self.app.window
                )

    def _on_focus_key(self, event: KeyEvent) -> bool:
        """Move or use the keyboard focus.

        Returns:
            bool: Whether the key was the focus's.

        """
        if self._jump_for(event):
            return True
        self._scroll_for(event)
        used, picked = self.focus.press(
            event,
            self._stops(),
            typing={self.player_name.id},
            current=self.player_name.id,
        )
        if picked is not None:
            self._act(picked)
        return used

    def _scroll(self, rows: int) -> None:
        """Move the list of worlds, keeping the focus on its world."""
        if not rows:
            return
        active = self.focus.focused(self._stops())
        self.first = max(
            0, min(self.first + rows, len(self.worlds) - self.capacity)
        )
        self.layout()
        self.focus.follow(active, self._stops())

    def _jump_for(self, event: KeyEvent) -> bool:
        """Move the focus a page, or to either end, of a long list.

        Returns:
            bool: Whether the key was Home, End, Page Up or Page Down with
            the focus on a world.

        """
        active = self.focus.focused(self._stops()) or ""
        kind, _, number = active.partition(":")
        if (
            kind not in {"world", "fav", "del"}
            or event.action not in HELD
            or event.key not in JUMP_KEYS
        ):
            return False
        last = len(self.worlds) - 1
        target = {
            keys.KEY_HOME: 0,
            keys.KEY_END: last,
            keys.KEY_PAGE_UP: int(number) - self.capacity,
            keys.KEY_PAGE_DOWN: int(number) + self.capacity,
        }[event.key]
        target = max(0, min(target, last))
        if target < self.first:
            self.first = target
        elif target >= self.first + self.capacity:
            self.first = target - self.capacity + 1
        self.layout()
        self.focus.follow(f"{kind}:{target}", self._stops())
        return True

    def _scroll_for(self, event: KeyEvent) -> None:
        """Scroll a row when the focus is about to leave the list's edge."""
        active = self.focus.focused(self._stops()) or ""
        kind, _, number = active.partition(":")
        if kind not in {"world", "fav", "del"} or event.action not in HELD:
            return
        shift = bool(event.mods & keys.MOD_SHIFT)
        index = int(number)
        last = self.first + len(self.world_buttons) - 1
        if event.key == keys.KEY_DOWN or (
            event.key == keys.KEY_TAB and not shift and kind == "del"
        ):
            if index == last:
                self._scroll(1)
        elif (
            event.key == keys.KEY_UP or (event.key == keys.KEY_TAB and shift)
        ) and index == self.first:
            self._scroll(-1)

    def _on_click(self, pos: tuple[float, float]) -> None:
        self.focus.index = None
        if self.player_name.contains(pos):
            self.player_name.click(pos, self.app.text, self.app.ui)
            return
        self._act(
            hit_button(
                self.buttons + self.world_buttons + self.side_buttons, pos
            )
        )

    def _act(self, button_id: str | None) -> None:
        """Do what a clicked or picked button asks."""
        if self.confirming is not None and button_id != (
            f"del:{self.confirming}"
        ):
            self._cancel_deleting()
        match button_id:
            case "new":
                self.new_world()
            case "back":
                self.app.switch(self.back)
            case str() if button_id.startswith("world:"):
                self.play(self.worlds[int(button_id.removeprefix("world:"))])
            case str() if button_id.startswith("fav:"):
                index = int(button_id.removeprefix("fav:"))
                self.toggle_favorite(self.worlds[index])
            case str() if button_id.startswith("del:"):
                self.delete(int(button_id.removeprefix("del:")))
            case _:
                pass

    @property
    def text_field(self) -> Rect:
        """The player name field, which typing goes to."""
        return self.focused.rect

    def on_event(self, event: Event) -> None:
        """Handle typing and clicks."""
        match event:
            case CharEvent(char=char):
                if self.focus.types_into_field(
                    self._stops(), {self.player_name.id}
                ):
                    self._type(char)
            case KeyEvent():
                self._on_key(event)
            # A finger may go on to drag and scroll a list, so its tap acts
            # when it lifts, unless it scrolled.
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT, touch=True):
                if event.pressed:
                    self._tap = event.pos
                elif self._tap is not None:
                    tap, self._tap = self._tap, None
                    self._on_click(tap)
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT) if (
                event.pressed
            ):
                self._on_click(event.pos)
            case MouseMoveEvent():
                self.focus.index = None
            case ScrollEvent(dy=dy) if dy:
                self._tap = None
                self._scroll(self.wheel_rows(dy))
            case _:
                pass

    def tick(self) -> None:
        """Keep the menu world going."""
        self.ticks += 1
        self.back.tick_backdrop()

    def _text(
        self, text: str, pos: tuple[float, float], style: TextStyle
    ) -> None:
        self.app.text.draw(self.app.batch, text, pos, style)

    def _heart(self, button: Button) -> None:
        """Draw a pixel heart just left of a world button's label."""
        app = self.app
        label_width, _ = app.text.measure(
            button.label, app.ui.font(app.ui.button.font_size)
        )
        heart_gap = app.ui.px(HEART_GAP)
        cell = max(HEART_PIXEL, round(app.batch.ui_pixel))
        """One heart pixel in screen pixels: a whole number, so it stays
        sharp and lines up with the chunky interface."""
        width = len(HEART_ROWS[0]) * cell
        center_x, center_y = button.rect.center
        left = round(
            max(
                button.rect.x + heart_gap,
                center_x - label_width / 2 - heart_gap - width,
            )
        )
        top = round(center_y - len(HEART_ROWS) * cell / 2)
        for row, pixels in enumerate(HEART_ROWS):
            for column, pixel in enumerate(pixels):
                if pixel in HEART_COLORS:
                    app.batch.shape(
                        (
                            left + column * cell,
                            top + row * cell,
                            cell,
                            cell,
                        ),
                        rgba(HEART_COLORS[pixel]),
                        pixel=0,
                    )

    def render(self) -> None:
        """Draw the screen."""
        app = self.app
        style = app.ui
        px = style.px
        pad = px(PANEL_PADDING)
        size, empty = style.font(TEXT_SIZE), style.font(EMPTY_SIZE)
        mouse = app.window.mouse_pos
        dim_color = rgba(style.color("text_dim"))

        draw_menu_background(app, self.back, DIM)
        app.text.draw_shadowed(
            app.batch,
            tr("Singleplayer"),
            (app.screen[0] / 2, px(TITLE_Y)),
            TextStyle(
                style.font(32), rgba(style.color("text")), Anchor.CENTER
            ),
        )
        draw_panel(app.batch, self.panel, style)
        caret = (self.ticks // CARET_BLINK_TICKS) % 2 == 0
        self.player_name.track_mouse(mouse)
        stops = self._stops()
        active = self.focus.focused(stops)
        self.player_name.draw(
            app.batch,
            app.text,
            style,
            focused=active in {None, self.player_name.id},
            caret=caret,
        )
        self._text(
            tr("Your worlds"),
            (self.panel.x + pad, self.list_top - px(4)),
            TextStyle(size, dim_color, Anchor.BOTTOM_LEFT),
        )
        if len(self.worlds) > self.capacity:
            self._text(
                f"{self.first + 1}-{self.first + len(self.world_buttons)}"
                f" / {len(self.worlds)}",
                (self.panel.right - pad, self.list_top - px(4)),
                TextStyle(size, dim_color, Anchor.BOTTOM_RIGHT),
            )
        if not self.world_buttons:
            line = self._empty_line_height()
            for index, part in enumerate(self._empty_lines()):
                self._text(
                    part,
                    (self.panel.x + pad, self.list_top + (index + 0.5) * line),
                    TextStyle(empty, dim_color, Anchor.MIDDLE_LEFT),
                )
        for button in self.world_buttons + self.side_buttons:
            button.draw(
                app.batch, app.text, style, mouse, focused=button.id == active
            )
        for button, world in zip(
            self.world_buttons, self.worlds[self.first :], strict=False
        ):
            if world.favorite:
                self._heart(button)
        self._draw_message(size, pad)
        for button in self.buttons:
            button.draw(
                app.batch, app.text, style, mouse, focused=button.id == active
            )
        app.draw_cursor()
