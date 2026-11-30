# Copyright (c) 2026 Schunche
"""The screen where a new single player world is set up."""

from __future__ import annotations

import secrets
import zlib
from typing import TYPE_CHECKING

import glfw

from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.scenes.base import Scene
from sch5n.client.ui import (
    FIELD_HEIGHT,
    FIELD_LABEL_GAP,
    FOOTER_WIDTH,
    GAP,
    PANEL_PADDING,
    PANEL_WIDTH,
    Button,
    TextField,
    aligned_rect,
    draw_panel,
    hit_button,
)
from sch5n.client.window import CharEvent, KeyEvent, MouseButtonEvent
from sch5n.client.world_start import (
    NewWorld,
    WorldOptions,
    generated_source,
    plan_for,
    start_map_source,
)
from sch5n.game.config import Difficulty, GameMode
from sch5n.math.rect import Rect
from sch5n.world.save import (
    MAX_NAME_LENGTH,
    clean_name,
    unique_name,
    world_path,
)
lazy from sch5n.client.scenes.loading import loading_world
lazy from sch5n.client.scenes.menu import draw_menu_background

if TYPE_CHECKING:
    from sch5n.client.app import App
    from sch5n.client.window import Event

TITLE_Y = 60
DIM = 0.55
TEXT_SIZE = 14
MESSAGE_ROOM = GAP + TEXT_SIZE
"""Room for the message line at the bottom of the panel."""
CARET_BLINK_TICKS = 30
MAX_SEED_LENGTH = 24
SEED_RANGE = 2**32
"""Seeds are 32 bit numbers."""


def seed_from_text(text: str) -> int | None:
    """Turn what was typed in the seed field into a seed.

    Returns:
        int | None: A number as itself, other text hashed, `None` if blank.

    """
    text = text.strip()
    if not text:
        return None
    if text.isdigit():
        return int(text) % SEED_RANGE
    return zlib.crc32(text.encode()) % SEED_RANGE


class NewWorldScene(Scene):
    """Name, seed, terrain, mode, difficulty and cheats of a new world."""

    def __init__(self, app: App, back: Scene, backdrop: Scene) -> None:
        """Create the screen.

        `back` is shown again when leaving; `backdrop` is the main menu
        whose world is drawn behind.
        """
        super().__init__(app)
        self.back = back
        self.backdrop = backdrop
        self.world_name = TextField(
            "name", "World name", Rect(0, 0, 0, 0), "", MAX_NAME_LENGTH
        )
        self.world_name.text = unique_name(
            app.worlds_dir, f"{self._player()}'s world"
        )[:MAX_NAME_LENGTH]
        self.seed_field = TextField(
            "seed", "Seed (random)", Rect(0, 0, 0, 0), "", MAX_SEED_LENGTH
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
        self.buttons: list[Button] = []
        self.message = ""
        self.ticks = 0
        self.update_layout()

    def _player(self) -> str:
        return " ".join(self.app.settings.player_name.split()) or "Player"

    def layout(self) -> None:
        """Place everything for the window size."""
        w, h = self.app.screen
        button_height = self.app.ui.button.height
        height = 2 * PANEL_PADDING + 2 * (FIELD_LABEL_GAP + FIELD_HEIGHT)
        height += 2 * (GAP + button_height) + MESSAGE_ROOM
        self.panel = Rect(
            (w - PANEL_WIDTH) / 2, TITLE_Y + 40, PANEL_WIDTH, height
        )
        left = self.panel.x + PANEL_PADDING
        inner = PANEL_WIDTH - 2 * PANEL_PADDING
        y = self.panel.y + PANEL_PADDING + FIELD_LABEL_GAP
        self.world_name.rect = Rect(left, y, inner, FIELD_HEIGHT)
        y += FIELD_HEIGHT + FIELD_LABEL_GAP
        self.seed_field.rect = Rect(left, y, inner, FIELD_HEIGHT)
        y += FIELD_HEIGHT + GAP
        # The four options sit in two columns of two rows.
        half = (inner - GAP) / 2
        labels = (
            (
                "terrain",
                f"Terrain: {"Generated" if self.generated else "Start map"}",
            ),
            ("mode", f"Mode: {self.mode.label}"),
            ("difficulty", f"Difficulty: {self.difficulty.label}"),
            ("cheats", f"Cheats: {"On" if self.cheats else "Off"}"),
        )
        options = [
            Button(
                button_id,
                label,
                Rect(
                    left + (index % 2) * (half + GAP),
                    y + (index // 2) * (button_height + GAP),
                    half,
                    button_height,
                ),
            )
            for index, (button_id, label) in enumerate(labels)
        ]
        footer_y = min(
            self.panel.bottom + PANEL_PADDING, h - button_height - GAP
        )
        create = Button(
            "create",
            "Create",
            aligned_rect(
                (w / 2 - FOOTER_WIDTH - GAP / 2, footer_y),
                (FOOTER_WIDTH, button_height),
            ),
        )
        back = Button(
            "back",
            "Back",
            aligned_rect(
                (w / 2 + GAP / 2, footer_y), (FOOTER_WIDTH, button_height)
            ),
        )
        self.buttons = [*options, create, back]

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
        if world_path(directory, name).exists():
            self.message = f"A world called {name!r} already exists"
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
        if event.action not in {glfw.PRESS, glfw.REPEAT}:
            return
        match event.key:
            case glfw.KEY_ESCAPE:
                self.app.switch(self.back)
            case glfw.KEY_TAB:
                self.focused = (
                    self.seed_field
                    if self.focused is self.world_name
                    else self.world_name
                )
            case glfw.KEY_ENTER | glfw.KEY_KP_ENTER:
                self.create()
            case _:
                self.focused.handle_window_key(
                    event.key, event.mods, self.app.window
                )

    def _on_click(self, pos: tuple[float, float]) -> None:
        for field in (self.world_name, self.seed_field):
            if field.contains(pos):
                self.focused = field
                return
        match hit_button(self.buttons, pos):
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

    def on_event(self, event: Event) -> None:
        """Handle typing and clicks."""
        match event:
            case CharEvent(char=char):
                self.focused.type(char)
            case KeyEvent():
                self._on_key(event)
            case MouseButtonEvent(button=glfw.MOUSE_BUTTON_LEFT) if (
                event.pressed
            ):
                self._on_click(event.pos)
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
        app.text.draw(
            app.batch,
            "New world",
            (app.screen[0] / 2, TITLE_Y),
            TextStyle(32, rgba(style.color("text")), Anchor.CENTER),
        )
        draw_panel(app.batch, self.panel, style)
        caret = (self.ticks // CARET_BLINK_TICKS) % 2 == 0
        for field in (self.world_name, self.seed_field):
            field.track_mouse(mouse)
            field.draw(
                app.batch,
                app.text,
                style,
                focused=field is self.focused,
                caret=caret,
            )
        if self.message:
            app.text.draw(
                app.batch,
                self.message,
                (
                    self.panel.x + PANEL_PADDING,
                    self.panel.bottom - PANEL_PADDING - TEXT_SIZE / 2,
                ),
                TextStyle(
                    TEXT_SIZE, rgba(style.color("accent")), Anchor.MIDDLE_LEFT
                ),
            )
        for button in self.buttons:
            button.draw(app.batch, app.text, style, mouse)
        app.draw_cursor()
