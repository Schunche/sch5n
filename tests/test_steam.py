# Copyright (c) 2026 Schunche
"""Steam integration, with a fake Steam in place of the real library."""

from __future__ import annotations

import importlib.util
import types
from typing import TYPE_CHECKING

import pytest

from sch5n.client import steam as steam_module
from sch5n.client.steam import (
    CONNECT_KEY,
    DISABLE_ENV,
    HOST_KEY,
    MAX_STATUS_LENGTH,
    STATUS_KEY,
    Steam,
    clean_name,
    load_backend,
    lobby_from_connect,
)
from sch5n.game.config import MAX_NAME_LENGTH
from sch5n.net.protocol import MAX_CLIENT_FRAME, decode_client_message

if TYPE_CHECKING:
    from collections.abc import Callable

OWN_ID = 76561197960287930
FRIEND_ID = 76561197960287931
LOBBY = 109775241000000001
FRIEND_LOBBY = 109775241000000002


class FakeSteam:  # ruff: ignore[too-many-public-methods]
    """Records calls; can be told to fail."""

    def __init__(
        self, *, running: bool = True, name: str = "Gabe", fail: str = ""
    ) -> None:
        """Act as a Steam client."""
        self.running = running
        self.name = name
        self.fail = fail
        self.presence: dict[str, str] = {}
        self.sent: list[str] = []
        self.callbacks = 0
        self.shut_down = 0
        self.no_lobby = False
        self.max_members = 0
        self.pending: list[Callable[[], None]] = []
        self.lobbies: dict[int, dict[str, str]] = {}
        self.owners: dict[int, int] = {}
        self.members: dict[int, list[int]] = {}
        self.left: list[int] = []
        self.invited: list[int] = []
        self.joins: list[int] = []
        self.achievements: list[tuple[str, bool]] = []
        self.nicknames: dict[int, str] = {}

    def _maybe_fail(self, call: str) -> None:
        if self.fail == call:
            msg = f"{call} broke"
            raise RuntimeError(msg)

    def initialize(self) -> bool:
        """Connect, unless told not to run.

        Returns:
            bool: Whether Steam runs.

        """
        self._maybe_fail("initialize")
        return self.running

    def persona_name(self) -> str:
        """Give the fake name.

        Returns:
            str: The name.

        """
        self._maybe_fail("persona_name")
        return self.name

    def nickname(self, steam_id: int) -> str:
        """Give the fake nickname.

        Returns:
            str: The nickname, empty for none.

        """
        self._maybe_fail("nickname")
        return self.nicknames.get(steam_id, "")

    def set_presence(self, key: str, value: str) -> None:
        """Record a status."""
        self._maybe_fail("set_presence")
        self.presence[key] = value
        self.sent.append(value)

    def clear_presence(self) -> None:
        """Forget statuses."""
        self.presence.clear()

    def run_callbacks(self) -> None:
        """Count calls."""
        self._maybe_fail("run_callbacks")
        self.callbacks += 1

    def shutdown(self) -> None:
        """Count shutdowns."""
        self.shut_down += 1

    # Lobbies.

    def steam_id(self) -> int:  # ruff: ignore[no-self-use]
        """Give the fake user's id.

        Returns:
            int: The id.

        """
        return OWN_ID

    def create_lobby(
        self, max_members: int, done: Callable[[int | None], None]
    ) -> None:
        """Make a lobby, or fail when told to."""
        self._maybe_fail("create_lobby")
        self.max_members = max_members
        self.pending.append(lambda: done(None if self.no_lobby else LOBBY))

    def join_lobby(self, lobby: int, done: Callable[[bool], None]) -> None:
        """Enter a lobby, if it exists."""
        self.pending.append(lambda: done(lobby in self.lobbies))

    def leave_lobby(self, lobby: int) -> None:
        """Record leaving."""
        self.left.append(lobby)

    def set_lobby_data(self, lobby: int, key: str, value: str) -> None:
        """Store a lobby value."""
        self.lobbies.setdefault(lobby, {})[key] = value

    def lobby_data(self, lobby: int, key: str) -> str:
        """Read a lobby value.

        Returns:
            str: The value, empty when unset.

        """
        return self.lobbies.get(lobby, {}).get(key, "")

    def lobby_owner(self, lobby: int) -> int:
        """Give the lobby's owner.

        Returns:
            int: Its Steam id.

        """
        return self.owners.get(lobby, 0)

    def lobby_members(self, lobby: int) -> list[int]:
        """Give the lobby's members.

        Returns:
            list[int]: Their Steam ids.

        """
        return self.members.get(lobby, [])

    def invite_overlay(self, lobby: int) -> None:
        """Record opening the overlay."""
        self.invited.append(lobby)

    def take_join_requests(self) -> list[int]:
        """Take the lobbies chosen in Steam.

        Returns:
            list[int]: The lobbies.

        """
        joins, self.joins = self.joins, []
        return joins

    def finish(self) -> None:
        """Deliver the results of asynchronous calls, like Steam does."""
        pending, self.pending = self.pending, []
        for call in pending:
            call()

    # Networking: nothing arrives.

    def send_message(self, peer: int, channel: int, data: bytes) -> bool:
        """Drop a message, or fail when told to.

        Returns:
            bool: Taken.

        """
        self._maybe_fail("send_message")
        del peer, channel, data
        return True

    def receive_messages(self, channel: int) -> list[tuple[int, bytes]]:  # ruff: ignore[no-self-use]
        """Receive nothing.

        Returns:
            list: Nothing.

        """
        del channel
        return []

    def accept_session(self, peer: int) -> None:
        """Accept anyone."""

    def take_session_requests(self) -> list[int]:  # ruff: ignore[no-self-use]
        """Nobody asks.

        Returns:
            list[int]: Nobody.

        """
        return []

    def take_session_failures(self) -> list[tuple[int, str]]:  # ruff: ignore[no-self-use]
        """Nothing fails.

        Returns:
            list: Nothing.

        """
        return []

    def set_achievements(self, names: list[str], *, unlocked: bool) -> None:
        """Record achievements set or cleared."""
        self.achievements.extend((name, unlocked) for name in names)


