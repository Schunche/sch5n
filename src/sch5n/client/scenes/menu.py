# Copyright (c) 2026 Schunche
"""The title screen, with the game running behind it."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from sch5n.about import __full_version__
from sch5n.client import keys
from sch5n.client.button_focus import ButtonFocus
from sch5n.client.camera import Camera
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
    wrap_to_width,
)
from sch5n.client.window import KeyEvent, MouseButtonEvent
from sch5n.client.world_view import WorldRenderer, load_start_map
from sch5n.error.exceptions import ParseError
from sch5n.game.config import MenuBackground, ShakeLevel
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.i18n import tr, translate_line
from sch5n.log.logger import LOGGER
from sch5n.math.rect import Rect
from sch5n.world.tilemap import TileMap
lazy from sch5n.client.scenes.achievements import AchievementsScene
lazy from sch5n.client.scenes.multiplayer import MultiplayerScene
lazy from sch5n.client.scenes.settings import SettingsScene
lazy from sch5n.client.scenes.worlds import WorldsScene

if TYPE_CHECKING:
    from sch5n.client.app import App
    from sch5n.client.window import Event

MENU_BUTTON_HEIGHT = 40
TITLE_SIZE = 56
ENTRIES = (
    ("singleplayer", "Singleplayer"),
    ("multiplayer", "Multiplayer"),
    ("settings", "Settings"),
    ("exit", "Exit"),
)
NOTICE_SIZE = 16
NOTICE_WIDTH = 640
"""Widest line of the notice under the buttons, in pixels."""
QUIT_NOTICE = "Press Esc again to quit."
"""Said after the first Escape on the main menu."""
NOTICE_LINE_GAP = 4
VERSION_SIZE = 14
VERSION_ICON_GAP = 6
TROPHY_BUTTON = 40
"""Side of the achievements button, at the 100% GUI scale."""
TROPHY_IMAGE = "gui/trophy"
TROPHY_PIXELS = 16
"""Art pixels across the trophy picture."""
TROPHY_SHARE = 0.7
"""How much of the button the trophy fills, at most."""
TROPHY_LABEL_SIZE = 16
TROPHY_LABEL_GAP = 8
"""Space between the trophy button and its name, at the 100% GUI scale."""
TROPHY_LABEL_PADDING = 8

DRIFT_PERIOD = (2400, 3700)
"""Ticks for one camera sway, horizontally and vertically."""
DRIFT_RANGE = (0.15, 0.06)
"""How far the camera sways, as a fraction of the screen."""
CAMERA_SMOOTHING = 0.02
DIM = 0.35
"""Opacity of the theme color over the world, for readability."""


def dim_screen(app: App, alpha: float) -> None:
    """Darken the whole screen with the theme's background color."""
    app.batch.begin(app.screen)
    app.batch.shape(
        (0, 0, *app.screen),
        rgba(app.ui.color("background"), alpha),
        pixel=0,
    )


def draw_menu_background(app: App, scene: Scene, dim: float) -> None:
    """Draw `scene`'s backdrop dimmed, or the theme background.

    The user's menu background setting decides, and scenes without a
    backdrop always get the theme background.
    """
    wants_world = app.settings.menu_background is MenuBackground.WORLD
    if wants_world and scene.has_backdrop:
        scene.draw_backdrop()
        dim_screen(app, dim)
    else:
        app.draw_background()


def join_sentences(*parts: str) -> str:
    """Put texts in a row, each ended with a full stop if it has none.

    Returns:
        str: The texts of `parts` that are not empty, with spaces between.

    """
    kept = [part.strip() for part in parts if part.strip()]
    return " ".join(
        part
        if part.endswith((".", "!", "?")) or n == len(kept) - 1
        else part + "."
        for n, part in enumerate(kept)
    )


class MenuWorld:
    """A game session shown behind the menus, with a drifting camera."""

    def __init__(self, app: App) -> None:
        """Load the map Play would load and start it."""
        self.app = app
        try:
            tilemap = load_start_map(app)
        except OSError, ValueError, ParseError, RecursionError:
            # A map that cannot be read leaves the menu an empty backdrop,
            # not a game that does not start.
            LOGGER.exception("Cannot read the start map for the backdrop")
            tilemap = TileMap(app.content.blocks)
        self.game = Game(app.content, tilemap, GameSetup(host_player=False))
        bounds = self.game.tilemap.bounds() or (0, 0, 1, 1)
        size = app.content.game.tile_size
        self.center = (
            (bounds[0] + bounds[2]) / 2 * size,
            (bounds[1] + bounds[3]) / 2 * size,
        )
        self.camera = Camera()
        self.camera.center_on(self._target())
        self.renderer = WorldRenderer(app)

    def _target(self) -> tuple[float, float]:
        if self.app.settings.screen_shake is ShakeLevel.OFF:
            # Those who turned the motion down get a still backdrop.
            return self.center
        ticks = self.game.ticks
        w, h = self.app.screen
        return (
            self.center[0]
            + math.sin(ticks * math.tau / DRIFT_PERIOD[0])
            * w
            * DRIFT_RANGE[0],
            self.center[1]
            + math.sin(ticks * math.tau / DRIFT_PERIOD[1])
            * h
            * DRIFT_RANGE[1],
        )

    def tick(self) -> None:
        """Advance the world and move the camera."""
        self.game.tick(TickInput(view=self.camera.view(self.app.screen)))
        self.camera.follow(self._target(), CAMERA_SMOOTHING)

    def draw(self) -> None:
        """Draw the world."""
        self.renderer.draw(self.game, self.camera)


