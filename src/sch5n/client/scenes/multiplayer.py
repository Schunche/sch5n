# Copyright (c) 2026 Schunche
"""Joining a game: on the local network, by address, or a Steam friend's."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.about import __version__
from sch5n.client import keys
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.scenes.base import Scene
from sch5n.client.ui import (
    Button,
    ButtonSpec,
    TextField,
    draw_panel,
    fitted_width,
    footer_buttons,
    hit_button,
    wrap_to_width,
)
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
)
from sch5n.game.config import MAX_NAME_LENGTH, remember_server
from sch5n.log.logger import LOGGER
from sch5n.math.rect import Rect
from sch5n.net.client import ClientSession, Dialer, SessionState, parse_address
from sch5n.net.discovery import Browser
from sch5n.net.notices import describe_end, describe_timeout
lazy from sch5n.client.scenes.menu import MainMenu, draw_menu_background
lazy from sch5n.client.scenes.play import PlayScene

if TYPE_CHECKING:
    from sch5n.client.app import App
    from sch5n.client.window import Event
    from sch5n.net.discovery import LanGame

PANEL_WIDTH = 560
PADDING = 24
TITLE_Y = 44
PANEL_TOP = 76
FIELD_HEIGHT = 36
FIELD_GAP = 30
"""Space above a field, for its label."""
ROW_HEIGHT = 32
ROW_GAP = 6
ROW_PADDING = 12
"""Space between a row's edge and its text."""
MAX_LISTED_GAMES = 4
MAX_LISTED_RECENT = 3
DIM = 0.55
HEADER_SIZE = 16
ROW_SIZE = 16
MESSAGE_SIZE = 14
MESSAGE_LINES = 3
"""Lines of messages the panel has room for."""
MESSAGE_LINE_HEIGHT = 18
CONNECTING_SIZE = 26
STATUS_SIZE = 16
STATUS_GAP = 30
ERROR_COLOR = (1.0, 0.55, 0.5, 1.0)
REFRESH_TICKS = 30
"""How often the list of games on the network is refreshed."""
JOIN_TIMEOUT_SECONDS = 10
"""Give up joining after this long without an answer. The clock restarts
once connected, for the server to let the player in."""
CARET_BLINK_TICKS = 30
DOT_TICKS = 20
"""Ticks between the dots after "Connecting" growing by one."""
DOT_CYCLE = 4
CONNECTING_HEIGHT = 190
"""Height of the panel while joining, when it holds no lists."""


@dataclass(frozen=True, slots=True)
class Row:
    """A line of the lists, clicked to join."""

    button: Button
    label: str
    note: str = ""
    """Shown at the right end of the row."""
    usable: bool = True
    """Whether clicking joins; otherwise it tells why not."""


def server_label(name: str, address: str) -> str:
    """Name a server for the player: its world, and where it is.

    Returns:
        str: Like `Fun world (192.168.1.5:25565)`, or the address alone.

    """
    return f"{name} ({address})" if name else address


def game_note(game: LanGame) -> str:
    """Say how full a game on the network is, or why it cannot be joined.

    Returns:
        str: The note shown at the right end of its row.

    """
    if not game.compatible:
        return f"Needs v{game.version}" if game.version else "Other version"
    if game.max_players:
        return "Full" if game.full else f"{game.players}/{game.max_players}"
    return f"{game.players} playing"


def refusal(game: LanGame) -> str:
    """Say why a game on the network cannot be joined.

    Returns:
        str: A sentence, empty if the game can be joined.

    """
    if not game.compatible:
        theirs = f"v{game.version}" if game.version else "another version"
        return (
            f"{game.name} runs {theirs} of the game and you run"
            f" v{__version__}. Everyone needs the same version."
        )
    if game.full:
        return f"{game.name} is full ({game.players}/{game.max_players})."
    return ""


