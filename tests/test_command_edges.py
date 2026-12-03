# Copyright (c) 2026 Schunche
"""Chat commands given odd arguments answer clearly and never raise."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.commands import (
    ALIASES,
    COMMANDS,
    completions,
    craftable,
    recipes_for,
)
from sch5n.game.daylight import DAY_SECONDS
from sch5n.game.inventory import ItemStack
from sch5n.game.session import GameSetup
from sch5n.i18n import set_language, translate_line
from sch5n.server import server as server_module
from tests.test_cheats import alone, held, hosted, said, type_lines

if TYPE_CHECKING:
    from sch5n.game.content import Content

CHEATY = GameSetup(seed=1, spawn=(0, 0), cheats=True)
HUGE = 40


@pytest.mark.parametrize(
    "line",
    [
        "/give stick ²",
        "/give stick ٣",
        "/time set ²",
        "/time add ²",
        "/effect swiftness ²",
        "/time add " + "9" * HUGE,
        "/time add -" + "9" * HUGE,
    ],
)
def test_odd_digits_do_not_break_a_command(
    content: Content, line: str
) -> None:
    """A superscript is no number, and a huge one is refused, not run."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, [line])
    assert said(alice)


def test_a_superscript_is_not_an_amount(content: Content) -> None:
    """`/give stick ²` says the ² is no number, and gives nothing."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, ["/give stick ²"])
    assert said(alice)[-1] == (
        "'²' is not a number. Use /give [player] <item> [amount]."
    )
    assert "stick" not in held(server, "alice")


def test_what_was_typed_is_quoted_as_typed(content: Content) -> None:
    """An apostrophe does not turn the quotes into double ones."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, ["/give o'brien"])
    assert said(alice)[-1] == "No item called 'o'brien'."


def test_an_unknown_item_is_named_and_translated(content: Content) -> None:
    """`/give wood` says no item has that name; no words show the use."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, ["/give wood 3", "/give"])
    lines = said(alice)
    assert lines[-2] == "No item called 'wood'."
    assert lines[-1].startswith("Name an item first. Use /give")
    set_language("hu")
    assert translate_line(lines[-2]) == "Nincs ilyen nevű tárgy: 'wood'."


def test_other_scripts_count(content: Content) -> None:
    """Digits of other scripts are numbers, as `int` reads them."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, ["/give stick ٣"])
    assert held(server, "alice")["stick"] == 3  # ruff: ignore[magic-value-comparison]


def test_a_huge_time_skip_is_refused(content: Content) -> None:
    """The clock stays where it was after an absurd `/time add`."""
    server, alice = alone(content, CHEATY)
    before = server.game.time_offset
    type_lines(server, [alice], alice, ["/time add " + "9" * HUGE])
    assert server.game.time_offset == before
    assert said(alice)[-1].endswith(
        "Use /time add <ticks>. A day is 24000 ticks."
    )


def test_recipes_without_an_item_shows_the_use(content: Content) -> None:
    """`/recipes` alone does not dump the first recipes of the book."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, ["/recipes", "/recipe  "])
    assert said(alice) == ["Name an item first. Use /recipes <item>."] * 2


def test_a_bare_slash_shows_the_help(content: Content) -> None:
    """A slash and nothing else is not an unknown command called ''."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, ["/"])
    assert said(alice)[0].startswith("Commands")


def test_nobody_is_sent_to_themselves(content: Content) -> None:
    """`/tp` to oneself, or a player to the same player, is refused."""
    server, alice, _bob = hosted(content, CHEATY)
    type_lines(server, [alice], alice, ["/tp alice", "/tp bob bob"])
    assert said(alice) == ["That would send a player to themselves."] * 2


def test_a_full_backpack_says_so(content: Content) -> None:
    """`/give` that hands over nothing does not claim it gave 0."""
    server, alice, bob = hosted(content, CHEATY)
    lines = ["/give stone_block 1024"] * 20
    type_lines(server, [alice, bob], alice, lines)
    assert any(line == "No room for Stone Block." for line in said(alice))
    assert not any(line.startswith("Gave 0") for line in said(alice))
    type_lines(
        server, [alice, bob], alice, ["/give bob stone_block 1024"] * 20
    )
    assert any(
        line == "bob has no room for Stone Block." for line in said(alice)
    )


def test_item_names_in_replies_are_translated() -> None:
    """The item of "Gave 3 Sticks." and of a broken tool reads in Hungarian."""
    set_language("hu")
    assert translate_line("Gave 3 Sticks.") == "Átadva: 3 Bot."
    assert translate_line("Gave 1 Stick.") == "Átadva: 1 Bot."
    assert translate_line("Gave 2 Leaves to bob.") == (
        "Átadva bob játékosnak: 2 Levél."
    )
    assert translate_line("No room for Oak Planks.") == (
        "Nincs hely ehhez: Tölgy deszka."
    )
    assert translate_line("bob's Iron Axe broke").startswith("bob ")
    assert "Iron Axe" not in translate_line("bob's Iron Axe broke")


