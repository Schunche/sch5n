# Copyright (c) 2026 Schunche
"""LAN discovery against a fake zeroconf, without any network."""

import threading
from typing import TYPE_CHECKING, Self

import pytest
from zeroconf import Error as ZeroconfError

from sch5n.net import discovery
from sch5n.net.discovery import Announcer, Browser, LanGame

if TYPE_CHECKING:
    from collections.abc import Callable

PORT = 4321
PLAYERS = 2
MAX_PLAYERS = 4


class FakeZeroconf:
    """Records what is registered, or fails on request."""

    fail_register: type[Exception] | None = None
    fail_update: type[Exception] | None = None
    fail_unregister = False
    instances: list[FakeZeroconf] = []  # ruff: ignore[mutable-class-default]

    def __init__(self, **_: object) -> None:  # ruff: ignore[undocumented-public-init]
        self.registered: list[object] = []
        self.updates: list[object] = []
        self.closed = False
        FakeZeroconf.instances.append(self)

    def register_service(self, info: object, **_: object) -> None:
        """Register, or raise."""
        if self.fail_register is not None:
            raise self.fail_register
        self.registered.append(info)

    def update_service(self, info: object) -> None:
        """Update, or raise."""
        if self.fail_update is not None:
            raise self.fail_update
        self.updates.append(info)

    def unregister_service(self, _: object) -> None:
        """Withdraw, or raise."""  # ruff: ignore[docstring-missing-exception]
        if self.fail_unregister:
            raise OSError

    def close(self) -> None:
        """Remember being closed."""
        self.closed = True


class FakeBrowser:
    """Remembers being cancelled, which ends the real browser's thread."""

    instances: list[FakeBrowser] = []  # ruff: ignore[mutable-class-default]

    def __init__(self, *_: object) -> None:  # ruff: ignore[undocumented-public-init]
        self.cancelled = False
        FakeBrowser.instances.append(self)

    def cancel(self) -> None:
        """Remember being cancelled."""
        self.cancelled = True


