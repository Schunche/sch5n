# Copyright (c) 2026 Schunche
"""The map viewer, which edits maps with `--edit`."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.button_focus import ButtonFocus
from sch5n.client.camera import Camera
from sch5n.client.keybinds import Action, Context, ContextBinds
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.scenes.base import Scene
from sch5n.client.scenes.settings import SettingsScene
from sch5n.client.ui import (
    GAP,
    PANEL_PADDING,
    Button,
    GridLayout,
    StackArea,
    button_stack,
    draw_panel,
    group_width,
    hit_button,
    specs,
)
from sch5n.client.window import KeyEvent, MouseButtonEvent, ScrollEvent
from sch5n.client.world_view import TileRenderer
from sch5n.game.content import AIR
from sch5n.i18n import tr
from sch5n.log.logger import LOGGER
from sch5n.math.rect import Rect
from sch5n.world.io import (
    READ_ONLY_REASON,
    BackupError,
    is_protected,
    load_tilemap,
    save_tilemap,
    tilemap_to_json,
)
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.client.app import App
    from sch5n.client.render.atlas import Region
    from sch5n.client.window import Event

PAN_SPEED = 5.0
"""Screen pixels per tick."""
ZOOM_STEP = 1.25
BACKGROUND = (0, 0, 0)

PROMPT_TITLE = "Unsaved changes"
PROMPT_ENTRIES = (
    ("save", "Save & Quit"),
    ("discard", "Quit Without Saving"),
    ("cancel", "Keep Editing"),
)
PROMPT_TITLE_SIZE = 20

PALETTE_COLUMNS = 4
PALETTE_CELL = 48
PALETTE_GAP = 6
PALETTE_PADDING = 12
PALETTE_MARGIN = 12
"""Space between the palette and the window's edges."""
PALETTE_TEXT_SIZE = 16
PALETTE_LABEL = PALETTE_TEXT_SIZE + 8
"""Height of the palette's title and of the block name below it."""
PALETTE_SCROLLBAR = 4

UNDO_STROKES = 50
"""How many strokes (a press of the mouse to its release) can be undone."""

TOAST_TEXT_SIZE = 18
TOAST_PADDING = 12
TOAST_TOP = 16
TOAST_SECONDS = 2.5
TOAST_ERROR_SECONDS = 8.0
ERROR_COLOR = (255, 96, 96)

STATUS_SIZE = 14
STATUS_MARGIN = 8
SELECTED_SIZE = 16


@dataclass(slots=True)
class Toast:
    """A short lived message about something that just happened."""

    text: str
    error: bool
    ticks: int
    """Ticks left to show it."""