def test_recipes_are_found_by_the_hungarian_name(content: Content) -> None:
    """`/recipes tolgy deszka` finds Oak Planks, with or without accents."""
    set_language("hu")
    english = recipes_for("oak planks", content)
    assert english
    assert recipes_for("tölgy deszka", content) == english
    assert recipes_for("TOLGY_deszka", content) == english


def test_help_lists_exactly_the_commands_that_exist(content: Content) -> None:
    """Every command in `/help` runs, and `/help` leaves out none that do."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, ["/help"])
    listed = [
        line.split()[0].removeprefix("/")
        for line in said(alice)
        if line.startswith("/")
    ]
    assert listed == list(COMMANDS)
    # Aliases go to a command that is listed too.
    assert set(ALIASES.values()) <= set(COMMANDS)
    for command in COMMANDS:
        alice.chat.clear()
        type_lines(server, [alice], alice, [f"/{command}"])
        assert said(alice), command
        assert not said(alice)[0].startswith("Unknown command"), command
    for alias in ALIASES:
        alice.chat.clear()
        type_lines(server, [alice], alice, [f"/{alias}"])
        assert not said(alice)[0].startswith("Unknown command"), alias


def test_the_clock_never_runs_back_past_the_first_day(
    content: Content,
) -> None:
    """`/time add` of a negative number stops at the start of day 1."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, ["/time add -24000000", "/time query"])
    assert server.game.clock >= 0
    assert said(alice)[-1].startswith("It is ")
    assert "day 1;" in said(alice)[-1]
    assert said(alice)[-2] == "The time moved back by 24000000 ticks"
    set_language("hu")
    assert translate_line(said(alice)[-2]) == (
        "Az idő 24000000 tickkel hátrébb lépett"
    )


def test_one_tick_is_not_ticks(content: Content) -> None:
    """`/time add 1` says "1 tick", in both languages."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, ["/time add 1", "/time add -1"])
    assert said(alice)[-2] == "The time moved by 1 tick"
    assert said(alice)[-1] == "The time moved back by 1 tick"
    set_language("hu")
    assert translate_line(said(alice)[-2]) == "Az idő 1 tickkel előrébb lépett"
    assert translate_line(said(alice)[-1]) == "Az idő 1 tickkel hátrébb lépett"


def test_time_set_says_the_moment_it_set(content: Content) -> None:
    """A number past the day wraps, and the reply names the wrapped tick."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, ["/time set 30000", "/time set 007"])
    assert "The time was set to 6000 ticks" in said(alice)
    assert "The time was set to 7 ticks" in said(alice)
    type_lines(server, [alice], alice, ["/time set 1", "/time query"])
    assert "The time was set to 1 tick" in said(alice)
    assert said(alice)[-1].startswith("It is 1 tick into day ")
    set_language("hu")
    assert translate_line("The time was set to 1 tick") == (
        "Az idő beállítva: 1 tick"
    )
    assert translate_line("It is 1 tick into day 2; speed 0.5.") == (
        "2. nap, 1. tick; sebesség: 0,5."
    )
    assert translate_line("The time was set to 6000 ticks") == (
        "Az idő beállítva: 6000 tick"
    )


def test_every_suggestion_of_recipes_has_a_recipe(content: Content) -> None:
    """Completion offers items that have recipes, and each one finds them."""
    names = [item.name for item in content.items]
    offered = completions("/recipes ", [], names, made=craftable(content))
    assert 0 < len(offered) < len(names)
    for name in offered:
        assert not recipes_for(name, content)[0].startswith("No recipe"), name
    # Things made by hand or smelted are there, and so are the odd names.
    assert {"mason_table", "glass_block", "stick"} <= set(offered)
    assert "oak_log" not in offered
    assert completions("/give ", [], names, made=["stick"]) == sorted(names)


def test_recipes_find_items_by_id(content: Content) -> None:
    """The id completion offers finds the Mason's Table, named with a 's."""
    assert recipes_for("mason_table", content)[0].startswith("Mason's Table")


def test_clear_empties_everything_carried(content: Content) -> None:
    """The grid, the armor and the cursor go too, not only the slots."""
    server, alice = alone(content, CHEATY)
    inventory = next(iter(server.game.players.values())).inventory
    inventory.crafting[0] = ItemStack(content.items["stick"])
    inventory.armor[0] = ItemStack(content.items["iron_helmet"])
    inventory.cursor = ItemStack(content.items["stick"])
    type_lines(server, [alice], alice, ["/clear"])
    assert not held(server, "alice")
    assert not any(inventory.crafting)
    assert not any(inventory.armor)
    assert inventory.cursor is None