def test_without_steam_everything_is_a_no_op() -> None:
    """Nothing breaks and nothing happens without Steam."""
    steam = Steam(None)
    assert not steam.available
    assert steam.player_name() is None
    steam.set_status("Playing")
    steam.tick()
    steam.close()


def test_steam_not_running() -> None:
    """A library without a running Steam client stays off."""
    fake = FakeSteam(running=False)
    steam = Steam(fake)
    assert not steam.available
    steam.set_status("Playing")
    assert fake.sent == []


def test_failing_start_is_not_fatal() -> None:
    """An error while connecting leaves Steam off."""
    assert not Steam(FakeSteam(fail="initialize")).available


def test_name_status_and_shutdown() -> None:
    """The name is cleaned, unchanged statuses are skipped, close once."""
    fake = FakeSteam(name="  Big   Gabe ")
    steam = Steam(fake)
    assert steam.available
    assert steam.player_name() == "Big Gabe"
    steam.set_status("In the menus")
    steam.set_status("In the menus")
    steam.set_status("Playing")
    assert fake.sent == ["In the menus", "Playing"]
    assert fake.presence == {STATUS_KEY: "Playing"}
    steam.tick()
    assert fake.callbacks == 1
    steam.close()
    steam.close()
    assert fake.presence == {}
    assert fake.shut_down == 1
    assert not steam.available


def test_long_status_is_cut() -> None:
    """Statuses are cut to what Steam accepts."""
    fake = FakeSteam()
    Steam(fake).set_status("x" * 1000)
    assert len(fake.presence[STATUS_KEY]) == MAX_STATUS_LENGTH


@pytest.mark.parametrize(
    "call", ["persona_name", "set_presence", "run_callbacks"]
)
def test_an_error_turns_steam_off(call: str) -> None:
    """Any Steam error turns it off for good."""
    fake = FakeSteam(fail=call)
    steam = Steam(fake)
    steam.player_name()
    steam.set_status("Playing")
    steam.tick()
    assert not steam.available
    assert fake.shut_down == 1


def test_clean_name() -> None:
    """Names fit the game's player names."""
    assert clean_name("a\tb\nc") == "a b c"
    assert not clean_name("   ")
    assert len(clean_name("n" * 100)) == MAX_NAME_LENGTH


