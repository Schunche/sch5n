# Copyright (c) 2026 Schunche
"""Optional Steam integration: name, status, and playing with friends.

The player's Steam name and a status in the friends list are used. Friends
join through a Steam lobby: the host makes one and invites
friends from the Steam overlay, or friends pick "Join Game" in their
friends list. The game traffic then goes over Steam networking (see
`sch5n.net.steam`), so nobody forwards ports.

Steam is reached through `steamworks-bindings`, an optional dependency
(`uv sync --extra steam`; it builds against your own Steamworks SDK).
Everything here does nothing when Steam is not available: the bindings are
missing, the Steam client is not running, or Steam is turned off
in the settings. Steam errors are logged once and turn the integration off,
so they never stop the game.
"""

from __future__ import annotations

import itertools
import os
from typing import TYPE_CHECKING, Protocol

# Optional extra (`--extra steam`), stubbed in `typings/steamworks`. Lazy, so
# a missing package only raises when `SteamworksBackend` first touches it.
lazy import steamworks

from sch5n.game.config import MAX_NAME_LENGTH
from sch5n.i18n import tr
from sch5n.log.logger import LOGGER
from sch5n.net.steam import SteamHub

if TYPE_CHECKING:
    from collections.abc import Callable

DISABLE_ENV = "SCH5N_NO_STEAM"
"""Set this environment variable to keep Steam off, like in tests."""
STATUS_KEY = "status"
"""Rich presence key Steam shows in the friends list."""
MAX_STATUS_LENGTH = 255
"""Steam rejects longer rich presence values."""
CONNECT_KEY = "connect"
"""Rich presence key that gives friends a "Join Game" button. Steam
hands its value to the friend's game, or its command line."""
CONNECT_LOBBY = "+connect_lobby"
"""Steam's command line option for joining a lobby."""
HOST_KEY = "host"
"""Lobby data: Steam id of the player whose game the lobby is for."""
NAME_KEY = "name"
"""Lobby data: name of the world."""
NOT_RUNNING = "Steam is not running"
"""Why there is no Steam when its client does not answer."""
TURNED_OFF = "Steam is turned off in the settings"
"""Why there is no Steam when the player switched it off."""
TURNED_OFF_HERE = "Steam is turned off for this run"
"""Why there is no Steam when `DISABLE_ENV` is set."""
NO_LIBRARY = "This copy of the game has no Steam support"
"""Why there is no Steam when the bindings are not installed."""
MAX_RECEIVE = 256
"""Most Steam messages taken at once."""


def lobby_from_connect(text: str) -> int | None:
    """Read the lobby of a `+connect_lobby <id>` connect string.

    Returns:
        int | None: The lobby's Steam id, `None` if there is none.

    """
    words = text.split()
    for word, value in itertools.pairwise(words):
        if word == CONNECT_LOBBY and value.isdigit():
            return int(value)
    return None


