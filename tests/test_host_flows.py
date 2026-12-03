# Copyright (c) 2026 Schunche
# ruff: file-ignore[private-member-access]
"""Typing an address, opening to LAN and the Steam fallbacks."""

from __future__ import annotations

import errno
import socket
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import steam as steam_module
from sch5n.client.app import App, Options
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.multiplayer import (
    HEADER_SIZE,
    PADDING,
    MultiplayerScene,
)
from sch5n.client.scenes.play import PlayScene
from sch5n.client.scenes.settings import (
    Option,
    OptionRow,
    Page,
    SettingsScene,
)
from sch5n.client.steam import Steam
from sch5n.client.window import WindowError
from sch5n.game.config import Settings
from sch5n.i18n import set_language, tr
from sch5n.net.client import DEFAULT_PORT, parse_address
from sch5n.net.notices import describe_connect_error
from tests.test_steam import FakeSteam

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture(params=["en", "hu"])
def language(request: pytest.FixtureRequest) -> Iterator[str]:
    """Run a test in English and in Hungarian.

    Yields:
        str: The language code.

    """
    set_language(request.param)
    yield request.param
    set_language("en")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("example.org", ("example.org", DEFAULT_PORT)),
        ("example.org:", ("example.org", DEFAULT_PORT)),
        (" host :5 ", ("host", 5)),
        ("[::1]", ("::1", DEFAULT_PORT)),
        ("[::1]:", ("::1", DEFAULT_PORT)),
        ("[fe80::1%eth0]:6", ("fe80::1%eth0", 6)),
        ("::1", ("::1", DEFAULT_PORT)),
        ("10.0.0.2:65535", ("10.0.0.2", 65535)),
    ],
)
def test_addresses_that_work(text: str, expected: tuple[str, int]) -> None:
    """Hostnames, IPv4 and IPv6 are read, with or without a port."""
    assert parse_address(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "[::1",
        "[::1]x",
        "[::1]5",
        "[]:5",
        "a:b:c",
        "fe80:::1:5",
        "http://example.org",
        "host:65536",
        "host:0",
        "host:²",
        "host:١٢",
    ],
)
def test_addresses_that_say_what_is_wrong(text: str, language: str) -> None:
    """Bad input gets a sentence in the language in use, no Python error."""
    with pytest.raises(ValueError, match=r".") as caught:
        parse_address(text)
    message = str(caught.value)
    assert "literal" not in message
    assert "{" not in message
    english = ("must be a number", "missing a closing", "Put an IPv6", "Type ")
    assert any(word in message for word in english) == (language == "en")


def test_a_port_error_names_the_range(language: str) -> None:
    """A port out of range tells what is allowed."""
    with pytest.raises(ValueError, match=r"65535") as caught:
        parse_address("host:70000")
    expected = "from 1 to 65535" if language == "en" else "1 és 65535 közötti"
    assert expected in str(caught.value)


def test_a_silent_server_hints_at_the_firewall(language: str) -> None:
    """A connection that never answers mentions the firewall."""
    text = describe_connect_error(TimeoutError(), "pc", 1)
    assert ("firewall" if language == "en" else "tűzfal") in text


def test_a_name_that_is_not_found_is_said(language: str) -> None:
    """An unknown host is named, with what to do."""
    text = describe_connect_error(socket.gaierror(), "nowhere", 1)
    assert "nowhere" in text
    assert ("Check" if language == "en" else "Ellenőrizd") in text


# Opening to LAN, from the pause menu.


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


@pytest.fixture
def busy_port() -> Iterator[int]:
    """Listen on a port, so that nobody else gets it.

    Yields:
        int: The port.

    """
    with socket.socket() as blocker:
        blocker.bind(("", 0))
        blocker.listen()
        yield blocker.getsockname()[1]


def open_menu(app: App, play: PlayScene) -> SettingsScene:
    """Show the pause menu over a game.

    Returns:
        SettingsScene: The menu.

    """
    menu = SettingsScene(app, back=play, in_game=True, page=Page.VIDEO)
    app.switch(menu)
    return menu