def test_blank_steam_name_is_ignored() -> None:
    """A blank Steam name is not used."""
    assert Steam(FakeSteam(name=" ")).player_name() is None


def test_turned_off_by_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """The environment variable keeps Steam off."""
    monkeypatch.setenv(DISABLE_ENV, "1")
    assert load_backend() is None


def test_missing_library_gives_no_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing library is not an error."""

    def broken() -> None:
        msg = "no Steamworks here"
        raise OSError(msg)

    monkeypatch.delenv(DISABLE_ENV, raising=False)
    monkeypatch.setattr(steam_module, "SteamworksBackend", broken)
    assert load_backend() is None


def test_start_respects_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    """The setting decides whether to connect."""
    monkeypatch.setattr(steam_module, "load_backend", FakeSteam)
    assert Steam.start(enabled=True).available
    assert not Steam.start(enabled=False).available


class _Friends:
    """Fake `ISteamFriends`."""

    def __init__(self, log: list[str]) -> None:
        """Write calls to `log`."""
        self.log = log

    def GetPersonaName(self) -> str:  # ruff: ignore[invalid-function-name, no-self-use]
        """Return a name.

        Returns:
            str: The name.

        """
        return "Gabe"

    def SetRichPresence(self, key: str, value: str) -> bool:  # ruff: ignore[invalid-function-name]
        """Record the call.

        Returns:
            bool: Always succeeds.

        """
        self.log.append(f"set {key}={value}")
        return True

    def ClearRichPresence(self) -> None:  # ruff: ignore[invalid-function-name]
        """Record the call."""
        self.log.append("clear")


def fake_bindings(log: list[str], *, ok: bool) -> types.ModuleType:
    """Build a stand-in for the `steamworks` module of steamworks-bindings.

    Returns:
        types.ModuleType: The module.

    """
    module = types.ModuleType("steamworks")
    good = "k_ESteamAPIInitResult_OK"
    module.ESteamAPIInitResult = types.SimpleNamespace(  # type: ignore[attr-defined]
        k_ESteamAPIInitResult_OK=good
    )
    module.SteamAPI_InitEx = lambda: (good, "") if ok else ("bad", "no Steam")  # type: ignore[attr-defined]
    module.SteamFriends = lambda: _Friends(log)  # type: ignore[attr-defined]
    module.SteamAPI_RunCallbacks = lambda: log.append("callbacks")  # type: ignore[attr-defined]
    module.SteamAPI_Shutdown = lambda: log.append("shutdown")  # type: ignore[attr-defined]
    return module


def test_bindings_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    """The game drives steamworks-bindings with the C++ API's calls."""
    log: list[str] = []
    monkeypatch.setitem(
        vars(steam_module), "steamworks", fake_bindings(log, ok=True)
    )
    monkeypatch.delenv(DISABLE_ENV, raising=False)
    steam = Steam.start()
    assert steam.available
    assert steam.player_name() == "Gabe"
    steam.set_status("Playing")
    steam.tick()
    steam.close()
    assert log == [
        f"set {STATUS_KEY}=Playing",
        "callbacks",
        "clear",
        "shutdown",
    ]


