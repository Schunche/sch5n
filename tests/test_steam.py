# Copyright (c) 2026 Schunche
"""Steam integration, with a fake Steam in place of the real library."""

from __future__ import annotations

import importlib.util
import types

import pytest

from sch5n.client import steam as steam_module
from sch5n.client.steam import (
    DISABLE_ENV,
    MAX_STATUS_LENGTH,
    STATUS_KEY,
    Steam,
    clean_name,
    load_backend,
)
from sch5n.game.config import MAX_NAME_LENGTH


class FakeSteam:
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
