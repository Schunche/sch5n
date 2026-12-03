# Copyright (c) 2026 Schunche
"""The achievements screen: every achievement, the locked ones greyed."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.achievements import (
    HIDDEN_HINT,
    HIDDEN_TITLE,
    LOCKED_TINT,
    TOAST_ICON,
)
from sch5n.client.button_focus import ButtonFocus
from sch5n.client.render.batch import WHITE, rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.scenes.base import Scene
from sch5n.client.scenes.menu import draw_menu_background
from sch5n.client.ui import (
    FOOTER_MARGIN,
    GAP,
    PANEL_PADDING,
    Button,
    ButtonSpec,
    block_height,
    draw_panel,
    footer_buttons,
    hit_button,
    wrap_to_width,
)
from sch5n.client.window import KeyEvent, MouseButtonEvent, ScrollEvent
from sch5n.game.achievements import Secrecy, any_hidden, visible
from sch5n.i18n import tr
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from sch5n.client.app import App
    from sch5n.client.render.batch import RGBA
    from sch5n.client.scenes.play import PlayScene
    from sch5n.client.window import Event
    from sch5n.game.achievements import AchievementDef

LIST_WIDTH = 560
TITLE_Y = 44
PANEL_TOP = 84
ROW_HEIGHT = 64
ROW_PADDING = 8
BACKDROP_DIM = 0.55
"""Opacity of the theme color over the backdrop."""
COUNT_HEIGHT = 28
"""Room for the "n/N unlocked" line at the top of the panel."""
HIDDEN_NOTE = "and some hidden ones"
"""Said after the count while a hidden achievement is still locked: that
there are some, never how many."""
HIDDEN_NOTE_SHORT = "+ hidden ones"
"""The note where the whole one would not fit beside the count."""
NOTE_GAP = 8
"""Pixels between the count and the note."""
NOTE_ALPHA = 0.55
TITLE_SIZE = 32
COUNT_SIZE = 16
NAME_SIZE = 18
DESCRIPTION_SIZE = 14
NOTE_SIZE = 14
DESCRIPTION_LINES = 4
"""Most lines a description may take before it is cut."""
LINE_SPACING = 0.8
"""Share of its height that a line of a description takes in a row."""
STATUS_UNLOCKED = "Unlocked"
STATUS_LOCKED = "Locked"
"""The word at the right of a row's title: whether the player has it."""
CLEAR = "Clear All"
CONFIRM_CLEAR = "Sure?"
"""Clear asks for a second click: it cannot be undone."""
SCROLLBAR_GAP = 8
SCROLLBAR_WIDTH = 4


SCROLL_KEYS = frozenset({
    keys.KEY_UP,
    keys.KEY_DOWN,
    keys.KEY_PAGE_UP,
    keys.KEY_PAGE_DOWN,
    keys.KEY_HOME,
    keys.KEY_END,
})
"""Keys that scroll the list."""


