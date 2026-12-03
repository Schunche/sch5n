# Copyright (c) 2026 Schunche
"""The language question, asked on the first start."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.button_focus import ButtonFocus
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.scenes.base import Scene
from sch5n.client.ui import (
    MENU_BUTTON_MINIMUM,
    PANEL_PADDING,
    Button,
    StackArea,
    button_stack,
    draw_panel,
    fitted_width,
    hit_button,
    specs,
)
from sch5n.client.window import KeyEvent, MouseButtonEvent
from sch5n.game.config import DEFAULT_PLAYER_NAME
from sch5n.i18n import LANGUAGES, tr
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.client.app import App
    from sch5n.client.window import Event

BUTTON_HEIGHT = 40
TITLE_SIZE = 32
TITLE_GAP = 24
"""Space between the title and the buttons, at the 100% GUI scale."""
TITLE = "Language / Nyelv"
"""Shown in every language: the player may not read any of them."""


class LanguageScene(Scene):
    """Lists the languages; the pick is saved and the next screen follows."""

    def __init__(self, app: App, then: Callable[[], Scene]) -> None:
        """Create the screen; `then` makes the scene that follows a pick."""
        super().__init__(app)
        self.then = then
        self.buttons: list[Button] = []
        self.panel = Rect(0, 0, 0, 0)
        self.focus = ButtonFocus()
        """Where the keyboard is on the languages."""
        self.update_layout()

    def layout(self) -> None:
        """Place the panel and one button per language."""
        w, h = self.app.screen
        px = self.app.ui.px
        pad = px(PANEL_PADDING)
        group = specs(tuple(LANGUAGES.items()))
        bw = fitted_width(
            self.app.text,
            [spec.label for spec in group],
            self.app.ui,
            px(MENU_BUTTON_MINIMUM),
        )
        bh = self.app.ui.fit_height(BUTTON_HEIGHT)
        spacing = px(self.app.ui.main_menu.button_spacing)
        height = (len(group) - 1) * spacing + bh + 2 * pad
        self.panel = Rect(
            (w - bw) / 2 - pad, h * 0.5 - height / 2, bw + 2 * pad, height
        )
        self.buttons = button_stack(
            group,
            self.app.text,
            self.app.ui,
            StackArea(
                self.panel.x + pad,
                self.panel.y + pad,
                width=bw,
                spacing=spacing,
                height=bh,
            ),
        )

    def on_event(self, event: Event) -> None:
        """Pick a language by click, tap, key or gamepad; Esc does nothing."""
        match event:
            case KeyEvent(key=keys.KEY_ESCAPE):
                pass  # nothing to go back to, and no reason to quit yet
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT) if (
                event.pressed
            ):
                self.on_button(hit_button(self.buttons, event.pos))
            case _:
                self.on_button(self.focus.handle(event, self.buttons))

    def on_button(self, code: str | None) -> None:
        """Save the language and go on."""
        if code in LANGUAGES:
            self.app.update_settings(language=code)
            self._translate_default_name()
            self.app.switch(self.then())

    def _translate_default_name(self) -> None:
        """Give a player who has no name yet the language's word for one."""
        if self.app.settings.player_name != DEFAULT_PLAYER_NAME:
            return
        name = tr(DEFAULT_PLAYER_NAME)
        if name != DEFAULT_PLAYER_NAME:
            self.app.update_settings(player_name=name)

    def render(self) -> None:
        """Draw the screen."""
        app = self.app
        style = app.ui
        app.draw_background()
        app.text.draw(
            app.batch,
            TITLE,
            (app.screen[0] / 2, self.panel.y - style.px(TITLE_GAP)),
            TextStyle(
                style.font(TITLE_SIZE),
                rgba(style.color("accent")),
                Anchor.BOTTOM_CENTER,
            ),
        )
        draw_panel(app.batch, self.panel, style)
        mouse = app.window.mouse_pos
        focused = self.focus.focused(self.buttons)
        for button in self.buttons:
            button.draw(
                app.batch,
                app.text,
                style,
                mouse,
                focused=button.id == focused,
            )
        app.draw_cursor()
