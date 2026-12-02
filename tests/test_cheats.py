# Copyright (c) 2026 Schunche
"""Cheats are opt in: a world without them refuses the cheat commands.

Every command that changes the world or gives an advantage is a cheat; the
server refuses it before anything else, for the host and guests alike.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from sch5n.game.achievements import TriggerKind
from sch5n.game.chat import ChatKind, RateLimit
from sch5n.game.commands import (
    CHEAT_COMMANDS,
    COMMANDS,
    PLAIN_USAGE,
    completions,
    help_lines,
    listed,
    needs_cheats,
    suggestion_note,
    usage_line,
)
from sch5n.game.inventory import ItemStack
from sch5n.game.mobs import KINDS, Mob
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
from tests.test_server import connect_tcp, join, step, wait_until
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Iterable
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
ALICE_TILE = 12
"""Where Alice waits, away from spawn, so `/home` and `/tp` would show."""
BOB_TILE = -12
WOLF_TILE = 2
"""Where a sitting tamed wolf waits, so `/pets call` would show."""
NEAR = 2
"""Tiles a body may drift by itself between two looks."""
CHEAT_LINES = (
    "/give stick 5",
    "/effect swiftness",
    "/tp bob",
    "/time set midnight",
    "/time add 100",
    "/time speed 4",
    "/weather storm",
    "/clear",
    "/clear bob",
    "/home",
    "/home bob",
    "/pets call",
)
"""One use of every cheat that changes something, as the host types it."""
ALL_CHEATS = (*CHEAT_LINES, "/locate vault", "/effect clear", "/weather auto")
"""Every cheat, also those that may happen to change nothing."""
HARMLESS = (
    "/help",
    "/? give",
    "/players",
    "/list",
    "/seed",
    "/pos",
    "/biome",
    "/recipes torch",
    "/me waves",
    "/weather",
    "/pets",
    "/sort",
    "/sign hello",
    "/difficulty",
)
"""What anybody may do in a world without cheats."""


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


def alone(content: Content, setup: GameSetup) -> tuple[Server, ClientSession]:
    """Start a single player game: Alice hosts her own world, in memory.

    Returns:
        tuple[Server, ClientSession]: The server and the player.

    """
    server = Server(content, flat_world(content), setup, name="test")
    server.host = "alice"
    alice = join(server, content, "alice")
    step(server, [alice])
    return server, alice


def type_lines(
    server: Server,
    sessions: list[ClientSession],
    sender: ClientSession,
    lines: Iterable[str],
) -> None:
    """Send chat lines one by one, past the limit on chatting fast."""
    for line in lines:
        for client in server.clients:
            client.chat_limit = RateLimit()
        sender.say(line)
        step(server, sessions)
    step(server, sessions, 2)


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
    counts: dict[str, int] = {}
    for stack in player.inventory.slots:
        if stack:
            counts[stack.item.name] = (
                counts.get(stack.item.name, 0) + stack.amount
            )
    return counts


def set_the_scene(server: Server, content: Content) -> None:
    """Give everyone a stick, move the players off spawn, seat a wolf."""
    size = content.game.tile_size
    for player in server.game.players.values():
        player.inventory.add(ItemStack(content.items["stick"]))
        player.body.x += (
            ALICE_TILE if player.name == "alice" else BOB_TILE
        ) * size
    wolf = Mob(KINDS["wolf"], (WOLF_TILE * size, 0.0))
    wolf.tamed = True
    wolf.sitting = True
    server.game.mobs[900] = wolf


def look(server: Server, content: Content) -> dict[str, object]:
    """Note everything a cheat could change.

    Returns:
        dict[str, object]: The state, with places in whole tiles.

    """
    game = server.game
    size = content.game.tile_size
    state: dict[str, object] = {
        "sky": game.sky.override,
        "speed": f"{game.time_scale:g}",
        "offset": game.time_offset,
    }
    for player in game.players.values():
        state[f"{player.name} held"] = held(server, player.name)
        state[f"{player.name} effects"] = bool(player.vitals.effects)
        state[f"{player.name} x"] = player.body.x / size
    state["wolf x"] = game.mobs[900].body.x / size
    return state


def changed(before: dict[str, object], after: dict[str, object]) -> set[str]:
    """Name what differs, ignoring a little drift of the bodies.

    Returns:
        set[str]: The keys that changed.

    """
    return {
        key for key, value in before.items() if _differs(value, after[key])
    }


def _differs(old: object, new: object) -> bool:
    if isinstance(old, float) and isinstance(new, float):
        return abs(new - old) > NEAR
    return new != old


@pytest.mark.parametrize("line", ALL_CHEATS)
def test_every_cheat_is_refused_without_cheats(
    content: Content, line: str
) -> None:
    """The host is told cheats are off, and nothing happens."""
    server, alice, bob = hosted(content, PLAIN)
    set_the_scene(server, content)
    before = look(server, content)
    alice.say(line)
    step(server, [alice, bob], 2)
    assert said(alice).count(CHEATS_OFF) == 1
    assert not changed(before, look(server, content))


@pytest.mark.parametrize("line", ALL_CHEATS)
def test_every_cheat_is_refused_in_single_player(
    content: Content, line: str
) -> None:
    """Playing alone in a world without cheats, the player cannot cheat."""
    server, alice = alone(content, PLAIN)
    set_the_scene(server, content)
    before = look(server, content)
    alice.say(line)
    step(server, [alice], 2)
    assert said(alice).count(CHEATS_OFF) == 1
    assert not changed(before, look(server, content))


@pytest.mark.parametrize("line", ALL_CHEATS)
def test_a_joined_guest_is_refused_every_cheat(
    content: Content, line: str
) -> None:
    """A guest hears that cheats are off, not that they are no host."""
    server, alice, bob = hosted(content, PLAIN)
    set_the_scene(server, content)
    before = look(server, content)
    bob.say(line.replace("bob", "alice"))
    step(server, [alice, bob], 2)
    assert said(bob).count(CHEATS_OFF) == 1
    assert "Only the host can do that." not in said(bob)
    assert not changed(before, look(server, content))


@pytest.mark.parametrize("line", CHEAT_LINES)
def test_every_cheat_works_with_cheats_on(content: Content, line: str) -> None:
    """In a world with cheats the host's cheat does its work."""
    server, alice, bob = hosted(content, CHEATY)
    set_the_scene(server, content)
    before = look(server, content)
    alice.say(line)
    step(server, [alice, bob], 2)
    assert CHEATS_OFF not in said(alice)
    assert "Only the host can do that." not in said(alice)
    assert changed(before, look(server, content))