class AchievementsScene(Scene):
    """Lists every achievement with its title and description.

    Unlocked ones are lit, locked ones greyed. Hidden ones are left out
    until they are unlocked. The wheel scrolls; Escape or Back returns to
    the screen it was opened from.
    """

    drag_scrolls = True

    def __init__(
        self, app: App, back: Scene, game: PlayScene | None = None
    ) -> None:
        """Create the screen.

        Args:
            app: The application.
            back: Screen shown again when leaving.
            game: The game whose player's achievements are listed, kept
                running behind the screen (waiting, like behind the
                settings, if `back` is not the game itself). Without one,
                the player's achievements from every world are listed, and
                can be cleared.

        """
        super().__init__(app)
        self.back = back
        self.game = game
        self.controls = back.controls
        self.scroll = 0.0
        self._rows = 0
        """How many rows the layout was made for."""
        self._lines = 1
        """Lines of the longest description."""
        self._tops: list[float] = [0.0]
        """Distance from the list's top to each row's top, and then to the
        end of the last (with its gap): a row is as tall as its own words."""
        self.panel = Rect(0, 0, 0, 0)
        self.area = Rect(0, 0, 0, 0)
        """Where the rows are, between the count and the panel's bottom."""
        self.back_button = Button("back", tr("Back"), Rect(0, 0, 0, 0))
        self.buttons: list[Button] = []
        self.confirming = False
        """Whether Clear was clicked once and waits for a second click."""
        self.focus = ButtonFocus()
        """Where the keyboard is on the footer buttons."""
        self.update_layout()

    @property
    def unlocked(self) -> set[str]:
        """Ids of the achievements the player has."""
        if self.game is None:
            return self.app.trophies.earned
        return self.game.session.achievements

    @property
    def listed(self) -> tuple[AchievementDef, ...]:
        """The achievements on the list, in order.

        Hidden ones the player has not unlocked are left out.
        """
        return visible(self.app.content.achievements, self.unlocked)

    @property
    def has_hidden(self) -> bool:
        """Whether a hidden achievement is still waiting."""
        return any_hidden(self.app.content.achievements, self.unlocked)

    @property
    def count(self) -> tuple[int, int]:
        """How many achievements are unlocked, and how many there are.

        Returns:
            tuple[int, int]: Unlocked, total. Only achievements on the list
            count, so a locked hidden one gives nothing away.

        """
        found = self.listed
        return sum(a.id in self.unlocked for a in found), len(found)

    # Layout

    def layout(self) -> None:
        """Place the panel, the list and the back button.

        Only whole rows are shown: the panel ends right under the last.
        """
        w, h = self.app.screen
        px = self.app.ui.px
        pad, gap = px(PANEL_PADDING), px(GAP)
        top, margin = px(PANEL_TOP), px(FOOTER_MARGIN)
        # A window too narrow for the buttons side by side stacks them.
        footer = block_height(
            footer_buttons(
                self._footer_specs(), self.app.text, self.app.ui, w, 0
            )
        )
        room = h - top - footer - 2 * margin
        width = min(px(LIST_WIDTH) + 2 * pad, w - 2 * pad)
        self._lines = self._most_lines(width - 2 * pad)
        chrome = 2 * pad + px(COUNT_HEIGHT)
        total = self._rows = len(self.listed)
        self._measure_rows(width - 2 * pad)
        # Whole rows only, as many as the room holds.
        shown = 1
        while shown < total and self._tops[shown + 1] - gap <= room - chrome:
            shown += 1
        list_height = self._tops[shown] - gap
        # A later row can be taller than those first shown (a long
        # description): the list is never shorter than the tallest row, or
        # that row could not be seen whole.
        tallest = max((self.row_pitch(i) for i in range(total)), default=0.0)
        list_height = max(list_height, min(tallest - gap, room - chrome))
        self.panel = Rect((w - width) / 2, top, width, chrome + list_height)
        self.area = Rect(
            self.panel.x + pad,
            self.panel.y + pad + px(COUNT_HEIGHT),
            self.panel.w - 2 * pad,
            list_height,
        )
        self.buttons = footer_buttons(
            self._footer_specs(),
            self.app.text,
            self.app.ui,
            w,
            self.panel.bottom + margin,
        )
        self.back_button = self.buttons[-1]
        self.scroll = self.clamp_scroll(self.scroll)

    def _measure_rows(self, row_width: float) -> None:
        """Work out how tall each row is, from the lines of its words.

        A row holds the title and the lines of its own description, and is
        at least `ROW_HEIGHT` interface pixels: the pixel font does not
        shrink below a size, so in a small window the text needs more than
        the scale gives. A short row does not pay for a long one's room.
        """
        style = self.app.ui
        title, line = self._line_heights()
        size = style.font(DESCRIPTION_SIZE)
        room = self._text_room(row_width)[1]
        minimum = style.px(ROW_HEIGHT)
        tops = [0.0]
        for achievement in self.listed:
            count = len(
                self._description_lines(
                    tr(achievement.description), size, room
                )
            )
            content = title + line * count + style.px(ROW_PADDING)
            tops.append(
                tops[-1] + max(minimum, round(content) + style.px(GAP))
            )
        self._tops = tops

    def row_pitch(self, index: int) -> float:
        """Distance from a row's top to the next row's.

        Returns:
            float: Pixels, with the gap between the rows.

        """
        return self._tops[index + 1] - self._tops[index]

    @property
    def row_height(self) -> float:
        """The tallest row's pitch: the step of a page and of a key."""
        return max(
            (self.row_pitch(i) for i in range(self._rows)),
            default=float(self.app.ui.px(ROW_HEIGHT)),
        )

    def _line_heights(self) -> tuple[float, float]:
        """Measure the title and one line of a description.

        Returns:
            tuple[float, float]: Pixels each takes up in a row; a line of
            a description is a little closer than the font's own height.

        """
        style, text = self.app.ui, self.app.text
        title = text.measure("Ag", style.font(NAME_SIZE))[1]
        line = text.measure("Ag", style.font(DESCRIPTION_SIZE))[1]
        return title, line * LINE_SPACING

    def _text_room(self, row_width: float) -> tuple[float, float]:
        """Work out where the words of a row start, and how wide they run.

        Returns:
            tuple[float, float]: Distance from the row's left edge, and
            width, in pixels.

        """
        px = self.app.ui.px
        left = 2 * px(ROW_PADDING) + px(TOAST_ICON)
        return left, row_width - left - px(ROW_PADDING)

    def _most_lines(self, row_width: float) -> int:
        """Count the lines the longest description takes.

        Returns:
            int: From one to `DESCRIPTION_LINES`.

        """
        size = self.app.ui.font(DESCRIPTION_SIZE)
        room = self._text_room(row_width)[1]
        texts = [tr(a.description) for a in self.listed]
        return max(
            len(self._description_lines(text, size, room))
            for text in [*texts, tr(HIDDEN_HINT)]
        )

    @property
    def max_scroll(self) -> float:
        """Largest useful scroll offset."""
        content = self._tops[self._rows] - self.app.ui.px(GAP)
        return max(0.0, content - self.area.h)

    def clamp_scroll(self, scroll: float) -> float:
        """Limit a scroll offset to the list.

        Returns:
            float: Offset in [0, max_scroll].

        """
        return min(max(scroll, 0.0), self.max_scroll)

    def row_rect(self, index: int) -> Rect:
        """Where a row is, whether or not it is on screen.

        Returns:
            Rect: Screen rectangle.

        """
        return Rect(
            self.area.x,
            self.area.y + self._tops[index] - self.scroll,
            self.area.w,
            self.row_pitch(index) - self.app.ui.px(GAP),
        )

    def is_visible(self, index: int) -> bool:
        """Whether a row lies completely inside the list.

        Returns:
            bool: True if it is drawn.

        """
        row = self.row_rect(index)
        return row.y >= self.area.y and row.bottom <= self.area.bottom + 1e-6

    # Input

    def _leave(self) -> None:
        self.app.switch(self.back)

    def on_event(self, event: Event) -> None:
        """Scroll, or go back."""
        match event:
            case KeyEvent(key=keys.KEY_ESCAPE) if (
                event.pressed and self.confirming
            ):
                # Like the world list: the first Esc only withdraws the
                # question.
                self.confirming = False
                self.layout()
            case KeyEvent(key=keys.KEY_ESCAPE) if event.pressed:
                self._leave()
            case KeyEvent(key=key) if key in SCROLL_KEYS:
                self._scroll_key(key, event.action)
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT) if (
                event.pressed
            ):
                self.focus.index = None
                self._click(hit_button(self.buttons, event.pos))
            case ScrollEvent(dy=dy) if dy:
                self._scroll_by(-dy)
            case _:
                self._click_picked(
                    self.focus.handle(event, self.stops, current="list")
                )

    @property
    def stops(self) -> list[Button]:
        """List the buttons the keyboard can reach.

        Clear is not one while it is dim, so Tab does not land on a button
        that shows no focus.

        Returns:
            list[Button]: The buttons, left to right.

        """
        return [b for b in self.buttons if b.id != "clear" or self.unlocked]

    def _click_picked(self, button_id: str | None) -> None:
        if button_id is not None:
            self._click(button_id)

    def _scroll_by(self, rows: float) -> None:
        """Scroll a number of rows: whole rows land on a row's top.

        A finger's drag gives fractions, which follow it smoothly.
        """
        if rows != int(rows):
            self.scroll = self.clamp_scroll(
                self.scroll + rows * self.row_height
            )
            return
        # The first row that starts inside the list, then so many further.
        first = next(
            (i for i in range(self._rows) if self._tops[i] >= self.scroll - 1),
            self._rows - 1,
        )
        last = max(0, self._rows - 1)
        index = min(max(first + int(rows), 0), last)
        self.scroll = self.clamp_scroll(self._tops[index])

    def _scroll_key(self, key: int, action: int) -> None:
        """Scroll by the keyboard: a row, a page, or to either end."""
        if action not in {keys.PRESS, keys.REPEAT}:
            return
        page = max(self.area.h - self.row_height, self.row_height)
        if key in {keys.KEY_UP, keys.KEY_DOWN}:
            self._scroll_by(-1 if key == keys.KEY_UP else 1)
            return
        target = {
            keys.KEY_PAGE_UP: self._snap(self.scroll - page, up=True),
            keys.KEY_PAGE_DOWN: self._snap(self.scroll + page, up=False),
            keys.KEY_HOME: 0.0,
            keys.KEY_END: self.max_scroll,
        }[key]
        self.scroll = self.clamp_scroll(target)

    def _snap(self, offset: float, *, up: bool) -> float:
        """Move an offset to the top of a row, so no row is left half shown.

        Returns:
            float: Going up, the nearest row top at or after `offset`;
            going down, the nearest at or before it.

        """
        tops = self._tops[: max(1, self._rows)]
        if up:
            return min((t for t in tops if t >= offset - 1), default=0.0)
        return max((t for t in tops if t <= offset + 1), default=0.0)

    def _footer_specs(self) -> list[ButtonSpec]:
        """Buttons under the list: Clear, from the main menu, and Back.

        Returns:
            list[ButtonSpec]: Left to right.

        """
        back = ButtonSpec("back", tr("Back"))
        if self.game is not None:
            return [back]
        clear = ButtonSpec(
            "clear",
            self._clear_label,
            (tr(CLEAR), tr(CONFIRM_CLEAR)),
        )
        return [clear, back]

    @property
    def _clear_label(self) -> str:
        return tr(CONFIRM_CLEAR if self.confirming else CLEAR)

    def _click(self, button_id: str | None) -> None:
        """Go back, or clear the list on a second click of Clear."""
        match button_id:
            case "back":
                self._leave()
            case "clear" if not self.unlocked:
                self.confirming = False
            case "clear" if self.confirming:
                self.app.trophies.clear()
                self.app.steam.clear_achievements([
                    a.id for a in self.app.content.achievements
                ])
                self.confirming = False
                self.scroll = 0.0
                # Clear is dim now, and the focus was on it.
                self.focus.index = None
                self.layout()
            case "clear":
                self.confirming = True
                self.layout()
            case _:
                self.confirming = False
                self.layout()

    def _follow_rows(self) -> None:
        """Lay the screen out again if the list has grown."""
        if len(self.listed) != self._rows:
            self.layout()

    def tick(self) -> None:
        """Keep the game or menu world behind running, as the settings do.

        A hidden achievement unlocked meanwhile joins the list.
        """
        game = self.game
        if game is None:
            self.back.tick_backdrop()
        elif self.back is game:
            game.tick()
        else:
            # Opened from the pause menu: the game behind waits like it does
            # behind the settings.
            game.tick_backdrop()
        self._follow_rows()

    # Drawing

    def _draw_row(self, index: int, achievement: AchievementDef) -> None:
        app = self.app
        style = app.ui
        px = style.px
        have = achievement.id in self.unlocked
        row = self.row_rect(index)
        box = (row.x, row.y, row.w, row.h)
        radius = px(style.button.border_radius)
        app.batch.shape(
            box,
            rgba(style.color("button_inner"), 0.9 if have else 0.5),
            radius=radius,
        )
        app.batch.shape(
            box,
            rgba(style.color("accent" if have else "button_border"), 0.9),
            radius=radius,
            border=px(style.button.border_width / 2),
        )
        hidden = achievement.secrecy is Secrecy.VEILED and not have
        icon = px(TOAST_ICON)
        padding = px(ROW_PADDING)
        if not hidden:
            self._draw_icon(
                achievement,
                (row.x + padding + icon / 2, row.center[1]),
                WHITE if have else LOCKED_TINT,
            )
        self._draw_words(row, achievement, hidden=hidden, have=have)

    def _draw_words(
        self,
        row: Rect,
        achievement: AchievementDef,
        *,
        hidden: bool,
        have: bool,
    ) -> None:
        """Write the title and the description lines of a row."""
        app = self.app
        style = app.ui
        padding = style.px(ROW_PADDING)
        name, spacing = self._line_heights()
        left = row.x + self._text_room(row.w)[0]
        shade = "accent" if have else "text_dim"
        room = self._text_room(row.w)[1]
        size = style.font(DESCRIPTION_SIZE)
        lines = self._description_lines(
            tr(HIDDEN_HINT if hidden else achievement.description), size, room
        )
        # Said in words too, not only in the greying: the state must not
        # rest on color.
        status = tr(STATUS_UNLOCKED if have else STATUS_LOCKED)
        small = style.font(NOTE_SIZE)
        status_width, status_height = app.text.measure(status, small)
        app.text.draw(
            app.batch,
            status,
            (
                row.right - padding,
                row.y + padding / 2 + (name - status_height) / 2,
            ),
            TextStyle(
                small,
                rgba(style.color(shade), 1.0 if have else 0.7),
                Anchor.TOP_RIGHT,
            ),
        )
        app.text.draw(
            app.batch,
            app.text.fit(
                tr(HIDDEN_TITLE if hidden else achievement.title),
                style.font(NAME_SIZE),
                room - status_width - padding,
            ),
            (left, row.y + padding / 2 + name / 2),
            TextStyle(
                style.font(NAME_SIZE),
                rgba(style.color(shade)),
                Anchor.MIDDLE_LEFT,
            ),
        )
        for number, line in enumerate(lines):
            app.text.draw(
                app.batch,
                line,
                (left, row.y + padding / 2 + name + (number + 0.5) * spacing),
                TextStyle(
                    size,
                    rgba(
                        style.color("text" if have else "text_dim"),
                        1.0 if have else 0.7,
                    ),
                    Anchor.MIDDLE_LEFT,
                ),
            )

    def _description_lines(
        self, text: str, size: int, room: float
    ) -> list[str]:
        """Break a description into lines.

        The last is cut with an ellipsis if it would still run out of the
        row.

        Returns:
            list[str]: One to `DESCRIPTION_LINES` lines.

        """
        lines = wrap_to_width(self.app.text, text, size, room)
        if len(lines) <= DESCRIPTION_LINES:
            return lines
        rest = " ".join(lines[DESCRIPTION_LINES - 1 :])
        return [
            *lines[: DESCRIPTION_LINES - 1],
            self.app.text.fit(rest, size, room),
        ]

    def _draw_icon(
        self,
        achievement: AchievementDef,
        center: tuple[float, float],
        tint: RGBA,
    ) -> None:
        """Draw the picture of an achievement, `TOAST_ICON` at the scale."""
        app = self.app
        item = app.content.items[achievement.icon]
        region = app.assets.slot_icon(item, app.ui.px(TOAST_ICON))
        w, h = region.width, region.height
        app.batch.sprite(
            app.assets.atlas,
            (round(center[0] - w / 2), round(center[1] - h / 2), w, h),
            region,
            tint,
        )

    def _draw_scrollbar(self) -> None:
        area = self.area
        px = self.app.ui.px
        content = self._tops[self._rows] - px(GAP)
        height = area.h * area.h / content
        top = area.y + (area.h - height) * (self.scroll / self.max_scroll)
        width = px(SCROLLBAR_WIDTH)
        self.app.batch.shape(
            (area.right + px(SCROLLBAR_GAP), top, width, height),
            rgba(self.app.ui.color("text_dim"), 0.5),
            radius=width / 2,
        )

    def render(self) -> None:
        """Draw the screen."""
        self._follow_rows()
        app = self.app
        style = app.ui
        px = style.px
        w = app.screen[0]
        mouse = app.window.mouse_pos

        draw_menu_background(app, self.game or self.back, BACKDROP_DIM)
        app.text.draw_shadowed(
            app.batch,
            tr("Achievements"),
            (w / 2, px(TITLE_Y)),
            TextStyle(
                style.font(TITLE_SIZE),
                rgba(style.color("text")),
                Anchor.CENTER,
            ),
        )
        draw_panel(app.batch, self.panel, style)
        unlocked, total = self.count
        count = tr(
            "{unlocked}/{total} unlocked", unlocked=unlocked, total=total
        )
        size = style.font(COUNT_SIZE)
        line = self.panel.y + px(PANEL_PADDING) + px(COUNT_HEIGHT) / 2 - px(4)
        app.text.draw(
            app.batch,
            count,
            (self.area.x, line),
            TextStyle(size, rgba(style.color("text_dim")), Anchor.MIDDLE_LEFT),
        )
        if self.has_hidden:
            note_x = (
                self.area.x + app.text.measure(count, size)[0] + px(NOTE_GAP)
            )
            note_size = style.font(NOTE_SIZE)
            note = tr(HIDDEN_NOTE)
            if app.text.measure(note, note_size)[0] > self.area.right - note_x:
                note = tr(HIDDEN_NOTE_SHORT)
            app.text.draw(
                app.batch,
                app.text.fit(note, note_size, self.area.right - note_x),
                (note_x, line),
                TextStyle(
                    style.font(NOTE_SIZE),
                    rgba(style.color("text_dim"), NOTE_ALPHA),
                    Anchor.MIDDLE_LEFT,
                ),
            )
        for index, achievement in enumerate(self.listed):
            if self.is_visible(index):
                self._draw_row(index, achievement)
        if self.max_scroll > 0:
            self._draw_scrollbar()
        focused = self.focus.focused(self.stops)
        for button in self.buttons:
            button.draw(
                app.batch,
                app.text,
                style,
                mouse,
                selected=button.id == "clear" and self.confirming,
                focused=button.id == focused,
                enabled=button.id != "clear" or bool(self.unlocked),
            )
        app.draw_cursor()
