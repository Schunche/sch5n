# Copyright (c) 2026 Schunche
"""Finding games on the local network with multicast DNS (zeroconf).

Servers open to the network announce themselves; the multiplayer screen
browses for them. Both are best effort: networks that block multicast
just show no games, and players type the address instead.
"""

from __future__ import annotations

import socket
import threading
from dataclasses import dataclass
from importlib.util import find_spec
from itertools import chain
from time import monotonic
from typing import TYPE_CHECKING, override

import ifaddr
from zeroconf import (
    Error as ZeroconfError,
)
from zeroconf import (
    IPVersion,
    ServiceBrowser,
    ServiceInfo,
    ServiceListener,
    Zeroconf,
)
lazy import psutil

from sch5n.about import __version__
from sch5n.game.chat import sanitize
from sch5n.log.logger import LOGGER
from sch5n.net.protocol import PROTOCOL_VERSION

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

SERVICE_TYPE = "_sch5n._tcp.local."
RESOLVE_TIMEOUT_MS = 3000
CHECK_SECONDS = 20.0
"""How long a listed game may go unheard before the list asks it again.
Listeners are only told when a game appears, changes or says goodbye, and
the records they keep outlive a crash by 75 minutes (and by at least 19 on
python-zeroconf, which raises a short lifetime)."""
CHECK_TIMEOUT_MS = 1500
"""How long a game gets to answer a check."""
CHECKS_MISSED = 2
"""Unanswered checks after which a game leaves the list."""
_SERVICE_NAME_LIMIT = 60
"""mDNS instance names may be 63 bytes long."""
HAS_PSUTIL = find_spec("psutil") is not None
"""Whether psutil is installed. Android has no build of it; there the
network interfaces come from ifaddr, which zeroconf uses as well."""


def _ipv4_addresses() -> Iterator[str]:
    """IPv4 addresses of every network interface, loopback included.

    Yields:
        str: An address.

    """
    if HAS_PSUTIL:
        for address in chain.from_iterable(psutil.net_if_addrs().values()):
            if address.family == socket.AF_INET:
                yield address.address
        return
    for adapter in ifaddr.get_adapters():
        for ip in adapter.ips:
            if isinstance(ip.ip, str):
                yield ip.ip


def lan_addresses() -> list[str]:
    """IPv4 addresses of this computer on its networks, loopback excluded.

    Returns:
        list[str]: Addresses, like `"192.168.1.20"`.

    """
    return [
        address
        for address in _ipv4_addresses()
        if not address.startswith(("127.", "169.254."))
    ]


@dataclass(frozen=True, slots=True)
class LanGame:
    """A game announced on the local network."""

    name: str
    """The world's name."""
    host: str
    port: int
    players: int = 0
    """Players in the game when it was last announced."""
    max_players: int = 0
    """Players the game takes, 0 if the announcement does not say."""
    protocol: int = PROTOCOL_VERSION
    """Version of the network protocol the game speaks, 0 if unknown."""
    version: str = ""
    """Game version of the host, empty if the announcement does not say."""

    @property
    def address(self) -> str:
        """`host:port`, as typed to join."""
        return f"{self.host}:{self.port}"

    @property
    def compatible(self) -> bool:
        """Whether this version of the game can join."""
        return self.protocol == PROTOCOL_VERSION

    @property
    def full(self) -> bool:
        """Whether no more players fit."""
        return 0 < self.max_players <= self.players


MAX_DIGITS = 9
"""Longer numbers in an announcement are nonsense."""
MAX_ANNOUNCED = 10**6
"""Largest number of an announcement that is taken as it is."""
MAX_TITLE = 80
"""Longest game name or version shown for a game found on the network."""


def _number(text: str | None) -> int:
    """Read a number of an announcement, 0 if it is missing or invalid.

    Returns:
        int: A number, never negative.

    """
    if text is None or not text.isdecimal() or len(text) > MAX_DIGITS:
        return 0
    return min(int(text), MAX_ANNOUNCED)


def _in_background(task: Callable[[], None], name: str) -> None:
    threading.Thread(target=task, name=name, daemon=True).start()


