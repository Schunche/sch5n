# Copyright (c) 2026 Schunche
# ruff: file-ignore[private-member-access, any-type]
"""Join screen: Steam lobbies, keys, recent servers, drawing."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.scenes import multiplayer
from sch5n.client.scenes.language import LanguageScene
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.multiplayer import (
    MultiplayerScene,
    follow_steam,
    server_label,
)
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    WindowError,
)
from sch5n.game.config import RecentServer
from sch5n.net.client import SessionState
from sch5n.net.discovery import LanGame

if TYPE_CHECKING:
    from collections.abc import Iterator

LOBBY = 77
HOST = 5
SECOND = 2
TICKS = 1000


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with its own settings file.

    Yields:
        App: The application.

    """
    user = tmp_path_factory.mktemp("user")
    try:
        application = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


class FakeSteam:
    """Stands in for Steam, recording what the screen asks."""

    def __init__(self) -> None:
        """Start with no lobby and no requests."""
        self.lobby: int | None = None
        self.hub: Any = None
        self.name: str | None = "Steamer"
        self.joined: list[int] = []
        self.left = 0
        self.callback: Any = None
        self.notice = ""
        self.request: int | None = None

    def player_name(self) -> str | None:
        """Give the persona name.

        Returns:
            str | None: The name.

        """
        return self.name

    def join_lobby(self, lobby: int, done: Any) -> None:
        """Remember the callback instead of calling Steam."""
        self.joined.append(lobby)
        self.callback = done

    def leave_lobby(self) -> None:
        """Count leaving."""
        self.left += 1
        self.lobby = None

    def take_notice(self) -> str:
        """Hand out the notice once.

        Returns:
            str: The notice.

        """
        notice, self.notice = self.notice, ""
        return notice

    def take_join_request(self) -> int | None:
        """Hand out the join request once.

        Returns:
            int | None: The lobby.

        """
        request, self.request = self.request, None
        return request


@pytest.fixture
def steam(app: App, monkeypatch: pytest.MonkeyPatch) -> FakeSteam:
    """Replace Steam with a fake.

    Returns:
        FakeSteam: The fake.

    """
    fake = FakeSteam()
    monkeypatch.setattr(app, "steam", fake)
    return fake


@pytest.fixture
def screen(app: App) -> Iterator[MultiplayerScene]:
    """Show the screen with no recent servers.

    Yields:
        MultiplayerScene: The screen.

    """
    app.update_settings(recent_servers=[], player_name="Guest")
    scene = MultiplayerScene(app, back=MainMenu(app))
    app.switch(scene)
    yield scene
    scene.on_exit()


def click(pos: tuple[float, float]) -> MouseButtonEvent:
    """Create a left click.

    Returns:
        MouseButtonEvent: The event.

    """
    return MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos)


def press(key: int) -> KeyEvent:
    """Create a key press.

    Returns:
        KeyEvent: The event.

    """
    return KeyEvent(key, keys.PRESS, 0)


def test_server_label() -> None:
    """A world name comes before the address."""
    assert server_label("W", "a:1") == "W (a:1)"
    assert server_label("", "a:1") == "a:1"


def test_steam_join_fills_in_a_name_and_waits(
    app: App, screen: MultiplayerScene, steam: FakeSteam
) -> None:
    """No saved name: the Steam one is used; the screen shows it waits."""
    screen.name.text = " "
    screen.join_steam(LOBBY)
    assert steam.joined == [LOBBY]
    assert screen.joining
    assert screen.name.text == "Steamer"
    assert app.settings.player_name == "Steamer"
    assert screen._status() == "Entering the game through Steam"
    screen.render()
    app.batch.flush()
    screen.cancel()
    assert not screen.joining
    assert steam.left == 1


def test_steam_name_falls_back_to_player(
    app: App, screen: MultiplayerScene, steam: FakeSteam
) -> None:
    """Without a persona name the player is just "Player"."""
    app.update_settings(player_name=" ")
    steam.name = None
    screen.join_steam(LOBBY)
    assert app.settings.player_name == "Player"