def test_bindings_without_steam(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failed SteamAPI_InitEx leaves Steam off."""
    log: list[str] = []
    monkeypatch.setitem(
        vars(steam_module), "steamworks", fake_bindings(log, ok=False)
    )
    monkeypatch.delenv(DISABLE_ENV, raising=False)
    assert not Steam.start().available


def test_without_the_bindings_steam_stays_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The lazy import fails only when used, and that leaves Steam off."""
    if importlib.util.find_spec("steamworks") is not None:
        pytest.skip("steamworks-bindings is installed")
    monkeypatch.delenv(DISABLE_ENV, raising=False)
    assert load_backend() is None
    assert not Steam.start().available


# Playing with friends.


def test_hosting_a_lobby_invites_friends() -> None:
    """The lobby names the host, offers "Join Game", then invites."""
    fake = FakeSteam()
    steam = Steam(fake)
    steam.host_lobby("My world", 6)
    assert steam.invite_friends()  # opens once the lobby is made
    assert fake.invited == []
    fake.finish()
    assert steam.lobby == LOBBY
    assert steam.hosting
    assert fake.max_members == 6  # ruff: ignore[magic-value-comparison]
    assert fake.lobbies[LOBBY][HOST_KEY] == str(OWN_ID)
    assert fake.presence[CONNECT_KEY] == f"+connect_lobby {LOBBY}"
    assert fake.invited == [LOBBY]
    assert steam.invite_friends()
    assert fake.invited == [LOBBY, LOBBY]

    fake.members[LOBBY] = [OWN_ID, FRIEND_ID]
    assert steam.in_lobby(FRIEND_ID)
    assert not steam.in_lobby(FRIEND_ID + 5)

    steam.leave_lobby()
    assert steam.lobby is None
    assert fake.left == [LOBBY]
    assert not fake.presence[CONNECT_KEY]
    assert not steam.in_lobby(FRIEND_ID)


def test_failed_lobby_tells_the_player() -> None:
    """A lobby Steam would not make leaves a notice, once."""
    fake = FakeSteam()
    fake.no_lobby = True
    steam = Steam(fake)
    steam.host_lobby("My world", 4)
    steam.invite_friends()
    fake.finish()
    assert steam.lobby is None
    assert fake.invited == []
    assert steam.take_notice()
    assert not steam.take_notice()
    # The menu must not keep offering to close what never opened.
    assert steam.lobby_failed
    fake.no_lobby = False
    steam.host_lobby("My world", 4)  # asked again: Open to Friends
    assert not steam.lobby_failed
    fake.finish()
    assert steam.hosting
    assert not steam.lobby_failed


def test_joining_a_friends_lobby_finds_the_host() -> None:
    """Entering a friend's lobby gives the Steam id to connect to."""
    fake = FakeSteam()
    fake.lobbies[FRIEND_LOBBY] = {HOST_KEY: str(FRIEND_ID)}
    steam = Steam(fake)
    results: list[tuple[int | None, str]] = []
    steam.join_lobby(
        FRIEND_LOBBY, lambda host, why: results.append((host, why))
    )
    fake.finish()
    assert results == [(FRIEND_ID, "")]
    assert steam.lobby == FRIEND_LOBBY
    assert not steam.hosting


@pytest.mark.parametrize(
    ("data", "owner", "reason"),
    [
        (None, 0, "Could not join your friend's lobby"),
        ({}, 0, "Your friend's game is not open"),
        ({HOST_KEY: str(OWN_ID)}, 0, "That is your own game"),
    ],
)
def test_joining_a_lobby_can_fail(
    data: dict[str, str] | None, owner: int, reason: str
) -> None:
    """Missing lobbies, hosts, and the own game are not joined."""
    fake = FakeSteam()
    if data is not None:
        fake.lobbies[FRIEND_LOBBY] = data
    fake.owners[FRIEND_LOBBY] = owner
    steam = Steam(fake)
    results: list[tuple[int | None, str]] = []
    steam.join_lobby(
        FRIEND_LOBBY, lambda host, why: results.append((host, why))
    )
    fake.finish()
    assert results == [(None, reason)]
    assert steam.lobby is None


def test_lobby_owner_is_the_host_without_data() -> None:
    """Without a host value, the lobby's owner is the host."""
    fake = FakeSteam()
    fake.lobbies[FRIEND_LOBBY] = {}
    fake.owners[FRIEND_LOBBY] = FRIEND_ID
    steam = Steam(fake)
    results: list[tuple[int | None, str]] = []
    steam.join_lobby(
        FRIEND_LOBBY, lambda host, why: results.append((host, why))
    )
    fake.finish()
    assert results == [(FRIEND_ID, "")]


def test_join_requests() -> None:
    """Invites accepted in Steam and at launch are taken once."""
    fake = FakeSteam()
    steam = Steam(fake)
    assert steam.take_join_request() is None
    steam.request_join(LOBBY)
    fake.joins.append(FRIEND_LOBBY)
    assert steam.take_join_request() == FRIEND_LOBBY
    assert steam.take_join_request() is None


def test_without_steam_friends_cannot_join() -> None:
    """Everything for friends is a no-op without Steam."""
    steam = Steam(None)
    assert steam.hub is None
    assert not steam.invite_friends()
    steam.host_lobby("x", 4)
    steam.leave_lobby()
    assert steam.take_join_request() is None
    results: list[tuple[int | None, str]] = []
    steam.join_lobby(LOBBY, lambda host, why: results.append((host, why)))
    assert results == [(None, "Steam is not running")]


def test_steam_failing_ends_steam_connections() -> None:
    """A Steam error mid game closes the connections over Steam."""
    fake = FakeSteam(fail="send_message")
    steam = Steam(fake)
    hub = steam.hub
    assert hub is not None
    connection = hub.connect(FRIEND_ID)
    assert not steam.available
    connection.receive()
    assert connection.closed
    assert connection.reason == "Steam stopped working"


def test_lobby_from_connect() -> None:
    """The connect string of "Join Game" names the lobby."""
    assert lobby_from_connect(f"+connect_lobby {LOBBY}") == LOBBY
    assert lobby_from_connect(f"-x +connect_lobby {LOBBY} -y") == LOBBY
    assert lobby_from_connect("+connect_lobby") is None
    assert lobby_from_connect("+connect_lobby abc") is None


class _Handle:
    """Fake `CCallback` and `CCallResult`: keeps the function to call."""

    registry: dict[type, list[_Handle]]

    def __init__(
        self,
        callback_type: type,
        func: Callable[..., None] | None = None,
        registry: dict[type, list[_Handle]] | None = None,
    ) -> None:
        """Remember what to call for `callback_type`."""
        self.callback_type = callback_type
        self.func = func
        if registry is not None and func is not None:
            registry.setdefault(callback_type, []).append(self)

    def Set(self, call: int, func: Callable[..., None]) -> None:  # ruff: ignore[invalid-function-name]
        """Wait for `call`."""
        self.call = call
        self.func = func

    def Unregister(self) -> None:  # ruff: ignore[invalid-function-name]
        """Stop."""

    def Cancel(self) -> None:  # ruff: ignore[invalid-function-name]
        """Stop."""


class _Identity:
    """Fake `SteamNetworkingIdentity`."""

    def __init__(self, steam_id: int = 0) -> None:
        """Start as `steam_id`."""
        self.steam_id = steam_id

    def SetSteamID64(self, steam_id: int) -> None:  # ruff: ignore[invalid-function-name]
        """Set the id."""
        self.steam_id = steam_id

    def GetSteamID64(self) -> int:  # ruff: ignore[invalid-function-name]
        """Get the id.

        Returns:
            int: The id.

        """
        return self.steam_id


def networking_bindings(
    log: list[str],
) -> tuple[types.ModuleType, dict[type, list[_Handle]], list[_Handle]]:
    """Extend `fake_bindings` with lobbies and networking.

    Returns:
        tuple: The module, its registered callbacks and call results.

    """
    module = fake_bindings(log, ok=True)
    callbacks: dict[type, list[_Handle]] = {}
    results: list[_Handle] = []
    ns = types.SimpleNamespace
    for name in (
        "GameLobbyJoinRequested_t",
        "GameRichPresenceJoinRequested_t",
        "SteamNetworkingMessagesSessionRequest_t",
        "SteamNetworkingMessagesSessionFailed_t",
        "LobbyCreated_t",
        "LobbyEnter_t",
    ):
        setattr(module, name, type(name, (), {}))

    def call_result(callback_type: type) -> _Handle:
        handle = _Handle(callback_type)
        results.append(handle)
        return handle

    message = ns(
        m_identityPeer=_Identity(FRIEND_ID),
        GetData=lambda: b"hi",
        Release=lambda: log.append("release"),
    )
    members = [OWN_ID, FRIEND_ID]

    def create_lobby(kind: str, size: int) -> int:
        log.append(f"create {kind} {size}")
        return 7

    def send(who: _Identity, data: bytes, flags: int, channel: int) -> str:
        log.append(f"send {who.steam_id} {data!r} {flags} {channel}")
        return "ok"

    matchmaking = ns(
        CreateLobby=create_lobby,
        SetLobbyData=lambda lobby, k, v: log.append(f"data {lobby} {k}={v}"),
        GetNumLobbyMembers=lambda _: len(members),
        GetLobbyMemberByIndex=lambda _, i: members[i],
    )
    messages = ns(
        SendMessageToUser=send,
        ReceiveMessagesOnChannel=lambda *_: [message],
        AcceptSessionWithUser=lambda who: log.append(f"accept {who.steam_id}"),
    )
    attributes = {
        "CCallback": lambda kind, func: _Handle(kind, func, callbacks),
        "CCallResult": call_result,
        "CSteamID": lambda steam_id: steam_id,
        "SteamNetworkingIdentity": _Identity,
        "EResult": ns(k_EResultOK="ok"),
        "ELobbyType": ns(k_ELobbyTypeFriendsOnly="friends"),
        "EChatRoomEnterResponse": ns(k_EChatRoomEnterResponseSuccess=1),
        "k_nSteamNetworkingSend_Reliable": 8,
        "SteamMatchmaking": lambda: matchmaking,
        "SteamNetworkingMessages": lambda: messages,
        "SteamUser": lambda: ns(GetSteamID=lambda: OWN_ID),
    }
    for name, value in attributes.items():
        setattr(module, name, value)
    return module, callbacks, results


def test_bindings_lobbies_and_networking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lobbies and messages use the C++ API's calls and callbacks."""
    log: list[str] = []
    module, callbacks, results = networking_bindings(log)
    monkeypatch.setitem(vars(steam_module), "steamworks", module)
    monkeypatch.delenv(DISABLE_ENV, raising=False)
    steam = Steam.start()
    assert steam.available
    sw = types.SimpleNamespace(**vars(module))

    (joined,) = callbacks[sw.GameLobbyJoinRequested_t]
    assert joined.func is not None
    joined.func(types.SimpleNamespace(m_steamIDLobby=LOBBY))
    (presence,) = callbacks[sw.GameRichPresenceJoinRequested_t]
    assert presence.func is not None
    presence.func(
        types.SimpleNamespace(m_rgchConnect=f"+connect_lobby {FRIEND_LOBBY}")
    )
    assert steam.take_join_request() == FRIEND_LOBBY

    steam.host_lobby("World", 4)
    (created,) = results
    assert created.func is not None
    io_failure = False
    created.func(
        types.SimpleNamespace(m_eResult="ok", m_ulSteamIDLobby=LOBBY),
        io_failure,
    )
    assert steam.lobby == LOBBY
    assert steam.in_lobby(FRIEND_ID)
    assert "create friends 4" in log
    assert f"data {LOBBY} {HOST_KEY}={OWN_ID}" in log

    hub = steam.hub
    assert hub is not None
    (request,) = callbacks[sw.SteamNetworkingMessagesSessionRequest_t]
    assert request.func is not None
    request.func(types.SimpleNamespace(m_identityRemote=_Identity(FRIEND_ID)))
    hub.listen(steam.in_lobby, decode_client_message, MAX_CLIENT_FRAME)
    hub.poll()
    assert f"accept {FRIEND_ID}" in log
    assert "release" in log
    hub.connect(FRIEND_ID)
    assert f"send {FRIEND_ID} b'\\x00' 8 0" in log
    steam.close()


def test_closing_before_the_lobby_is_made() -> None:
    """A lobby that arrives after closing to friends is left at once."""
    fake = FakeSteam()
    steam = Steam(fake)
    steam.host_lobby("World", 4)
    steam.leave_lobby()
    fake.finish()
    assert steam.lobby is None
    assert not steam.hosting
    assert fake.left == [LOBBY]
    assert CONNECT_KEY not in fake.presence


def test_nicknames_are_cleaned_and_optional() -> None:
    """Nicknames fit player names; none, no Steam or an error give `None`."""
    fake = FakeSteam()
    fake.nicknames[7] = "  Little \t Bro "
    steam = Steam(fake)
    assert steam.nickname(7) == "Little Bro"
    assert steam.nickname(8) is None
    fake.nicknames[9] = "   "
    assert steam.nickname(9) is None
    assert Steam(None).nickname(7) is None
    fake.fail = "nickname"
    assert steam.nickname(7) is None
    assert not steam.available
