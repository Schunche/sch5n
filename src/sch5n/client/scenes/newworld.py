# Copyright (c) 2026 Schunche
"""The screen where a new single player world is set up."""

from __future__ import annotations

import secrets
import zlib
from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.button_focus import ONCE_KEYS, ButtonFocus, field_stop
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import ELLIPSIS, Anchor, TextStyle, short
from sch5n.client.scenes.base import Scene
from sch5n.client.ui import (
    GAP,
    PANEL_PADDING,
    PANEL_WIDTH,
    Button,
    ButtonSpec,
    RowArea,
    TextField,
    block_height,
    button_row,
    draw_panel,
    footer_buttons,
    group_width,
    hit_button,
    label_gap,
    specs,
    wrap_to_width,
)
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
)
from sch5n.client.world_start import (
    NewWorld,
    WorldOptions,
    generated_source,
    plan_for,
    start_map_source,
)
from sch5n.game.config import Difficulty, GameMode
from sch5n.i18n import tr
from sch5n.math.rect import Rect
from sch5n.world.save import (
    MAX_NAME_LENGTH,
    clean_name,
    list_worlds,
    unique_name,
    world_path,
)
lazy from sch5n.client.scenes.loading import loading_world
lazy from sch5n.client.scenes.menu import draw_menu_background

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from sch5n.client.app import App
    from sch5n.client.window import Event

TITLE_Y = 60
TITLE_MIN = 24
"""Least height of the title's middle, in a window too low for it."""
DIM = 0.55
TEXT_SIZE = 14
MESSAGE_LINES = 2
"""Lines the message or hint at the bottom of the panel may take."""
LOW_WINDOW = 480
"""Height under which the message has a single line, to keep room."""
CARET_BLINK_TICKS = 30
MAX_SEED_LENGTH = 24
SEED_RANGE = 2**32
"""Seeds are 32 bit numbers."""
TERRAINS = ("Generated", "Start map")
DIFFICULTY_HINTS = {
    Difficulty.PEACEFUL: "Peaceful: no hostile creatures, and no starving.",
    Difficulty.EASY: "Easy: fewer creatures, gentler hits, slower hunger.",
    Difficulty.NORMAL: "Normal: the standard game.",
    Difficulty.HARD: "Hard: more creatures, harder hits and bosses.",
}
"""What each difficulty changes, shown under the choices."""
MESSAGE_NAME = 22
"""Most characters of a world's name in a message, which has one line."""
MODES = (GameMode.SURVIVAL, GameMode.CREATIVE)


def seed_from_text(text: str) -> int | None:
    """Turn what was typed in the seed field into a seed.

    Returns:
        int | None: A number as itself, other text hashed, `None` if blank.

    """
    text = text.strip()
    if not text:
        return None
    # `isdigit` also takes "²", which `int` cannot read.
    if text.isdecimal():
        return int(text) % SEED_RANGE
    return zlib.crc32(text.encode()) % SEED_RANGE


def taken_message(name: str, path: Path) -> str:
    """Say why `name` cannot be used: its file is taken.

    Names that differ only in characters left out of file names, or in
    case on a system that ignores it, share a file: the message names
    the world that has it.

    Returns:
        str: The refusal, already translated.

    """
    other = next(
        (w.name for w in list_worlds(path.parent) if w.path == path), name
    )
    if clean_name(other) == name:
        return tr(
            "A world called {name} already exists",
            name=repr(short(name, MESSAGE_NAME)),
        )
    return tr(
        "Too similar to the world {name}: change the name",
        name=repr(short(other, MESSAGE_NAME)),
    )