class MapScene(Scene):
    """Fly over a map, or edit it.

    Viewing and editing share the map viewer's key bindings; the editing
    ones only work when editing. Blocks are picked from a palette on the
    right. Leaving with unsaved changes asks whether to save them.
    """

    has_backdrop = True

    def __init__(
        self,
        app: App,
        map_path: Path,
        *,
        editing: bool = False,
        edit_default: bool = False,
    ) -> None:
        """Open `map_path`. A missing file gives an empty map.

        Editing the default map needs `edit_default`.

        Raises:
            ValueError: Editing the default map without asking for it.

        """
        if editing and not edit_default and is_protected(map_path):
            msg = f"{map_path.name} is the default map and is protected"
            raise ValueError(msg)
        super().__init__(app)
        self.map_path = map_path
        self.editing = editing
        self.controls = Context.VIEWER
        blocks = app.content.blocks
        if map_path.exists():
            self.tilemap = load_tilemap(map_path, blocks)
        else:
            LOGGER.info("%s does not exist, starting empty", map_path)
            self.tilemap = TileMap(blocks)
        self._saved = tilemap_to_json(self.tilemap)
        """The map as loaded or last saved."""
        self.edited = False
        """Whether a tile changed since the map was loaded or last saved.
        Cheap to ask every frame, unlike `unsaved`, which is exact."""
        self._undo: list[list[tuple[int, int, int, int]]] = []
        """Strokes made, each the tiles as they were: x, y, block, variant."""
        self._stroke: list[tuple[int, int, int, int]] = []
        """The stroke being made, while a button is held."""
        self.prompting = False
        """Whether the unsaved changes question is shown."""
        self.buttons: list[Button] = []
        self.focus = ButtonFocus()
        """Where the keyboard is on the buttons of the question."""
        self.panel = Rect(0, 0, 0, 0)
        self.toast: Toast | None = None
        self._leaving = False
        self._await_release = False
        """Do not edit until the mouse button that clicked the question or
        the palette is released."""
        if editing:
            app.close_guard = self.may_close
        self.tile_size = app.content.game.tile_size
        self.camera = Camera.showing_top_left((0, 0), app.screen)
        self.tiles = TileRenderer(app.assets, self.tile_size)
        self.palette = [
            (block.id, variant)
            for block in app.content.blocks
            for variant in range(len(block.spec.textures))
        ]
        self.selected = 0
        self.palette_scroll = 0
        """Rows of the palette scrolled past."""
        self._wheel = 0.0
        """Wheel movement over the palette not yet worth a row."""
        self._set_title()

    def _set_title(self) -> None:
        """Name the map and the tool in the window's title, `*` if edited."""
        title = tr("Map Editor") if self.editing else tr("Map Viewer")
        mark = " *" if self.edited else ""
        self.app.window.set_title(f"{self.map_path.stem}{mark} - {title}")

    @property
    def keys(self) -> ContextBinds:
        """Bindings of the map viewer."""
        return self.app.keybinds[self.controls]

    def mouse_tile(self) -> tuple[int, int]:
        """Tile under the mouse cursor.

        Returns:
            tuple[int, int]: Tile coordinate.

        """
        x, y = self.camera.screen_to_world(
            self.app.window.mouse_pos, self.app.screen
        )
        return math.floor(x / self.tile_size), math.floor(y / self.tile_size)

    @property
    def unsaved(self) -> bool:
        """Whether the map differs from what was loaded or last saved."""
        return self.editing and tilemap_to_json(self.tilemap) != self._saved

    def save(self) -> bool:
        """Write the map to disk, and say on screen how that went.

        Returns:
            bool: False if it could not be written.

        """
        try:
            save_tilemap(self.map_path, self.tilemap)
        except OSError as error:
            LOGGER.exception("Cannot save %s", self.map_path)
            self._notify(
                self._not_saved(error, self.map_path.name), error=True
            )
            return False
        self._saved = tilemap_to_json(self.tilemap)
        self.edited = False
        self._set_title()
        self._notify(tr("Saved {name}", name=self.map_path.name))
        LOGGER.info("Saved %s tiles to %s", len(self.tilemap), self.map_path)
        return True

    @staticmethod
    def _not_saved(error: OSError, name: str) -> str:
        """Say why a save failed, keeping the system's own words apart.

        Returns:
            str: The message; the operating system's text is quoted after a
            lead-in in the player's language.

        """
        reason = error.strerror or str(error)
        if reason == READ_ONLY_REASON:
            return tr(
                "Could not save {name}: the default map is read-only",
                name=name,
            )
        if isinstance(error, BackupError):
            return tr(
                "Could not save {name}: backup failed: {reason}",
                name=name,
                reason=reason,
            )
        return tr("Could not save {name}: {reason}", name=name, reason=reason)

    def _notify(self, text: str, *, error: bool = False) -> None:
        seconds = TOAST_ERROR_SECONDS if error else TOAST_SECONDS
        ticks = round(seconds * self.app.tick_rate)
        self.toast = Toast(text, error, ticks)

    @property
    def icon_size(self) -> int:
        """Size of a block picture in the interface.

        Returns:
            int: The tile size, enlarged by a whole factor at large GUI
            scales so the block is still drawn in whole pixels.

        """
        return self.tile_size * max(1, math.floor(self.app.ui.scale))

    def palette_grid(self) -> GridLayout:
        """Where the palette's blocks are on screen.

        Returns:
            GridLayout: The grid, docked to the right edge.

        """
        w, h = self.app.screen
        px = self.app.ui.px
        cell, gap = px(PALETTE_CELL), px(PALETTE_GAP)
        margin, pad = px(PALETTE_MARGIN), px(PALETTE_PADDING)
        label = px(PALETTE_LABEL)
        step = cell + gap
        width = PALETTE_COLUMNS * step - gap
        chrome = 2 * (margin + pad + label)
        return GridLayout(
            count=len(self.palette),
            columns=PALETTE_COLUMNS,
            visible_rows=max(int((h - chrome + gap) // step), 1),
            origin=(w - margin - pad - width, margin + pad + label),
            cell=cell,
            gap=gap,
        )

    def palette_panel(self) -> Rect:
        """Area the palette covers. Tiles under it cannot be edited.

        Returns:
            Rect: Screen rectangle.

        """
        area = self.palette_grid().area
        px = self.app.ui.px
        pad, label = px(PALETTE_PADDING), px(PALETTE_LABEL)
        return Rect(
            area.x - pad,
            area.y - label - pad,
            area.w + 2 * pad,
            area.h + 2 * (label + pad),
        )

    def over_palette(self, pos: tuple[float, float]) -> bool:
        """Whether a screen position is on the palette.

        Returns:
            bool: Always False when only viewing.

        """
        return self.editing and self.palette_panel().contains_point(*pos)

    def _select(self, index: int) -> None:
        """Pick a block of the palette and scroll it into view."""
        self.selected = index % len(self.palette)
        self.palette_scroll = self.palette_grid().scroll_to(
            self.selected, self.palette_scroll
        )

    def may_close(self) -> bool:
        """Whether the program may close. Asks first about unsaved changes.

        Returns:
            bool: False while the question is open.

        """
        if self._leaving or not self.unsaved:
            return True
        self.prompting = True
        self.focus.index = None
        # The window may be closed from the settings opened from here.
        self.app.switch(self)
        return False

    def on_escape(self) -> None:
        """Quit, or close the question about unsaved changes."""
        if self.prompting:
            self._answer("cancel")
        elif self.may_close():
            self.app.quit()

    def _answer(self, answer: str | None) -> None:
        """Handle a button of the unsaved changes question."""
        match answer:
            case "save" if self.save():
                self._leave()
            case "discard":
                self._leave()
            case "save" | "cancel":
                self.prompting = False
                self._await_release = True
            case _:
                pass

    def _leave(self) -> None:
        self._leaving = True
        self.app.quit()

    def layout(self) -> None:
        """Keep the palette in range and center the question."""
        self.palette_scroll = self.palette_grid().clamp_scroll(
            self.palette_scroll
        )
        app = self.app
        px = app.ui.px
        pad, gap = px(PANEL_PADDING), px(GAP)
        group = specs((id_, tr(label)) for id_, label in PROMPT_ENTRIES)
        width = group_width(app.text, group, app.ui)
        step = app.ui.button_height() + gap
        title = app.ui.font(PROMPT_TITLE_SIZE) + pad
        w, h = app.screen
        height = title + len(PROMPT_ENTRIES) * step - gap
        self.panel = Rect(
            (w - width) / 2 - pad,
            (h - height) / 2 - pad,
            width + 2 * pad,
            height + 2 * pad,
        )
        self.buttons = button_stack(
            group,
            app.text,
            app.ui,
            StackArea(
                self.panel.x + pad,
                self.panel.y + pad + title,
                width=width,
            ),
        )

    def on_action(self, action: Action) -> None:
        """Handle a pressed binding."""
        mouse = self.app.window.mouse_pos
        match action:
            case Action.ZOOM_IN:
                self.camera.zoom_at(ZOOM_STEP, mouse, self.app.screen)
            case Action.ZOOM_OUT:
                self.camera.zoom_at(1 / ZOOM_STEP, mouse, self.app.screen)
            case Action.RESET_CAMERA:
                self.camera = Camera.showing_top_left((0, 0), self.app.screen)
            case Action.SETTINGS:
                self.app.switch(SettingsScene(self.app, back=self))
            case Action.SAVE if self.editing:
                self.save()
            case Action.UNDO if self.editing:
                self._undo_stroke()
            case Action.NEXT_TILE if self.editing:
                self._select(self.selected + 1)
            case Action.PREVIOUS_TILE if self.editing:
                self._select(self.selected - 1)
            case _:
                pass

    def on_event(self, event: Event) -> None:
        """Handle input."""
        if (
            isinstance(event, KeyEvent)
            and event.pressed
            and event.key == keys.KEY_ESCAPE
        ):
            self.on_escape()
            return
        if self.prompting:
            if (
                isinstance(event, MouseButtonEvent)
                and event.pressed
                and event.button == keys.MOUSE_BUTTON_LEFT
            ):
                self._answer(hit_button(self.buttons, event.pos))
            else:
                # Enter with nothing focused picks the first: save.
                self._answer(self.focus.handle(event, self.buttons))
            return
        if self._on_palette_event(event):
            return
        action = self.keys.pressed(event)
        if action is not None:
            self.on_action(action)

    def _on_palette_event(self, event: Event) -> bool:
        """Scroll the palette, or pick a block from it.

        Returns:
            bool: Whether the event was meant for the palette.

        """
        match event:
            case ScrollEvent() if self.over_palette(self.app.window.mouse_pos):
                self._wheel -= event.dy
                rows = int(self._wheel)
                self._wheel -= rows
                self.palette_scroll = self.palette_grid().clamp_scroll(
                    self.palette_scroll + rows
                )
                return True
            case MouseButtonEvent(pressed=True) if self.over_palette(
                event.pos
            ):
                self._await_release = True
                if event.button == keys.MOUSE_BUTTON_LEFT:
                    index = self.palette_grid().cell_at(
                        event.pos, self.palette_scroll
                    )
                    if index is not None:
                        self.selected = index
                return True
            case _:
                return False

    def tick(self) -> None:
        """Pan the camera; when editing, place and remove tiles."""
        if self.toast is not None:
            self.toast.ticks -= 1
            if self.toast.ticks <= 0:
                self.toast = None
        if self.prompting:
            return
        window = self.app.window
        binds = self.keys
        dx = binds.is_held(Action.PAN_RIGHT, window) - binds.is_held(
            Action.PAN_LEFT, window
        )
        dy = binds.is_held(Action.PAN_DOWN, window) - binds.is_held(
            Action.PAN_UP, window
        )
        speed = PAN_SPEED / self.camera.zoom
        self.camera.pan(dx * speed, dy * speed)
        if not self.editing:
            return
        x, y = self.mouse_tile()
        place = binds.is_held(Action.PLACE_TILE, window)
        erase = binds.is_held(Action.ERASE_TILE, window)
        if not (place or erase) and self._stroke:
            self._undo.append(self._stroke)
            self._stroke = []
            del self._undo[:-UNDO_STROKES]
        if self._await_release:
            self._await_release = place or erase
        elif self.over_palette(window.mouse_pos):
            return
        elif place:
            block, variant = self.palette[self.selected]
            self._edit(x, y, block, variant)
        elif erase:
            self._edit(x, y, AIR, 0)

    def _undo_stroke(self) -> None:
        """Put back the tiles of the last stroke."""
        if self._stroke:
            self._undo.append(self._stroke)
            self._stroke = []
        if not self._undo:
            self._notify(tr("Nothing to undo"))
            return
        stroke = self._undo.pop()
        for x, y, block, variant in reversed(stroke):
            self.tilemap.set(x, y, block, variant)
        if not self.edited:
            # Undoing a saved stroke changes the map from what is on disk.
            self.edited = True
            self._set_title()
        self._notify(tr("Undone"))

    def _edit(self, x: int, y: int, block: int, variant: int) -> None:
        """Put a tile on the map, and note that the map changed if it did."""
        tilemap = self.tilemap
        if tilemap.get(x, y) == block and (
            block == AIR or tilemap.get_variant(x, y) == variant
        ):
            return
        self._stroke.append((
            x,
            y,
            tilemap.get(x, y),
            tilemap.get_variant(x, y),
        ))
        tilemap.set(x, y, block, variant)
        if not self.edited:
            self.edited = True
            self._set_title()

    def status_lines(self) -> list[str]:
        """Text shown in the corner.

        Returns:
            list[str]: Lines of text.

        """
        x, y = self.mouse_tile()
        settings = self.keys.slots(Action.SETTINGS)[0]
        tiles = len(self.tilemap)
        parts = [
            tr(
                "{x}, {y}  zoom {zoom}  {tiles} tile"
                if tiles == 1
                else "{x}, {y}  zoom {zoom}  {tiles} tiles",
                x=x,
                y=y,
                zoom=f"{self.camera.zoom:.2f}",
                tiles=tiles,
            )
        ]
        if self.editing:
            if (name := self._hovered_name()) is not None:
                parts.append(name)
            if self.edited:
                parts.append(tr(PROMPT_TITLE))
            save = self.keys.slots(Action.SAVE)[0]
            if save:
                parts.append(tr("{key}: save", key=save.label))
        if settings:
            parts.append(tr("{key}: controls", key=settings.label))
        parts.append(tr("Esc: quit"))
        return self._wrapped(parts)

    def _hovered_name(self) -> str | None:
        """Name of the block under the mouse cursor.

        Returns:
            str | None: None over air, the palette and the question.

        """
        if self.prompting or self.over_palette(self.app.window.mouse_pos):
            return None
        x, y = self.mouse_tile()
        block = self.tilemap.get(x, y)
        if block == AIR:
            return None
        return self._name(block, self.tilemap.get_variant(x, y))

    def _wrapped(self, parts: list[str]) -> list[str]:
        """Put the parts of the status text on as few lines as fit.

        The text stays clear of the palette. A part wider than the room
        left is first split where it has a double space (the position, zoom
        and tile count), and only then cut with an ellipsis.

        Returns:
            list[str]: Lines of text.

        """
        app = self.app
        size = app.ui.font(STATUS_SIZE)
        margin = app.ui.px(STATUS_MARGIN)
        room = app.screen[0] - margin
        if self.editing:
            room = self.palette_panel().x - margin
        room = max(room - margin, 1)
        lines: list[str] = []
        for part in (p for text in parts for p in text.split("  ")):
            joined = f"{lines[-1]}  {part}" if lines else part
            if lines and app.text.measure(joined, size)[0] <= room:
                lines[-1] = joined
            else:
                lines.append(app.text.fit(part, size, room))
        return lines

    def _selected_region(self) -> Region:
        block, variant = self.palette[self.selected]
        return self.app.assets.blocks[block][variant]

    def draw_backdrop(self) -> None:
        """Draw the map without the editing overlays."""
        app = self.app
        app.clear(BACKGROUND)
        app.batch.begin(
            app.screen, self.camera.offset(app.screen), self.camera.zoom
        )
        self.tiles.draw(
            app.batch,
            self.tilemap,
            self.camera.view(app.screen),
            breakage=False,
        )

    def render(self) -> None:
        """Draw the map, and what editing needs."""
        app = self.app
        self.draw_backdrop()
        if (
            self.editing
            and not self.prompting
            and not self.over_palette(app.window.mouse_pos)
        ):
            self._draw_ghost()

        app.batch.begin(app.screen)
        px = app.ui.px
        color = rgba(app.ui.color("text"))
        size, margin = app.ui.font(STATUS_SIZE), px(STATUS_MARGIN)
        y = app.screen[1] - margin
        for line in reversed(self.status_lines()):
            _, h = app.text.measure(line, size)
            y -= h
            app.text.draw(
                app.batch, line, (margin, y), TextStyle(size=size, color=color)
            )
        if self.editing:
            self._draw_selected()
            self._draw_palette()
        if self.prompting:
            self._draw_prompt()
        self._draw_toast()
        app.draw_cursor()

    def _block_name(self, index: int) -> str:
        """Name of a palette entry, numbered if the block has variants.

        Returns:
            str: The name.

        """
        return self._name(*self.palette[index])

    def _name(self, block_id: int, variant: int) -> str:
        """Name of a block, numbered if it has variants.

        Returns:
            str: The name, as words: `Oak Log` for the block `oak_log`.

        """
        block = self.app.content.blocks.get(block_id)
        if block is None:
            return "?"
        name = tr(block.name.replace("_", " ").title())
        if len(block.spec.textures) > 1:
            return f"{name} {variant + 1}"
        return name

    def _draw_palette(self) -> None:
        """Draw the grid of blocks, naming the hovered or selected one."""
        app = self.app
        grid = self.palette_grid()
        panel = self.palette_panel()
        draw_panel(app.batch, panel, app.ui)
        mouse = app.window.mouse_pos
        hovered = (
            None
            if self.prompting
            else grid.cell_at(mouse, self.palette_scroll)
        )
        for index in grid.visible(self.palette_scroll):
            self._draw_cell(
                index,
                grid.cell_rect(index, self.palette_scroll),
                hovered=index == hovered,
            )
        if grid.max_scroll:
            self._draw_scrollbar(grid)

        px = app.ui.px
        color = rgba(app.ui.color("text"))
        middle = panel.center[0]
        edge = px(PALETTE_PADDING) + px(PALETTE_LABEL) / 2
        name = self._block_name(self.selected if hovered is None else hovered)
        for text, y in (
            (tr("Blocks"), panel.top + edge),
            (name, panel.bottom - edge),
        ):
            app.text.draw(
                app.batch,
                text,
                (middle, y),
                TextStyle(
                    app.ui.font(PALETTE_TEXT_SIZE), color, Anchor.CENTER
                ),
            )

    def _draw_cell(self, index: int, cell: Rect, *, hovered: bool) -> None:
        """Draw one block of the palette."""
        app = self.app
        style = app.ui.button
        px = app.ui.px
        box = (cell.x, cell.y, cell.w, cell.h)
        fill = "button_hover" if hovered else "button_inner"
        radius = px(style.border_radius)
        app.batch.shape(box, rgba(app.ui.color(fill)), radius=radius)
        selected = index == self.selected
        app.batch.shape(
            box,
            rgba(app.ui.color("accent" if selected else "button_border")),
            radius=radius,
            border=px(
                style.border_width if selected else style.border_width / 2
            ),
        )
        block, variant = self.palette[index]
        size = self.icon_size
        x, y = cell.center
        app.batch.sprite(
            app.assets.atlas,
            (round(x - size / 2), round(y - size / 2), size, size),
            app.assets.blocks[block][variant],
        )

    def _draw_scrollbar(self, grid: GridLayout) -> None:
        """Show which part of the palette is visible."""
        app = self.app
        px = app.ui.px
        area = grid.area
        bar = px(PALETTE_SCROLLBAR)
        x = area.right + (px(PALETTE_PADDING) - bar) / 2
        height = area.h * grid.visible_rows / grid.rows
        top = area.y + area.h * self.palette_scroll / grid.rows
        for y, h, color in (
            (area.y, area.h, "button_inner"),
            (top, height, "accent"),
        ):
            app.batch.shape(
                (x, y, bar, h),
                rgba(app.ui.color(color)),
                radius=bar / 2,
            )

    def _draw_toast(self) -> None:
        """Show the latest message at the top of the window."""
        toast = self.toast
        if toast is None:
            return
        app = self.app
        px = app.ui.px
        size = app.ui.font(TOAST_TEXT_SIZE)
        w, h = app.text.measure(toast.text, size)
        width = w + 2 * px(TOAST_PADDING)
        height = h + 2 * px(TOAST_PADDING)
        # Centered in the room left of the palette, when it fits there.
        room = self.palette_panel().x if self.editing else app.screen[0]
        x = max((room - width) / 2, 0)
        rect = Rect(x, px(TOAST_TOP), width, height)
        draw_panel(app.batch, rect, app.ui)
        edge = ERROR_COLOR if toast.error else app.ui.color("accent")
        app.batch.shape(
            (rect.x, rect.y, rect.w, rect.h),
            rgba(edge),
            radius=px(app.ui.button.border_radius),
            border=px(app.ui.button.border_width),
        )
        app.text.draw(
            app.batch,
            toast.text,
            rect.center,
            TextStyle(size, rgba(app.ui.color("text")), Anchor.CENTER),
        )

    def _draw_prompt(self) -> None:
        """Ask what to do with unsaved changes."""
        app = self.app
        draw_panel(app.batch, self.panel, app.ui)
        app.text.draw(
            app.batch,
            tr(PROMPT_TITLE),
            (
                app.screen[0] / 2,
                self.panel.y
                + app.ui.px(PANEL_PADDING)
                + app.ui.font(PROMPT_TITLE_SIZE) / 2,
            ),
            TextStyle(
                app.ui.font(PROMPT_TITLE_SIZE),
                rgba(app.ui.color("text")),
                Anchor.CENTER,
            ),
        )
        mouse = app.window.mouse_pos
        focused = self.focus.focused(self.buttons)
        for button in self.buttons:
            button.draw(
                app.batch,
                app.text,
                app.ui,
                mouse,
                focused=button.id == focused,
            )

    def _draw_ghost(self) -> None:
        """Ghost of the selected tile under the cursor, in world space."""
        x, y = self.mouse_tile()
        size = self.tile_size
        self.app.batch.sprite(
            self.app.assets.atlas,
            (x * size, y * size, size, size),
            self._selected_region(),
            (1.0, 1.0, 1.0, 0.5),
        )

    def _draw_selected(self) -> None:
        """Preview of the selected tile in the corner."""
        app = self.app
        size = self.icon_size
        pad = size // 2
        app.batch.sprite(
            app.assets.atlas, (pad, pad, size, size), self._selected_region()
        )
        app.text.draw(
            app.batch,
            self._block_name(self.selected),
            (pad * 2 + size, pad + size / 4),
            TextStyle(
                size=app.ui.font(SELECTED_SIZE),
                color=rgba(app.ui.color("text")),
            ),
        )