@pytest.mark.parametrize("line", CHEAT_LINES)
def test_every_cheat_works_in_single_player_with_cheats(
    content: Content, line: str
) -> None:
    """Alone in a world with cheats, every cheat works."""
    server, alice = alone(content, CHEATY)
    set_the_scene(server, content)
    before = look(server, content)
    alice.say(line)
    step(server, [alice], 2)
    assert CHEATS_OFF not in said(alice)
    if "bob" not in line:
        assert changed(before, look(server, content))


def test_locating_works_with_cheats_on(content: Content) -> None:
    """`/locate` answers, even where there is nothing to find."""
    server, alice = alone(content, CHEATY)
    alice.say("/locate vault")
    alice.say("/effect clear")
    alice.say("/weather auto")
    step(server, [alice], 2)
    assert CHEATS_OFF not in said(alice)
    assert "The weather is natural again." in said(alice)
    assert "Your effects were cleared." in said(alice)


def test_a_refused_cheat_says_so_in_these_words(content: Content) -> None:
    """The reply is exactly the one the players are promised."""
    server, alice, bob = hosted(content, PLAIN)
    alice.say("/give stick")
    step(server, [alice, bob], 2)
    assert (
        "Cheats are off in this world. They are chosen when a world is "
        "created."
    ) in said(alice)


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


def test_give_names_an_item_it_does_not_know(content: Content) -> None:
    """A misspelt item is called one, instead of repeating the usage."""
    server, alice, bob = hosted(content, CHEATY)
    alice.say("/give oak plankz 3")
    step(server, [alice, bob], 2)
    assert said(alice)[-1] == (
        "No item called 'oak plankz'. Did you mean oak_planks?"
    )