class MainMenu(Scene):
    """Title, single player, multiplayer, settings and exit."""

    has_backdrop = True

    def __init__(self, app: App, notice: str = "") -> None:
        """Create the screen and start the background world.

        `notice` is shown under the buttons, like why a game ended.
        """
        super().__init__(app)
        self.notice = notice
        self.quit_armed = False
        """Whether Escape was pressed once and a second press quits."""
        self.problems = app.take_notices()
        """Problems with the settings and the like, already translated."""
        self.world = MenuWorld(app)
        self.buttons: list[Button] = []
        self.trophy = Button("achievements", "", Rect(0, 0, 0, 0))
        """Square button in the top right corner that opens the list."""
        self.focus = ButtonFocus()
        """Where the keyboard is on the buttons, trophy last."""
        self.panel = Rect(0, 0, 0, 0)
        self.update_layout()

    def layout(self) -> None:
        """Place the panel and buttons for the window size."""
        w, h = self.app.screen
        px = self.app.ui.px
        spacing = px(self.app.ui.main_menu.button_spacing)
        pad = px(PANEL_PADDING)
        group = specs((id_, tr(label)) for id_, label in ENTRIES)
        bw = fitted_width(
            self.app.text,
            [spec.label for spec in group],
            self.app.ui,
            px(MENU_BUTTON_MINIMUM),
        )
        bh = self.app.ui.fit_height(MENU_BUTTON_HEIGHT)
        height = (len(ENTRIES) - 1) * spacing + bh + 2 * pad
        self.panel = Rect(
            (w - bw) / 2 - pad,
            h * 0.55 - height / 2,
            bw + 2 * pad,
            height,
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
        side = px(TROPHY_BUTTON)
        edge = px(self.app.ui.outer_padding)
        self.trophy.rect = Rect(w - edge - side, edge, side, side)

    def on_event(self, event: Event) -> None:
        """Handle clicks and escape."""
        match event:
            case KeyEvent(key=keys.KEY_ESCAPE) if event.pressed:
                if self.quit_armed:
                    self.app.quit()
                else:
                    # Escape leaves every other screen: asking first keeps
                    # a stray press from closing the game.
                    self.quit_armed = True
                    self.notice = QUIT_NOTICE
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT) if (
                event.pressed
            ):
                self.on_button(
                    hit_button([*self.buttons, self.trophy], event.pos)
                )
            case _:
                self.on_button(
                    self.focus.handle(event, [*self.buttons, self.trophy])
                )

    def notify(self, text: str) -> None:
        """Show a message under the buttons."""
        self.notice = text

    def on_button(self, button_id: str | None) -> None:
        """Start the game, open settings or quit."""
        if button_id is not None:
            # Read by now: coming back later would show it as news.
            self.notice = self.problems = ""
            self.quit_armed = False
        match button_id:
            case "singleplayer":
                self.app.switch(WorldsScene(self.app, back=self))
            case "multiplayer":
                self.app.switch(MultiplayerScene(self.app, back=self))
            case "settings":
                self.app.switch(SettingsScene(self.app, back=self))
            case "achievements":
                self.app.switch(AchievementsScene(self.app, back=self))
            case "exit":
                self.app.quit()
            case _:
                pass

    def tick(self) -> None:
        """Keep the background world running."""
        self.world.tick()

    def tick_backdrop(self) -> None:
        """Keep the world running behind the settings too."""
        self.world.tick()

    def draw_backdrop(self) -> None:
        """Draw the running world."""
        self.world.draw()

    def render(self) -> None:
        """Draw the screen."""
        app = self.app
        style = app.ui
        px = style.px
        w, h = app.screen
        draw_menu_background(app, self, DIM)

        title = app.content.game.title
        size = style.font(TITLE_SIZE)
        shadow = TextStyle(size, (0.0, 0.0, 0.0, 0.5), Anchor.CENTER)
        drop = px(3)
        app.text.draw(
            app.batch, title, (w / 2 + drop, h * 0.22 + drop), shadow
        )
        app.text.draw(
            app.batch,
            title,
            (w / 2, h * 0.22),
            TextStyle(size, rgba(style.color("accent")), Anchor.CENTER),
        )

        draw_panel(app.batch, self.panel, style)
        mouse = app.window.mouse_pos
        focused = self.focus.focused([*self.buttons, self.trophy])
        for button in self.buttons:
            button.draw(
                app.batch,
                app.text,
                style,
                mouse,
                focused=button.id == focused,
            )
        self._draw_trophy(mouse, focused=focused == self.trophy.id)

        self._draw_notice()
        self._draw_version()
        app.draw_cursor()

    def notice_lines(self) -> tuple[list[str], float, float]:
        """Break the notice and the problems into the lines drawn.

        In a low window the lines that do not fit are cut with an ellipsis,
        so none is drawn off the screen.

        Returns:
            tuple[list[str], float, float]: The lines (none without a
            notice), the top of the first and the distance between lines.

        """
        app = self.app
        style = app.ui
        px = style.px
        shown = join_sentences(translate_line(self.notice), self.problems)
        top = self.panel.bottom + px(PANEL_PADDING)
        size = style.font(NOTICE_SIZE)
        step = size + px(NOTICE_LINE_GAP)
        if not shown:
            return [], top, step
        room = min(app.screen[0], px(NOTICE_WIDTH))
        lines = wrap_to_width(app.text, shown, size, room)
        fit = max(
            1, int((app.screen[1] - px(style.outer_padding) - top) // step)
        )
        if len(lines) > fit:
            rest = " ".join(lines[fit - 1 :])
            lines = [*lines[: fit - 1], app.text.fit(rest, size, room)]
        return lines, top, step

    def _draw_notice(self) -> None:
        """Write the notice and the problems under the buttons."""
        app = self.app
        style = app.ui
        lines, top, step = self.notice_lines()
        color = rgba(style.color("accent"))
        size = style.font(NOTICE_SIZE)
        for index, line in enumerate(lines):
            app.text.draw(
                app.batch,
                line,
                (app.screen[0] / 2, top + index * step),
                TextStyle(size, color, Anchor.CENTER),
            )

    def _draw_trophy(
        self, mouse: tuple[float, float], *, focused: bool = False
    ) -> None:
        """Draw the achievements button: a trophy, whole art pixels big."""
        app = self.app
        button = self.trophy
        button.draw(app.batch, app.text, app.ui, mouse, focused=focused)
        cell = max(1, round(button.rect.h * TROPHY_SHARE / TROPHY_PIXELS))
        side = TROPHY_PIXELS * cell
        x, y = button.rect.center
        app.batch.sprite(
            app.texture(TROPHY_IMAGE),
            (round(x - side / 2), round(y - side / 2), side, side),
        )
        if focused or button.contains(mouse):
            self._draw_trophy_label()

    def _draw_trophy_label(self) -> None:
        """Name the button, which has only a picture, left of it."""
        app = self.app
        style = app.ui
        px = style.px
        label = tr("Achievements")
        size = style.font(TROPHY_LABEL_SIZE)
        width, height = app.text.measure(label, size)
        pad = px(TROPHY_LABEL_PADDING)
        rect = self.trophy.rect
        box = Rect(
            rect.x - px(TROPHY_LABEL_GAP) - width - 2 * pad,
            rect.center[1] - height / 2 - pad,
            width + 2 * pad,
            height + 2 * pad,
        )
        draw_panel(app.batch, box, style)
        app.text.draw(
            app.batch,
            label,
            (box.x + pad, rect.center[1]),
            TextStyle(size, rgba(style.color("text")), Anchor.MIDDLE_LEFT),
        )

    def _draw_version(self) -> None:
        """Draw the game icon and version in the bottom right corner."""
        app = self.app
        style = app.ui
        w, h = app.screen
        text = f"v{__full_version__}"
        size = style.font(VERSION_SIZE)
        right = w - style.px(style.outer_padding)
        bottom = h - style.px(style.outer_padding)
        app.text.draw(
            app.batch,
            text,
            (right, bottom),
            TextStyle(size, rgba(style.color("text")), Anchor.BOTTOM_RIGHT),
        )
        width, height = app.text.measure(text, size)
        icon = app.texture(app.animations.window_icon, (height, height))
        app.batch.sprite(
            icon,
            (
                round(right - width - style.px(VERSION_ICON_GAP) - height),
                round(bottom - height),
                height,
                height,
            ),
        )