class Announcer:
    """Announces a server on the local network until closed."""

    def __init__(
        self, name: str, port: int, players: int = 0, max_players: int = 0
    ) -> None:
        """Start announcing in the background.

        Args:
            name: Server name shown to players: the world's name.
            port: TCP port the server listens on.
            players: Players in the game now.
            max_players: Players the game takes.

        """
        self.name = name
        self.port = port
        self._lock = threading.Lock()
        self._zeroconf: Zeroconf | None = None
        self._info: ServiceInfo | None = None
        self._closed = False
        self._counts = (players, max_players)
        """The player counts to announce."""
        self._announced = (players, max_players)
        """The player counts the network was last told."""
        self._updating = False
        self._revision = 0
        """Counts the announcements. Listeners keep the records they have
        until they expire, and when a count goes back to an earlier value
        they take the stale record for the news; a new revision makes
        every announcement different."""
        _in_background(self._register, "sch5n-announce")

    def _properties(self, players: int, max_players: int) -> dict[str, str]:
        return {
            "name": self.name,
            "protocol": str(PROTOCOL_VERSION),
            "version": __version__,
            "players": str(players),
            "max_players": str(max_players),
            "revision": str(self._revision),
        }

    def _register(self) -> None:
        addresses = lan_addresses()
        if not addresses:
            LOGGER.info("No network to announce the game on")
            return
        label = "".join(c for c in self.name if c.isprintable() and c != ".")
        with self._lock:
            counts = self._announced = self._counts
        info = ServiceInfo(
            SERVICE_TYPE,
            f"{label[:_SERVICE_NAME_LIMIT] or "sch5n"}.{SERVICE_TYPE}",
            addresses=[socket.inet_aton(a) for a in addresses],
            port=self.port,
            properties=self._properties(*counts),
        )
        try:
            zeroconf = Zeroconf(ip_version=IPVersion.V4Only)
            zeroconf.register_service(info, allow_name_change=True)
        except (OSError, ZeroconfError) as error:
            LOGGER.warning("Could not announce the game: %s", error)
            return
        with self._lock:
            if self._closed:
                zeroconf.close()
                return
            self._zeroconf, self._info = zeroconf, info
        LOGGER.info("Announcing %r on %s", self.name, ", ".join(addresses))
        with self._lock:
            self._updating = True
        self._send_updates()

    def update(self, players: int, max_players: int) -> None:
        """Announce new player counts, without waiting for the network."""
        with self._lock:
            self._counts = (players, max_players)
            start = (
                not self._updating
                and self._info is not None
                and self._counts != self._announced
            )
            self._updating = self._updating or start
        if start:
            _in_background(self._send_updates, "sch5n-announce-update")

    def _send_updates(self) -> None:
        """Announce the latest counts until the network has them."""
        while True:
            with self._lock:
                zeroconf, info = self._zeroconf, self._info
                counts = self._counts
                if (
                    self._closed
                    or zeroconf is None
                    or info is None
                    or counts == self._announced
                ):
                    self._updating = False
                    return
                self._announced = counts
                self._revision += 1
            fresh = ServiceInfo(
                SERVICE_TYPE,
                info.name,
                addresses=info.addresses,
                server=info.server,
                port=self.port,
                properties=self._properties(*counts),
            )
            try:
                zeroconf.update_service(fresh)
            except (OSError, ZeroconfError, RuntimeError) as error:
                LOGGER.debug("Could not update the announcement: %s", error)
                with self._lock:
                    self._updating = False
                return

    def close(self, *, wait: bool = True) -> None:
        """Stop announcing.

        Withdrawing the announcement sends its goodbyes over the network,
        which takes a quarter of a second or so. With `wait` off that
        happens on another thread, which the game stays open for when it
        closes meanwhile, so the screen does not stop for it.
        """
        with self._lock:
            self._closed = True
            zeroconf, info = self._zeroconf, self._info
            self._zeroconf = None
        if zeroconf is None or info is None:
            return
        if wait:
            self._withdraw(zeroconf, info)
            return
        threading.Thread(
            target=self._withdraw,
            args=(zeroconf, info),
            name="sch5n-announce-close",
        ).start()

    @staticmethod
    def _withdraw(zeroconf: Zeroconf, info: ServiceInfo) -> None:
        try:
            zeroconf.unregister_service(info)
        except (OSError, ZeroconfError) as error:
            LOGGER.debug("Could not withdraw the announcement: %s", error)
        finally:
            # Whatever went wrong above, the sockets and threads go.
            zeroconf.close()


class _Listener(ServiceListener):
    """Resolves announced services into `LanGame`s."""

    def __init__(self, browser: Browser) -> None:
        self.browser = browser

    def _resolve(self, zc: Zeroconf, type_: str, name: str) -> None:
        def resolve() -> None:
            info = ServiceInfo(type_, name)
            if not info.request(zc, RESOLVE_TIMEOUT_MS):
                return
            addresses = info.parsed_addresses(IPVersion.V4Only)
            if not addresses or info.port is None:
                return
            properties = info.decoded_properties
            # Anybody on the network may announce anything: show it clean.
            title = sanitize(properties.get("name") or "", MAX_TITLE) or (
                sanitize(name.removesuffix(f".{SERVICE_TYPE}"), MAX_TITLE)
            )
            self.browser.found(
                name,
                LanGame(
                    title,
                    addresses[0],
                    info.port,
                    players=_number(properties.get("players")),
                    max_players=_number(properties.get("max_players")),
                    protocol=_number(properties.get("protocol")),
                    version=sanitize(
                        properties.get("version") or "", MAX_TITLE
                    ),
                ),
            )

        _in_background(resolve, "sch5n-resolve")

    @override
    def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        self._resolve(zc, type_, name)

    @override
    def update_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        self._resolve(zc, type_, name)

    @override
    def remove_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        self.browser.lost(name)