class SteamBackend(Protocol):  # ruff: ignore[too-many-public-methods]
    """The few Steamworks calls the game uses."""

    def initialize(self) -> bool:
        """Connect to the running Steam client."""
        ...

    def persona_name(self) -> str:
        """Name of the signed in Steam user."""
        ...

    def nickname(self, steam_id: int) -> str:
        """Give the nickname the player gave the user `steam_id`, or empty."""
        ...

    def set_presence(self, key: str, value: str) -> None:
        """Set one rich presence value."""
        ...

    def clear_presence(self) -> None:
        """Remove every rich presence value."""
        ...

    def run_callbacks(self) -> None:
        """Let Steam deliver its callbacks. Called once per frame."""
        ...

    def shutdown(self) -> None:
        """Disconnect from Steam."""
        ...

    # Lobbies.

    def steam_id(self) -> int:
        """Steam id of the signed in user."""
        ...

    def create_lobby(
        self, max_members: int, done: Callable[[int | None], None]
    ) -> None:
        """Make a friends only lobby, then call `done` with its id.

        `done` gets `None` when it could not be made.
        """
        ...

    def join_lobby(self, lobby: int, done: Callable[[bool], None]) -> None:
        """Enter a lobby, then call `done` with whether it worked."""
        ...

    def leave_lobby(self, lobby: int) -> None:
        """Leave a lobby."""
        ...

    def set_lobby_data(self, lobby: int, key: str, value: str) -> None:
        """Set one value of an owned lobby."""
        ...

    def lobby_data(self, lobby: int, key: str) -> str:
        """One value of a lobby, empty when unset."""
        ...

    def lobby_owner(self, lobby: int) -> int:
        """Steam id of whoever owns a lobby."""
        ...

    def lobby_members(self, lobby: int) -> list[int]:
        """Steam ids of the users in a lobby."""
        ...

    def invite_overlay(self, lobby: int) -> None:
        """Open the Steam overlay to invite friends to a lobby."""
        ...

    def take_join_requests(self) -> list[int]:
        """Lobbies the player chose to join in Steam since the last call.

        That is accepting an invite or "Join Game" in the friends list
        while the game runs.
        """
        ...

    # Networking, see `sch5n.net.steam.PeerNetwork`.

    def send_message(self, peer: int, channel: int, data: bytes) -> bool:
        """Send one reliable message. `False` when Steam's buffer is full."""
        ...

    def receive_messages(self, channel: int) -> list[tuple[int, bytes]]:
        """Take the messages that arrived, as `(sender, data)`."""
        ...

    def accept_session(self, peer: int) -> None:
        """Let a user who wants to talk send messages."""
        ...

    def take_session_requests(self) -> list[int]:
        """Users who want to start talking, since the last call."""
        ...

    def take_session_failures(self) -> list[tuple[int, str]]:
        """Users the connection to broke, with why, since the last call."""
        ...

    def set_achievements(self, names: list[str], *, unlocked: bool) -> None:
        """Unlock or clear Steam achievements, by API name, and store them."""
        ...


