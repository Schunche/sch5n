# Copyright (c) 2026 Schunche
"""The world map: the land a player has explored, on the whole screen.

The map is drawn at a whole number of screen pixels per tile, so it stays
crisp. It can be dragged and zoomed, shows players, the spawn, the bed and
the last death, and takes pings and waypoints.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from sch5n.client import keys
from sch5n.client.hints import readable
from sch5n.client.keybinds import Action, Context
from sch5n.client.nicknames import Nicknames
from sch5n.client.player_colors import player_color
from sch5n.client.render.atlas import create_texture
from sch5n.client.render.batch import rgba
from sch5n.client.render.minimap import block_colors
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.signbox import SignBox
from sch5n.client.touch_map import (
    HOLD_SLOP,
    LABELS,
    LongPress,
    MapButton,
    MapButtons,
)
from sch5n.client.ui import wrap_to_width
from sch5n.client.window import (
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ScrollEvent,
)
from sch5n.game.worldmap import (
    MAX_WAYPOINT_NAME,
    PING_SECONDS,
    Waypoint,
)
from sch5n.i18n import tr
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    import moderngl

    from sch5n.client.app import App
    from sch5n.client.render.batch import RGBA, SpriteBatch
    from sch5n.client.render.text import TextRenderer
    from sch5n.client.window import Event
    from sch5n.game.worldmap import Explored
    from sch5n.net.client import ClientSession, ClientWorld, MapPingMark
    from sch5n.world.tilemap import TileMap

type Area = tuple[int, int, int, int]
type Point = tuple[float, float]

MIN_SCALE = 1
MAX_SCALE = 16
"""Screen pixels per tile: the map zooms through every whole number."""
DEFAULT_SCALE = 4
DRAG_SLOP = 4.0
"""Pixels the mouse may move between press and release for a click."""
HIT_RADIUS = 12.0
"""Pixels around a waypoint that count as pointing at it."""
FINGER_RADIUS = 28.0
"""The same for a finger, which is wider than a mouse pointer."""
MARGIN_TILES = 24
"""Tiles drawn beyond the screen, at least, so small drags need no new
picture."""
MARGIN_SHARE = 4
"""The margin is also this fraction of the tiles across the screen."""
REFRESH_FRAMES = 30
"""Frames until the picture is made again, to follow changes."""
OFFSCREEN = 64
"""Pixels beyond the screen up to which markers are still drawn."""
EDGE_MARGIN = 28
"""Pixels between a ping's arrow and the edge of the screen."""

UNSEEN = (10, 14, 24, 255)
SKY = (112, 164, 226, 255)
CAVE = (42, 36, 50, 255)
"""Colors of land never seen, of open sky and of empty space behind a wall."""
SPAWN_COLOR = (110, 220, 120)
BED_COLOR = (240, 130, 170)
DEATH_COLOR = (230, 70, 70)
RALLY_COLOR = (70, 200, 220)
WAYPOINT_COLOR = (90, 210, 240)
SELF_COLOR = (250, 240, 120)
PING_COLOR = (255, 214, 64)
OUTLINE = (0, 0, 0)
LABEL_SIZE = 16
HINT_SIZE = 16
DOT = 5.0
"""Radius in pixels of a marker."""
PULSE_SECONDS = 1.2
"""Seconds a ping's ring takes to grow."""
FADE_SECONDS = 1.5
"""Seconds a ping takes to fade out at the end."""
RING_GROWTH = 22.0
"""Pixels a ping's ring grows by."""
HINT_PAD = 8
HINT_GAP = "   "
"""Between the items of the key hint line: wider than a word space."""
WAYPOINT_TITLE = "Name the waypoint (Enter to save, Esc to cancel)"


def clamp_to_screen(
    point: Point, screen: tuple[float, float], margin: float
) -> tuple[Point, bool]:
    """Pull a point inside the screen, to point at what is off it.

    Returns:
        tuple[Point, bool]: The point, kept `margin` pixels from the edges,
        and whether it had to move.

    """
    x = min(max(point[0], margin), screen[0] - margin)
    y = min(max(point[1], margin), screen[1] - margin)
    return (x, y), (x, y) != point


MARKER_WIDTH = 120.0
"""Width of the room an edge marker and its name take."""


