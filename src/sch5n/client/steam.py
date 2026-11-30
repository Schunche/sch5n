# Copyright (c) 2026 Schunche
"""Optional Steam integration: the player's name and a friends list status.

Steam is reached through `steamworks-bindings`, an optional dependency
(`uv sync --extra steam`; it builds against your own Steamworks SDK).
Everything here does nothing when Steam is not available: the bindings are
missing, the Steam client is not running, or Steam is turned off
in the settings. Steam errors are logged once and turn the integration off,
so they never stop the game.
"""

from __future__ import annotations

import os
from typing import Protocol

# Optional extra (`--extra steam`), stubbed in `typings/steamworks`. Lazy, so
# a missing package only raises when `SteamworksBackend` first touches it.
lazy import steamworks

from sch5n.game.config import MAX_NAME_LENGTH
from sch5n.log.logger import LOGGER

DISABLE_ENV = "SCH5N_NO_STEAM"
"""Set this environment variable to keep Steam off, like in tests."""
STATUS_KEY = "status"
"""Rich presence key Steam shows in the friends list."""
MAX_STATUS_LENGTH = 255
"""Steam rejects longer rich presence values."""


class SteamBackend(Protocol):
    """The few Steamworks calls the game uses."""

    def initialize(self) -> bool:
        """Connect to the running Steam client."""
        ...

    def persona_name(self) -> str:
        """Name of the signed in Steam user."""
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


class SteamworksBackend:
    """`SteamBackend` on top of `steamworks-bindings` (`import steamworks`).

    That package mirrors the C++ Steamworks API, so the calls below are the
    ones in Valve's documentation.
    """

    def __init__(self) -> None:
        """Load the Steamworks bindings. Raises if they cannot be loaded."""
        self._sw = steamworks  # the lazy import happens here

    def initialize(self) -> bool:  # ruff: ignore[undocumented-public-method]
        result, error = self._sw.SteamAPI_InitEx()
        if result != self._sw.ESteamAPIInitResult.k_ESteamAPIInitResult_OK:
            LOGGER.info("Steam did not start: %s", error)
            return False
        return True

    def persona_name(self) -> str:  # ruff: ignore[undocumented-public-method]
        return str(self._friends().GetPersonaName())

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

    def shutdown(self) -> None:  # ruff: ignore[undocumented-public-method]
        self._sw.SteamAPI_Shutdown()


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


class Steam:
    """The game's view of Steam. Every method is safe to call without it."""

    def __init__(self, backend: SteamBackend | None) -> None:
        """Connect through `backend`, if there is one."""
        self._backend: SteamBackend | None = None
        self._status: str | None = None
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
        return cls(load_backend() if enabled else None)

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

    def tick(self) -> None:
        """Let Steam do its work. Call once per frame."""
        if self._backend is None:
            return
        try:
            self._backend.run_callbacks()
        except Exception as e:  # ruff: ignore[blind-except]
            self._fail(e)

    def close(self) -> None:
        """Clear the status and disconnect. Safe to call twice."""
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
        backend, self._backend = self._backend, None
        if backend is not None:
            try:
                backend.shutdown()
            except Exception:  # ruff: ignore[blind-except]
                LOGGER.debug("Steam shutdown after an error failed")
