# Copyright (c) 2026 Schunche
"""Chat completion follows each command's arguments."""

from __future__ import annotations

import pytest

from sch5n.game.commands import COMMANDS, TIMES, completions, suggestion_note
from sch5n.world.biomes import BIOMES

PLAYERS = ["Alice", "Bob"]
ITEMS = ["iron_axe", "stick"]


def offered(text: str) -> list[str]:
    """Complete a line with the usual players and items.

    Returns:
        list[str]: The candidates.

    """
    return completions(text, PLAYERS, ITEMS)


def test_time_follows_its_grammar() -> None:
    """A moment is complete on its own; set takes one; others take none."""
    assert set(offered("/time ")) == {"set", "add", "speed", "query"}
    assert offered("/time day ") == []
    assert offered("/time set ") == sorted(TIMES)
    assert offered("/time set day ") == []
    assert offered("/time set 100 ") == []
    assert offered("/time add ") == []
    assert offered("/time speed ") == []
    assert offered("/time query ") == []
    assert offered("/time set d") == ["day"]


def test_weather_takes_one_kind() -> None:
    """One value, then nothing."""
    assert "rain" in offered("/weather ")
    assert offered("/weather rain ") == []
    assert offered("/weather r") == ["rain"]


def test_recipes_takes_one_item() -> None:
    """An item, then nothing."""
    assert offered("/recipes ") == ITEMS
    assert offered("/recipes stick ") == []


def test_give_takes_player_item_amount() -> None:
    """Player is optional; the amount is a number nobody suggests."""
    assert offered("/give ") == sorted([*ITEMS, *PLAYERS])
    assert offered("/give Alice ") == ITEMS
    assert offered("/give alice st") == ["stick"]
    assert offered("/give Alice stick ") == []
    assert offered("/give stick ") == []
    assert offered("/give stick 5 ") == []


def test_tp_takes_two_different_players() -> None:
    """The second player is not the first again."""
    assert offered("/tp ") == PLAYERS
    assert offered("/tp Alice ") == ["Bob"]
    assert offered("/tp Alice Bob ") == []


@pytest.mark.parametrize(
    "command", ["msg", "home", "clear", "kick", "mute", "unmute"]
)
def test_player_commands_take_one_player(command: str) -> None:
    """A player, then nothing (a whisper's text is free)."""
    assert offered(f"/{command} ") == PLAYERS
    assert offered(f"/{command} Alice ") == []


@pytest.mark.parametrize("command", ["help", "players", "me"])
def test_commands_without_choices_offer_nothing(command: str) -> None:
    """No values to pick from."""
    assert command in COMMANDS
    assert offered(f"/{command} ") == []


def test_aliases_follow_the_same_grammar() -> None:
    """`/w` is `/msg`."""
    assert offered("/w ") == PLAYERS
    assert offered("/w Bob ") == []


def test_locate_offers_structures_and_every_biome() -> None:
    """The places `/locate` knows, one value, then nothing."""
    assert set(offered("/locate ")) == {
        "vault",
        "hut",
        "mine",
        "well",
        "shrine",
        *BIOMES,
    }
    assert offered("/locate j") == ["jungle"]
    assert offered("/locate vault ") == []
    assert completions("/locate ", PLAYERS, ITEMS, cheats=False) == []


def test_pets_offers_call_with_cheats_only() -> None:
    """Calling the wolves is a cheat; without them nothing is offered."""
    assert offered("/pets ") == ["call"]
    assert offered("/pets call ") == []
    assert completions("/pets ", PLAYERS, ITEMS, cheats=False) == []


def test_whisper_does_not_offer_yourself() -> None:
    """Nobody can whisper to themselves, but others take their own name."""
    assert completions("/msg ", PLAYERS, ITEMS, me="Alice") == ["Bob"]
    assert completions("/w ", PLAYERS, ITEMS, me="Alice") == ["Bob"]
    assert completions("/tp ", PLAYERS, ITEMS, me="Alice") == PLAYERS


def test_a_tight_note_keeps_what_the_command_does() -> None:
    """The arguments give way, so the end of the description is not cut."""
    roomy = suggestion_note("", "ban")
    assert roomy.startswith("<player> [reason]")
    what = suggestion_note("", "ban", room=len(roomy) - 1)
    assert what == roomy.split("  ", 1)[1]
    assert suggestion_note("", "ban", room=len(roomy)) == roomy