def test_a_busy_port_is_said_and_the_address_can_be_copied(
    app: App, busy_port: int, language: str
) -> None:
    """The host hears of the other port; the button then copies the address."""
    app.update_settings(
        multiplayer_port=busy_port, lan_announce=False, language=language
    )
    play = PlayScene.singleplayer(app)
    try:
        menu = open_menu(app, play)
        assert ("lan", tr("Open to LAN")) in menu._game_entries()
        menu._click_world_button("lan")
        assert play.server is not None
        port = play.server.port
        assert port is not None
        assert port != busy_port
        assert f"{port}" in menu.message
        assert f"{busy_port}" in menu.message
        # Not announced: others are told to type the address.
        assert ("type the address" if language == "en" else "címet") in (
            menu.message
        )
        ids = [id_ for id_, _ in menu._game_entries()]
        assert "lancopy" in ids
        assert "lan" not in ids
        menu._click_world_button("lancopy")
        assert app.window.clipboard.endswith(f":{port}")
        assert menu.message == tr("Copied {address}", address=play.lan_address)
        # The hint mentions the firewall, the address and the way to copy.
        hint = tr(
            "Others on your network join at {address}. Click to copy it. If "
            "they cannot connect, allow the game through your firewall.",
            address=play.lan_address,
        )
        assert str(port) in hint
        assert ("firewall" if language == "en" else "tűzfal") in hint
    finally:
        play.leave()
        app.update_settings(
            multiplayer_port=Settings().multiplayer_port,
            lan_announce=True,
            language="en",
        )


def test_a_port_the_system_refuses_is_not_called_busy(
    app: App, monkeypatch: pytest.MonkeyPatch, language: str
) -> None:
    """Without the right to use a port, "in use" would send the host off."""
    app.update_settings(multiplayer_port=80, language=language)
    play = PlayScene.singleplayer(app)
    try:
        assert play.server is not None
        listen = play.server.listen
        calls: list[int] = []

        def refuse_once(host: str, port: int, **options: bool) -> None:
            calls.append(port)
            if len(calls) == 1:
                raise PermissionError(errno.EACCES, "Permission denied")
            listen(host, port, **options)

        monkeypatch.setattr(play.server, "listen", refuse_once)
        play.open_to_lan()
        assert calls == [80, 0]
        assert play.lan_note.startswith(
            tr(
                "Port {port} cannot be used, so this game uses port {actual}.",
                port=80,
                actual=play.server.port,
            )
        )
        assert ("in use" if language == "en" else "foglalt") not in (
            play.lan_note
        )
    finally:
        play.leave()
        app.update_settings(
            multiplayer_port=Settings().multiplayer_port, language="en"
        )


@pytest.mark.parametrize("button", ["menu", "discard"])
def test_the_menu_warns_that_leaving_disconnects_guests(
    app: App, monkeypatch: pytest.MonkeyPatch, button: str, language: str
) -> None:
    """Save & Quit says so when somebody else is playing."""
    app.update_settings(language=language)
    play = PlayScene.singleplayer(app)
    try:
        menu = open_menu(app, play)
        menu.tight = False
        monkeypatch.setattr(menu.focus, "focused", lambda _stops: button)
        alone = menu._hint()
        assert not menu._others_playing()
        assert play.server is not None
        monkeypatch.setattr(
            type(play.server), "player_count", property(lambda _: 2)
        )
        assert menu._others_playing()
        warned = menu._hint()
        assert warned.startswith(alone)
        assert warned != alone
        assert ("disconnected" if language == "en" else "megszakad") in (
            warned
        )
    finally:
        play.leave()
        app.update_settings(language="en")


# Steam, or no Steam.