class SteamworksBackend:  # ruff: ignore[too-many-public-methods]
    """`SteamBackend` on top of `steamworks-bindings` (`import steamworks`).

    That package mirrors the C++ Steamworks API, so the calls below are the
    ones in Valve's documentation.
    """

    def __init__(self) -> None:
        """Load the Steamworks bindings. Raises if they cannot be loaded."""
        self._sw = steamworks  # the lazy import happens here
        self._handlers: list[steamworks.CCallback] = []
        """Registered callbacks, kept alive."""
        self._calls: list[steamworks.CCallResult] = []
        """Call results still waiting, kept alive."""
        self._joins: list[int] = []
        self._requests: list[int] = []
        self._failures: list[tuple[int, str]] = []

    def initialize(self) -> bool:  # ruff: ignore[undocumented-public-method]
        result, error = self._sw.SteamAPI_InitEx()
        if result != self._sw.ESteamAPIInitResult.k_ESteamAPIInitResult_OK:
            LOGGER.info("Steam did not start: %s", error)
            return False
        try:
            self._listen()
        except Exception as e:  # ruff: ignore[blind-except]
            LOGGER.info("Playing with Steam friends is not available: %s", e)
        return True

    def _listen(self) -> None:
        sw = self._sw
        self._handlers = [
            sw.CCallback(sw.GameLobbyJoinRequested_t, self._on_lobby_join),
            sw.CCallback(
                sw.GameRichPresenceJoinRequested_t, self._on_presence_join
            ),
            sw.CCallback(
                sw.SteamNetworkingMessagesSessionRequest_t,
                self._on_session_request,
            ),
            sw.CCallback(
                sw.SteamNetworkingMessagesSessionFailed_t,
                self._on_session_failed,
            ),
        ]

    def _on_lobby_join(
        self, param: steamworks.GameLobbyJoinRequested_t
    ) -> None:
        self._joins.append(int(param.m_steamIDLobby))

    def _on_presence_join(
        self, param: steamworks.GameRichPresenceJoinRequested_t
    ) -> None:
        lobby = lobby_from_connect(param.m_rgchConnect)
        if lobby is not None:
            self._joins.append(lobby)

    def _on_session_request(
        self, param: steamworks.SteamNetworkingMessagesSessionRequest_t
    ) -> None:
        self._requests.append(param.m_identityRemote.GetSteamID64())

    def _on_session_failed(
        self, param: steamworks.SteamNetworkingMessagesSessionFailed_t
    ) -> None:
        info = param.m_info
        LOGGER.info(
            "Steam connection failed (%s): %s",
            int(info.m_eEndReason),
            info.m_szEndDebug,
        )
        self._failures.append((
            info.m_identityRemote.GetSteamID64(),
            "Connection lost: Steam closed the connection",
        ))

    def persona_name(self) -> str:  # ruff: ignore[undocumented-public-method]
        return str(self._friends().GetPersonaName())

    def nickname(self, steam_id: int) -> str:  # ruff: ignore[undocumented-public-method]
        return self._friends().GetPlayerNickname(self._id(steam_id)) or ""

    def set_presence(self, key: str, value: str) -> None:  # ruff: ignore[undocumented-public-method]
        self._friends().SetRichPresence(key, value)

    def clear_presence(self) -> None:  # ruff: ignore[undocumented-public-method]
        self._friends().ClearRichPresence()

    def run_callbacks(self) -> None:  # ruff: ignore[undocumented-public-method]
        self._sw.SteamAPI_RunCallbacks()

    def _friends(self) -> steamworks.ISteamFriends:
        friends = self._sw.SteamFriends()
        if friends is None:
            msg = "Steam friends are not available"
            raise RuntimeError(msg)
        return friends

    def set_achievements(  # ruff: ignore[undocumented-public-method]
        self, names: list[str], *, unlocked: bool
    ) -> None:
        stats = self._sw.SteamUserStats()
        if stats is None:
            msg = "Steam achievements are not available"
            raise RuntimeError(msg)
        for name in names:
            if unlocked:
                stats.SetAchievement(name)
            else:
                stats.ClearAchievement(name)
        stats.StoreStats()

    def shutdown(self) -> None:  # ruff: ignore[undocumented-public-method]
        for handler in self._handlers:
            handler.Unregister()
        self._handlers.clear()
        for call in self._calls:
            call.Cancel()
        self._calls.clear()
        self._sw.SteamAPI_Shutdown()

    # Lobbies.

    def _matchmaking(self) -> steamworks.ISteamMatchmaking:
        matchmaking = self._sw.SteamMatchmaking()
        if matchmaking is None:
            msg = "Steam lobbies are not available"
            raise RuntimeError(msg)
        return matchmaking

    def _id(self, steam_id: int) -> steamworks.CSteamID:
        return self._sw.CSteamID(steam_id)

    def steam_id(self) -> int:  # ruff: ignore[undocumented-public-method]
        user = self._sw.SteamUser()
        if user is None:
            msg = "Steam user is not available"
            raise RuntimeError(msg)
        return int(user.GetSteamID())

    def _call[T](
        self,
        call: int,
        result_type: type[T],
        done: Callable[[T | None], None],
    ) -> None:
        """Wait for an asynchronous Steam call, then call `done`."""
        handle = self._sw.CCallResult(result_type)

        def finished(param: T | None, io_failure: bool) -> None:  # ruff: ignore[boolean-type-hint-positional-argument]
            if handle in self._calls:
                self._calls.remove(handle)
            done(None if io_failure else param)

        handle.Set(call, finished)
        self._calls.append(handle)

    def create_lobby(  # ruff: ignore[undocumented-public-method]
        self, max_members: int, done: Callable[[int | None], None]
    ) -> None:
        sw = self._sw

        def created(param: steamworks.LobbyCreated_t | None) -> None:
            if param is None or param.m_eResult != sw.EResult.k_EResultOK:
                done(None)
            else:
                done(int(param.m_ulSteamIDLobby))

        call = self._matchmaking().CreateLobby(
            sw.ELobbyType.k_ELobbyTypeFriendsOnly, max_members
        )
        self._call(call, sw.LobbyCreated_t, created)

    def join_lobby(  # ruff: ignore[undocumented-public-method]
        self, lobby: int, done: Callable[[bool], None]
    ) -> None:
        sw = self._sw
        success = sw.EChatRoomEnterResponse.k_EChatRoomEnterResponseSuccess

        def entered(param: steamworks.LobbyEnter_t | None) -> None:
            done(
                param is not None and param.m_EChatRoomEnterResponse == success
            )

        call = self._matchmaking().JoinLobby(self._id(lobby))
        self._call(call, sw.LobbyEnter_t, entered)

    def leave_lobby(self, lobby: int) -> None:  # ruff: ignore[undocumented-public-method]
        self._matchmaking().LeaveLobby(self._id(lobby))

    def set_lobby_data(self, lobby: int, key: str, value: str) -> None:  # ruff: ignore[undocumented-public-method]
        self._matchmaking().SetLobbyData(self._id(lobby), key, value)

    def lobby_data(self, lobby: int, key: str) -> str:  # ruff: ignore[undocumented-public-method]
        return str(self._matchmaking().GetLobbyData(self._id(lobby), key))

    def lobby_owner(self, lobby: int) -> int:  # ruff: ignore[undocumented-public-method]
        return int(self._matchmaking().GetLobbyOwner(self._id(lobby)))

    def lobby_members(self, lobby: int) -> list[int]:  # ruff: ignore[undocumented-public-method]
        matchmaking = self._matchmaking()
        steam_id = self._id(lobby)
        return [
            int(matchmaking.GetLobbyMemberByIndex(steam_id, index))
            for index in range(matchmaking.GetNumLobbyMembers(steam_id))
        ]

    def invite_overlay(self, lobby: int) -> None:  # ruff: ignore[undocumented-public-method]
        self._friends().ActivateGameOverlayInviteDialog(self._id(lobby))

    def take_join_requests(self) -> list[int]:  # ruff: ignore[undocumented-public-method]
        joins, self._joins = self._joins, []
        return joins

    # Networking.

    def _messages(self) -> steamworks.ISteamNetworkingMessages:
        messages = self._sw.SteamNetworkingMessages()
        if messages is None:
            msg = "Steam networking is not available"
            raise RuntimeError(msg)
        return messages

    def _identity(self, peer: int) -> steamworks.SteamNetworkingIdentity:
        identity = self._sw.SteamNetworkingIdentity()
        identity.SetSteamID64(peer)
        return identity

    def send_message(self, peer: int, channel: int, data: bytes) -> bool:  # ruff: ignore[undocumented-public-method]
        sw = self._sw
        result = self._messages().SendMessageToUser(
            self._identity(peer),
            data,
            sw.k_nSteamNetworkingSend_Reliable,
            channel,
        )
        return bool(result == sw.EResult.k_EResultOK)

    def receive_messages(self, channel: int) -> list[tuple[int, bytes]]:  # ruff: ignore[undocumented-public-method]
        received: list[tuple[int, bytes]] = []
        for message in self._messages().ReceiveMessagesOnChannel(
            channel, MAX_RECEIVE
        ):
            received.append((
                message.m_identityPeer.GetSteamID64(),
                bytes(message.GetData()),
            ))
            message.Release()
        return received

    def accept_session(self, peer: int) -> None:  # ruff: ignore[undocumented-public-method]
        self._messages().AcceptSessionWithUser(self._identity(peer))

    def take_session_requests(self) -> list[int]:  # ruff: ignore[undocumented-public-method]
        requests, self._requests = self._requests, []
        return requests

    def take_session_failures(self) -> list[tuple[int, str]]:  # ruff: ignore[undocumented-public-method]
        failures, self._failures = self._failures, []
        return failures