def test_a_guest_may_go_home_with_cheats_on(content: Content) -> None:
    """The cheats a guest had before, their own `/home`, stay theirs."""
    server, alice, bob = hosted(content, CHEATY)
    set_the_scene(server, content)
    bob.say("/home")
    step(server, [alice, bob], 2)
    assert "You are home." in said(bob)


@pytest.mark.parametrize("host", [True, False])
def test_what_is_no_cheat_still_works(content: Content, *, host: bool) -> None:
    """Information, chat and tidying need no cheats, and change nothing."""
    server, alice, bob = hosted(content, PLAIN)
    set_the_scene(server, content)
    before = look(server, content)
    sender, other = (alice, "bob") if host else (bob, "alice")
    lines = (*HARMLESS, f"/msg {other} hi", f"/w {other} psst")
    type_lines(server, [alice, bob], sender, lines)
    assert CHEATS_OFF not in said(sender)
    assert not changed(before, look(server, content))
    assert any(text.startswith("2 online") for text in said(sender))
    assert any(text.startswith("It is ") for text in said(sender))
    assert "Your backpack was sorted." in said(sender)
    assert "No sign within reach." in said(sender)
    heard = [m.text for m in alice.chat] + [m.text for m in bob.chat]
    assert "hi" in heard
    assert "psst" in heard
    assert any("waves" in text for text in heard)


def test_harmless_commands_work_in_single_player(content: Content) -> None:
    """Alone in a world without cheats, nothing harmless is refused."""
    server, alice = alone(content, PLAIN)
    type_lines(server, [alice], alice, (*HARMLESS, "/time query", "/time"))
    assert CHEATS_OFF not in said(alice)
    assert sum(text.startswith("It is ") for text in said(alice)) >= REFUSALS


def test_moderation_needs_no_cheats(content: Content) -> None:
    """The host mutes, lists bans and changes the difficulty without."""
    server, alice, bob = hosted(content, PLAIN)
    type_lines(
        server,
        [alice, bob],
        alice,
        ("/mute bob", "/unmute bob", "/banlist", "/difficulty hard"),
    )
    assert CHEATS_OFF not in said(alice)
    assert server.game.difficulty.value == "hard"


def test_moderation_stays_with_the_host(content: Content) -> None:
    """Cheats or not, a guest may not moderate; cheats do not grant it."""
    for setup in (PLAIN, CHEATY):
        server, alice, bob = hosted(content, setup)
        bob.say("/kick alice")
        bob.say("/difficulty hard")
        step(server, [alice, bob], 2)
        assert CHEATS_OFF not in said(bob)
        assert said(bob).count("Only the host can do that.") == REFUSALS
        assert any(c.name == "alice" for c in server.clients)


def test_kicking_needs_no_cheats(content: Content) -> None:
    """The host's moderation works in a world without cheats."""
    server, alice, bob = hosted(content, PLAIN)
    alice.say("/kick bob")
    step(server, [alice, bob], 3)
    assert not any(c.name == "bob" for c in server.clients)


def test_a_client_over_tcp_cannot_cheat(content: Content) -> None:
    """A player who joined over the network is refused like anyone."""
    server = Server(content, flat_world(content), PLAIN, name="test")
    server.host = "alice"
    server.listen("127.0.0.1", 0, announce=False)
    try:
        alice = join(server, content, "alice")
        guest = connect_tcp(server, content, "guest")
        sessions = [alice, guest]
        wait_until(
            lambda: len(server.game.players) == REFUSALS, server, sessions
        )
        guest.say("/clear")
        guest.say("/give stick")
        guest.say("/seed")
        wait_until(lambda: len(said(guest)) > REFUSALS, server, sessions)
        assert said(guest).count(CHEATS_OFF) == REFUSALS
        assert "stick" not in held(server, "guest")
        assert CHEATS_OFF not in said(guest)[-1]
        guest.close()
    finally:
        server.close()


