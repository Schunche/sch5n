# Copyright (c) 2026 Schunche
"""Joining a game: on the local network, by address, or a Steam friend's."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.about import __version__
from sch5n.client import keys
from sch5n.client.button_focus import (
    HELD,
    ONCE_KEYS,
    ButtonFocus,
    field_stop,
)
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.scenes.base import Scene
from sch5n.client.scenes.language import LanguageScene
from sch5n.client.ui import (
    FIELD_LABEL_SIZE,
    FIELD_PADDING,
    Button,
    ButtonSpec,
    TextField,
    draw_panel,
    fitted_width,
    footer_buttons,
    hit_button,
    label_gap,
    lock_to_steam,
    wrap_to_width,
)
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ScrollEvent,
)
from sch5n.game.config import MAX_NAME_LENGTH, RecentServer, remember_server
from sch5n.i18n import tr, translate_line
from sch5n.log.logger import LOGGER
from sch5n.math.rect import Rect
from sch5n.net.client import ClientSession, Dialer, SessionState, parse_address
from sch5n.net.notices import describe_end, describe_timeout
from sch5n.net.protocol import PROTOCOL_VERSION
lazy from sch5n.client.scenes.menu import MainMenu, draw_menu_background
lazy from sch5n.client.scenes.play import PlayScene
lazy from sch5n.net.discovery import Browser

if TYPE_CHECKING:
    from sch5n.client.app import App
    from sch5n.client.window import Event
    from sch5n.net.discovery import LanGame

PANEL_WIDTH = 560
PADDING = 24
TITLE_Y = 44
PANEL_TOP = 76
FIELD_GAP = 30
"""Space above a field, for its label."""
ROW_HEIGHT = 32
ROW_GAP = 6
ROW_PADDING = 12
"""Space between a row's edge and its text."""
MAX_LISTED_GAMES = 4
MAX_LISTED_RECENT = 3
"""Rows each list shows at most, when the window is tall enough; the rest
are scrolled to."""
FOOTER_ROOM = 8
"""Space kept under the Back button, before the window's edge."""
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
SETTLE_TICKS = 20
"""Ticks after the list of games changed in which a click on a game is
ignored: the rows moved, and the click was aimed at what was there before."""
SEARCH_SECONDS = 5
"""How long the list says it is looking, before it says nothing was found.
It goes on looking: a game that appears later is listed."""
JOIN_TIMEOUT_SECONDS = 10
"""Give up joining after this long without an answer. The clock restarts
once connected, for the server to let the player in."""
SHOW_PROGRESS = 1 << 19
"""Bytes of a world from which the screen says how much has come."""
MEGABYTE = 1 << 20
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
        if game.version:
            return tr("Needs v{version}", version=game.version)
        return tr("Other version")
    if game.max_players:
        if game.full:
            return tr("Full")
        return f"{game.players}/{game.max_players}"
    return tr("{players} playing", players=game.players)


def refusal(game: LanGame) -> str:
    """Say why a game on the network cannot be joined.

    Returns:
        str: A sentence, empty if the game can be joined.

    """
    if not game.compatible:
        if game.version:
            text = tr(
                "{name} runs v{theirs} of the game and you run v{yours}."
                " Everyone needs the same version.",
                name=game.name,
                theirs=game.version,
                yours=__version__,
            )
        else:
            text = tr(
                "{name} runs another version of the game and you run"
                " v{yours}. Everyone needs the same version.",
                name=game.name,
                yours=__version__,
            )
        # The protocol is what tells which side is behind.
        if 0 < game.protocol < PROTOCOL_VERSION:
            return f"{text} {tr("Ask the host to update.")}"
        if game.protocol > PROTOCOL_VERSION:
            return f"{text} {tr("Update your game to join.")}"
        return text
    if game.full:
        return tr(
            "{name} is full ({players}/{max}).",
            name=game.name,
            players=game.players,
            max=game.max_players,
        )
    return ""