def load_backend() -> SteamBackend | None:
    """Find the Steamworks library.

    Returns:
        SteamBackend | None: The backend, or `None` if Steam is turned off by
        `SCH5N_NO_STEAM` or `steamworks-bindings` is not installed.

    """
    if os.environ.get(DISABLE_ENV):
        return None
    try:
        return SteamworksBackend()
    except Exception as e:  # ruff: ignore[blind-except]
        LOGGER.info("Steam is not available: %s", e)
        return None


def clean_name(name: str) -> str:
    """Fit a Steam name to the game's player names.

    Returns:
        str: The name with whitespace collapsed and cut to the longest
        player name, or empty if nothing is left.

    """
    return " ".join(name.split())[:MAX_NAME_LENGTH].strip()


class Steam:  # ruff: ignore[too-many-public-methods]
    """The game's view of Steam. Every method is safe to call without it."""

    def __init__(
        self, backend: SteamBackend | None, reason: str = NOT_RUNNING
    ) -> None:
        """Connect through `backend`, if there is one.

        `reason` says, in English, why there is none: `unavailable` gives
        it in the language in use.
        """
        self._reason = reason
        self._backend: SteamBackend | None = None
        self._status: str | None = None
        self.lobby: int | None = None
        """The lobby this player is in, for playing with friends."""
        self.hosting = False
        """Whether `lobby` is for this player's own game."""
        self.lobby_failed = False
        """Whether the last lobby asked for could not be made."""
        self._creating = False
        self._wanted = False
        """Whether a lobby being made is still wanted."""
        self._invite_when_ready = False
        self._world_name = ""
        self._joins: list[int] = []
        self._network = _SafeNetwork(self)
        self._hub: SteamHub | None = None
        self.notice = ""
        """Something to tell the player, like a lobby that failed. Taken
        by `take_notice`."""
        if backend is None:
            return
        try:
            connected = backend.initialize()
        except Exception as e:  # ruff: ignore[blind-except]
            LOGGER.info("Steam did not start: %s", e)
            return
        if not connected:
            LOGGER.info("Steam is not running")
            return
        self._backend = backend
        LOGGER.info("Connected to Steam")

    @classmethod
    def start(cls, *, enabled: bool = True) -> Steam:
        """Connect to Steam unless it is turned off.

        Returns:
            Steam: Connected when the Steam client is running and allowed.

        """
        if not enabled:
            return cls(None, TURNED_OFF)
        if os.environ.get(DISABLE_ENV):
            return cls(None, TURNED_OFF_HERE)
        backend = load_backend()
        return cls(backend, NO_LIBRARY if backend is None else NOT_RUNNING)

    @property
    def unavailable(self) -> str:
        """Why Steam is not there, for the player; empty when it is."""
        if self._backend is not None:
            return ""
        return tr(self._reason)

    @property
    def available(self) -> bool:
        """Whether Steam is connected."""
        return self._backend is not None

    def player_name(self) -> str | None:
        """Steam name of the player, fitted to the game's names.

        Returns:
            str | None: The name, or `None` without Steam or a usable name.

        """
        if self._backend is None:
            return None
        try:
            name = clean_name(self._backend.persona_name())
        except Exception as e:  # ruff: ignore[blind-except]
            self._fail(e)
            return None
        return name or None

    def nickname(self, steam_id: int) -> str | None:
        """Look up the nickname the player gave another Steam user.

        Returns:
            str | None: The nickname fitted to the game's names, `None`
            without Steam or a nickname.

        """
        name = self._call(lambda backend: backend.nickname(steam_id))
        return (clean_name(name) or None) if name else None

    def set_status(self, text: str) -> None:
        """Show `text` to friends. Unchanged text is not sent again."""
        if self._backend is None or text == self._status:
            return
        try:
            self._backend.set_presence(STATUS_KEY, text[:MAX_STATUS_LENGTH])
        except Exception as e:  # ruff: ignore[blind-except]
            self._fail(e)
            return
        self._status = text

    def unlock_achievements(self, names: list[str]) -> None:
        """Unlock achievements on Steam too; already unlocked ones stay.

        Their Steam API names are the game's achievement ids, so the app's
        achievements on Steamworks must use those names.
        """
        self._set_achievements(names, unlocked=True)

    def clear_achievements(self, names: list[str]) -> None:
        """Lock achievements on Steam again."""
        self._set_achievements(names, unlocked=False)

    def _set_achievements(self, names: list[str], *, unlocked: bool) -> None:
        if self._backend is None or not names:
            return
        try:
            self._backend.set_achievements(names, unlocked=unlocked)
        except Exception as e:  # ruff: ignore[blind-except]
            # Achievements missing on Steamworks should not end the rest.
            LOGGER.warning("Steam achievements failed: %s", e)

    def tick(self) -> None:
        """Let Steam do its work. Call once per frame."""
        if self._backend is None:
            return
        try:
            self._backend.run_callbacks()
        except Exception as e:  # ruff: ignore[blind-except]
            self._fail(e)

    # Playing with friends.

    @property
    def hub(self) -> SteamHub | None:
        """Game traffic over Steam, `None` without Steam."""
        if self._backend is None:
            return None
        if self._hub is None:
            self._hub = SteamHub(self._network)
        return self._hub

    def own_id(self) -> int | None:
        """Look up the player's Steam id.

        Returns:
            int | None: The id, `None` without Steam.

        """
        return self._call(lambda backend: backend.steam_id())

    def host_lobby(self, world_name: str, max_players: int) -> None:
        """Make a lobby for this player's game, for friends to join.

        Friends see "Join Game" in their friends list once it is made.
        """
        if self._backend is None:
            return
        self._wanted = True
        self.lobby_failed = False
        if self._creating or self.hosting:
            return
        if self.lobby is not None:
            self.leave_lobby()
        self._world_name = world_name
        self._creating = True
        self._call(
            lambda backend: backend.create_lobby(
                max_players, self._lobby_created
            )
        )
        if not self.available:
            self._creating = False

    def _lobby_created(self, lobby: int | None) -> None:
        self._creating = False
        if lobby is not None and not self._wanted:
            self._call(lambda backend: backend.leave_lobby(lobby))
            return
        if lobby is None:
            self._invite_when_ready = False
            self.lobby_failed = True
            self.notice = tr("Steam could not make a lobby for friends")
            return
        own = self.own_id()
        if self._backend is None or own is None:
            return
        self.lobby, self.hosting = lobby, True
        self._call(
            lambda backend: backend.set_lobby_data(lobby, HOST_KEY, str(own))
        )
        self._call(
            lambda backend: backend.set_lobby_data(
                lobby, NAME_KEY, self._world_name
            )
        )
        self._set_connect(f"{CONNECT_LOBBY} {lobby}")
        LOGGER.info("Made Steam lobby %s", lobby)
        if self._invite_when_ready:
            self._invite_when_ready = False
            self.invite_friends()

    def invite_friends(self) -> bool:
        """Open the Steam overlay to invite friends to the lobby.

        Waits for the lobby when it is still being made.

        Returns:
            bool: Whether the overlay opens, now or once the lobby is made.

        """
        if self._backend is None:
            return False
        lobby = self.lobby
        if lobby is None or not self.hosting:
            self._invite_when_ready = self._creating
            return self._creating
        self._call(lambda backend: backend.invite_overlay(lobby))
        return self.available

    def in_lobby(self, peer: int) -> bool:
        """Whether `peer` is in this player's lobby, so may join the game.

        Returns:
            bool: Whether they may join.

        """
        lobby = self.lobby
        if lobby is None or not self.hosting:
            return False
        members = self._call(lambda backend: backend.lobby_members(lobby))
        return members is not None and peer in members

    def join_lobby(
        self, lobby: int, done: Callable[[int | None, str], None]
    ) -> None:
        """Enter a friend's lobby, then call `done` with their Steam id.

        `done` gets `None` and why when it did not work.
        """
        if self._backend is None:
            done(None, self.unavailable)
            return
        if self.lobby is not None:
            self.leave_lobby()

        def entered(ok: bool) -> None:  # ruff: ignore[boolean-type-hint-positional-argument]
            if not ok:
                done(None, tr("Could not join your friend's lobby"))
                return
            self.lobby, self.hosting = lobby, False
            host = self._lobby_host(lobby)
            if host is None:
                self.leave_lobby()
                done(None, tr("Your friend's game is not open"))
            elif host == self.own_id():
                self.leave_lobby()
                done(None, tr("That is your own game"))
            else:
                done(host, "")

        self._call(lambda backend: backend.join_lobby(lobby, entered))
        if not self.available:
            done(None, tr(NOT_RUNNING))

    def _lobby_host(self, lobby: int) -> int | None:
        text = self._call(lambda backend: backend.lobby_data(lobby, HOST_KEY))
        if text and text.isdigit():
            return int(text)
        owner = self._call(lambda backend: backend.lobby_owner(lobby))
        return owner or None

    def leave_lobby(self) -> None:
        """Leave the lobby, if in one. Friends can no longer join."""
        self._invite_when_ready = False
        self._wanted = False
        self.lobby_failed = False
        lobby, self.lobby = self.lobby, None
        if lobby is None:
            return
        if self.hosting:
            self._set_connect("")
        self.hosting = False
        self._call(lambda backend: backend.leave_lobby(lobby))
        if self._hub is not None:
            self._hub.stop_listening()

    def _set_connect(self, text: str) -> None:
        self._call(lambda backend: backend.set_presence(CONNECT_KEY, text))

    def request_join(self, lobby: int) -> None:
        """Join `lobby` soon, as asked by `+connect_lobby` at launch."""
        self._joins.append(lobby)

    def take_join_request(self) -> int | None:
        """Take the lobby the player last chose to join in Steam.

        Returns:
            int | None: The lobby, `None` when none was chosen.

        """
        joins = self._call(lambda backend: backend.take_join_requests())
        if joins:
            self._joins.extend(joins)
        if not self._joins:
            return None
        lobby = self._joins[-1]
        self._joins.clear()
        return lobby

    def take_notice(self) -> str:
        """Take what to tell the player, if anything.

        Returns:
            str: The notice, empty for none.

        """
        notice, self.notice = self.notice, ""
        return notice

    def _call[T](self, call: Callable[[SteamBackend], T]) -> T | None:
        """Call the backend, turning Steam off when that fails.

        Returns:
            T | None: What the call returned, `None` without Steam or when
            it failed.

        """
        backend = self._backend
        if backend is None:
            return None
        try:
            return call(backend)
        except Exception as e:  # ruff: ignore[blind-except]
            self._fail(e)
            return None

    def close(self) -> None:
        """Clear the status and disconnect. Safe to call twice."""
        self.leave_lobby()
        backend, self._backend = self._backend, None
        if backend is None:
            return
        try:
            backend.clear_presence()
            backend.shutdown()
        except Exception as e:  # ruff: ignore[blind-except]
            LOGGER.warning("Steam did not shut down cleanly: %s", e)

    def _fail(self, error: Exception) -> None:
        LOGGER.warning("Steam stopped working, turning it off: %s", error)
        if self.hosting:
            self.notice = tr("Steam stopped working, so friends cannot join")
        self.lobby, self.hosting = None, False
        self._reason = NOT_RUNNING
        self._network.broken = True
        backend, self._backend = self._backend, None
        if backend is not None:
            try:
                backend.shutdown()
            except Exception:  # ruff: ignore[blind-except]
                LOGGER.debug("Steam shutdown after an error failed")