def test_needs_cheats_matches_the_hints() -> None:
    """What the hints offer without cheats is exactly what is no cheat."""
    shown = listed(cheats=False)
    for name in COMMANDS:
        assert needs_cheats(f"/{name}") is (name not in shown), name
        assert (not usage_line(f"/{name}", cheats=False)) is (
            name not in shown
        )
        assert (not suggestion_note("", name, cheats=False)) is (
            name not in shown
        )
    for name, plain in PLAIN_USAGE.items():
        for word in plain.split():
            assert not needs_cheats(f"/{name} {word}")
    assert needs_cheats("/time set day")
    assert needs_cheats("/WEATHER rain")
    assert needs_cheats("/pets call")
    assert needs_cheats("/clear")
    assert needs_cheats("/home")
    assert not needs_cheats("/w bob hi")
    assert not needs_cheats("/list")
    assert not needs_cheats("/ban bob")
    assert not needs_cheats("/difficulty hard")
    assert not needs_cheats("/nonsense")


def test_help_and_completion_hide_cheats_when_off() -> None:
    """Cheat commands are left out of the lists, the hints and the help."""
    listed_help = help_lines("", cheats=False)
    assert not any(
        f"/{name} " in line for line in listed_help for name in CHEAT_COMMANDS
    )
    assert any("/kick" in line for line in listed_help)
    assert any(
        f"/{name} " in line
        for line in help_lines("")
        for name in CHEAT_COMMANDS
    )
    offered = completions("/", PLAYERS, ITEMS, cheats=False)
    assert not CHEAT_COMMANDS & set(offered)
    assert set(offered) == set(COMMANDS) - CHEAT_COMMANDS
    assert {"clear", "home"} <= CHEAT_COMMANDS
    assert set(CHEAT_COMMANDS) <= set(completions("/", PLAYERS, ITEMS))
    assert completions("/c", PLAYERS, ITEMS, cheats=False) == []
    assert completions("/h", PLAYERS, ITEMS, cheats=False) == ["help"]
    assert completions("/give ", PLAYERS, ITEMS, cheats=False) == []
    assert completions("/tp ", PLAYERS, ITEMS, cheats=False) == []
    assert completions("/time ", PLAYERS, ITEMS, cheats=False) == ["query"]
    assert completions("/weather ", PLAYERS, ITEMS, cheats=False) == []
    assert completions("/home ", PLAYERS, ITEMS, cheats=False) == []
    assert completions("/clear ", PLAYERS, ITEMS, cheats=False) == []
    assert completions("/kick ", PLAYERS, ITEMS, cheats=False) == PLAYERS
    assert "set" in completions("/time ", PLAYERS, ITEMS)
    assert usage_line("/time", cheats=False) == "/time query"
    assert usage_line("/pets", cheats=False) == "/pets"
    assert not usage_line("/clear", cheats=False)
    assert not usage_line("/give stick", cheats=False)
    assert usage_line("/clear") == "/clear [player]"
    assert not suggestion_note("", "give", cheats=False)
    assert not suggestion_note("", "home", cheats=False)
    assert suggestion_note("", "home")
    assert suggestion_note("", "kick", cheats=False)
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


@pytest.mark.parametrize("setup", [PLAIN, CHEATY])
def test_a_guest_may_ask_what_time_it_is(
    content: Content, setup: GameSetup
) -> None:
    """Looking at the clock is for all; changing it stays with the host."""
    server, alice, bob = hosted(content, setup)
    type_lines(server, [alice, bob], bob, ("/time", "/time query"))
    assert sum(text.startswith("It is ") for text in said(bob)) == REFUSALS
    type_lines(server, [alice, bob], bob, ("/time set noon",))
    assert said(bob)[-1] in {CHEATS_OFF, "Only the host can do that."}


def test_me_without_words_says_how_to_use_it(content: Content) -> None:
    """`/me` alone is a missing argument, not an unknown command."""
    server, alice = alone(content, PLAIN)
    type_lines(server, [alice], alice, ("/me",))
    assert said(alice)[-1] == "Say what you do. Use /me <action>."


def test_help_for_a_command_ignores_what_follows_it() -> None:
    """`/help give now` explains `/give`, not an unknown `/give now`."""
    assert help_lines("give now") == help_lines("give")
    assert help_lines("nope at all")[0].startswith("Unknown command /nope.")


def test_recipes_tell_how_a_furnace_makes_an_ingot(content: Content) -> None:
    """Smelted things are found by `/recipes` as well as crafted ones."""
    server, alice = alone(content, PLAIN)
    type_lines(server, [alice], alice, ("/recipes iron ingot",))
    assert said(alice)[-1] == "Iron Ingot: smelt Iron Ore in a furnace"