def clear_of(
    point: Point, screen: tuple[float, float], keep_out: Sequence[Rect]
) -> Point:
    """Slide an edge marker along its edge until it is off every area.

    Args:
        point: Where the marker sits, on an edge of the screen.
        screen: Window size.
        keep_out: Areas of the HUD that must stay uncovered.

    Returns:
        Point: The marker's place, which is `point` if nothing is in the way.

    """
    x, y = point
    on_side = x in {EDGE_MARGIN, screen[0] - EDGE_MARGIN}
    for _ in range(len(keep_out) + 1):
        box = Rect(
            x - MARKER_WIDTH / 2,
            y - EDGE_MARGIN,
            MARKER_WIDTH,
            2 * EDGE_MARGIN,
        )
        hit = next((r for r in keep_out if r.collides(box)), None)
        if hit is None:
            break
        if on_side:
            y = hit.bottom + EDGE_MARGIN
            if y > screen[1] - EDGE_MARGIN:
                y = hit.y - EDGE_MARGIN
        else:
            x = hit.x - MARKER_WIDTH / 2
            if x < EDGE_MARGIN:
                x = hit.right + MARKER_WIDTH / 2
    return (
        min(max(x, EDGE_MARGIN), screen[0] - EDGE_MARGIN),
        min(max(y, EDGE_MARGIN), screen[1] - EDGE_MARGIN),
    )


def wrap_hint(
    text: TextRenderer, hint: str, size: int, width: float
) -> list[str]:
    """Break the key hint into lines, between its items, keeping the gaps.

    Returns:
        list[str]: At least one line; an item wider than a line is wrapped
        on its own.

    """
    lines: list[str] = []
    current = ""
    for item in hint.split(HINT_GAP):
        joined = f"{current}{HINT_GAP}{item}" if current else item
        if not current or text.measure(joined, size)[0] <= width:
            current = joined
            continue
        lines.append(current)
        current = item
    lines.append(current)
    return [
        part
        for line in lines
        for part in (
            [line]
            if text.measure(line, size)[0] <= width
            else wrap_to_width(text, line, size, width)
        )
    ]