class NewWorldScene(Scene):
    """Name, seed, terrain, mode, difficulty and cheats of a new world."""

    keyboard_on_tap = True

    def __init__(self, app: App, back: Scene, backdrop: Scene) -> None:
        """Create the screen.

        `back` is shown again when leaving; `backdrop` is the main menu
        whose world is drawn behind.
        """
        super().__init__(app)
        self.back = back
        self.backdrop = backdrop
        self.world_name = TextField(
            "name", tr("World name"), Rect(0, 0, 0, 0), "", MAX_NAME_LENGTH
        )
        self.world_name.text = unique_name(
            app.worlds_dir, tr("{player}'s world", player=self._player())
        )[:MAX_NAME_LENGTH]
        self.seed_field = TextField(
            "seed", tr("Seed (random)"), Rect(0, 0, 0, 0), "", MAX_SEED_LENGTH
        )
        """Anything typed here makes the same land every time."""
        self.focused = self.world_name
        self.generated = True
        """Whether the world is generated (biomes, trees, ores) instead of
        loaded from the start map."""
        self.mode = GameMode.SURVIVAL
        """How the world is played: survival or creative."""
        self.difficulty = Difficulty.NORMAL
        """How hard the creatures and hunger are."""
        self.cheats = False
        """Whether the host may use cheat commands: opt in."""
        self.panel = Rect(0, 0, 0, 0)
        self.title_y: float = 0.0
        self.buttons: list[Button] = []
        self.focus = ButtonFocus()
        """Where the keyboard is: a field, a choice or the footer."""
        self.message = ""
        self.bottom_padding = 0.0
        """Space under the message in the panel, less in a low window."""
        self.ticks = 0
        self.update_layout()

    def _stops(self) -> list[Button]:
        """Everything the keyboard can be on, top to bottom.

        Returns:
            list[Button]: The two fields, then the choices and footer.

        """
        return [
            field_stop(self.world_name),
            field_stop(self.seed_field),
            *self.buttons,
        ]

    def _field_ids(self) -> set[str]:
        return {self.world_name.id, self.seed_field.id}

    def _player(self) -> str:
        return " ".join(self.app.settings.player_name.split()) or tr("Player")

    def _toggles(self) -> list[ButtonSpec]:
        """Make the buttons that change a choice.

        Each is wide enough for all of its values, so none resizes.

        Returns:
            list[ButtonSpec]: Terrain, mode, difficulty and cheats.

        """
        terrain = TERRAINS[0] if self.generated else TERRAINS[1]
        return [
            self._toggle("terrain", "Terrain", terrain, TERRAINS),
            self._toggle(
                "mode",
                "Mode",
                self.mode.label,
                [mode.label for mode in MODES],
            ),
            self._toggle(
                "difficulty",
                "Difficulty",
                self.difficulty.label,
                [d.label for d in Difficulty],
            ),
            self._toggle(
                "cheats",
                "Cheats",
                "On" if self.cheats else "Off",
                ("On", "Off"),
            ),
        ]

    @staticmethod
    def _toggle(
        id_: str, name: str, value: str, values: Iterable[str]
    ) -> ButtonSpec:
        """Make a button that reads `name: value`, sized for every value.

        Returns:
            ButtonSpec: The button, in the language in use.

        """

        def text(each: str) -> str:
            return tr("{name}: {value}", name=tr(name), value=tr(each))

        return ButtonSpec(id_, text(value), tuple(map(text, values)))

    def _seed_label(self) -> str:
        """Say what the seed field does now.

        The start map is a fixed world, so a seed does nothing for it.
        "(random)" is what an empty field means, not what a typed seed is.

        Returns:
            str: The label above the field, in the language in use.

        """
        if not self.generated:
            return tr("Seed (not used by the start map)")
        return tr("Seed" if self.seed_field.text.strip() else "Seed (random)")

    def _hint(self, button_id: str | None) -> str:
        """Explain a choice, for the line under the choices.

        Returns:
            str: A short sentence in the language in use; empty for a
            button that is no choice.

        """
        match button_id:
            case "terrain":
                return tr(
                    "Generated: new land from the seed."
                    if self.generated
                    else "Start map: the game's ready-made world."
                )
            case "mode":
                return tr(
                    "Creative: build freely, with no harm and no hunger."
                    if self.mode is GameMode.CREATIVE
                    else "Survival: gather, craft, eat and stay alive."
                )
            case "difficulty":
                return tr(DIFFICULTY_HINTS[self.difficulty])
            case "cheats":
                return tr(
                    "Cheats on: the host can use /give, /tp and /time set."
                    if self.cheats
                    else "Cheats off: /give, /tp and /time set do nothing."
                )
            case _:
                return ""

    def _toggle_buttons(
        self, left: float, top: float, inner: float, *, two_columns: bool
    ) -> list[Button]:
        """Place the toggle buttons: a row each, or two columns.

        Returns:
            list[Button]: Terrain, mode, difficulty and cheats; in two
            columns they share the width, whatever their labels need.

        """
        text, style = self.app.text, self.app.ui
        if not two_columns:
            return button_row(
                self._toggles(), text, style, RowArea(left, top, inner)
            )
        gap, high = style.px(GAP), style.button_height()
        toggles = self._toggles()
        widths = self._column_widths(toggles, inner - gap)
        return [
            Button(
                spec.id,
                spec.label,
                Rect(
                    left + (index % 2) * (widths[0] + gap),
                    top + (index // 2) * (high + gap),
                    widths[index % 2],
                    high,
                ),
            )
            for index, spec in enumerate(toggles)
        ]

    def _column_widths(
        self, toggles: list[ButtonSpec], room: float
    ) -> tuple[float, float]:
        """Split `room` between two columns of toggles by what they need.

        A column that needs less lends its space to the other, so a label
        is only cut when both together do not fit.

        Returns:
            tuple[float, float]: Widths of the left and the right column.

        """
        text, style = self.app.text, self.app.ui
        need = [
            group_width(text, toggles[start::2], style, 0.0)
            for start in (0, 1)
        ]
        total = sum(need)
        if 2 * max(need) <= room:
            return room / 2, room / 2
        if total >= room:
            return room * need[0] / total, room * need[1] / total
        spare = (room - total) / 2
        return need[0] + spare, need[1] + spare

    def _panel_geometry(
        self, *, two_columns: bool
    ) -> tuple[float, float, float]:
        """Find the panel's width, and where its content starts and is wide.

        Returns:
            tuple[float, float, float]: Panel width, left edge of the
            content and its width; a low window gets the whole width.

        """
        w = self.app.screen[0]
        style = self.app.ui
        px = style.px
        pad = px(PANEL_PADDING)
        room = w - 2 * px(style.outer_padding)
        width = min(px(PANEL_WIDTH), room)
        if two_columns:
            # Two toggles side by side, each as wide as one alone.
            each = self._toggle_buttons(0, 0, room, two_columns=False)[0]
            width = min(2 * each.rect.w + px(GAP) + 2 * pad, room)
            if width == room:
                # A window as narrow as the toggles: less padding at the
                # sides leaves them more room.
                pad = min(pad, px(GAP))
        if self.app.screen[1] < LOW_WINDOW:
            # The hint has a single line there: all the width there is.
            width = room
        return width, (w - width) / 2 + pad, width - 2 * pad

    def _panel_height(self, *, two_columns: bool, label: float) -> float:
        """Find how tall the panel is.

        Returns:
            float: Pixels, from the top padding to the bottom one.

        """
        style = self.app.ui
        px = style.px
        pad, field = px(PANEL_PADDING), style.field_height()
        _, left, inner = self._panel_geometry(two_columns=two_columns)
        toggles = self._toggle_buttons(left, 0, inner, two_columns=two_columns)
        return (
            pad
            + 2 * (label + field)
            + px(GAP)
            + block_height(toggles)
            + self._message_room()
            + pad
        )

    @property
    def _message_lines(self) -> int:
        """Lines the message may take: one in a low window."""
        return 1 if self.app.screen[1] < LOW_WINDOW else MESSAGE_LINES

    def _message_room(self) -> float:
        """Height kept under the choices for the message or hint.

        The lines count at the size the text is drawn in, which a pixel font
        keeps from shrinking as far as the rest does. A low window has no
        height to give: there the text is as high as the buttons allow.

        Returns:
            float: Pixels.

        """
        style = self.app.ui
        if self.app.screen[1] < LOW_WINDOW:
            return style.px(GAP + TEXT_SIZE)
        return style.px(GAP) + self._message_lines * style.font(TEXT_SIZE)

    def _draw_message(self, text: str, *, alert: bool) -> None:
        """Write the message or hint under the choices, wrapped.

        What does not fit in the lines allowed is cut with dots.
        """
        app, style = self.app, self.app.ui
        size = style.font(TEXT_SIZE)
        room = self.panel.w - 2 * style.px(PANEL_PADDING)
        lines = wrap_to_width(app.text, text, size, room)
        if len(lines) > self._message_lines:
            rest = " ".join(lines[self._message_lines - 1 :])
            shown = app.text.fit(rest, size, room)
            if shown.endswith(ELLIPSIS):
                # Cut at a word, not in the middle of one ("/t...").
                start = shown.removesuffix(ELLIPSIS)
                if rest[len(start) : len(start) + 1].strip() and " " in start:
                    shown = start[: start.rindex(" ")].rstrip() + ELLIPSIS
            lines = [*lines[: self._message_lines - 1], shown]
        top = (
            self.panel.bottom
            - self.bottom_padding
            - self._message_lines * size
        )
        color = rgba(style.color("accent" if alert else "text_dim"))
        for number, line in enumerate(lines):
            app.text.draw(
                app.batch,
                line,
                (
                    self.panel.x + style.px(PANEL_PADDING),
                    top + (number + 0.5) * size,
                ),
                TextStyle(size, color, Anchor.MIDDLE_LEFT),
            )

    def _footer_room(self) -> float:
        """Height the Create and Back buttons need under the panel.

        Returns:
            float: Pixels.

        """
        style = self.app.ui
        return style.button_height() + 2 * style.px(GAP)

    def _in_two_columns(self, label: float) -> bool:
        """Whether the window is too low for the toggles in single file.

        Returns:
            bool: True if the panel, the title and the footer buttons only
            fit with the toggles two to a row.

        """
        px = self.app.ui.px
        room = (
            self.app.screen[1] - self._footer_room() - px(TITLE_MIN) - px(40)
        )
        return self._panel_height(two_columns=False, label=label) > room

    def _panel_top(self, label: float) -> float:
        """Find where the panel starts, and so where the title goes.

        In a low window both move up so the footer buttons stay clear of
        the panel.

        Returns:
            float: Top of the panel.

        """
        px = self.app.ui.px
        height = self._panel_height(
            two_columns=self._in_two_columns(label), label=label
        )
        top = max(
            min(
                px(TITLE_Y) + px(40),
                self.app.screen[1] - self._footer_room() - height,
            ),
            px(TITLE_MIN) + px(40),
        )
        self.title_y = top - px(40)
        return top

    def layout(self) -> None:
        """Place everything for the window size."""
        w, h = self.app.screen
        text, style = self.app.text, self.app.ui
        pad, field = style.px(PANEL_PADDING), style.field_height()
        two = self._in_two_columns(label := label_gap(text, style))
        width, left, inner = self._panel_geometry(two_columns=two)
        top = self._panel_top(label)
        y: float = top + pad + label
        self.world_name.rect = Rect(left, y, inner, field)
        y += field + label
        self.seed_field.rect = Rect(left, y, inner, field)
        y += field + style.px(GAP)
        toggles = self._toggle_buttons(left, y, inner, two_columns=two)
        y += block_height(toggles) + self._message_room()
        # In a window too low even then, the padding under the message and
        # the space before the footer share what is left, so the buttons
        # never rest on the panel.
        last = h - style.button_height() - style.px(GAP)
        self.bottom_padding = min(pad, max(0.0, (last - y) / 2))
        self.panel = Rect(
            (w - width) / 2, top, width, y + self.bottom_padding - top
        )
        footer_y = min(self.panel.bottom + self.bottom_padding, last)
        self.buttons = [
            *toggles,
            *footer_buttons(
                specs([("create", tr("Create")), ("back", tr("Back"))]),
                text,
                style,
                w,
                footer_y,
            ),
        ]

    def options(self) -> WorldOptions:
        """Gather what the screen has been set to.

        Returns:
            WorldOptions: Mode, difficulty and cheats of the new world.

        """
        return WorldOptions(self.mode, self.difficulty, self.cheats)

    def create(self) -> None:
        """Start the world, named as typed."""
        directory = self.app.worlds_dir
        name = clean_name(self.world_name.text)
        taken = world_path(directory, name)
        if taken.exists():
            self.message = taken_message(name, taken)
            self.focused = self.world_name
            self.focus.follow(self.world_name.id, self._stops())
            return
        app = self.app
        if self.generated:
            seed = seed_from_text(self.seed_field.text)
            source = generated_source(
                NewWorld(
                    name,
                    secrets.randbelow(SEED_RANGE) if seed is None else seed,
                    self.options(),
                    app.settings.player_name,
                ),
                app.content,
            )
        else:
            source = start_map_source(
                name, self.options(), app.options.map_path, app.content
            )
        plan = plan_for(app, name, source, world_path(directory, name))
        app.switch(
            loading_world(
                app,
                plan,
                behind=self,
                backdrop=self.backdrop,
                generating=self.generated,
            )
        )

    def notify(self, text: str) -> None:
        """Show a message, like why the world could not be started."""
        self.message = text

    def _on_key(self, event: KeyEvent) -> None:
        if event.action not in {keys.PRESS, keys.REPEAT} or (
            event.key in ONCE_KEYS and not event.pressed
        ):
            return
        match event.key:
            case keys.KEY_ESCAPE:
                self.app.switch(self.back)
            case _ if self._on_focus_key(event):
                pass
            case keys.KEY_ENTER | keys.KEY_KP_ENTER:
                self.create()
            case _:
                self.message = ""
                self.focused.handle_window_key(
                    event.key, event.mods, self.app.window
                )

    def _on_focus_key(self, event: KeyEvent) -> bool:
        """Move or use the keyboard focus.

        Returns:
            bool: Whether the key was the focus's.

        """
        stops = self._stops()
        used, picked = self.focus.press(
            event,
            stops,
            typing=self._field_ids(),
            current=self.focused.id,
        )
        landed = self.focus.focused(stops)
        for field in (self.world_name, self.seed_field):
            if field.id == landed:
                self.focused = field
        self._act(picked)
        return used

    def _on_click(self, pos: tuple[float, float]) -> None:
        self.focus.index = None
        for field in (self.world_name, self.seed_field):
            if field.contains(pos):
                self.focused = field
                field.click(pos, self.app.text, self.app.ui)
                return
        self._act(hit_button(self.buttons, pos))

    def _act(self, button_id: str | None) -> None:
        """Do what a clicked or picked button asks."""
        match button_id:
            case "create":
                self.create()
            case "terrain":
                self.generated = not self.generated
                self.layout()
            case "mode":
                self.mode = (
                    GameMode.CREATIVE
                    if self.mode is GameMode.SURVIVAL
                    else GameMode.SURVIVAL
                )
                self.layout()
            case "difficulty":
                self.difficulty = self.difficulty.next
                self.layout()
            case "cheats":
                self.cheats = not self.cheats
                self.layout()
            case "back":
                self.app.switch(self.back)
            case _:
                pass

    @property
    def text_field(self) -> Rect:
        """The field typing goes to: the world name or the seed."""
        return self.focused.rect

    def on_event(self, event: Event) -> None:
        """Handle typing and clicks."""
        match event:
            case CharEvent(char=char):
                if self.focus.types_into_field(
                    self._stops(), self._field_ids()
                ):
                    self.message = ""
                    self.focused.type(char)
            case KeyEvent():
                self._on_key(event)
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT) if (
                event.pressed
            ):
                self._on_click(event.pos)
            case MouseMoveEvent():
                self.focus.index = None
            case _:
                pass

    def tick(self) -> None:
        """Keep the menu world going."""
        self.ticks += 1
        self.backdrop.tick_backdrop()

    def render(self) -> None:
        """Draw the screen."""
        app = self.app
        style = app.ui
        mouse = app.window.mouse_pos
        draw_menu_background(app, self.backdrop, DIM)
        app.text.draw_shadowed(
            app.batch,
            tr("New World"),
            (app.screen[0] / 2, self.title_y),
            TextStyle(
                style.font(32), rgba(style.color("text")), Anchor.CENTER
            ),
        )
        draw_panel(app.batch, self.panel, style)
        caret = (self.ticks // CARET_BLINK_TICKS) % 2 == 0
        active = self.focus.focused(self._stops())
        self.seed_field.label = self._seed_label()
        for field in (self.world_name, self.seed_field):
            field.track_mouse(mouse)
            field.draw(
                app.batch,
                app.text,
                style,
                focused=field is self.focused and active in {None, field.id},
                caret=caret,
            )
        hint = self._hint(
            active
            if active in {b.id for b in self.buttons}
            else hit_button(self.buttons, mouse)
        )
        if self.message or hint:
            self._draw_message(self.message or hint, alert=bool(self.message))
        for button in self.buttons:
            button.draw(
                app.batch, app.text, style, mouse, focused=button.id == active
            )
        app.draw_cursor()