def test_steam_join_again_cancels_the_first(
    screen: MultiplayerScene, steam: FakeSteam
) -> None:
    """A second request replaces the first; late answers are ignored."""
    screen.join_steam(LOBBY)
    first = steam.callback
    screen.join_steam(LOBBY + 1)
    assert screen.steam_lobby == LOBBY + 1
    # stale: the host left again
    first(HOST, "")
    assert steam.left >= SECOND
    assert screen.steam_lobby == LOBBY + 1
    first(None, "")
    assert screen.steam_lobby == LOBBY + 1


def test_lobby_failure_is_shown(
    screen: MultiplayerScene, steam: FakeSteam
) -> None:
    """A lobby that cannot be entered tells why, or that Steam is off."""
    screen.join_steam(LOBBY)
    steam.callback(None, "Lobby is full")
    assert not screen.joining
    assert screen.message == "Lobby is full"
    screen.join_steam(LOBBY)
    steam.callback(None, "")
    assert screen.message == "Steam is not running"
    screen.join_steam(LOBBY)
    steam.hub = None
    steam.callback(HOST, "")
    assert screen.message == "Steam is not running"


def test_lobby_entered_connects_through_the_hub(
    screen: MultiplayerScene,
    steam: FakeSteam,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With a host, a session starts; a closed one ends with a message."""
    made: list[Any] = []

    class Session:
        """A session that closes at once."""

        state = SessionState.CLOSED
        error = "Kicked by the host"
        world = None
        arriving = None

        def __init__(self, *args: object) -> None:
            made.append(args)

        def poll(self) -> None:
            """Do nothing."""

        def close(self) -> None:
            """Do nothing."""

    monkeypatch.setattr(multiplayer, "ClientSession", Session)
    steam.hub = SimpleNamespace(connect=lambda host: f"conn{host}")
    screen.join_steam(LOBBY)
    steam.callback(HOST, "")
    assert made[0][0] == f"conn{HOST}"
    assert screen._status() == "Connected. Getting the world..."
    screen.tick()
    assert not screen.joining
    assert screen.message == "You were kicked by the host."


def test_session_with_player_is_remembered_and_switches(
    app: App,
    screen: MultiplayerScene,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A joined session is saved as recent and the game starts."""
    world = SimpleNamespace(player=object(), server_name="Fun")
    session = SimpleNamespace(
        state=SessionState.PLAYING,
        error="",
        world=world,
        poll=lambda: None,
        arriving=None,
    )
    switched: list[Any] = []
    monkeypatch.setattr(multiplayer, "PlayScene", lambda _app, s: ("play", s))
    monkeypatch.setattr(app, "switch", switched.append)
    screen.session = session  # pyright: ignore[reportAttributeAccessIssue]
    screen.address_joined = "h:1"
    screen.tick()
    assert switched == [("play", session)]
    assert app.settings.recent_servers[0] == RecentServer(
        address="h:1", name="Fun"
    )
    # Nothing is remembered without an address (Steam) or a world.
    screen._remember(SimpleNamespace(world=None))  # pyright: ignore[reportArgumentType]
    screen.address_joined = ""
    screen._remember(session)  # pyright: ignore[reportArgumentType]
    assert len(app.settings.recent_servers) == 1


def test_dialer_error_is_shown(screen: MultiplayerScene) -> None:
    """A failed dial ends joining with its message."""
    screen.dialer = SimpleNamespace(  # pyright: ignore[reportAttributeAccessIssue]
        error="No luck", cancel=lambda: None, take=lambda: None
    )
    screen.tick()
    assert not screen.joining
    assert screen.message == "No luck"


def test_join_checks_name_and_address(screen: MultiplayerScene) -> None:
    """Missing names and bad addresses stay on the screen."""
    screen.name.text = "  "
    screen.join("127.0.0.1:1")
    assert screen.message == "Type your name first"
    assert screen.focused is screen.name
    screen.name.text = "Guest"
    screen.join("host:notaport")
    assert screen.message
    assert screen.focused is screen.address
    assert not screen.joining


def test_a_refused_join_hands_typing_back_to_the_field(
    screen: MultiplayerScene,
) -> None:
    """With Join the keyboard's stop, a refusal moves it to the field."""
    screen.focus.follow("join", screen._stops())
    screen.name.text = "  "
    screen._act("join")
    assert screen.focus.focused(screen._stops()) == "name"
    assert screen.focus.types_into_field(
        screen._stops(),
        screen._field_ids(),
    )


def test_keys_switch_fields_and_leave(
    app: App, screen: MultiplayerScene
) -> None:
    """Up and Down swap fields, typing goes to one, Esc goes back."""
    assert screen.focused is screen.address
    screen.on_event(press(keys.KEY_UP))
    assert screen.focused is screen.name
    screen.on_event(press(keys.KEY_DOWN))
    assert screen.focused is screen.address
    screen.on_event(KeyEvent(keys.KEY_TAB, keys.RELEASE, 0))
    screen.address.text = ""
    screen.on_event(CharEvent("x"))
    assert screen.address.text == "x"
    screen.on_event(press(keys.KEY_BACKSPACE))
    assert not screen.address.text
    assert screen.text_field is screen.address.rect
    screen.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is screen.back


def test_clicks_pick_fields_back_and_recent(
    app: App, screen: MultiplayerScene
) -> None:
    """Clicking fields focuses them; recent rows join; Back leaves."""
    app.update_settings(
        recent_servers=[
            RecentServer(address="127.0.0.1:1", name="Old"),
            RecentServer(address="[::1]:2"),
        ]
    )
    screen.layout()
    assert [r.label for r in screen.recent_rows] == ["Old", "[::1]:2"]
    screen.on_event(click(screen.name.rect.center))
    assert screen.focused is screen.name
    screen.on_event(click(screen.address.rect.center))
    assert screen.focused is screen.address
    screen.render()
    app.batch.flush()
    screen.on_event(click(screen.recent_rows[1].button.rect.center))
    assert screen.joining
    assert screen.target == "[::1]:2"
    assert screen.address_joined == "[::1]:2"
    screen.cancel()
    screen._click_recent(9)
    screen._click_game(9)
    assert not screen.joining
    screen.on_event(click((-5, -5)))
    back = next(b for b in screen.buttons if b.id == "back")
    screen.on_event(click(back.rect.center))
    assert app.pending_scene is screen.back


def test_join_button_and_message_drawing(
    app: App, screen: MultiplayerScene
) -> None:
    """The Join button joins; long names and messages draw."""
    screen.name.text = "Guest"
    screen.address.text = "127.0.0.1:1"
    screen.message = "word " * 40
    screen.render()
    app.batch.flush()
    join = next(b for b in screen.buttons if b.id == "join")
    screen.on_event(click(join.rect.center))
    assert screen.joining
    # ignored while joining
    screen.on_event(CharEvent("x"))
    assert screen.text_field is None
    screen.on_event(press(keys.KEY_TAB))
    screen.on_event(press(keys.KEY_ENTER))
    screen.on_event(click(join.rect.center))
    screen.cancel()


def test_long_row_labels_are_cut(app: App, screen: MultiplayerScene) -> None:
    """A world name too wide for its row is shortened with dots."""
    screen.games = [LanGame("W" * 200, "10.0.0.1", 1, players=1)]
    screen.layout()
    screen.render()
    app.batch.flush()
    assert screen._fit("W" * 200, 16, 100).endswith("...")
    assert screen._fit("W", 16, 1000) == "W"


def test_timeout_and_connecting_text(
    app: App, screen: MultiplayerScene
) -> None:
    """Too many ticks without an answer gives up."""
    screen.target = "pc:1"
    screen.dialer = SimpleNamespace(  # pyright: ignore[reportAttributeAccessIssue]
        error=None, cancel=lambda: None, take=lambda: None
    )
    screen.layout()
    screen.ticks = multiplayer.DOT_TICKS
    screen.render()
    app.batch.flush()
    screen.joining_ticks = TICKS * app.tick_rate
    screen.tick()
    assert "did not answer" in screen.message


def test_a_world_that_keeps_coming_in_is_not_given_up_on(
    app: App, screen: MultiplayerScene
) -> None:
    """A big world over a slow link takes longer than the wait for an answer.

    The wait restarts while more of the world comes in and the screen says
    how much has come; it ends only when the world stops coming.
    """
    megabyte = multiplayer.MEGABYTE
    size = 12 * megabyte
    state = SimpleNamespace(
        state=SessionState.JOINING,
        error="",
        world=None,
        arriving=(0, size),
        poll=lambda: None,
        close=lambda: None,
    )
    screen.target = "pc:1"
    screen.session = state  # pyright: ignore[reportAttributeAccessIssue]
    limit = multiplayer.JOIN_TIMEOUT_SECONDS * app.tick_rate
    # Three times the wait, a megabyte more every few seconds.
    for tick in range(3 * limit):
        if tick % (limit // 2) == 0:
            state.arriving = (tick // (limit // 2) * megabyte, size)
        screen.tick()
        assert screen.joining, f"gave up at tick {tick}"
    assert screen._status() == "Getting the world: 5.0 of 12.0 MB"
    screen.layout()
    screen.render()
    app.batch.flush()
    # Once nothing more comes the wait runs out as before.
    for _ in range(limit + 1):
        screen.tick()
    assert not screen.joining
    assert "10 seconds" in screen.message


def test_refresh_lists_compatible_games_first(
    screen: MultiplayerScene,
) -> None:
    """Found games are sorted, and the layout follows their number."""
    old = LanGame("A", "h", 1, protocol=0)
    new = LanGame("B", "h", 2)
    screen.browser = SimpleNamespace(games=[old, new], close=lambda: None)  # pyright: ignore[reportAttributeAccessIssue]
    screen._refresh_games()
    assert screen.games == [new, old]
    screen.browser = SimpleNamespace(games=[new], close=lambda: None)  # pyright: ignore[reportAttributeAccessIssue]
    screen._refresh_games()
    assert screen.games == [new]
    screen.browser = None
    screen._refresh_games()
    screen.notify("hi")
    assert screen.message == "hi"
    screen.on_event(MouseButtonEvent(keys.MOUSE_BUTTON_RIGHT, 1, 0, (0, 0)))


def test_a_new_game_does_not_move_the_listed_ones(
    screen: MultiplayerScene,
) -> None:
    """A new game goes last; a click just after rows moved is ignored."""
    first = LanGame("Z", "h", 1)
    second = LanGame("A", "h", 2)
    screen.browser = SimpleNamespace(games=[first], close=lambda: None)  # pyright: ignore[reportAttributeAccessIssue]
    screen._refresh_games()
    screen.ticks = 1000
    screen.browser = SimpleNamespace(games=[second, first], close=lambda: None)  # pyright: ignore[reportAttributeAccessIssue]
    screen._refresh_games()
    assert screen.games == [first, second]
    screen.browser = SimpleNamespace(games=[second], close=lambda: None)  # pyright: ignore[reportAttributeAccessIssue]
    screen._refresh_games()
    assert screen.games == [second]
    screen._click_game(0)
    assert not screen.joining
    screen.ticks += multiplayer.SETTLE_TICKS
    screen._click_game(0)
    assert screen.joining
    screen.cancel()


def test_a_new_game_keeps_the_keyboard_on_its_button(
    screen: MultiplayerScene,
) -> None:
    """Rows that appear above the focus do not move it to another button."""
    screen.app.update_settings(
        recent_servers=[RecentServer(address="127.0.0.1:1", name="Old")]
    )
    screen.layout()
    screen.focus.follow("recent:0", screen._stops())
    screen.browser = SimpleNamespace(
        games=[LanGame("A", "h", 1)], close=lambda: None
    )  # pyright: ignore[reportAttributeAccessIssue]
    screen._refresh_games()
    assert screen.focus.focused(screen._stops()) == "recent:0"


def test_enter_creates_a_browser_once(screen: MultiplayerScene) -> None:
    """Entering starts a browser; exiting closes it."""
    screen.on_enter()
    browser = screen.browser
    assert browser is not None
    screen.on_enter()
    assert screen.browser is browser
    screen.on_exit()
    assert screen.browser is None


# follow_steam


def test_follow_steam_nothing_to_do(app: App, steam: FakeSteam) -> None:
    """No request, no change."""
    scene = MainMenu(app)
    follow_steam(app, scene)
    steam.request = LOBBY
    steam.lobby = LOBBY
    follow_steam(app, scene)


def test_follow_steam_joins_from_the_screen(
    app: App, screen: MultiplayerScene, steam: FakeSteam
) -> None:
    """On the join screen the lobby is joined in place."""
    steam.request = LOBBY
    follow_steam(app, screen)
    assert screen.steam_lobby == LOBBY


def test_follow_steam_opens_the_screen_elsewhere(
    app: App, steam: FakeSteam
) -> None:
    """From the menu, a join screen opens for the lobby."""
    steam.request = LOBBY
    follow_steam(app, MainMenu(app))
    scene = app.pending_scene
    assert isinstance(scene, MultiplayerScene)
    assert scene.steam_lobby == LOBBY
    scene.on_exit()


def test_follow_steam_waits_for_the_language_pick(
    app: App, steam: FakeSteam
) -> None:
    """An invite accepted on the language question is joined after it."""
    steam.request = LOBBY
    picker = LanguageScene(app, lambda: MainMenu(app))
    before = app.pending_scene
    follow_steam(app, picker)
    assert app.pending_scene is before
    assert steam.request == LOBBY  # still waiting
    picker.on_button("en")
    menu = app.pending_scene
    assert menu is not None
    assert menu is not before
    follow_steam(app, menu)
    scene = app.pending_scene
    assert isinstance(scene, MultiplayerScene)
    assert scene.steam_lobby == LOBBY
    scene.on_exit()


def test_the_language_pick_names_a_new_player_in_that_language(
    app: App,
) -> None:
    """The default name becomes the language's word; a chosen one stays."""
    app.update_settings(player_name="Player")
    picker = LanguageScene(app, lambda: MainMenu(app))
    picker.on_button("en")
    assert app.settings.player_name == "Player"
    picker.on_button("hu")
    assert app.settings.player_name == "Játékos"
    app.update_settings(player_name="Bob")
    picker.on_button("hu")
    assert app.settings.player_name == "Bob"


def test_escape_on_the_language_question_does_not_quit(app: App) -> None:
    """Esc has nowhere to go back to, and keeps the question open."""
    picker = LanguageScene(app, lambda: MainMenu(app))
    before = app.pending_scene
    picker.on_event(press(keys.KEY_ESCAPE))
    picker.on_event(KeyEvent(keys.KEY_ESCAPE, keys.RELEASE, 0))
    assert not app.window.should_close
    assert app.pending_scene is before


def test_follow_steam_notices_reach_the_game(
    app: App, steam: FakeSteam, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Notices show in the game behind, and the game is left to join."""
    shown: list[str] = []
    left: list[bool] = []
    game = SimpleNamespace(
        show_notice=shown.append, leave=lambda: left.append(True)
    )
    monkeypatch.setattr(multiplayer, "_game_behind", lambda _scene: game)
    steam.notice = "Friend joined"
    steam.request = LOBBY
    follow_steam(app, MainMenu(app))
    assert shown == ["Friend joined"]
    assert left == [True]
    scene = app.pending_scene
    assert isinstance(scene, MultiplayerScene)
    scene.on_exit()


def test_game_behind_finds_a_play_scene(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A scene is its own game, or has one in `back`; others have none."""

    class FakePlay:
        """A game."""

    monkeypatch.setattr(multiplayer, "PlayScene", FakePlay)
    game = FakePlay()
    assert multiplayer._game_behind(game) is game  # pyright: ignore[reportArgumentType]
    over = SimpleNamespace(back=game)
    assert multiplayer._game_behind(over) is game  # pyright: ignore[reportArgumentType]
    assert multiplayer._game_behind(MainMenu(app)) is None


def test_recent_servers_can_be_forgotten(
    app: App, screen: MultiplayerScene
) -> None:
    """Delete or a right click drops a recent server and keeps the focus."""
    app.update_settings(
        recent_servers=[
            RecentServer(address="10.0.0.1:1", name="A"),
            RecentServer(address="10.0.0.2:2", name="B"),
            RecentServer(address="10.0.0.3:3", name="C"),
        ]
    )
    screen.layout()
    screen.focus.follow("recent:1", screen._stops())
    screen.on_event(press(keys.KEY_DELETE))
    assert [e.name for e in app.settings.recent_servers] == ["A", "C"]
    assert screen.focus.focused(screen._stops()) == "recent:1"
    screen.render()
    app.batch.flush()
    right = MouseButtonEvent(
        keys.MOUSE_BUTTON_RIGHT,
        keys.PRESS,
        0,
        screen.recent_rows[0].button.rect.center,
    )
    screen.on_event(right)
    assert [e.name for e in app.settings.recent_servers] == ["C"]
    screen.forget(5)
    assert len(app.settings.recent_servers) == 1


def test_the_forget_hint_is_for_a_mouse_and_a_keyboard(
    app: App, screen: MultiplayerScene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A touch screen has neither a right click nor a Delete key to name."""
    app.update_settings(recent_servers=[RecentServer(address="10.0.0.1:1")])
    screen.layout()
    shown: list[str] = []
    monkeypatch.setattr(
        screen,
        "_draw_message",
        lambda _left, _width, text="", *_rest: shown.append(text),
    )
    screen.focus.follow("recent:0", screen._stops())
    screen.render()
    assert shown == ["Delete or right-click: forget this server"]
    shown.clear()
    monkeypatch.setattr(app.touch, "enabled", True)
    screen.render()
    assert not shown


def test_recent_server_listed_on_the_network_is_hidden(
    app: App, screen: MultiplayerScene
) -> None:
    """A game found on the network is not also listed as recent."""
    app.update_settings(
        recent_servers=[
            RecentServer(address="10.0.0.1:1", name="A"),
            RecentServer(address="10.0.0.2:2", name="B"),
        ]
    )
    screen.layout()
    assert len(screen.recent_rows) == len(app.settings.recent_servers)
    screen.games = [LanGame("A", "10.0.0.1", 1, players=1)]
    screen.layout()
    assert [r.label for r in screen.recent_rows] == ["B"]
    screen.render()
    app.batch.flush()
    screen.games = []
    screen.layout()
    assert len(screen.recent_rows) == len(app.settings.recent_servers)


def test_typing_clears_a_complaint_about_the_fields(
    app: App, screen: MultiplayerScene
) -> None:
    """A message about a bad field goes away when the field is edited."""
    del app
    screen.name.text = ""
    screen.join()
    assert screen.message
    assert screen.focused is screen.name
    screen.on_event(CharEvent("G"))
    assert not screen.message
    screen.address.text = "a:b:c"
    screen.join()
    assert screen.message
    screen.on_event(press(keys.KEY_BACKSPACE))
    assert not screen.message