class Browser:
    """Collects the games announced on the local network until closed."""

    def __init__(self) -> None:
        """Start browsing in the background."""
        self._lock = threading.Lock()
        self._games: dict[str, LanGame] = {}
        self._heard: dict[str, float] = {}
        """When each listed game was last announced or answered a check."""
        self._missed: dict[str, int] = {}
        """Checks each game did not answer in a row. Games over
        `CHECKS_MISSED` are off the list but still asked, so one that was
        only slow comes back."""
        self._checking = False
        self._zeroconf: Zeroconf | None = None
        self._browser: ServiceBrowser | None = None
        self._closed = False
        _in_background(self._start, "sch5n-browse")

    def _start(self) -> None:
        try:
            zeroconf = Zeroconf(ip_version=IPVersion.V4Only)
            browser = ServiceBrowser(zeroconf, SERVICE_TYPE, _Listener(self))
        except (OSError, ZeroconfError) as error:
            LOGGER.warning("Could not look for games: %s", error)
            return
        with self._lock:
            if self._closed:
                # Closing the Zeroconf alone leaves the browser's thread.
                browser.cancel()
                zeroconf.close()
                return
            self._zeroconf = zeroconf
            self._browser = browser

    def found(self, key: str, game: LanGame) -> None:
        """Remember an announced game."""
        with self._lock:
            self._games[key] = game
            self._heard[key] = monotonic()
            self._missed.pop(key, None)

    def lost(self, key: str) -> None:
        """Forget a game that is no longer announced."""
        with self._lock:
            self._games.pop(key, None)
            self._heard.pop(key, None)
            self._missed.pop(key, None)

    @property
    def games(self) -> list[LanGame]:
        """Games found so far, by name, except those that stopped answering.

        Asking the games again happens in the background, now and then.
        """
        with self._lock:
            listed = sorted(
                (
                    game
                    for key, game in self._games.items()
                    if self._missed.get(key, 0) < CHECKS_MISSED
                ),
                key=lambda g: g.name,
            )
            due = not self._checking and any(
                monotonic() - heard > CHECK_SECONDS
                for heard in self._heard.values()
            )
            self._checking = self._checking or due
        if due:
            _in_background(self._check, "sch5n-check")
        return listed

    def _check(self) -> None:
        """Ask the games not heard from lately whether they are still there.

        A game that crashed, or lost its network, says no goodbye, so
        nothing else takes it off the list. The question goes out on a
        socket of its own: one with no memory of the answers it heard.
        """
        try:
            with self._lock:
                stale = [
                    key
                    for key, heard in self._heard.items()
                    if monotonic() - heard > CHECK_SECONDS
                ]
            try:
                zeroconf = Zeroconf(ip_version=IPVersion.V4Only)
            except (OSError, ZeroconfError) as error:
                LOGGER.debug("Could not check the games: %s", error)
                return
            try:
                for key in stale:
                    with self._lock:
                        if self._closed:
                            return
                    info = ServiceInfo(SERVICE_TYPE, key)
                    # Any answer shows the game is there, even a partial one.
                    answered = (
                        info.request(zeroconf, CHECK_TIMEOUT_MS)
                        or info.port is not None
                    )
                    self.checked(key, answered=answered)
            finally:
                zeroconf.close()
        finally:
            with self._lock:
                self._checking = False

    def checked(self, key: str, *, answered: bool) -> None:
        """Note whether a game answered the question whether it is there."""
        with self._lock:
            if key not in self._games:
                return
            if answered:
                self._heard[key] = monotonic()
                self._missed.pop(key, None)
                return
            self._heard[key] = monotonic()
            missed = self._missed.get(key, 0) + 1
            self._missed[key] = missed
            if missed == CHECKS_MISSED:
                LOGGER.info("%r does not answer, so it left the list", key)

    def close(self) -> None:
        """Stop browsing."""
        with self._lock:
            self._closed = True
            zeroconf, browser = self._zeroconf, self._browser
            self._zeroconf = self._browser = None
        if browser is not None:
            # Closing the Zeroconf alone leaves the browser's thread.
            browser.cancel()
        if zeroconf is not None:
            zeroconf.close()
