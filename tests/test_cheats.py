# Copyright (c) 2026 Schunche
"""Cheats are opt in: a world without them refuses the cheat commands."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from sch5n.game.achievements import TriggerKind
from sch5n.game.chat import ChatKind
from sch5n.game.commands import (
    CHEAT_COMMANDS,
    COMMANDS,
    completions,
    help_lines,
    usage_line,
)
from sch5n.game.session import Game, GameSetup
from sch5n.server.__main__ import apply_options, parse_arguments
from sch5n.server.config import ServerConfig, load_server_config
from sch5n.server.server import CHEATS_OFF, Server
from sch5n.world.save import (
    SUFFIX,
    list_worlds,
    load_world,
    save_world,
    world_path,
)
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content
    from sch5n.net.client import ClientSession

PLAIN = GameSetup(seed=1, spawn=(0, 0))
"""The default: a world without cheats."""
CHEATY = GameSetup(seed=1, spawn=(0, 0), cheats=True)
GIVEN = 3
REFUSALS = 2
PLAYERS = ["Alice", "Bob"]
ITEMS = ["iron_axe", "stick"]
CHEAT_LINES = (
    "/give iron pickaxe",
    "/effect swiftness",
    "/tp bob",
    "/locate vault",
    "/time set midnight",
    "/time add 100",
    "/time speed 4",
    "/weather storm",
    "/clear bob",
    "/home bob",
)
"""One use of every cheat, as the host types it."""


def hosted(
    content: Content, setup: GameSetup
) -> tuple[Server, ClientSession, ClientSession]:
    """Start a server with Alice as host and Bob as a guest.

    Returns:
        tuple[Server, ClientSession, ClientSession]: The server, the host
        and the guest.

    """
    server = Server(content, flat_world(content), setup, name="test")
    server.host = "alice"
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    return server, alice, bob


def said(session: ClientSession) -> list[str]:
    """Collect what the server told a client in chat.

    Returns:
        list[str]: The system lines, oldest first.

    """
    return [m.text for m in session.chat if m.kind is ChatKind.SYSTEM]


def held(server: Server, name: str) -> dict[str, int]:
    """Count what a player carries.

    Returns:
        dict[str, int]: Amounts by item name.

    """
    player = next(p for p in server.game.players.values() if p.name == name)
    return {s.item.name: s.amount for s in player.inventory.slots if s}


@pytest.mark.parametrize("line", CHEAT_LINES)
def test_every_cheat_is_refused_without_cheats(
    content: Content, line: str
) -> None:
    """The host is told cheats are off, and nothing happens."""
    server, alice, bob = hosted(content, PLAIN)
    before = held(server, "alice")
    alice.say(line)
    step(server, [alice, bob], 2)
    game = server.game
    assert said(alice).count(CHEATS_OFF) == 1
    assert held(server, "alice") == before
    assert not game.sky.override
    assert game.time_scale == pytest.approx(1.0)
    assert not game.time_offset
    assert not any(p.vitals.effects for p in game.players.values())


def test_a_refused_cheat_says_so_in_these_words(content: Content) -> None:
    """The reply is exactly the one the players are promised."""
    server, alice, bob = hosted(content, PLAIN)
    alice.say("/give stick")
    step(server, [alice, bob], 2)
    assert "Cheats are off in this world" in said(alice)


def test_guests_hear_that_cheats_are_off_first(content: Content) -> None:
    """Without cheats nobody can use them, so that is the answer."""
    server, alice, bob = hosted(content, PLAIN)
    bob.say("/give stick")
    step(server, [alice, bob], 2)
    assert CHEATS_OFF in said(bob)
    assert "stick" not in held(server, "bob")


def test_cheats_on_work_for_the_host_only(content: Content) -> None:
    """With cheats on the host may; a guest is still not the host."""
    server, alice, bob = hosted(content, CHEATY)
    alice.say("/give stick 3")
    bob.say("/give stick 3")
    bob.say("/weather rain")
    step(server, [alice, bob], 2)
    assert held(server, "alice")["stick"] == GIVEN
    assert "stick" not in held(server, "bob")
    assert CHEATS_OFF not in said(alice)
    assert said(bob).count("Only the host can do that.") == REFUSALS
    assert not server.game.sky.override


def test_what_is_no_cheat_still_works(content: Content) -> None:
    """Moderation, information and the host's own comforts need no cheats."""
    server, alice, bob = hosted(content, PLAIN)
    for line in (
        "/time query",
        "/weather",
        "/home",
        "/clear",
        "/sort",
        "/seed",
        "/pos",
        "/biome",
        "/help",
        "/msg bob hi",
        "/mute bob",
        "/unmute bob",
        "/banlist",
        "/difficulty",
        "/difficulty hard",
    ):
        alice.say(line)
    step(server, [alice, bob], 3)
    assert CHEATS_OFF not in said(alice)
    assert "You are home." in said(alice)
    assert "Your inventory was cleared." in said(alice)
    assert any(text.startswith("It is ") for text in said(alice))


def test_a_guest_can_still_ask_the_weather(content: Content) -> None:
    """Bare `/weather` and `/home` are for everyone."""
    server, alice, bob = hosted(content, PLAIN)
    bob.say("/weather")
    bob.say("/home")
    step(server, [alice, bob], 2)
    assert CHEATS_OFF not in said(bob)
    assert "You are home." in said(bob)


def test_kicking_needs_no_cheats(content: Content) -> None:
    """The host's moderation works in a world without cheats."""
    server, alice, bob = hosted(content, PLAIN)
    alice.say("/kick bob")
    step(server, [alice, bob], 3)
    assert not any(c.name == "bob" for c in server.clients)