MISUSE = {
    "/kick": "Name a player first. Use /kick <player> [reason].",
    "/mute": "Name a player first. Use /mute <player>.",
    "/unban": "Name a player first. Use /unban <player>.",
    "/msg": "Name a player first. Use /msg <player> <text>.",
    "/msg bob": "Write a message after the name. Use /msg <player> <text>.",
    "/msg zed hi": "Nobody is called 'zed'. Use /msg <player> <text>.",
    "/give": "Name an item first. Use /give [player] <item> [amount].",
    "/give bob": "Name an item first. Use /give [player] <item> [amount].",
    "/give stick lots": "'lots' is not a number. Use "
    "/give [player] <item> [amount].",
    "/give stick 0": "The amount must be at least 1. Use "
    "/give [player] <item> [amount].",
    "/effect swiftness 0": "The time must be at least 1 second. Use "
    "/effect [player] <name|clear> [seconds].",
    "/effect": "Name an effect first. Use /effect [player] <name|clear> "
    "[seconds].",
    "/effect swiftness soon": "'soon' is not a number of seconds. Use "
    "/effect [player] <name|clear> [seconds].",
    "/effect nonsense": "No effect called 'nonsense'. Try regeneration, "
    "swiftness, leaping, featherfall, night_vision, sticky, clear.",
    "/tp": "Name a player first. Use /tp <player> [to-player].",
    "/tp zed": "Nobody is called 'zed'. Use /tp <player> [to-player].",
    "/tp alice bob extra": "Unexpected 'extra'. Use /tp <player> [to-player].",
    "/clear zed": "Nobody is called 'zed'. Use /clear [player].",
    "/clear bob extra": "Unexpected 'extra'. Use /clear [player].",
    "/home zed": "Nobody is called 'zed'. Use /home [player].",
    "/time fast": "Unknown time option 'fast'. Use /time set <moment|ticks> "
    "| add <ticks> | speed <n> | query.",
    "/time day": "Did you mean /time set day?",
    "/time set": "Say what time to set. Use /time set <sunrise|day|noon|"
    "sunset|night|midnight|ticks>.",
    "/time set later": "'later' is not a time of day or a number of ticks. "
    "Use /time set <sunrise|day|noon|sunset|night|midnight|ticks>.",
    "/time add": "Add a number. Use /time add <ticks>.",
    "/time add 1.5": "'1.5' is not a number. Use /time add <ticks>.",
    "/time speed fast": "'fast' is not a number. Use /time speed <0 to 100>.",
    "/time speed 500": "'500' is out of range. Use /time speed <0 to 100>.",
    "/weather hail": "'hail' is not a kind of weather. Use /weather "
    "[clear|cloudy|rain|storm|fog|snow|auto].",
    "/difficulty brutal": "'brutal' is not a difficulty. Use /difficulty "
    "[peaceful|easy|normal|hard].",
    "/locate": "Name a place first. Use /locate "
    "<vault|hut|mine|well|shrine|biome-name>.",
    "/locate moon": "'moon' is not a place or a biome. Use /locate "
    "<vault|hut|mine|well|shrine|biome-name>.",
    "/sign": "Say what to write on the sign. Use /sign <text>.",
    "/me": "Say what you do. Use /me <action>.",
}
"""Commands given too little or the wrong thing, and what they answer."""


@pytest.mark.parametrize("line", list(MISUSE))
def test_a_misused_command_says_what_was_wrong(
    content: Content, line: str
) -> None:
    """Each reply names the mistake and the right way to use the command."""
    server, alice, bob = hosted(content, CHEATY)
    type_lines(server, [alice, bob], alice, [line])
    assert said(alice)[-1] == MISUSE[line]
    assert any(hint in said(alice)[-1] for hint in ("Use /", "Did you", "Try"))
    set_language("hu")
    assert translate_line(said(alice)[-1]) != said(alice)[-1]


@pytest.mark.parametrize(
    ("hours", "ending"), [(0.5, "1 hour."), (1, "1 hour."), (3, "3 hours.")]
)
def test_the_next_rain_is_counted_in_whole_hours(
    content: Content,
    monkeypatch: pytest.MonkeyPatch,
    hours: float,
    ending: str,
) -> None:
    """One hour is "1 hour", and a rain in half an hour is not "0 hours"."""
    server, alice = alone(content, CHEATY)
    rate = server.game.config.tick_rate
    start = server.game.clock
    monkeypatch.setattr(
        server_module,
        "rain_amount",
        lambda clock, _rate: float(
            clock - start >= hours * DAY_SECONDS * rate / 24
        ),
    )
    server.game.sky.set("", server.game.clock, rate)
    type_lines(server, [alice], alice, ["/weather"])
    line = said(alice)[-1]
    assert line.endswith(f"The next rain is in about {ending}"), line
    set_language("hu")
    assert translate_line(line) != line


def test_the_weather_is_told_in_adjectives(content: Content) -> None:
    """The sky is "rainy" or "stormy", never "rain" or "storm"."""
    server, alice = alone(content, CHEATY)
    type_lines(
        server,
        [alice],
        alice,
        ["/weather rain", "/weather", "/weather storm", "/weather"],
    )
    assert said(alice) == [
        "The weather is now rainy.",
        "The weather is rainy.",
        "The weather is now stormy.",
        "The weather is stormy.",
    ]