class MultiplayerScene(Scene):
    """Lists games on the network and joins one, or one typed in."""

    keyboard_on_tap = True

    def __init__(self, app: App, back: Scene) -> None:
        """Create the screen. `back` is shown again when leaving."""
        super().__init__(app)
        self.back = back
        settings = app.settings
        self.name = TextField(
            "name",
            "Your name",
            Rect(0, 0, 0, 0),
            settings.player_name,
            MAX_NAME_LENGTH,
        )
        self.address = TextField(
            "address", "Server address", Rect(0, 0, 0, 0), settings.last_server
        )
        self.focused: TextField = self.address
        self.browser: Browser | None = None
        self.games: list[LanGame] = []
        self.game_rows: list[Row] = []
        self.recent_rows: list[Row] = []
        self.buttons: list[Button] = []
        self.panel = Rect(0, 0, 0, 0)
        self.games_top = 0.0
        self.recent_top = 0.0
        self.message = ""
        self.dialer: Dialer | None = None
        self.session: ClientSession | None = None
        self.steam_lobby: int | None = None
        """The Steam lobby being entered, before connecting to its host."""
        self.target = ""
        """What the player is joining, for the screen: a world and address."""
        self.address_joined = ""
        """`host:port` being joined, remembered once it works. Empty for
        Steam, which has no address."""
        self.joining_ticks = 0
        self.ticks = 0
        self.update_layout()

    @property
    def joining(self) -> bool:
        """Whether a connection is being made."""
        return (
            self.dialer is not None
            or self.session is not None
            or self.steam_lobby is not None
        )

    def on_enter(self) -> None:
        """Start looking for games on the network."""
        if self.browser is None:
            self.browser = Browser()

    def on_exit(self) -> None:
        """Stop looking for games, and joining."""
        if self.joining:
            self.cancel()
        if self.browser is not None:
            self.browser.close()
            self.browser = None

    def layout(self) -> None:
        """Place everything for the window size."""
        w, _ = self.app.screen
        games = max(1, min(len(self.games), MAX_LISTED_GAMES))
        recent = min(len(self.app.settings.recent_servers), MAX_LISTED_RECENT)
        row = ROW_HEIGHT + ROW_GAP
        height = (
            2 * PADDING
            + 2 * (FIELD_GAP + FIELD_HEIGHT)
            + FIELD_GAP
            + games * row
            + (FIELD_GAP + recent * row if recent else 0)
            + MESSAGE_LINES * MESSAGE_LINE_HEIGHT
        )
        if self.joining:
            height = CONNECTING_HEIGHT
        self.panel = Rect(
            (w - PANEL_WIDTH) / 2, PANEL_TOP, PANEL_WIDTH, height
        )
        left = self.panel.x + PADDING
        inner = PANEL_WIDTH - 2 * PADDING
        y = self.panel.y + PADDING + FIELD_GAP
        self.name.rect = Rect(left, y, inner / 2, FIELD_HEIGHT)
        y += FIELD_HEIGHT + FIELD_GAP
        join_width = fitted_width(self.app.text, ["Join"], self.app.ui)
        self.address.rect = Rect(
            left, y, inner - join_width - PADDING / 2, FIELD_HEIGHT
        )
        join = Button(
            "join",
            "Join",
            Rect(left + inner - join_width, y, join_width, FIELD_HEIGHT),
        )
        self.games_top = y + FIELD_HEIGHT + FIELD_GAP
        self.recent_top = self.games_top + games * row + FIELD_GAP
        footer = self._footer()
        self.buttons = footer if self.joining else [join, *footer]
        self._place_rows()

    def _footer(self) -> list[Button]:
        """Place the button under the panel: back, or cancel while joining.

        Returns:
            list[Button]: The one button.

        """
        w, h = self.app.screen
        style = self.app.ui
        spec = (
            ButtonSpec("cancel", "Cancel")
            if self.joining
            else ButtonSpec("back", "Back")
        )
        top = min(self.panel.bottom + PADDING, h - style.button.height - 8)
        return footer_buttons([spec], self.app.text, style, w, top)

    def _row_rect(self, top: float, index: int) -> Rect:
        return Rect(
            self.panel.x + PADDING,
            top + index * (ROW_HEIGHT + ROW_GAP),
            PANEL_WIDTH - 2 * PADDING,
            ROW_HEIGHT,
        )

    def _place_rows(self) -> None:
        self.game_rows = [
            Row(
                Button(
                    f"game:{index}", "", self._row_rect(self.games_top, index)
                ),
                game.name,
                game_note(game),
                usable=not refusal(game),
            )
            for index, game in enumerate(self.games[:MAX_LISTED_GAMES])
        ]
        recent = self.app.settings.recent_servers[:MAX_LISTED_RECENT]
        self.recent_rows = [
            Row(
                Button(
                    f"recent:{index}",
                    "",
                    self._row_rect(self.recent_top, index),
                ),
                entry.name or entry.address,
                entry.address if entry.name else "",
            )
            for index, entry in enumerate(recent)
        ]

    def _refresh_games(self) -> None:
        if self.browser is None:
            return
        games = sorted(
            self.browser.games, key=lambda g: (not g.compatible, g.name)
        )
        if games != self.games:
            before = min(len(self.games), MAX_LISTED_GAMES)
            self.games = games
            if min(len(games), MAX_LISTED_GAMES) != before:
                self.layout()
            else:
                self._place_rows()

    def notify(self, text: str) -> None:
        """Show a message in the panel."""
        self.message = text

    # Joining

    def join(self, address: str | None = None, name: str = "") -> None:
        """Connect to `address`, or to the one typed in.

        `name` is the world's name, when it is known, for showing it.
        """
        if self.joining:
            return
        if address is not None:
            self.address.text = address
        player = " ".join(self.name.text.split())
        if not player:
            self.message = "Type a name first"
            self.focused = self.name
            return
        try:
            host, port = parse_address(
                self.address.text, self.app.settings.multiplayer_port
            )
        except ValueError as error:
            self.message = str(error)
            self.focused = self.address
            return
        self.app.update_settings(
            player_name=player, last_server=self.address.text.strip()
        )
        shown = f"[{host}]" if ":" in host else host
        self.address_joined = f"{shown}:{port}"
        self.target = server_label(name, self.address_joined)
        self.message = ""
        self.dialer = Dialer(host, port)
        self.joining_ticks = 0
        self.layout()

    def join_steam(self, lobby: int) -> None:
        """Join a Steam friend's game through its lobby."""
        if self.joining:
            self.cancel()
        if not self.app.settings.player_name.strip():
            name = self.app.steam.player_name() or "Player"
            self.app.update_settings(player_name=name)
            self.name.text = name
        self.message = ""
        self.target = "your friend's game"
        self.address_joined = ""
        self.steam_lobby = lobby
        self.joining_ticks = 0
        self.layout()
        self.app.steam.join_lobby(
            lobby, lambda host, error: self._lobby_entered(lobby, host, error)
        )

    def _lobby_entered(self, lobby: int, host: int | None, error: str) -> None:
        if self.steam_lobby != lobby:
            if host is not None:
                self.app.steam.leave_lobby()
            return
        self.steam_lobby = None
        hub = self.app.steam.hub
        if host is None or hub is None:
            self.cancel(error or "Steam is not running")
            return
        self.session = ClientSession(
            hub.connect(host), self.app.content, self.app.settings.player_name
        )
        self.joining_ticks = 0
        self.layout()

    def cancel(self, reason: str = "") -> None:
        """Stop joining, showing `reason`."""
        if self.steam_lobby is not None or self.app.steam.lobby is not None:
            self.steam_lobby = None
            self.app.steam.leave_lobby()
        if self.dialer is not None:
            self.dialer.cancel()
            self.dialer = None
        if self.session is not None:
            self.session.close()
            self.session = None
        self.message = reason
        self.layout()

    def _remember(self, session: ClientSession) -> None:
        """Keep the server just joined for joining it again in one click."""
        if not self.address_joined or session.world is None:
            return
        self.app.update_settings(
            recent_servers=remember_server(
                self.app.settings.recent_servers,
                self.address_joined,
                session.world.server_name,
            )
        )

    def _tick_joining(self) -> None:
        self.joining_ticks += 1
        if self.joining_ticks > JOIN_TIMEOUT_SECONDS * self.app.tick_rate:
            self.cancel(
                describe_timeout(
                    self.target,
                    JOIN_TIMEOUT_SECONDS,
                    connected=self.session is not None,
                )
            )
            return
        dialer = self.dialer
        if dialer is not None:
            if dialer.error is not None:
                self.cancel(dialer.error)
                return
            connection = dialer.take()
            if connection is None:
                return
            self.dialer = None
            self.session = ClientSession(
                connection, self.app.content, self.app.settings.player_name
            )
            self.joining_ticks = 0
        session = self.session
        if session is None:
            return
        session.poll()
        if session.state is SessionState.CLOSED:
            self.session = None
            self.cancel(
                describe_end(session.error or "Disconnected", joined=False)
            )
            return
        if session.world is not None and session.world.player is not None:
            self.session = None
            self._remember(session)
            self.app.switch(PlayScene(self.app, session))

    # Input

    def _on_key(self, event: KeyEvent) -> None:
        if event.action not in {keys.PRESS, keys.REPEAT}:
            return
        match event.key:
            case keys.KEY_ESCAPE:
                if self.joining:
                    self.cancel()
                else:
                    self.app.switch(self.back)
            case _ if self.joining:
                pass
            case keys.KEY_TAB:
                self.focused = (
                    self.name if self.focused is self.address else self.address
                )
            case keys.KEY_ENTER | keys.KEY_KP_ENTER:
                self.join()
            case _:
                self.focused.handle_window_key(
                    event.key, event.mods, self.app.window
                )

    def _click_game(self, index: int) -> None:
        if index >= len(self.games):
            return
        game = self.games[index]
        reason = refusal(game)
        if reason:
            self.message = reason
        else:
            self.join(game.address, game.name)

    def _click_recent(self, index: int) -> None:
        recent = self.app.settings.recent_servers
        if index < len(recent):
            self.join(recent[index].address, recent[index].name)

    def _on_click(self, pos: tuple[float, float]) -> None:
        if not self.joining:
            for field in (self.name, self.address):
                if field.contains(pos):
                    self.focused = field
                    return
        rows = [] if self.joining else self.game_rows + self.recent_rows
        button_id = hit_button(self.buttons + [r.button for r in rows], pos)
        match button_id:
            case "join":
                self.join()
            case "back":
                self.app.switch(self.back)
            case "cancel":
                self.cancel()
            case str() if button_id.startswith("game:"):
                self._click_game(int(button_id.removeprefix("game:")))
            case str() if button_id.startswith("recent:"):
                self._click_recent(int(button_id.removeprefix("recent:")))
            case _:
                pass

    @property
    def text_field(self) -> Rect | None:
        """The field typing goes to, the name or the address; not joining."""
        return None if self.joining else self.focused.rect

    def on_event(self, event: Event) -> None:
        """Handle typing and clicks."""
        match event:
            case CharEvent(char=char) if not self.joining:
                self.focused.type(char)
            case KeyEvent():
                self._on_key(event)
            case MouseButtonEvent(button=keys.MOUSE_BUTTON_LEFT) if (
                event.pressed
            ):
                self._on_click(event.pos)
            case _:
                pass

    def tick(self) -> None:
        """Keep the menu world going, refresh games and join."""
        self.ticks += 1
        self.back.tick_backdrop()
        if self.ticks % REFRESH_TICKS == 1:
            self._refresh_games()
        if self.joining:
            self._tick_joining()

    # Drawing

    def _text(
        self, text: str, pos: tuple[float, float], style: TextStyle
    ) -> None:
        self.app.text.draw(self.app.batch, text, pos, style)

    def _fit(self, text: str, size: int, width: float) -> str:
        """Cut text with `...` so it is at most `width` pixels wide.

        Returns:
            str: The text, shortened if it was too wide.

        """
        measure = self.app.text.measure
        if measure(text, size)[0] <= width:
            return text
        while len(text) > 1 and measure(text + "...", size)[0] > width:
            text = text[:-1]
        return text + "..."

    def _draw_row(self, row: Row, mouse: tuple[float, float]) -> None:
        app = self.app
        style = app.ui
        rect = row.button.rect
        # A row that cannot be joined does not light up under the mouse.
        hover = mouse if row.usable else (-1.0, -1.0)
        row.button.draw(app.batch, app.text, style, hover)
        text = rgba(style.color("text" if row.usable else "text_dim"))
        dim = rgba(style.color("text_dim"))
        middle = rect.y + rect.h / 2
        used = 0
        if row.note:
            width = app.text.measure(row.note, ROW_SIZE)[0]
            used = width + ROW_PADDING
            self._text(
                row.note,
                (rect.right - ROW_PADDING - width, middle),
                TextStyle(
                    ROW_SIZE,
                    dim if row.usable else ERROR_COLOR,
                    Anchor.MIDDLE_LEFT,
                ),
            )
        label = self._fit(row.label, ROW_SIZE, rect.w - 2 * ROW_PADDING - used)
        self._text(
            label,
            (rect.x + ROW_PADDING, middle),
            TextStyle(ROW_SIZE, text, Anchor.MIDDLE_LEFT),
        )

    def _draw_message(self, left: float, width: float) -> None:
        lines = wrap_to_width(self.app.text, self.message, MESSAGE_SIZE, width)
        top = self.panel.bottom - PADDING - MESSAGE_LINES * MESSAGE_LINE_HEIGHT
        for index, line in enumerate(lines[:MESSAGE_LINES]):
            self._text(
                line,
                (left, top + index * MESSAGE_LINE_HEIGHT),
                TextStyle(MESSAGE_SIZE, ERROR_COLOR, Anchor.TOP_LEFT),
            )

    def _draw_browsing(self, mouse: tuple[float, float]) -> None:
        app = self.app
        style = app.ui
        left = self.panel.x + PADDING
        dim_color = rgba(style.color("text_dim"))
        caret = (self.ticks // CARET_BLINK_TICKS) % 2 == 0
        for field in (self.name, self.address):
            field.draw(
                app.batch,
                app.text,
                style,
                focused=field is self.focused,
                caret=caret,
            )
        self._text(
            "Games on your network",
            (left, self.games_top - 4),
            TextStyle(MESSAGE_SIZE, dim_color, Anchor.BOTTOM_LEFT),
        )
        if not self.game_rows:
            self._text(
                "Looking for games...",
                (left, self.games_top + ROW_HEIGHT / 2),
                TextStyle(HEADER_SIZE, dim_color, Anchor.MIDDLE_LEFT),
            )
        for row in self.game_rows:
            self._draw_row(row, mouse)
        if self.recent_rows:
            self._text(
                "Recent servers",
                (left, self.recent_top - 4),
                TextStyle(MESSAGE_SIZE, dim_color, Anchor.BOTTOM_LEFT),
            )
        for row in self.recent_rows:
            self._draw_row(row, mouse)
        if self.message:
            self._draw_message(left, PANEL_WIDTH - 2 * PADDING)

    def _status(self) -> str:
        """Say what joining is waiting for.

        Returns:
            str: A line for the player.

        """
        if self.steam_lobby is not None:
            return "Entering the game through Steam"
        if self.session is not None:
            return "Connected. Getting the world..."
        return "Waiting for the server to answer"

    def _draw_connecting(self) -> None:
        app = self.app
        style = app.ui
        text_color = rgba(style.color("text"))
        dim_color = rgba(style.color("text_dim"))
        x = self.panel.x + self.panel.w / 2
        y = self.panel.y + PADDING + CONNECTING_SIZE
        count = self.ticks // DOT_TICKS % DOT_CYCLE
        dots = "." * count + " " * (DOT_CYCLE - 1 - count)
        heading = wrap_to_width(
            app.text,
            f"Connecting to {self.target}",
            CONNECTING_SIZE,
            PANEL_WIDTH - 2 * PADDING,
        )
        for index, line in enumerate(heading):
            last = index == len(heading) - 1
            self._text(
                line + (dots if last else ""),
                (x, y),
                TextStyle(CONNECTING_SIZE, text_color, Anchor.CENTER),
            )
            y += CONNECTING_SIZE + 4
        y += STATUS_GAP / 2
        left = max(
            0, JOIN_TIMEOUT_SECONDS - self.joining_ticks // app.tick_rate
        )
        for line in (self._status(), f"Giving up in {left} s"):
            self._text(
                line, (x, y), TextStyle(STATUS_SIZE, dim_color, Anchor.CENTER)
            )
            y += STATUS_GAP

    def render(self) -> None:
        """Draw the screen."""
        app = self.app
        style = app.ui
        w = app.screen[0]
        mouse = app.window.mouse_pos
        text_color = rgba(style.color("text"))

        draw_menu_background(app, self.back, DIM)
        self._text(
            "Multiplayer",
            (w / 2, TITLE_Y),
            TextStyle(32, text_color, Anchor.CENTER),
        )
        draw_panel(app.batch, self.panel, style)
        if self.joining:
            self._draw_connecting()
        else:
            self._draw_browsing(mouse)
        for button in self.buttons:
            button.draw(app.batch, app.text, style, mouse)
        app.draw_cursor()


def _game_behind(scene: Scene) -> PlayScene | None:
    """Find the game `scene` is, or is shown over, like the pause menu.

    Returns:
        PlayScene | None: The game, `None` outside of one.

    """
    if isinstance(scene, PlayScene):
        return scene
    back = getattr(scene, "back", None)
    return back if isinstance(back, PlayScene) else None


def follow_steam(app: App, scene: Scene) -> None:
    """Act on what the player did in Steam, once per frame.

    Accepting an invite, or "Join Game" in the friends list, leaves the
    current game, saving it, and joins the friend's.
    """
    steam = app.steam
    game = _game_behind(scene)
    notice = steam.take_notice()
    if notice:
        if game is not None:
            game.show_notice(notice)
        LOGGER.info("%s", notice)
    lobby = steam.take_join_request()
    if lobby is None or lobby == steam.lobby:
        return
    if isinstance(scene, MultiplayerScene):
        scene.join_steam(lobby)
        return
    if game is not None:
        game.leave()
    join = MultiplayerScene(app, back=MainMenu(app))
    join.join_steam(lobby)
    app.switch(join)
