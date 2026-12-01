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
    draw_icon,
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
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from sch5n.client.app import App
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


class AchievementsScene(Scene):
    """Lists every achievement with its title and description.

    Unlocked ones are lit, locked ones greyed. Hidden ones are left out
    until they are unlocked. The wheel scrolls; Escape or Back returns to
    the screen it was opened from.
    """

    drag_scrolls = True

    def __init__(self, app: App, back: Scene, game: PlayScene) -> None:
        """Create the screen.

        Args:
            app: The application.
            back: Screen shown again when leaving.
            game: The game whose player's achievements are listed. It is
                kept running behind the screen, as the settings do.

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
        self.back_button = Button("back", "Back", Rect(0, 0, 0, 0))
        self.update_layout()

    @property
    def unlocked(self) -> set[str]:
        """Ids of the achievements the player has."""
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
        height = self.app.ui.button.height
        room = h - PANEL_TOP - height - 2 * FOOTER_MARGIN
        width = min(LIST_WIDTH + 2 * PANEL_PADDING, w - 2 * PANEL_PADDING)
        chrome = 2 * PANEL_PADDING + COUNT_HEIGHT
        total = self._rows = len(self.listed)
        shown = max(1, min(total, int((room - chrome + GAP) // ROW_HEIGHT)))
        list_height = shown * ROW_HEIGHT - GAP
        self.panel = Rect(
            (w - width) / 2, PANEL_TOP, width, chrome + list_height
        )
        self.area = Rect(
            self.panel.x + PANEL_PADDING,
            self.panel.y + PANEL_PADDING + COUNT_HEIGHT,
            self.panel.w - 2 * PANEL_PADDING,
            list_height,
        )
        (self.back_button,) = footer_buttons(
            [ButtonSpec("back", "Back")],
            self.app.text,
            self.app.ui,
            w,
            self.panel.bottom + FOOTER_MARGIN,
        )
        self.scroll = self.clamp_scroll(self.scroll)

    @property
    def max_scroll(self) -> float:
        """Largest useful scroll offset."""
        return max(0.0, self._rows * ROW_HEIGHT - GAP - self.area.h)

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
            self.area.y + index * ROW_HEIGHT - self.scroll,
            self.area.w,
            ROW_HEIGHT - GAP,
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
                if hit_button([self.back_button], event.pos) == "back":
                    self._leave()
            case ScrollEvent(dy=dy) if dy:
                self.scroll = self.clamp_scroll(self.scroll - dy * ROW_HEIGHT)
            case _:
                pass

    def _follow_rows(self) -> None:
        """Lay the screen out again if the list has grown."""
        if len(self.listed) != self._rows:
            self.layout()

    def tick(self) -> None:
        """Keep the game behind running, as the settings do.

        A hidden achievement unlocked meanwhile joins the list.
        """
        self.back.tick()
        self._follow_rows()

    # Drawing

    def _draw_row(self, index: int, achievement: AchievementDef) -> None:
        app = self.app
        style = app.ui
        have = achievement.id in self.unlocked
        row = self.row_rect(index)
        box = (row.x, row.y, row.w, row.h)
        app.batch.shape(
            box,
            rgba(style.color("button_inner"), 0.9 if have else 0.5),
            radius=style.button.border_radius,
        )
        app.batch.shape(
            box,
            rgba(style.color("accent" if have else "button_border"), 0.9),
            radius=style.button.border_radius,
            border=style.button.border_width / 2,
        )
        hidden = achievement.secrecy is Secrecy.VEILED and not have
        if not hidden:
            draw_icon(
                app.batch,
                app.assets,
                app.content.items,
                achievement,
                (row.x + ROW_PADDING + TOAST_ICON / 2, row.center[1]),
                WHITE if have else LOCKED_TINT,
            )
        left = row.x + 2 * ROW_PADDING + TOAST_ICON
        title = "accent" if have else "text_dim"
        app.text.draw(
            app.batch,
            HIDDEN_TITLE if hidden else achievement.title,
            (left, row.y + row.h * 0.32),
            TextStyle(18, rgba(style.color(title)), Anchor.MIDDLE_LEFT),
        )
        app.text.draw(
            app.batch,
            HIDDEN_HINT if hidden else achievement.description,
            (left, row.y + row.h * 0.7),
            TextStyle(
                14,
                rgba(
                    style.color("text" if have else "text_dim"),
                    1.0 if have else 0.7,
                ),
                Anchor.MIDDLE_LEFT,
            ),
        )

    def _draw_scrollbar(self) -> None:
        area = self.area
        content = self._rows * ROW_HEIGHT - GAP
        height = area.h * area.h / content
        top = area.y + (area.h - height) * (self.scroll / self.max_scroll)
        self.app.batch.shape(
            (area.right + 8, top, 4, height),
            rgba(self.app.ui.color("text_dim"), 0.5),
            radius=2,
        )

    def render(self) -> None:
        """Draw the screen."""
        self._follow_rows()
        app = self.app
        style = app.ui
        w = app.screen[0]
        mouse = app.window.mouse_pos

        draw_menu_background(app, self.game, BACKDROP_DIM)
        app.text.draw(
            app.batch,
            "Achievements",
            (w / 2, TITLE_Y),
            TextStyle(32, rgba(style.color("text")), Anchor.CENTER),
        )
        draw_panel(app.batch, self.panel, style)
        unlocked, total = self.count
        count = f"{unlocked}/{total} unlocked"
        line = self.panel.y + PANEL_PADDING + COUNT_HEIGHT / 2 - 4
        app.text.draw(
            app.batch,
            count,
            (self.area.x, line),
            TextStyle(16, rgba(style.color("text_dim")), Anchor.MIDDLE_LEFT),
        )
        if self.has_hidden:
            app.text.draw(
                app.batch,
                HIDDEN_NOTE,
                (
                    self.area.x + app.text.measure(count, 16)[0] + NOTE_GAP,
                    line,
                ),
                TextStyle(
                    14,
                    rgba(style.color("text_dim"), NOTE_ALPHA),
                    Anchor.MIDDLE_LEFT,
                ),
            )
        for index, achievement in enumerate(self.listed):
            if self.is_visible(index):
                self._draw_row(index, achievement)
        if self.max_scroll > 0:
            self._draw_scrollbar()
        self.back_button.draw(app.batch, app.text, style, mouse)
        app.draw_cursor()