class _SafeNetwork:
    """`PeerNetwork` through `Steam`: errors turn Steam off.

    Once Steam is off, every user talked to is reported as lost, so their
    connections close.
    """

    def __init__(self, steam: Steam) -> None:
        self._steam = steam
        self._peers: set[int] = set()
        self.broken = False

    def send_message(self, peer: int, channel: int, data: bytes) -> bool:
        self._peers.add(peer)
        sent = self._steam._call(  # ruff: ignore[private-member-access]
            lambda backend: backend.send_message(peer, channel, data)
        )
        return bool(sent)

    def receive_messages(self, channel: int) -> list[tuple[int, bytes]]:
        received = self._steam._call(  # ruff: ignore[private-member-access]
            lambda backend: backend.receive_messages(channel)
        )
        if not received:
            return []
        self._peers.update(peer for peer, _ in received)
        return received

    def accept_session(self, peer: int) -> None:
        self._peers.add(peer)
        self._steam._call(lambda backend: backend.accept_session(peer))  # ruff: ignore[private-member-access]

    def take_session_requests(self) -> list[int]:
        requests = self._steam._call(  # ruff: ignore[private-member-access]
            lambda backend: backend.take_session_requests()
        )
        return requests or []

    def take_session_failures(self) -> list[tuple[int, str]]:
        if self.broken:
            self.broken = False
            peers, self._peers = self._peers, set()
            return [(peer, tr("Steam stopped working")) for peer in peers]
        failures = self._steam._call(  # ruff: ignore[private-member-access]
            lambda backend: backend.take_session_failures()
        )
        return failures or []