class MultiplayerScene(Scene):
    """Lists games on the network and joins one, or one typed in."""

    keyboard_on_tap = True
    drag_scrolls = True

    def __init__(self, app: App, back: Scene) -> None:
        """Create the screen. `back` is shown again when leaving."""
        super().__init__(app)
        self.back = back
        self._tap: tuple[float, float] | None = None
        """Where a finger went down, to act on once it lifts."""
        settings = app.settings
        self.name = TextField(
            "name",
            tr("Your name"),
            Rect(0, 0, 0, 0),
            settings.player_name,
            MAX_NAME_LENGTH,
        )
        lock_to_steam(self.name, app)
        self.address = TextField(
            "address",
            tr("Server address (host or host:port)"),
            Rect(0, 0, 0, 0),
            settings.last_server,
        )
        self.focused: TextField = self.address
        self.browser: Browser | None = None
        self.games: list[LanGame] = []
        self.game_rows: list[Row] = []
        self.recent_rows: list[Row] = []
        self.buttons: list[Button] = []
        self.focus = ButtonFocus()
        """Where the keyboard is: a field, a game or the buttons."""
        self.panel = Rect(0, 0, 0, 0)
        self.games_top = 0.0
        self.recent_top = 0.0
        self.games_first = 0
        self.recent_first = 0
        """Index of the first game and of the first recent server listed,
        when there are more than fit."""
        self.games_listed = 1
        self.recent_listed = 0
        """Rows each list has room for."""
        self.message_lines = MESSAGE_LINES
        """Lines the panel keeps for messages, fewer in a short window."""
        self.squeezed = False
        """Whether the panel pads less above and below, in a window too short
        for its fields, a row and the Back button otherwise."""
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
        self.arrived: tuple[int, int] | None = None
        """How much of the world had come at the last tick, and its size."""
        self.ticks = 0
        self.settle_until = 0
        """Tick until which a click on a game is ignored, after its rows
        moved."""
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
        """Place everything for the window size, keeping the keyboard focus."""
        focused = self.focus.focused(self._stops())
        self._place()
        self.focus.follow(focused, self._stops())

    def _stops(self) -> list[Button]:
        """Everything the keyboard can be on, top to bottom.

        Returns:
            list[Button]: The fields, Join, the listed games and the footer.

        """
        if self.joining:
            return list(self.buttons)
        rows = [row.button for row in self.game_rows + self.recent_rows]
        return [
            field_stop(self.name),
            field_stop(self.address),
            *self.buttons[:1],
            *rows,
            *self.buttons[1:],
        ]

    def _recent(self) -> list[RecentServer]:
        """List the recent servers to show: those not found on the network.

        Returns:
            list[RecentServer]: Newest first.

        """
        found = {game.address for game in self.games}
        return [
            entry
            for entry in self.app.settings.recent_servers
            if entry.address not in found
        ]

    def _field_ids(self) -> set[str]:
        return {self.name.id, self.address.id}

    def _name_width(self, inner: float) -> float:
        """Width of the name field: half the panel, more for the longest name.

        Too narrow and the first letters of a long name scroll out of sight.

        Returns:
            float: Pixels, at most `inner`.

        """
        style = self.app.ui
        longest = self.app.text.measure(
            "M" * MAX_NAME_LENGTH, style.font(style.button.font_size)
        )[0]
        return min(
            inner, max(inner / 2, longest + 2 * style.px(FIELD_PADDING))
        )

    def _place(self) -> None:
        style = self.app.ui
        px = style.px
        pad, field = px(PADDING), style.field_height()
        gap = label_gap(self.app.text, style, FIELD_GAP)
        self._fit_lists()
        top_pad = self._vertical_padding()
        games = self.games_listed
        row = self.app.ui.fit_height(ROW_HEIGHT) + px(ROW_GAP)
        self._place_panel()
        left = self.panel.x + pad
        inner = self.panel.w - 2 * pad
        y = self.panel.y + top_pad + gap
        self.name.rect = Rect(left, y, self._name_width(inner), field)
        y += field + gap
        join_width = fitted_width(self.app.text, [tr("Join")], style)
        self.address.rect = Rect(left, y, inner - join_width - pad / 2, field)
        join = Button(
            "join",
            tr("Join"),
            Rect(left + inner - join_width, y, join_width, field),
        )
        self.games_top = y + field + gap
        self.recent_top = self.games_top + games * row + gap
        footer = self._footer()
        self.buttons = footer if self.joining else [join, *footer]
        self._place_rows()

    def _place_panel(self) -> None:
        """Size the panel and center it.

        It is wider than usual where the address field's label would be cut
        short in the width it gets, if the window has the room.
        """
        w = self.app.screen[0]
        style = self.app.ui
        px = style.px
        label = self.app.text.measure(
            self.address.label, style.font(FIELD_LABEL_SIZE)
        )[0]
        join = fitted_width(self.app.text, [tr("Join")], style)
        wanted = max(px(PANEL_WIDTH), label + join + 2.5 * px(PADDING))
        width = min(wanted, w - 2 * px(style.outer_padding))
        self.panel = Rect(
            (w - width) / 2, px(PANEL_TOP), width, self._panel_height()
        )

    def _vertical_padding(self) -> float:
        """Space inside the panel at its top and bottom, and above Back.

        Returns:
            float: Pixels: half as much in a window too short for the panel
            and Back with the full padding.

        """
        pad = self.app.ui.px(PADDING)
        return pad / 2 if self.squeezed else pad

    def _message_line(self) -> float:
        """Height of a line of the message: the font's, if it is taller.

        A small GUI scale shrinks the spacing but not the readable font.

        Returns:
            float: Pixels.

        """
        text, style = self.app.text, self.app.ui
        height = text.measure("Mg", style.font(MESSAGE_SIZE))[1]
        return max(style.px(MESSAGE_LINE_HEIGHT), height)

    def _fit_lists(self) -> None:
        """Choose how many rows each list shows, for the window's height.

        Up to `MAX_LISTED_GAMES` and `MAX_LISTED_RECENT`, fewer when the
        window is too short for the panel and the Back button under it, but
        always one row of each list that has any; the lists scroll.
        """
        style = self.app.ui
        px = style.px
        gap = label_gap(self.app.text, style, FIELD_GAP)
        row = style.fit_height(ROW_HEIGHT) + px(ROW_GAP)
        recent = len(self._recent())
        games = max(1, min(len(self.games), MAX_LISTED_GAMES))
        recent = min(recent, MAX_LISTED_RECENT)
        line = self._message_line()
        # A window too short for a row of each list loses message lines,
        # and then padding.
        least = 1 + (1 if recent else 0)
        for squeezed in (False, True):
            self.squeezed = squeezed
            pad = self._vertical_padding()
            fixed = (
                2 * pad
                + 2 * (gap + style.field_height())
                + gap
                + (gap if recent else 0)
            )
            below = pad + style.button_height() + px(FOOTER_ROOM)
            space = self.app.screen[1] - px(PANEL_TOP) - fixed - below
            lines = MESSAGE_LINES
            while lines > 0 and (space - lines * line) // row < least:
                lines -= 1
            if (space - lines * line) // row >= least:
                break
        self.message_lines = lines
        room = (space - lines * line) // row
        # Take a row from the longer list until both fit, the games first.
        while games + recent > room and (games > 1 or recent > 1):
            if games >= recent and games > 1:
                games -= 1
            else:
                recent -= 1
        self.games_listed, self.recent_listed = games, recent
        self.games_first = max(
            0, min(self.games_first, len(self.games) - games)
        )
        self.recent_first = max(
            0,
            min(
                self.recent_first,
                len(self._recent()) - recent,
            ),
        )

    def _panel_height(self) -> int:
        """Height of the panel for the rows listed, or while joining.

        Returns:
            int: Pixels at the GUI scale in use.

        """
        px = self.app.ui.px
        if self.joining:
            return px(CONNECTING_HEIGHT)
        gap = label_gap(self.app.text, self.app.ui, FIELD_GAP)
        recent = self.recent_listed
        row = self.app.ui.fit_height(ROW_HEIGHT) + px(ROW_GAP)
        return round(
            2 * self._vertical_padding()
            + 2 * (gap + self.app.ui.field_height())
            + gap
            + self.games_listed * row
            + (gap + recent * row if recent else 0)
            + self.message_lines * self._message_line()
        )

    def _footer(self) -> list[Button]:
        """Place the button under the panel: back, or cancel while joining.

        Returns:
            list[Button]: The one button.

        """
        w, h = self.app.screen
        style = self.app.ui
        spec = (
            ButtonSpec("cancel", tr("Cancel"))
            if self.joining
            else ButtonSpec("back", tr("Back"))
        )
        top = min(
            self.panel.bottom + self._vertical_padding(),
            h - style.button_height() - style.px(FOOTER_ROOM),
        )
        return footer_buttons([spec], self.app.text, style, w, top)

    def _row_rect(self, top: float, index: int) -> Rect:
        px = self.app.ui.px
        pad, height = px(PADDING), self.app.ui.fit_height(ROW_HEIGHT)
        return Rect(
            self.panel.x + pad,
            top + index * (height + px(ROW_GAP)),
            self.panel.w - 2 * pad,
            height,
        )

    def _game_label(self, game: LanGame) -> str:
        """Name a listed game, with its address if another has the same name.

        Returns:
            str: The world's name, or `name (address)` when the name alone
            would not tell two games apart.

        """
        same = sum(
            other.name.casefold() == game.name.casefold()
            for other in self.games
        )
        return server_label(game.name, game.address) if same > 1 else game.name

    def _place_rows(self) -> None:
        first, shown = self.games_first, self.games_listed
        self.game_rows = [
            Row(
                Button(
                    f"game:{index}",
                    "",
                    self._row_rect(self.games_top, index - first),
                ),
                self._game_label(game),
                game_note(game),
                usable=not refusal(game),
            )
            for index, game in enumerate(
                self.games[first : first + shown], start=first
            )
        ]
        first, shown = self.recent_first, self.recent_listed
        recent = self._recent()[first : first + shown]
        self.recent_rows = [
            Row(
                Button(
                    f"recent:{index}",
                    "",
                    self._row_rect(self.recent_top, index - first),
                ),
                entry.name or entry.address,
                entry.address if entry.name else "",
            )
            for index, entry in enumerate(recent, start=first)
        ]

    def _refresh_games(self) -> None:
        if self.browser is None:
            return
        found = {g.address: g for g in self.browser.games}
        # Games already listed keep their place, so a new one does not push
        # the row someone is about to click.
        games = [found[g.address] for g in self.games if g.address in found]
        games += sorted(
            (
                g
                for a, g in found.items()
                if a not in {x.address for x in games}
            ),
            key=lambda g: (not g.compatible, g.name),
        )
        if games != self.games:
            before = self.games_listed, self.recent_listed
            shown = self.games_listed
            if [g.address for g in games[:shown]] != [
                g.address for g in self.games[:shown]
            ]:
                self.settle_until = self.ticks + SETTLE_TICKS
            # Rows come and go above the focus: it stays on its button.
            active = self.focus.focused(self._stops())
            self.games = games
            self._fit_lists()
            if (self.games_listed, self.recent_listed) != before or bool(
                self.recent_rows
            ) != bool(self._recent()):
                self.layout()
            else:
                self._place_rows()
            self.focus.follow(active, self._stops())

    def notify(self, text: str) -> None:
        """Show a message in the panel."""
        self.message = text

    # Joining

    def _focus_field(self, field: TextField) -> None:
        """Send typing to a field, taking the keyboard focus off a button."""
        self.focused = field
        self.focus.follow(field.id, self._stops())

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
            self.message = tr("Type your name first")
            self._focus_field(self.name)
            return
        try:
            host, port = parse_address(
                self.address.text, self.app.settings.multiplayer_port
            )
        except ValueError as error:
            self.message = str(error)
            self._focus_field(self.address)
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
        if not self.name.text.strip():
            name = self.app.steam.player_name() or tr("Player")
            self.app.update_settings(player_name=name)
            self.name.text = name
        self.message = ""
        self.target = tr("your friend's game")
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
            self.cancel(error or tr("Steam is not running"))
            return
        self.session = ClientSession(
            hub.connect(host), self.app.content, self.app.settings.player_name
        )
        self.joining_ticks = 0
        self.layout()

    def cancel(self, reason: str = "") -> None:
        """Stop joining, showing `reason`."""
        self.arrived = None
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
        # A big world takes longer than the wait for an answer: while more of
        # it comes in the server has answered.
        arriving = session.arriving
        if arriving is not None and arriving != self.arrived:
            self.joining_ticks = 0
        self.arrived = arriving
        if session.world is not None and session.world.player is not None:
            self.session = None
            self._remember(session)
            self.app.switch(PlayScene(self.app, session))

    # Input

    def _on_key(self, event: KeyEvent) -> None:
        if event.action not in {keys.PRESS, keys.REPEAT} or (
            event.key in ONCE_KEYS and not event.pressed
        ):
            return
        match event.key:
            case keys.KEY_ESCAPE:
                if self.joining:
                    self.cancel()
                else:
                    self.app.switch(self.back)
            case keys.KEY_DELETE if (
                not self.joining and self._focused_recent() is not None
            ):
                self.forget(self._focused_recent() or 0)
            case _ if self._on_focus_key(event):
                pass
            case _ if self.joining:
                pass
            case keys.KEY_ENTER | keys.KEY_KP_ENTER:
                self.join()
            case _:
                before = self.focused.text
                self.focused.handle_window_key(
                    event.key, event.mods, self.app.window
                )
                self._edited(before)

    def _edited(self, before: str) -> None:
        """Drop the message about the last try once a field is changed."""
        if self.focused.text != before:
            self.message = ""

    def _on_focus_key(self, event: KeyEvent) -> bool:
        """Move or use the keyboard focus.

        Returns:
            bool: Whether the key was the focus's.

        """
        self._scroll_for(event)
        stops = self._stops()
        used, picked = self.focus.press(
            event,
            stops,
            typing=set() if self.joining else self._field_ids(),
            current=self.focused.id,
        )
        landed = self.focus.focused(stops)
        for field in (self.name, self.address):
            if field.id == landed and not self.joining:
                self.focused = field
        self._act(picked)
        return used

    def _scroll(self, kind: str, rows: int) -> None:
        """Move the list of games or of recent servers, keeping the focus."""
        active = self.focus.focused(self._stops())
        if kind == "game":
            total, shown = len(self.games), self.games_listed
            self.games_first = max(
                0, min(self.games_first + rows, total - shown)
            )
        else:
            total = len(self._recent())
            shown = self.recent_listed
            self.recent_first = max(
                0, min(self.recent_first + rows, total - shown)
            )
        self._place_rows()
        self.focus.follow(active, self._stops())

    def _scroll_for(self, event: KeyEvent) -> None:
        """Scroll a row when the focus is about to leave a list's edge."""
        if self.joining or event.action not in HELD:
            return
        active = self.focus.focused(self._stops()) or ""
        kind, _, number = active.partition(":")
        rows = {"game": self.game_rows, "recent": self.recent_rows}.get(kind)
        if not rows:
            return
        index = int(number)
        first = int(rows[0].button.id.partition(":")[2])
        last = first + len(rows) - 1
        backwards = bool(event.mods & keys.MOD_SHIFT)
        if event.key == keys.KEY_DOWN or (
            event.key == keys.KEY_TAB and not backwards
        ):
            if index == last:
                self._scroll(kind, 1)
        elif (
            event.key == keys.KEY_UP
            or (event.key == keys.KEY_TAB and backwards)
        ) and index == first:
            self._scroll(kind, -1)

    def _wheel(self, rows: int) -> None:
        """Scroll the list under the mouse, or the games' by default."""
        _, y = self.app.window.mouse_pos
        kind = (
            "recent" if self.recent_rows and y >= self.recent_top else "game"
        )
        self._scroll(kind, rows)

    def _click_game(self, index: int) -> None:
        if index >= len(self.games) or self.ticks < self.settle_until:
            return
        game = self.games[index]
        reason = refusal(game)
        if reason:
            self.message = reason
        else:
            self.join(game.address, game.name)

    def _click_recent(self, index: int) -> None:
        recent = self._recent()
        if index < len(recent):
            self.join(recent[index].address, recent[index].name)

    def forget(self, index: int) -> None:
        """Take a recent server off the list, keeping the focus near it."""
        recent = self._recent()
        if self.joining or index >= len(recent):
            return
        gone = recent[index].address
        focused = (self.focus.focused(self._stops()) or "").startswith(
            "recent:"
        )
        self.app.update_settings(
            recent_servers=[
                entry
                for entry in self.app.settings.recent_servers
                if entry.address != gone
            ]
        )
        self.layout()
        left = len(self._recent())
        if focused and left:
            self.focus.follow(f"recent:{min(index, left - 1)}", self._stops())

    def _recent_under(self, pos: tuple[float, float]) -> int | None:
        """Find the recent server row at `pos`.

        Returns:
            int | None: Its index in the list; `None` if there is none.

        """
        found = hit_button([r.button for r in self.recent_rows], pos)
        if found is None:
            return None
        return int(found.removeprefix("recent:"))

    def _focused_recent(self) -> int | None:
        """Find the recent server the keyboard is on.

        Returns:
            int | None: Its index in the list; `None` if it is elsewhere.

        """
        active = self.focus.focused(self._stops()) or ""
        kind, _, number = active.partition(":")
        return int(number) if kind == "recent" else None

    def _on_mouse_button(self, event: MouseButtonEvent) -> None:
        """Handle a click: left picks, right forgets a recent server."""
        if event.button == keys.MOUSE_BUTTON_LEFT and event.touch:
            # A finger may go on to drag and scroll a list, so its tap acts
            # when it lifts, unless it scrolled.
            if event.pressed:
                self._tap = event.pos
            elif self._tap is not None:
                tap, self._tap = self._tap, None
                self._on_click(tap)
        elif event.pressed and event.button == keys.MOUSE_BUTTON_LEFT:
            self._on_click(event.pos)
        elif event.pressed and event.button == keys.MOUSE_BUTTON_RIGHT:
            self._on_right_click(event.pos)

    def _on_right_click(self, pos: tuple[float, float]) -> None:
        """Forget the recent server clicked on, if any."""
        index = None if self.joining else self._recent_under(pos)
        if index is not None:
            self.forget(index)

    def _on_click(self, pos: tuple[float, float]) -> None:
        self.focus.index = None
        if not self.joining:
            for field in (self.name, self.address):
                if field.contains(pos):
                    self.focused = field
                    field.click(pos, self.app.text, self.app.ui)
                    return
        rows = [] if self.joining else self.game_rows + self.recent_rows
        self._act(hit_button(self.buttons + [r.button for r in rows], pos))

    def _act(self, button_id: str | None) -> None:
        """Do what a clicked or picked button asks."""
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
            case CharEvent(char=char) if (
                not self.joining
                and self.focus.types_into_field(
                    self._stops(), self._field_ids()
                )
            ):
                before = self.focused.text
                self.focused.type(char)
                self._edited(before)
            case KeyEvent():
                self._on_key(event)
            case MouseButtonEvent():
                self._on_mouse_button(event)
            case MouseMoveEvent():
                self.focus.index = None
            case ScrollEvent(dy=dy) if dy and not self.joining:
                self._tap = None
                if rows := self.wheel_rows(dy):
                    self._wheel(rows)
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

    def _draw_row(
        self, row: Row, mouse: tuple[float, float], active: str | None
    ) -> None:
        app = self.app
        style = app.ui
        rect = row.button.rect
        # A row that cannot be joined does not light up under the mouse.
        hover = mouse if row.usable else (-1.0, -1.0)
        row.button.draw(
            app.batch, app.text, style, hover, focused=row.button.id == active
        )
        text = rgba(style.color("text" if row.usable else "text_dim"))
        dim = rgba(style.color("text_dim"))
        middle = rect.y + rect.h / 2
        size, padding = style.font(ROW_SIZE), style.px(ROW_PADDING)
        used = 0
        if row.note:
            width = app.text.measure(row.note, size)[0]
            used = width + padding
            self._text(
                row.note,
                (rect.right - padding - width, middle),
                TextStyle(
                    size,
                    dim if row.usable else ERROR_COLOR,
                    Anchor.MIDDLE_LEFT,
                ),
            )
        label = self._fit(row.label, size, rect.w - 2 * padding - used)
        self._text(
            label,
            (rect.x + padding, middle),
            TextStyle(size, text, Anchor.MIDDLE_LEFT),
        )

    def _draw_message(
        self,
        left: float,
        width: float,
        text: str = "",
        color: tuple[float, float, float, float] = ERROR_COLOR,
    ) -> None:
        size = self.app.ui.font(MESSAGE_SIZE)
        line_height = self._message_line()
        lines = wrap_to_width(
            self.app.text, translate_line(text or self.message), size, width
        )
        top = (
            self.panel.bottom
            - self._vertical_padding()
            - self.message_lines * line_height
        )
        if self.message_lines and len(lines) > self.message_lines:
            # The last line shows that the message goes on.
            last = self.message_lines - 1
            lines[last] = self.app.text.fit(
                f"{lines[last]} {" ".join(lines[self.message_lines :])}",
                size,
                width,
            )
        for index, line in enumerate(lines[: self.message_lines]):
            self._text(
                line,
                (left, top + index * line_height),
                TextStyle(size, color, Anchor.TOP_LEFT),
            )

    def _draw_count(
        self, first: int, rows: list[Row], total: int, top: float
    ) -> None:
        """Say which rows of a list that scrolls are shown, like `1-4 / 9`."""
        if len(rows) >= total:
            return
        style = self.app.ui
        self._text(
            f"{first + 1}-{first + len(rows)} / {total}",
            (self.panel.right - style.px(PADDING), top - style.px(4)),
            TextStyle(
                style.font(MESSAGE_SIZE),
                rgba(style.color("text_dim")),
                Anchor.BOTTOM_RIGHT,
            ),
        )

    def _draw_browsing(self, mouse: tuple[float, float]) -> None:
        app = self.app
        style = app.ui
        px = style.px
        pad, small = px(PADDING), style.font(MESSAGE_SIZE)
        left = self.panel.x + pad
        dim_color = rgba(style.color("text_dim"))
        caret = (self.ticks // CARET_BLINK_TICKS) % 2 == 0
        active = self.focus.focused(self._stops())
        for field in (self.name, self.address):
            field.draw(
                app.batch,
                app.text,
                style,
                focused=field is self.focused and active in {None, field.id},
                caret=caret,
            )
        self._text(
            tr("Games on your network"),
            (left, self.games_top - px(4)),
            TextStyle(small, dim_color, Anchor.BOTTOM_LEFT),
        )
        self._draw_count(
            self.games_first, self.game_rows, len(self.games), self.games_top
        )
        if not self.game_rows:
            self._text(
                tr("Looking for games...")
                if self.ticks < SEARCH_SECONDS * self.app.tick_rate
                else tr("No games found. Type an address."),
                (
                    left,
                    self.games_top + self.app.ui.fit_height(ROW_HEIGHT) / 2,
                ),
                TextStyle(
                    style.font(HEADER_SIZE), dim_color, Anchor.MIDDLE_LEFT
                ),
            )
        for row in self.game_rows:
            self._draw_row(row, mouse, active)
        if self.recent_rows:
            self._text(
                tr("Recent servers"),
                (left, self.recent_top - px(4)),
                TextStyle(small, dim_color, Anchor.BOTTOM_LEFT),
            )
            self._draw_count(
                self.recent_first,
                self.recent_rows,
                len(self._recent()),
                self.recent_top,
            )
        for row in self.recent_rows:
            self._draw_row(row, mouse, active)
        if self.message:
            self._draw_message(left, self.panel.w - 2 * pad)
        elif (
            self.recent_rows
            and not self.app.touch.enabled  # a finger has no right click
            and (
                self._focused_recent() is not None
                or self._recent_under(mouse) is not None
            )
        ):
            self._draw_message(
                left,
                self.panel.w - 2 * pad,
                tr("Delete or right-click: forget this server"),
                dim_color,
            )

    def _status(self) -> str:
        """Say what joining is waiting for.

        Returns:
            str: A line for the player.

        """
        if self.steam_lobby is not None:
            return tr("Entering the game through Steam")
        if self.session is not None:
            if self.arrived is not None and self.arrived[1] >= SHOW_PROGRESS:
                have, size = self.arrived
                return tr(
                    "Getting the world: {have} of {size} MB",
                    have=f"{have / MEGABYTE:.1f}",
                    size=f"{size / MEGABYTE:.1f}",
                )
            return tr("Connected. Getting the world...")
        return tr("Waiting for the server to answer")

    def _countdown(self, left: int) -> list[str]:
        """Say how long until giving up, unless the world is coming in.

        Returns:
            list[str]: The line, or none.

        """
        if self.arrived is not None and self.arrived[1] >= SHOW_PROGRESS:
            return []
        return [tr("Giving up in {seconds} s", seconds=left)]

    def _draw_connecting(self) -> None:
        app = self.app
        style = app.ui
        text_color = rgba(style.color("text"))
        dim_color = rgba(style.color("text_dim"))
        px = style.px
        size, pad, status_gap = (
            style.font(CONNECTING_SIZE),
            px(PADDING),
            px(STATUS_GAP),
        )
        x = self.panel.x + self.panel.w / 2
        y = self.panel.y + pad + size
        count = self.ticks // DOT_TICKS % DOT_CYCLE
        dots = "." * count + " " * (DOT_CYCLE - 1 - count)
        heading = wrap_to_width(
            app.text,
            tr("Connecting to {target}", target=self.target),
            size,
            self.panel.w - 2 * pad,
        )
        for index, line in enumerate(heading):
            last = index == len(heading) - 1
            self._text(
                line + (dots if last else ""),
                (x, y),
                TextStyle(size, text_color, Anchor.CENTER),
            )
            y += size + px(4)
        y += status_gap / 2
        left = max(
            0, JOIN_TIMEOUT_SECONDS - self.joining_ticks // app.tick_rate
        )
        for line in (self._status(), *self._countdown(left)):
            self._text(
                line,
                (x, y),
                TextStyle(style.font(STATUS_SIZE), dim_color, Anchor.CENTER),
            )
            y += status_gap

    def render(self) -> None:
        """Draw the screen."""
        app = self.app
        style = app.ui
        w = app.screen[0]
        mouse = app.window.mouse_pos
        text_color = rgba(style.color("text"))

        draw_menu_background(app, self.back, DIM)
        app.text.draw_shadowed(
            app.batch,
            tr("Multiplayer"),
            (w / 2, style.px(TITLE_Y)),
            TextStyle(style.font(32), text_color, Anchor.CENTER),
        )
        draw_panel(app.batch, self.panel, style)
        if self.joining:
            self._draw_connecting()
        else:
            self._draw_browsing(mouse)
        active = self.focus.focused(self._stops())
        for button in self.buttons:
            button.draw(
                app.batch, app.text, style, mouse, focused=button.id == active
            )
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
    current game, saving it, and joins the friend's. On the language
    question that comes first.
    """
    steam = app.steam
    game = _game_behind(scene)
    notice = steam.take_notice()
    if notice:
        if game is not None:
            game.show_notice(notice)
        if game is not scene:
            # The pause menu covers the game, so its notice is not seen.
            complain = getattr(scene, "complain", None)
            if complain is None:
                scene.notify(notice)
            else:
                complain(notice)
                scene.layout()  # its friends button may read differently now
        LOGGER.info("%s", notice)
    if isinstance(scene, LanguageScene):
        # The invite waits (Steam keeps it): the pick comes first, so the
        # game that follows is in the language the player chose.
        return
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