def test_help_and_completion_hide_cheats_when_off() -> None:
    """Cheat commands are left out of the lists, the hints and the help."""
    listed = help_lines("", cheats=False)
    assert not any(
        f"/{name} " in line for line in listed for name in CHEAT_COMMANDS
    )
    assert any("/kick" in line for line in listed)
    assert any(
        f"/{name} " in line
        for line in help_lines("")
        for name in CHEAT_COMMANDS
    )
    offered = completions("/", PLAYERS, ITEMS, cheats=False)
    assert not CHEAT_COMMANDS & set(offered)
    assert set(offered) == set(COMMANDS) - CHEAT_COMMANDS
    assert set(CHEAT_COMMANDS) <= set(completions("/", PLAYERS, ITEMS))
    assert completions("/give ", PLAYERS, ITEMS, cheats=False) == []
    assert completions("/tp ", PLAYERS, ITEMS, cheats=False) == []
    assert completions("/time ", PLAYERS, ITEMS, cheats=False) == ["query"]
    assert completions("/weather ", PLAYERS, ITEMS, cheats=False) == []
    assert completions("/home ", PLAYERS, ITEMS, cheats=False) == []
    assert completions("/clear ", PLAYERS, ITEMS, cheats=False) == []
    assert "set" in completions("/time ", PLAYERS, ITEMS)
    assert usage_line("/time", cheats=False) == "/time query"
    assert "set" in usage_line("/time")
    assert help_lines("give", cheats=False) != help_lines("give")


def test_the_help_a_player_gets_follows_the_world(content: Content) -> None:
    """`/help` in a world without cheats does not mention giving items."""
    server, alice, bob = hosted(content, PLAIN)
    alice.say("/help")
    step(server, [alice, bob], 2)
    assert not any(text.startswith("/give") for text in said(alice))
    assert any(text.startswith("/kick") for text in said(alice))
    other, carol, dave = hosted(content, CHEATY)
    carol.say("/help")
    step(other, [carol, dave], 2)
    assert any(text.startswith("/give") for text in said(carol))


def test_the_welcome_tells_clients_whether_cheats_are_on(
    content: Content,
) -> None:
    """Clients show the right hints from the start."""
    _, alice, _ = hosted(content, PLAIN)
    _, carol, _ = hosted(content, CHEATY)
    assert alice.world is not None
    assert carol.world is not None
    assert not alice.world.cheats
    assert carol.world.cheats


def test_cheats_are_saved_with_the_world(
    tmp_path: Path, content: Content
) -> None:
    """A world keeps its choice, and the list of worlds can tell."""
    server = Server(content, flat_world(content), CHEATY, name="Cheaty")
    plain = Server(content, flat_world(content), PLAIN, name="Plain")
    server.save(world_path(tmp_path, "Cheaty"))
    plain.save(world_path(tmp_path, "Plain"))
    assert load_world(world_path(tmp_path, "Cheaty"), content).cheats
    assert not load_world(world_path(tmp_path, "Plain"), content).cheats
    cheats = {w.name: w.cheats for w in list_worlds(tmp_path)}
    assert cheats == {"Cheaty": True, "Plain": False}


def test_old_worlds_load_with_cheats_off(
    tmp_path: Path, content: Content
) -> None:
    """A world saved before the option existed has none."""
    path = world_path(tmp_path, "Old")
    save_world(path, "Old", flat_world(content), {})
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["cheats"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert not load_world(path, content).cheats
    assert path.name.endswith(SUFFIX)
    assert not list_worlds(tmp_path)[0].cheats


def test_a_world_loaded_into_a_game_keeps_its_choice(
    content: Content,
) -> None:
    """The setup carries it into the game, and the game saves it back."""
    assert not Game(content, flat_world(content), PLAIN).setup.cheats
    assert Game(content, flat_world(content), CHEATY).setup.cheats


def test_the_dedicated_server_asks_for_cheats(
    tmp_path: Path, content: Content
) -> None:
    """`--cheats` and server.json decide; the flag wins; no word keeps."""
    path = world_path(tmp_path, "w")
    save_world(path, "w", flat_world(content), {})
    world = load_world(path, content)
    none = ServerConfig()
    apply_options(world, parse_arguments([]), none)
    assert not world.cheats
    apply_options(world, parse_arguments(["--cheats"]), none)
    assert world.cheats
    apply_options(world, parse_arguments([]), none)
    assert world.cheats  # a saved choice stays
    apply_options(world, parse_arguments([]), ServerConfig(cheats=False))
    assert not world.cheats
    apply_options(world, parse_arguments([]), ServerConfig(cheats=True))
    assert world.cheats
    apply_options(
        world, parse_arguments(["--no-cheats"]), ServerConfig(cheats=True)
    )
    assert not world.cheats


def test_server_json_can_hold_cheats(tmp_path: Path) -> None:
    """The options file reads the key."""
    file = tmp_path / "server.json"
    file.write_text(json.dumps({"cheats": True}), encoding="utf-8")
    assert load_server_config(file).cheats is True
    assert load_server_config(tmp_path / "none.json").cheats is None


def test_achievements_still_unlock_in_a_cheats_world(content: Content) -> None:
    """Cheats leave no mark on what a player earns."""
    game = Game(content, flat_world(content), CHEATY)
    game.achieve(game.player, TriggerKind.DIE)
    assert "oops" in game.player.inventory.achievements