class MapView:
    """Which part of the world the map shows, and how big.

    Positions are in tiles. Every tile is `scale` screen pixels, and the
    picture is moved by whole pixels, so it never blurs.
    """

    __slots__ = ("center_x", "center_y", "scale")

    def __init__(
        self, center: Point = (0.0, 0.0), scale: int = DEFAULT_SCALE
    ) -> None:
        """Look at the tile position `center`."""
        self.center_x, self.center_y = center
        self.scale = min(max(scale, MIN_SCALE), MAX_SCALE)

    def origin(self, screen: tuple[float, float]) -> tuple[int, int]:
        """Find the world, in screen pixels, at the top left of the screen.

        Returns:
            tuple[int, int]: Whole pixels; a tile `t` is drawn at
            `t * scale - origin`.

        """
        return (
            round(self.center_x * self.scale) - int(screen[0]) // 2,
            round(self.center_y * self.scale) - int(screen[1]) // 2,
        )

    def to_screen(self, tile: Point, screen: tuple[float, float]) -> Point:
        """Find where a tile position is on the screen.

        Returns:
            Point: Screen pixels.

        """
        ox, oy = self.origin(screen)
        return (tile[0] * self.scale - ox, tile[1] * self.scale - oy)

    def to_tile(self, pos: Point, screen: tuple[float, float]) -> Point:
        """Find the tile position under a screen position.

        Returns:
            Point: Tiles, fractional.

        """
        ox, oy = self.origin(screen)
        return ((pos[0] + ox) / self.scale, (pos[1] + oy) / self.scale)

    def visible(self, screen: tuple[float, float]) -> Area:
        """Find the tiles on the screen, partly shown ones included.

        Returns:
            Area: Left, top, right and bottom (exclusive) tile.

        """
        ox, oy = self.origin(screen)
        return (
            math.floor(ox / self.scale),
            math.floor(oy / self.scale),
            math.ceil((ox + screen[0]) / self.scale),
            math.ceil((oy + screen[1]) / self.scale),
        )

    def pan(self, dx: float, dy: float) -> None:
        """Drag the map by screen pixels."""
        self.center_x -= dx / self.scale
        self.center_y -= dy / self.scale

    def zoom(
        self, steps: int, pivot: Point, screen: tuple[float, float]
    ) -> None:
        """Zoom by whole steps, keeping the tile under `pivot` in place."""
        scale = min(max(self.scale + steps, MIN_SCALE), MAX_SCALE)
        if scale == self.scale:
            return
        tile = self.to_tile(pivot, screen)
        self.scale = scale
        self.center_x = tile[0] - (pivot[0] - int(screen[0]) // 2) / scale
        self.center_y = tile[1] - (pivot[1] - int(screen[1]) // 2) / scale

    def center_on(self, tile: Point) -> None:
        """Look at a tile position."""
        self.center_x, self.center_y = tile


def _covers(outer: Area, inner: Area) -> bool:
    """Tell whether one area of tiles holds another.

    Returns:
        bool: `True` if `outer` covers all of `inner`.

    """
    return (
        outer[0] <= inner[0]
        and outer[1] <= inner[1]
        and outer[2] >= inner[2]
        and outer[3] >= inner[3]
    )


def map_pixels(
    tilemap: TileMap,
    explored: Explored,
    colors: np.ndarray,
    area: Area,
) -> np.ndarray:
    """Color the tiles of an area: what is known, and dark where it is not.

    Returns:
        np.ndarray: `(height, width, 4)` uint8 RGBA, the top row first.

    """
    x0, y0, x1, y1 = area
    ids = tilemap.region(x0, y0, x1, y1)
    known = len(colors)
    # One lookup colors every tile: the block colors, then sky, cave and
    # the dark of the unexplored, picked by index. Whole colors are moved as
    # one 32 bit number, which is several times quicker than painting the
    # tiles of each kind over a picture of a few million tiles.
    table = np.ascontiguousarray(
        np.vstack((colors, np.array((SKY, CAVE, UNSEEN), dtype=np.uint8)))
    )
    index = np.minimum(ids, known - 1).astype(np.intp)
    empty = ids == 0
    index[empty] = known
    index[empty & (tilemap.wall_region(x0, y0, x1, y1) > 0)] = known + 1
    index[~explored.region(x0, y0, x1, y1)] = known + 2
    packed = table.view(np.uint32).reshape(-1)
    pixels: np.ndarray = (
        packed[index].view(np.uint8).reshape((*index.shape, 4))
    )
    return pixels


class MapLayer:
    """The land of the map as one texture a little larger than the screen."""

    def __init__(self, ctx: moderngl.Context, colors: np.ndarray) -> None:
        """Keep the context and the block colors."""
        self.ctx = ctx
        self.colors = colors
        self.texture: moderngl.Texture | None = None
        self.area: Area | None = None
        """Tiles the texture shows."""
        self.age = 0
        """Frames since it was made."""

    def update(
        self, tilemap: TileMap, explored: Explored, visible: Area
    ) -> Area:
        """Make the picture again if the screen left it or it is stale.

        Returns:
            Area: The tiles the picture shows, which cover `visible`.

        """
        area = self.area
        self.age += 1
        if (
            area is not None
            and self.texture is not None
            and self.age < REFRESH_FRAMES
            and _covers(area, visible)
        ):
            return area
        margin = max(
            MARGIN_TILES,
            (visible[2] - visible[0]) // MARGIN_SHARE,
            (visible[3] - visible[1]) // MARGIN_SHARE,
        )
        area = (
            visible[0] - margin,
            visible[1] - margin,
            visible[2] + margin,
            visible[3] + margin,
        )
        pixels = map_pixels(tilemap, explored, self.colors, area)
        data = np.ascontiguousarray(pixels)
        if self.texture is not None and self.texture.size == (
            data.shape[1],
            data.shape[0],
        ):
            self.texture.write(data.tobytes())
        else:
            self.release()
            self.texture = create_texture(self.ctx, data)
        self.area = area
        self.age = 0
        return area

    def draw(
        self, batch: SpriteBatch, view: MapView, screen: tuple[float, float]
    ) -> None:
        """Queue the picture, at whole pixels."""
        if self.texture is None or self.area is None:
            return
        ox, oy = view.origin(screen)
        scale = view.scale
        left, top, right, bottom = self.area
        batch.sprite(
            self.texture,
            (
                left * scale - ox,
                top * scale - oy,
                (right - left) * scale,
                (bottom - top) * scale,
            ),
        )

    def release(self) -> None:
        """Free the texture."""
        if self.texture is not None:
            self.texture.release()
            self.texture = None
        self.area = None


def _draw_dot(
    batch: SpriteBatch, at: Point, color: tuple[int, int, int], r: float
) -> None:
    """Queue a round marker with a dark rim."""
    x, y = at
    batch.shape(
        (x - r - 1, y - r - 1, 2 * r + 2, 2 * r + 2),
        rgba(OUTLINE, 0.8),
        radius=r + 1,
        pixel=0,
    )
    batch.shape((x - r, y - r, 2 * r, 2 * r), rgba(color), radius=r, pixel=0)


def _draw_cross(
    batch: SpriteBatch, at: Point, color: tuple[int, int, int], r: float
) -> None:
    """Queue an X marker, built of small squares along both diagonals."""
    step = max(2.0, r / 2)
    for i in range(-2, 3):
        for sign in (-1, 1):
            x, y = at[0] + i * step, at[1] + sign * i * step
            batch.shape(
                (x - step / 2 - 1, y - step / 2 - 1, step + 2, step + 2),
                rgba(OUTLINE, 0.8),
                pixel=0,
            )
    for i in range(-2, 3):
        for sign in (-1, 1):
            x, y = at[0] + i * step, at[1] + sign * i * step
            batch.shape(
                (x - step / 2, y - step / 2, step, step), rgba(color), pixel=0
            )


def _draw_diamond(
    batch: SpriteBatch, at: Point, color: tuple[int, int, int], r: float
) -> None:
    """Queue a diamond marker, built of rows of small squares."""
    step = max(2.0, r / 2)
    rows = (1, 3, 5, 3, 1)
    for grow, fill in ((1.0, OUTLINE), (0.0, color)):
        for row, count in enumerate(rows):
            width = count * step + 2 * grow
            batch.shape(
                (
                    at[0] - width / 2,
                    at[1] + (row - 2) * step - step / 2 - grow,
                    width,
                    step + 2 * grow,
                ),
                rgba(fill, 0.8 if grow else 1.0),
                pixel=0,
            )


@dataclass(slots=True)
class _Drag:
    """A left button press that may become a drag or a click."""

    start: Point
    last: Point
    moved: bool = False


SIGNS = {"Equal": "+", "Minus": "-"}
"""Keys the hint writes as the sign on them, for the zoom keys."""


class WorldMap:
    """The full screen map of a game: state, input and drawing."""

    def __init__(
        self, app: App, session: ClientSession, world: ClientWorld
    ) -> None:
        """Start closed, for the game of `session`."""
        self.app = app
        self.session = session
        self.world = world
        self.nicknames = Nicknames()
        """The viewer's Steam nicknames for the players, shown in place of
        their names."""
        self.open = False
        self.view = MapView()
        self.layer: MapLayer | None = None
        self._generation = 0
        self._drag: _Drag | None = None
        self.buttons = MapButtons()
        """The buttons of a touch screen: zoom, recenter and close."""
        self._laid: tuple[object, ...] = ()
        self._hold = LongPress()
        """A finger resting on the map, which names a waypoint."""
        self.clock = time.monotonic
        self._named: list[Rect] = []
        """Where the names of the markers drawn so far stand, so a marker on
        the same spot puts its name below."""
        self.box = SignBox(WAYPOINT_TITLE, MAX_WAYPOINT_NAME)
        """The text field that names a new waypoint."""

    @property
    def _tile_size(self) -> int:
        return self.app.content.game.tile_size

    @property
    def _touch(self) -> bool:
        """Whether a finger works the map: the buttons and the long press."""
        return self.app.touch.enabled

    def own_tile(self) -> Point:
        """Find where the own player is.

        Returns:
            Point: Tile position, the world's origin before the player
            appears.

        """
        player = self.world.player
        if player is None:
            return (0.0, 0.0)
        x, y = player.body.center
        return (x / self._tile_size, y / self._tile_size)

    def show(self) -> None:
        """Open the map, centered on the own player."""
        if not self.open:
            self.app.audio.play("map_open", self.app.settings)
        self.open = True
        self._stop_fingers()
        self.box.tile = None
        self.view.center_on(self.own_tile())

    def hide(self) -> None:
        """Close the map."""
        if self.open:
            self.app.audio.play("map_close", self.app.settings)
        self.open = False
        self._stop_fingers()
        self.box.tile = None

    def _stop_fingers(self) -> None:
        """Forget the finger or mouse button that is down."""
        self._drag = None
        self.buttons.down = None
        self._hold.end()

    def release(self) -> None:
        """Free the texture."""
        if self.layer is not None:
            self.layer.release()
            self.layer = None

    def _screen(self) -> tuple[float, float]:
        return self.app.screen

    def _tile_at(self, pos: Point) -> tuple[int, int]:
        x, y = self.view.to_tile(pos, self._screen())
        return (math.floor(x), math.floor(y))

    def _waypoint_at(self, pos: Point) -> Waypoint | None:
        """Find the waypoint under a screen position.

        Returns:
            Waypoint | None: The nearest one within reach of the mouse.

        """
        best: tuple[float, Waypoint] | None = None
        reach = FINGER_RADIUS if self._touch else HIT_RADIUS
        for waypoint in self.world.inventory.waypoints:
            x, y = self.view.to_screen(
                (waypoint.x + 0.5, waypoint.y + 0.5), self._screen()
            )
            distance = math.hypot(x - pos[0], y - pos[1])
            if distance <= reach and (best is None or distance < best[0]):
                best = (distance, waypoint)
        return None if best is None else best[1]

    def on_event(self, event: Event) -> None:
        """Handle input while the map is open.

        Everything is used up here: nothing reaches the world behind.
        """
        if self.box.open:
            self._on_name_event(event)
            return
        match event:
            case KeyEvent(key=keys.KEY_ESCAPE) if event.pressed:
                self.hide()
            case ScrollEvent(dy=dy) if dy:
                steps = 1 if dy > 0 else -1
                self.view.zoom(
                    steps, self.app.window.mouse_pos, self._screen()
                )
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT):
                self._on_left(event)
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_RIGHT) if (
                event.pressed
            ):
                self._on_right(event.pos)
            case MouseMoveEvent(pos=pos):
                self._on_move(pos)
            case _:
                self._on_action(self.app.keybinds[Context.GAME].pressed(event))

    def _on_name_event(self, event: Event) -> None:
        window = self.app.window
        done = self.box.handle(
            self.box.keyed(event),
            lambda: window.clipboard,
            lambda value: setattr(window, "clipboard", value),
        )
        if done is not None:
            (x, y), name = done
            self.session.set_waypoint(x, y, name)
            self.app.audio.play("waypoint", self.app.settings)

    def _on_left(self, event: MouseButtonEvent) -> None:
        """Start a drag on press.

        On release, a click that did not move places a ping, unless it was
        a finger held long enough to name a waypoint. A finger on a button
        presses it instead, when it lets go on it.
        """
        if event.pressed:
            if self._touch and self.buttons.press(event.pos):
                return
            self._drag = _Drag(event.pos, event.pos)
            if self._touch:
                self._hold.begin(event.pos, self.clock())
            return
        button = self.buttons.release(event.pos)
        if button is not None:
            self._use(button)
            return
        held = self._hold.end()
        drag, self._drag = self._drag, None
        if drag is not None and not drag.moved and not held:
            self._ping(event.pos)

    def _use(self, button: MapButton) -> None:
        """Do what a button of the touch screen does."""
        screen = self._screen()
        center = (screen[0] / 2, screen[1] / 2)
        match button:
            case MapButton.ZOOM_IN:
                self.view.zoom(1, center, screen)
            case MapButton.ZOOM_OUT:
                self.view.zoom(-1, center, screen)
            case MapButton.CENTER:
                self.view.center_on(self.own_tile())
            case MapButton.CLOSE:
                self.hide()

    def _on_move(self, pos: Point) -> None:
        slop = HOLD_SLOP if self._touch else DRAG_SLOP
        self._hold.moved(pos, slop)
        drag = self._drag
        if drag is None:
            return
        if not drag.moved and (
            math.hypot(pos[0] - drag.start[0], pos[1] - drag.start[1]) > slop
        ):
            drag.moved = True
        if drag.moved:
            self.view.pan(pos[0] - drag.last[0], pos[1] - drag.last[1])
        drag.last = pos

    def _on_right(self, pos: Point) -> None:
        """Take off the waypoint under the mouse, or start naming a new one."""
        existing = self._waypoint_at(pos)
        if existing is not None:
            self.session.remove_waypoint(existing.x, existing.y)
        else:
            self.box.start(self._tile_at(pos))

    def _ping(self, pos: Point) -> None:
        x, y = self._tile_at(pos)
        self.session.ping_map(x, y)

    def _on_action(self, action: Action | None) -> None:
        mouse = self.app.window.mouse_pos
        match action:
            case Action.WORLD_MAP:
                self.hide()
            case Action.MAP_RECENTER:
                self.view.center_on(self.own_tile())
            case Action.MAP_PING:
                self._ping(mouse)
            case Action.ZOOM_IN | Action.ZOOM_OUT:
                self.view.zoom(
                    1 if action is Action.ZOOM_IN else -1,
                    mouse,
                    self._screen(),
                )
            case _:
                pass

    def _hint_line(self) -> str:
        binds = self.app.keybinds[Context.GAME]

        def name(action: Action) -> str:
            first = next((b for b in binds.slots(action) if b), None)
            if first is None:
                return tr("unbound")
            return SIGNS.get(first.label) or readable(first.label)

        return tr(
            "Drag: move   Wheel, {zoom_in} or {zoom_out}: zoom   "
            "Left click or {ping}: ping   "
            "Right click: waypoint (on one: remove)   "
            "{recenter}: recenter   {close} or Esc: close",
            zoom_in=name(Action.ZOOM_IN),
            zoom_out=name(Action.ZOOM_OUT),
            ping=name(Action.MAP_PING),
            recenter=name(Action.MAP_RECENTER),
            close=name(Action.WORLD_MAP),
        )

    def _layer(self) -> MapLayer:
        app = self.app
        if (
            self.layer is not None
            and self._generation != app.assets.generation
        ):
            self.release()
        if self.layer is None:
            self._generation = app.assets.generation
            self.layer = MapLayer(
                app.ctx,
                block_colors(
                    app.content.blocks,
                    app.assets.textures,
                    app.assets.colorkey,
                ),
            )
        return self.layer

    def _label(
        self,
        text: str,
        at: Point,
        color: RGBA,
        anchor: Anchor = Anchor.BOTTOM_CENTER,
    ) -> None:
        app = self.app
        if anchor in {Anchor.BOTTOM_CENTER, Anchor.TOP_CENTER}:
            # A name by a marker at the edge of the window stays readable.
            half = app.text.measure(text, LABEL_SIZE)[0] / 2
            width = self._screen()[0]
            if 2 * half < width:
                at = (min(max(at[0], half), width - half), at[1])
        app.text.draw_shadowed(
            app.batch,
            text,
            at,
            TextStyle(size=LABEL_SIZE, color=color, anchor=anchor),
        )

    def _marker(
        self,
        tile: tuple[int, int],
        color: tuple[int, int, int],
        label: str,
        radius: float = DOT,
        icon: Callable[[SpriteBatch, Point, tuple[int, int, int], float], None]
        | None = None,
    ) -> None:
        """Queue a marker on a tile, with its name below.

        Players and pings put theirs above, so the two do not overlap. The
        marker is a dot unless `icon` draws something else.
        """
        screen = self._screen()
        at = self.view.to_screen((tile[0] + 0.5, tile[1] + 0.5), screen)
        if not (
            -OFFSCREEN <= at[0] <= screen[0] + OFFSCREEN
            and -OFFSCREEN <= at[1] <= screen[1] + OFFSCREEN
        ):
            return
        (icon or _draw_dot)(self.app.batch, at, color, radius)
        width, height = self.app.text.measure(label, LABEL_SIZE)
        top = at[1] + radius + 2
        # Markers on one spot (a bed by the spawn) stack their names.
        while any(
            top < taken.bottom
            and top + height > taken.y
            and abs(at[0] - taken.x - taken.w / 2) < (width + taken.w) / 2
            for taken in self._named
        ):
            top += height
        self._named.append(Rect(at[0] - width / 2, top, width, height))
        self._label(label, (at[0], top), rgba(color), Anchor.TOP_CENTER)

    def _draw_marks(self) -> None:
        """Queue the spawn, bed, rally banner, last death and waypoints."""
        inventory = self.world.inventory
        self._named.clear()
        if self.session.spawn is not None:
            self._marker(self.session.spawn, SPAWN_COLOR, tr("Spawn"))
        if inventory.home is not None:
            self._marker(inventory.home, BED_COLOR, tr("Bed"))
        if self.world.rally is not None:
            self._marker(
                self.world.rally,
                RALLY_COLOR,
                tr("Rally"),
                DOT + 1,
                icon=_draw_diamond,
            )
        if inventory.death is not None:
            self._marker(
                inventory.death,
                DEATH_COLOR,
                tr("Death"),
                DOT,
                icon=_draw_cross,
            )
        mouse = self.app.window.mouse_pos
        hovered = None if self.box.open else self._waypoint_at(mouse)
        for waypoint in inventory.waypoints:
            self._marker(
                waypoint.tile,
                WAYPOINT_COLOR,
                waypoint.name,
                DOT + 2 if waypoint == hovered else DOT - 1,
            )

    def _draw_players(self) -> None:
        """Queue every player, with a name tag."""
        size = self._tile_size
        screen = self._screen()
        for player_id, player in self.world.players.items():
            local = player_id == self.world.local_id
            x, y = player.body.center
            at = self.view.to_screen((x / size, y / size), screen)
            radius = DOT + 1 if local else DOT
            color = SELF_COLOR if local else player_color(player.name)
            _draw_dot(self.app.batch, at, color, radius)
            if player.name:
                self._label(
                    self.nicknames.shown(player.name),
                    (at[0], at[1] - radius - 3),
                    rgba(color),
                )

    def live_pings(self) -> list[tuple[MapPingMark, float]]:
        """Find the pings still showing.

        Returns:
            list[tuple[MapPingMark, float]]: Each with its age in seconds.

        """
        rate = self.app.tick_rate
        shown = [
            (ping, (self.world.ticks - ping.tick) / rate)
            for ping in self.session.map_pings
        ]
        return [(ping, age) for ping, age in shown if 0 <= age < PING_SECONDS]

    def draw_ping(
        self, at: Point, ping: MapPingMark, age: float, *, edge: bool = False
    ) -> None:
        """Queue one ping: a growing ring, a dot and the pinger's name."""
        batch = self.app.batch
        fade = min(1.0, (PING_SECONDS - age) / FADE_SECONDS)
        pulse = (age / PULSE_SECONDS) % 1.0
        if not edge:
            r = DOT + RING_GROWTH * pulse
            batch.shape(
                (at[0] - r, at[1] - r, 2 * r, 2 * r),
                rgba(PING_COLOR, fade * (1.0 - pulse)),
                radius=r,
                border=2,
                pixel=0,
            )
        _draw_dot(batch, at, PING_COLOR, DOT)
        name = (
            tr("{name} pinged", name=self.nicknames.shown(ping.sender))
            if ping.sender
            else tr("Ping")
        )
        self._label(
            name,
            (at[0], at[1] - DOT - RING_GROWTH * 0.4),
            rgba(PING_COLOR, fade),
        )

    def _draw_pings(self) -> None:
        screen = self._screen()
        for ping, age in self.live_pings():
            at = self.view.to_screen((ping.x + 0.5, ping.y + 0.5), screen)
            self.draw_ping(at, ping, age)

    def _draw_readout(self) -> None:
        """Show the tile under the mouse and the zoom, top left."""
        x, y = self._tile_at(self.app.window.mouse_pos)
        pad = self.app.ui.outer_padding
        self._label(
            tr("{x}, {y}    zoom x{scale}", x=x, y=y, scale=self.view.scale),
            (pad, pad),
            rgba(self.app.ui.color("text")),
            Anchor.TOP_LEFT,
        )

    def _hint_place(
        self, keep_clear: Rect | None
    ) -> tuple[list[str], float, bool]:
        """Break the key hint into lines and say where they start.

        Returns:
            tuple[list[str], float, bool]: The lines, the left edge of the
            space they go in, and whether the chat is at the bottom left
            but leaves the hint so little room that it needs more lines than
            over the whole window (then the hint takes the whole width).
            The edge is right of the chat unless it is crowded.

        """
        app = self.app
        screen = self._screen()
        height = app.text.measure("Ag", HINT_SIZE)[1]
        hint = self._hint_line()
        full = wrap_hint(app.text, hint, HINT_SIZE, screen[0] - 4 * HINT_PAD)
        if (
            keep_clear is None
            or keep_clear.h <= 0
            or keep_clear.right >= screen[0] / 2
            or keep_clear.bottom <= screen[1] - 2 * (height + HINT_PAD)
        ):
            return full, 0.0, False
        left = keep_clear.right
        beside = wrap_hint(
            app.text, hint, HINT_SIZE, screen[0] - left - 4 * HINT_PAD
        )
        if len(beside) > len(full):
            return full, 0.0, True
        return beside, left, False

    def chat_in_the_way(self, keep_clear: Rect | None) -> bool:
        """Tell whether the chat leaves the key hint too little room.

        Returns:
            bool: True in a window so small that beside the chat the hint
            needs more lines than over the whole width, so the chat is
            better left out while the map is open.

        """
        return self._hint_place(keep_clear)[2]

    def _draw_hint(self, keep_clear: Rect | None) -> None:
        """Queue the key hint along the bottom, beside the chat if it is there.

        A narrow window wraps the hint instead of cutting it off.
        """
        app = self.app
        screen = self._screen()
        height = app.text.measure("Ag", HINT_SIZE)[1]
        lines, left, _ = self._hint_place(keep_clear)
        for number, line in enumerate(reversed(lines)):
            self._label(
                line,
                (
                    (left + screen[0]) / 2,
                    screen[1] - HINT_PAD - number * height,
                ),
                rgba(app.ui.color("text_dim")),
            )

    def _draw_buttons(self) -> None:
        """Queue the touch buttons; a finger long at rest names a waypoint."""
        held = self._hold.due(self.clock())
        if held is not None:
            self._drag = None
            self._on_right(held)
        if self.box.open:
            return
        app = self.app
        style = app.ui.config.touch
        unit = round(app.batch.ui_pixel)
        labels = {kind: tr(label) for kind, label in LABELS.items()}
        laid = (app.screen, unit, *labels.values())
        if laid != self._laid:
            self._laid = laid
            self.buttons.lay_out(app.text, app.screen, style, unit, labels)
        self.buttons.draw(app.batch, app.text, app.ui, style, unit)

    def draw(self, ticks: int, keep_clear: Rect | None = None) -> None:
        """Queue the whole map, over everything else in the game.

        `keep_clear` is the chat, which the key hint stays beside.
        """
        app = self.app
        batch = app.batch
        screen = self._screen()
        layer = self._layer()
        layer.update(
            self.world.tilemap,
            self.world.inventory.explored,
            self.view.visible(screen),
        )
        batch.shape((0, 0, *screen), rgba(UNSEEN), pixel=0)
        layer.draw(batch, self.view, screen)
        self._draw_marks()
        self._draw_pings()
        self._draw_players()
        self._draw_readout()
        self._draw_hint(keep_clear)
        if self._touch:
            self._draw_buttons()
        self.box.draw(
            batch,
            app.text,
            app.ui,
            app.screen,
            caret=(ticks // 30) % 2 == 0,
            touch=self._touch,
        )

    def draw_world_pings(
        self,
        top_left: Point,
        zoom: float,
        keep_out: Sequence[Rect] = (),
    ) -> None:
        """Queue the pings on the game's own screen.

        One that is off screen shows as a marker at the edge nearest to it,
        slid along the edge off the HUD areas in `keep_out`.

        Args:
            top_left: World pixels at the top left of the screen.
            zoom: Screen pixels per world pixel.
            keep_out: Parts of the HUD an edge marker must not cover.

        """
        screen = self._screen()
        size = self._tile_size
        for ping, age in self.live_pings():
            point = (
                ((ping.x + 0.5) * size - top_left[0]) * zoom,
                ((ping.y + 0.5) * size - top_left[1]) * zoom,
            )
            at, outside = clamp_to_screen(point, screen, EDGE_MARGIN)
            if outside:
                at = clear_of(at, screen, keep_out)
            self.draw_ping(at, ping, age, edge=outside)