@pytest.fixture(autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def fake(monkeypatch: pytest.MonkeyPatch) -> type[FakeZeroconf]:
    """Replace zeroconf and run background work on the spot.

    Returns:
        type[FakeZeroconf]: The fake, reset for this test.

    """
    FakeZeroconf.instances = []
    FakeZeroconf.fail_register = None
    FakeZeroconf.fail_update = None
    FakeZeroconf.fail_unregister = False
    FakeBrowser.instances = []
    monkeypatch.setattr(discovery, "Zeroconf", FakeZeroconf)
    monkeypatch.setattr(discovery, "ServiceBrowser", FakeBrowser)
    monkeypatch.setattr(
        discovery, "_in_background", lambda task, _name: task()
    )
    monkeypatch.setattr(discovery, "lan_addresses", lambda: ["192.168.1.5"])
    return FakeZeroconf


def test_lan_game_properties() -> None:
    """Games know their address, compatibility and fullness."""
    game = LanGame("w", "1.2.3.4", PORT, PLAYERS, PLAYERS)
    assert game.address == f"1.2.3.4:{PORT}"
    assert game.compatible
    assert game.full
    assert not LanGame("w", "h", PORT, protocol=-1).compatible
    assert not LanGame("w", "h", PORT, 1, 0).full


@pytest.mark.parametrize(
    ("text", "number"),
    [
        (None, 0),
        ("x", 0),
        ("-3", 0),
        ("7", 7),
        ("9" * 5000, 0),
        ("999999999", discovery.MAX_ANNOUNCED),
    ],
)
def test_number(text: str | None, number: int) -> None:
    """Bad counts in announcements read as zero."""
    assert discovery._number(text) == number  # ruff: ignore[private-member-access]


def test_addresses_without_psutil(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ifaddr feeds the address list when psutil is missing."""

    class Ip:  # ruff: ignore[class-as-data-structure]
        def __init__(self, ip: object) -> None:
            self.ip = ip

    class Adapter:
        ips = (Ip("10.0.0.2"), Ip("127.0.0.1"), Ip(("v6", 0, 0)))

    monkeypatch.setattr(discovery, "HAS_PSUTIL", False)
    monkeypatch.setattr(discovery.ifaddr, "get_adapters", lambda: [Adapter()])
    assert list(discovery._ipv4_addresses()) == ["10.0.0.2", "127.0.0.1"]  # ruff: ignore[private-member-access]


def test_lan_addresses_skip_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    """Loopback and link local addresses are not announced."""
    monkeypatch.undo()
    monkeypatch.setattr(
        discovery,
        "_ipv4_addresses",
        lambda: iter(["127.0.0.1", "169.254.1.1", "10.0.0.2"]),
    )
    assert discovery.lan_addresses() == ["10.0.0.2"]


def test_announcer_registers_and_updates(fake: type[FakeZeroconf]) -> None:
    """Counts changes are pushed, and close withdraws the service."""
    announcer = Announcer("My. World", PORT)
    zeroconf = fake.instances[0]
    assert len(zeroconf.registered) == 1
    announcer.update(PLAYERS, MAX_PLAYERS)
    assert len(zeroconf.updates) == 1
    # Same counts again need no new announcement.
    announcer.update(PLAYERS, MAX_PLAYERS)
    assert len(zeroconf.updates) == 1
    announcer.close()
    assert zeroconf.closed
    # Closing twice and updating after closing are harmless.
    announcer.close()
    announcer.update(0, 0)
    assert len(zeroconf.updates) == 1


def test_announcer_can_say_goodbye_on_another_thread(
    fake: type[FakeZeroconf],
) -> None:
    """With `wait` off, close returns while the goodbyes are still sent."""
    announcer = Announcer("w", PORT)
    zeroconf = fake.instances[0]
    announcer.close(wait=False)
    for thread in threading.enumerate():
        if thread.name == "sch5n-announce-close":
            thread.join()
    assert zeroconf.closed


def test_announcer_closes_zeroconf_when_the_goodbye_fails(
    fake: type[FakeZeroconf], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unexpected error while withdrawing still closes zeroconf."""
    announcer = Announcer("w", PORT)
    zeroconf = fake.instances[0]

    def boom(_: object) -> None:
        raise RuntimeError

    monkeypatch.setattr(zeroconf, "unregister_service", boom)
    with pytest.raises(RuntimeError):
        announcer.close()
    assert zeroconf.closed


def test_announcer_without_network(
    fake: type[FakeZeroconf], monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no address nothing is registered."""
    monkeypatch.setattr(discovery, "lan_addresses", list)
    announcer = Announcer("w", PORT)
    assert not fake.instances
    announcer.update(1, 1)
    announcer.close()


@pytest.mark.parametrize("error", [OSError, ZeroconfError])
def test_announcer_survives_register_failure(
    fake: type[FakeZeroconf], error: type[Exception]
) -> None:
    """A network that refuses is logged, not raised."""
    fake.fail_register = error
    announcer = Announcer("w", PORT)
    announcer.update(1, 1)
    announcer.close()


def test_announcer_survives_update_failure(fake: type[FakeZeroconf]) -> None:
    """A failed update stops the update loop quietly."""
    announcer = Announcer("w", PORT)
    fake.fail_update = RuntimeError
    announcer.update(PLAYERS, MAX_PLAYERS)
    fake.fail_update = None
    # The loop is free to run again afterwards.
    announcer.update(MAX_PLAYERS, MAX_PLAYERS)
    assert len(fake.instances[0].updates) == 1


def test_announcer_close_errors_are_swallowed(
    fake: type[FakeZeroconf],
) -> None:
    """A failing unregister still closes the socket."""
    announcer = Announcer("w", PORT)
    fake.fail_unregister = True
    announcer.close()
    assert fake.instances[0].closed


def test_announcer_closed_during_registration(
    fake: type[FakeZeroconf], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Closing before registration finishes shuts the new socket."""
    tasks: list[Callable[[], None]] = []
    monkeypatch.setattr(
        discovery, "_in_background", lambda task, _name: tasks.append(task)
    )
    announcer = Announcer("w", PORT)
    announcer.close()
    tasks[0]()
    assert fake.instances[0].closed


def test_browser_collects_and_forgets(fake: type[FakeZeroconf]) -> None:
    """Found games are listed by name until lost."""
    browser = Browser()
    browser.found("b", LanGame("b", "h", PORT))
    browser.found("a", LanGame("a", "h", PORT))
    assert [g.name for g in browser.games] == ["a", "b"]
    browser.lost("a")
    browser.lost("missing")
    assert [g.name for g in browser.games] == ["b"]
    browser.close()
    assert fake.instances[0].closed
    # Closing the Zeroconf alone would leave the browser's thread running.
    assert FakeBrowser.instances[0].cancelled
    browser.close()


def test_a_game_that_stops_answering_leaves_the_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Games not heard from are asked again; silent ones drop off."""
    now = [100.0]
    monkeypatch.setattr(discovery, "monotonic", lambda: now[0])
    tasks: list[Callable[[], None]] = []
    monkeypatch.setattr(
        discovery, "_in_background", lambda task, _name: tasks.append(task)
    )
    browser = Browser()
    tasks.clear()
    browser.found("a", LanGame("a", "h", PORT))
    assert [g.name for g in browser.games] == ["a"]
    assert not tasks  # just heard: nothing to ask
    now[0] += discovery.CHECK_SECONDS + 1
    assert [g.name for g in browser.games] == ["a"]
    assert len(tasks) == 1  # due: asked in the background
    assert [g.name for g in browser.games] == ["a"]
    assert len(tasks) == 1  # not twice at once
    for _ in range(discovery.CHECKS_MISSED):
        browser.checked("a", answered=False)
    assert not browser.games
    # Still asked, so a slow one is back when it answers.
    browser.checked("a", answered=True)
    assert [g.name for g in browser.games] == ["a"]
    # What has said goodbye is not asked, and nothing else is remembered.
    browser.lost("a")
    browser.checked("a", answered=False)
    assert not browser.games


def test_checking_the_games_asks_each_stale_one(
    fake: type[FakeZeroconf], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check opens its own socket, asks the old games and closes it."""
    now = [100.0]
    monkeypatch.setattr(discovery, "monotonic", lambda: now[0])
    asked: list[str] = []

    class Asked(FakeInfo):
        port = None

        def __init__(self, _type: str, name: str) -> None:
            super().__init__()
            self.name = name

        def request(self, *_: object) -> bool:
            asked.append(self.name)
            return self.name in {"up", "fresh"}

    monkeypatch.setattr(discovery, "ServiceInfo", Asked)
    browser = Browser()
    browser.found("up", LanGame("up", "h", PORT))
    browser.found("down", LanGame("down", "h", PORT))
    now[0] += discovery.CHECK_SECONDS + 1
    browser.found("fresh", LanGame("fresh", "h", PORT))
    assert len(browser.games) == 3  # ruff: ignore[magic-value-comparison]
    assert sorted(asked) == ["down", "up"]
    assert fake.instances[-1].closed
    for _ in range(discovery.CHECKS_MISSED):
        now[0] += discovery.CHECK_SECONDS + 1
        browser._check()  # ruff: ignore[private-member-access]
    assert [g.name for g in browser.games] == ["fresh", "up"]
    browser.close()


def test_browser_failure_and_early_close(
    fake: type[FakeZeroconf], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Browsing failures leave an empty list; early close frees sockets."""

    def broken(*_: object) -> None:
        raise OSError

    monkeypatch.setattr(discovery, "ServiceBrowser", broken)
    assert Browser().games == []
    monkeypatch.setattr(discovery, "ServiceBrowser", FakeBrowser)
    tasks: list[Callable[[], None]] = []
    monkeypatch.setattr(
        discovery, "_in_background", lambda task, _name: tasks.append(task)
    )
    late = Browser()
    late.close()
    tasks[0]()
    assert fake.instances[-1].closed
    assert FakeBrowser.instances[-1].cancelled


class FakeInfo:
    """A resolved service."""

    answer = True
    port: int | None = PORT
    addresses: tuple[str, ...] = ("10.0.0.9",)
    decoded_properties: dict[str, str | None]

    def __init__(self, *_: object, **_kw: object) -> None:  # ruff: ignore[undocumented-public-init]
        self.decoded_properties = {
            "name": "Lan",
            "players": "1",
            "max_players": "x",
            "protocol": str(discovery.PROTOCOL_VERSION),
            "version": "9",
        }

    def request(self, *_: object) -> bool:
        """Say whether the service answered.

        Returns:
            bool: The configured answer.

        """
        return self.answer

    def parsed_addresses(self, *_: object) -> list[str]:
        """List the addresses.

        Returns:
            list[str]: The configured addresses.

        """
        return list(self.addresses)

    def __enter__(self) -> Self:
        """Enter.

        Returns:
            Self: This.

        """
        return self


class HostileInfo(FakeInfo):
    """A service announced by somebody who means harm."""

    def __init__(self, *_: object, **_kw: object) -> None:  # ruff: ignore[undocumented-public-init]
        super().__init__()
        self.decoded_properties = {
            "name": "bad\x00\n" + "x" * 300,
            "players": "9" * 5000,
            "max_players": "999999999",
            "protocol": "1",
            "version": "v" * 300,
        }


def test_a_hostile_announcement_is_shown_clean(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Names are cleaned and cut, absurd counts are made harmless."""
    monkeypatch.setattr(discovery, "ServiceInfo", HostileInfo)
    browser = Browser()
    listener = discovery._Listener(browser)  # ruff: ignore[private-member-access]
    listener.add_service(
        FakeZeroconf(),  # pyright: ignore[reportArgumentType]
        discovery.SERVICE_TYPE,
        f"x.{discovery.SERVICE_TYPE}",
    )
    (game,) = browser.games
    assert len(game.name) <= discovery.MAX_TITLE
    assert game.name.startswith("bad x")
    assert len(game.version) <= discovery.MAX_TITLE
    assert game.players == 0
    assert game.max_players == discovery.MAX_ANNOUNCED


def test_listener_resolves_services(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A resolved announcement becomes a game; failures are ignored."""
    monkeypatch.setattr(discovery, "ServiceInfo", FakeInfo)
    browser = Browser()
    listener = discovery._Listener(browser)  # ruff: ignore[private-member-access]
    name = f"x.{discovery.SERVICE_TYPE}"
    listener.add_service(
        FakeZeroconf(),  # pyright: ignore[reportArgumentType]
        discovery.SERVICE_TYPE,
        name,
    )
    (game,) = browser.games
    assert (game.name, game.host, game.port) == ("Lan", "10.0.0.9", PORT)
    assert game.players == 1
    assert game.max_players == 0
    assert game.version == "9"
    listener.remove_service(
        FakeZeroconf(),  # pyright: ignore[reportArgumentType]
        discovery.SERVICE_TYPE,
        name,
    )
    assert not browser.games
    for attribute, value in (
        ("answer", False),
        ("addresses", ()),
        ("port", None),
    ):
        monkeypatch.setattr(FakeInfo, attribute, value)
        listener.update_service(
            FakeZeroconf(),  # pyright: ignore[reportArgumentType]
            discovery.SERVICE_TYPE,
            name,
        )
        assert not browser.games
        monkeypatch.undo()
        monkeypatch.setattr(discovery, "ServiceInfo", FakeInfo)
