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
    draw_panel,
    footer_buttons,
    hit_button,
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
NOTE_GAP = 8
"""Pixels between the count and the note."""
NOTE_ALPHA = 0.55
TITLE_SIZE = 32
COUNT_SIZE = 16
NAME_SIZE = 18
DESCRIPTION_SIZE = 14
NOTE_SIZE = 14
CLEAR = "Clear All"
CONFIRM_CLEAR = "Click Again to Clear"
"""Clear asks for a second click: it cannot be undone."""
SCROLLBAR_GAP = 8
SCROLLBAR_WIDTH = 4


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
                running behind the screen. Without one, the player's
                achievements from every world are listed, and can be
                cleared.

        """
        super().__init__(app)
        self.back = back
        self.game = game
        self.controls = back.controls
        self.scroll = 0.0
        self._rows = 0
        """How many rows the layout was made for."""
        self.panel = Rect(0, 0, 0, 0)
        self.area = Rect(0, 0, 0, 0)
        """Where the rows are, between the count and the panel's bottom."""
        self.back_button = Button("back", tr("Back"), Rect(0, 0, 0, 0))
        self.buttons: list[Button] = []
        self.confirming = False
        """Whether Clear was clicked once and waits for a second click."""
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
        pad, gap, row = px(PANEL_PADDING), px(GAP), self.row_height
        top, margin = px(PANEL_TOP), px(FOOTER_MARGIN)
        height = px(self.app.ui.button.height)
        room = h - top - height - 2 * margin
        width = min(px(LIST_WIDTH) + 2 * pad, w - 2 * pad)
        chrome = 2 * pad + px(COUNT_HEIGHT)
        total = self._rows = len(self.listed)
        shown = max(1, min(total, int((room - chrome + gap) // row)))
        list_height = shown * row - gap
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

    @property
    def row_height(self) -> int:
        """Distance from one row's top to the next's, at the GUI scale."""
        return self.app.ui.px(ROW_HEIGHT)

    @property
    def max_scroll(self) -> float:
        """Largest useful scroll offset."""
        content = self._rows * self.row_height - self.app.ui.px(GAP)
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
            self.area.y + index * self.row_height - self.scroll,
            self.area.w,
            self.row_height - self.app.ui.px(GAP),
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
            case KeyEvent(key=keys.KEY_ESCAPE) if event.pressed:
                self._leave()
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT) if (
                event.pressed
            ):
                self._click(hit_button(self.buttons, event.pos))
            case ScrollEvent(dy=dy) if dy:
                self.scroll = self.clamp_scroll(
                    self.scroll - dy * self.row_height
                )
            case _:
                pass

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
            case "clear" if self.confirming:
                self.app.trophies.clear()
                self.app.steam.clear_achievements([
                    a.id for a in self.app.content.achievements
                ])
                self.confirming = False
                self.scroll = 0.0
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
        if self.game is not None:
            self.back.tick()
        else:
            self.back.tick_backdrop()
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
        left = row.x + 2 * padding + icon
        title = "accent" if have else "text_dim"
        app.text.draw(
            app.batch,
            app.text.fit(
                tr(HIDDEN_TITLE if hidden else achievement.title),
                style.font(NAME_SIZE),
                row.right - padding - left,
            ),
            (left, row.y + row.h * 0.28),
            TextStyle(
                style.font(NAME_SIZE),
                rgba(style.color(title)),
                Anchor.MIDDLE_LEFT,
            ),
        )
        app.text.draw(
            app.batch,
            # Cut with an ellipsis where it would run out of the row.
            app.text.fit(
                tr(HIDDEN_HINT if hidden else achievement.description),
                style.font(DESCRIPTION_SIZE),
                row.right - padding - left,
            ),
            (left, row.y + row.h * 0.74),
            TextStyle(
                style.font(DESCRIPTION_SIZE),
                rgba(
                    style.color("text" if have else "text_dim"),
                    1.0 if have else 0.7,
                ),
                Anchor.MIDDLE_LEFT,
            ),
        )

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
        content = self._rows * self.row_height - px(GAP)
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
            app.text.draw(
                app.batch,
                app.text.fit(
                    tr(HIDDEN_NOTE),
                    style.font(NOTE_SIZE),
                    self.area.right - note_x,
                ),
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
        for button in self.buttons:
            button.draw(
                app.batch,
                app.text,
                style,
                mouse,
                selected=button.id == "clear" and self.confirming,
            )
        app.draw_cursor()
