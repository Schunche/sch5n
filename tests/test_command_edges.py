# Copyright (c) 2026 Schunche
"""Chat commands given odd arguments answer clearly and never raise."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.commands import recipes_for
from sch5n.game.session import GameSetup
from sch5n.i18n import set_language, translate_line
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
    """`/give stick ²` finds no item called `stick_²` and shows the use."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, ["/give stick ²"])
    assert said(alice)[-1].startswith("Use /give")
    assert "stick" not in held(server, "alice")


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
    assert said(alice)[-1].startswith("Use /time add")


def test_recipes_without_an_item_shows_the_use(content: Content) -> None:
    """`/recipes` alone does not dump the first recipes of the book."""
    server, alice = alone(content, CHEATY)
    type_lines(server, [alice], alice, ["/recipes", "/recipe  "])
    assert said(alice) == ["Use /recipes <item>."] * 2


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
    """The item of "Gave 3 Stick." and of a broken tool reads in Hungarian."""
    set_language("hu")
    assert translate_line("Gave 3 Stick.") == "Átadva: 3 Bot."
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