def test_steam_says_why_it_is_not_there(
    monkeypatch: pytest.MonkeyPatch, language: str
) -> None:
    """A friend's invite without Steam names the reason, in the language."""
    monkeypatch.delenv(steam_module.DISABLE_ENV, raising=False)
    monkeypatch.setattr(steam_module, "load_backend", lambda: None)
    reasons: dict[str, Steam] = {
        steam_module.TURNED_OFF: Steam.start(enabled=False),
        steam_module.NO_LIBRARY: Steam.start(),
        steam_module.NOT_RUNNING: Steam(None),
    }
    monkeypatch.setenv(steam_module.DISABLE_ENV, "1")
    reasons[steam_module.TURNED_OFF_HERE] = Steam.start()
    for english, steam in reasons.items():
        assert not steam.available
        assert steam.unavailable == tr(english)
        assert (steam.unavailable != english) == (language == "hu")
        results: list[tuple[int | None, str]] = []
        steam.join_lobby(
            1, lambda host, why, found=results: found.append((host, why))
        )
        assert results == [(None, tr(english))]


def test_steam_going_away_while_hosting_tells_the_host() -> None:
    """Friends cannot join any more: the host hears it, once."""
    fake = FakeSteam(fail="run_callbacks")
    steam = Steam(fake)
    steam.host_lobby("My world", 4)
    fake.finish()
    assert steam.hosting
    steam.tick()
    assert not steam.available
    assert not steam.hosting
    assert steam.take_notice() == tr(
        "Steam stopped working, so friends cannot join"
    )
    assert not steam.take_notice()
    assert steam.unavailable == tr(steam_module.NOT_RUNNING)


def test_the_steam_setting_says_when_steam_is_not_there(
    app: App, language: str
) -> None:
    """With Steam switched on but missing, its row says why."""
    app.update_settings(steam=True, language=language)
    app.steam = Steam(None)
    play = PlayScene.singleplayer(app)
    try:
        menu = open_menu(app, play)
        menu.show_page(Page.MULTIPLAYER)
        row = menu.row_index(OptionRow(Option.STEAM))
        hint = menu._row_hint(row)
        assert app.steam.unavailable in hint
        assert ("Right now" if language == "en" else "Jelenleg") in hint
    finally:
        play.leave()
        app.update_settings(steam=False, language="en")
        assert not app.steam.available


def test_switching_steam_on_does_not_say_it_is_switched_off(
    app: App, language: str
) -> None:
    """Steam was off at the start and is on now: the row says to restart."""
    app.update_settings(steam=True, language=language)
    app.steam = Steam.start(enabled=False)
    play = PlayScene.singleplayer(app)
    try:
        menu = open_menu(app, play)
        menu.show_page(Page.MULTIPLAYER)
        hint = menu._row_hint(menu.row_index(OptionRow(Option.STEAM)))
        assert app.steam.unavailable not in hint
        assert hint == tr(
            "Shares your Steam name and status with friends. Applies after a "
            "restart."
        )
    finally:
        play.leave()
        app.update_settings(steam=False, language="en")


@pytest.mark.parametrize("size", [(1280, 720), (640, 360)], ids=str)
def test_an_empty_list_points_at_the_address_field(
    app: App, size: tuple[int, int], language: str
) -> None:
    """With no game found, the line says to type an address, and fits."""
    app.update_settings(language=language)
    before = app.window.size
    app.window.set_size(size)
    app._update_viewport()
    try:
        screen = MultiplayerScene(app, back=MainMenu(app))
        text = tr("No games found. Type an address.")
        assert ("address" if language == "en" else "címet") in text
        width, _ = app.text.measure(text, app.ui.font(HEADER_SIZE))
        assert width <= screen.panel.w - 2 * app.ui.px(PADDING)
        screen.on_exit()
    finally:
        app.window.set_size(before)
        app._update_viewport()
        app.update_settings(language="en")


def test_the_pause_menu_buttons_stay_put_when_one_changes_its_label(
    app: App,
) -> None:
    """Asking "Sure?" or cycling the difficulty does not move the footer."""
    play = PlayScene.singleplayer(app)
    try:
        menu = open_menu(app, play)

        def places() -> dict[str, tuple[float, float, float]]:
            return {b.id: (b.rect.x, b.rect.y, b.rect.w) for b in menu.buttons}

        before = places()
        menu._click_world_button("discard")
        assert menu.discarding
        assert places() == before
        menu._withdraw()
        menu._click_world_button("difficulty")
        assert places() == before
    finally:
        play.leave()
