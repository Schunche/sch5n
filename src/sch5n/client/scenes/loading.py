# Copyright (c) 2026 Schunche
"""The screen shown while a world is made, read or joined on a worker thread.

The frame loop keeps running, so the window answers and the menu world
keeps moving behind it. Short jobs never show it: for the first moments
the screen the player came from stays up, and a job that is done by then
goes straight to its result.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.loading import LoadTask, describe_load_error
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.scenes.base import Scene
from sch5n.client.ui import (
    GAP,
    PANEL_PADDING,
    PANEL_WIDTH,
    Button,
    ButtonSpec,
    aligned_rect,
    draw_panel,
    footer_buttons,
    hit_button,
)
from sch5n.client.ui_sound import take_hovered
from sch5n.client.window import KeyEvent, MouseButtonEvent, Window
from sch5n.client.world_start import Launch, launch
from sch5n.i18n import tr, translate_line
from sch5n.math.rect import Rect
lazy from sch5n.client.scenes.menu import draw_menu_background
lazy from sch5n.client.scenes.play import PlayScene

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.client.app import App
    from sch5n.client.window import Event
    from sch5n.client.world_start import WorldPlan

SHOW_AFTER = 0.15
"""Seconds a job may take before this screen replaces the previous one."""
DIM = 0.55
HEADING_SIZE = 22
STAGE_SIZE = 16
HINT_SIZE = 14
BAR_HEIGHT = 18
BAR_BORDER = 2
BAR_EASING = 0.2
"""Share of the way to the real progress the bar covers each frame."""
BAR_RADIUS = 4
STAGE_GAP = 14
DOT_PERIOD = 0.4
"""Seconds between the dots after the heading growing by one."""
DOT_CYCLE = 4
FILL_ALPHA = 0.9


@dataclass(frozen=True, slots=True)
class Job[T]:
    """What the loading screen waits for, and what comes of it."""

    task: LoadTask[T]
    finish: Callable[[T], Scene]
    """Makes the next scene from the result, on the main thread."""
    heading: str
    """Like "Generating world"."""
    failure: str
    """What could not be done, for the notice: "open the world"."""


class LoadingScene[T](Scene):
    """Shows what a worker thread is doing, until it has a scene to show."""

    presence = "Loading a world"

    def __init__(
        self, app: App, job: Job[T], behind: Scene, backdrop: Scene
    ) -> None:
        """Wait for `job`.

        Args:
            app: The application.
            job: The work and what follows it.
            behind: The screen the job was started from. It stays on screen
                for a moment, and is shown again, with a notice if it
                failed, when the job is cancelled or fails.
            backdrop: The scene whose world is drawn behind the progress.

        """
        super().__init__(app)
        self.job = job
        self.behind = behind
        self.backdrop = backdrop
        self.started = Window.time()
        self.bar = 0.0
        """The progress the bar shows, easing towards the real one."""
        self.panel = Rect(0, 0, 0, 0)
        self.buttons: list[Button] = []
        self._over = False

    @property
    def shown(self) -> bool:
        """Whether this screen is drawn yet, or the previous one still is."""
        return Window.time() - self.started >= SHOW_AFTER

    def layout(self) -> None:
        """Place the panel and the cancel button."""
        w, h = self.app.screen
        style = self.app.ui
        px = style.px
        height = style.button_height()
        width = min(px(PANEL_WIDTH), w - 2 * px(style.outer_padding))
        panel_height = self._panel_height()
        # Panel and button are centered in the window as one block, not
        # left up under where the previous screen's title was.
        block = panel_height + px(PANEL_PADDING) + height
        top = max(px(GAP), (h - block) / 2)
        self.panel = aligned_rect(
            ((w - width) / 2, top), (width, panel_height)
        )
        footer_y = min(
            self.panel.bottom + px(PANEL_PADDING), h - height - px(GAP)
        )
        self.buttons = footer_buttons(
            [ButtonSpec("cancel", tr("Cancel"))],
            self.app.text,
            self.app.ui,
            w,
            footer_y,
        )

    def _panel_height(self) -> float:
        """Make the panel as tall as its lines, with equal padding around.

        The key hint is a line of its own, left out with the touch controls.

        Returns:
            float: Pixels.

        """
        style = self.app.ui
        px = style.px
        gap = px(STAGE_GAP)
        lines = [
            style.font(HEADING_SIZE) + gap + px(BAR_HEIGHT),
            gap + style.font(STAGE_SIZE),
        ]
        if self.key_hint():
            lines.append(gap + style.font(HINT_SIZE))
        return 2 * px(PANEL_PADDING) + sum(lines)

    def cancel(self) -> None:
        """Stop the job and go back to the screen it came from."""
        if self._over:
            return
        self._over = True
        self.job.task.cancel()
        self.app.switch(self.behind)

    def on_event(self, event: Event) -> None:
        """Cancel on Escape or the button."""
        match event:
            case KeyEvent(key=keys.KEY_ESCAPE) if event.pressed:
                self.cancel()
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT) if (
                event.pressed and self.shown
            ):
                if hit_button(self.buttons, event.pos) == "cancel":
                    self.cancel()
            case _:
                pass

    def on_exit(self) -> None:
        """Stop the job if the game closes while it still runs."""
        if not self.job.task.done:
            self.job.task.cancel()

    def _poll(self) -> None:
        """Move on once the job is over, with its result or its error."""
        task = self.job.task
        if self._over or not task.done:
            return
        self._over = True
        error = task.error
        if error is not None:
            self.behind.notify(describe_load_error(error, self.job.failure))
            self.app.switch(self.behind)
            return
        if self.shown:
            self.app.audio.play("ready", self.app.settings)
        self.app.switch(self.job.finish(task.result()))

    def tick(self) -> None:
        """Keep the menu world moving and watch the job."""
        self.backdrop.tick_backdrop()
        self._poll()

    def _draw_bar(self, left: float, top: float, width: float) -> None:
        batch = self.app.batch
        style = self.app.ui
        px = style.px
        high, edge, radius = px(BAR_HEIGHT), px(BAR_BORDER), px(BAR_RADIUS)
        box = (left, top, width, high)
        batch.shape(box, rgba(style.color("background"), 0.8), radius=radius)
        fill = max(0.0, min(1.0, self.bar)) * (width - 2 * edge)
        if fill > 0:
            batch.shape(
                (left + edge, top + edge, fill, high - 2 * edge),
                rgba(style.color("accent"), FILL_ALPHA),
                radius=radius,
            )
        batch.shape(
            box,
            rgba(style.color("button_border"), 0.8),
            radius=radius,
            border=edge,
        )

    def _draw_progress(self) -> None:
        app = self.app
        style = app.ui
        px = style.px
        heading_size, stage_size = (
            style.font(HEADING_SIZE),
            style.font(STAGE_SIZE),
        )
        hint_size, gap, pad = (
            style.font(HINT_SIZE),
            px(STAGE_GAP),
            px(PANEL_PADDING),
        )
        self.bar += (self.job.task.fraction - self.bar) * BAR_EASING
        middle = self.panel.x + self.panel.w / 2
        dots = int((Window.time() - self.started) / DOT_PERIOD) % DOT_CYCLE
        heading_text = tr(self.job.heading)
        heading = heading_text + "." * dots
        full = app.text.measure(
            heading_text + "." * (DOT_CYCLE - 1), heading_size
        )
        y = self.panel.y + pad + heading_size / 2
        app.text.draw(
            app.batch,
            heading,
            (middle - full[0] / 2, y),
            TextStyle(
                heading_size, rgba(style.color("text")), Anchor.MIDDLE_LEFT
            ),
        )
        y += heading_size / 2 + gap
        self._draw_bar(self.panel.x + pad, y, self.panel.w - 2 * pad)
        y += px(BAR_HEIGHT) + gap + stage_size / 2
        app.text.draw(
            app.batch,
            translate_line(self.job.task.stage),
            (middle, y),
            TextStyle(
                stage_size, rgba(style.color("text_dim")), Anchor.CENTER
            ),
        )
        hint = self.key_hint()
        if hint:
            y += stage_size / 2 + gap + hint_size / 2
            app.text.draw(
                app.batch,
                hint,
                (middle, y),
                TextStyle(
                    hint_size, rgba(style.color("text_dim")), Anchor.CENTER
                ),
            )

    def key_hint(self) -> str:
        """Name the key that cancels, for those who have a keyboard.

        Returns:
            str: The hint; empty with the touch controls on, where the
            Cancel button is the way.

        """
        return "" if self.app.touch.enabled else tr("Esc cancels")

    def render(self) -> None:
        """Draw the previous screen at first, then the progress."""
        self._poll()
        if self._over or not self.shown:
            # The window may have changed since it was last drawn.
            self.behind.update_layout()
            self.behind.render()
            # Its buttons do nothing while the job runs: no ticks for them.
            take_hovered()
            return
        app = self.app
        draw_menu_background(app, self.backdrop, DIM)
        draw_panel(app.batch, self.panel, app.ui)
        self._draw_progress()
        mouse = app.window.mouse_pos
        for button in self.buttons:
            button.draw(app.batch, app.text, app.ui, mouse)
        app.draw_cursor()


def loading_world(
    app: App,
    plan: WorldPlan,
    behind: Scene,
    backdrop: Scene,
    *,
    generating: bool = False,
) -> LoadingScene[Launch]:
    """Start a single player world on a worker thread.

    Returns:
        LoadingScene[Launch]: The screen to switch to. It leads to the
        game, or back to `behind` with a notice if the world cannot start.

    """
    job = Job(
        task=LoadTask(partial(launch, plan), discard=Launch.discard),
        finish=partial(PlayScene.adopt, app),
        heading="Generating world" if generating else "Loading world",
        failure=f"open {plan.name}",
    )
    return LoadingScene(app, job, behind, backdrop)
