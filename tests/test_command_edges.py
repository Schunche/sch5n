# Copyright (c) 2026 Schunche
"""Chat commands given odd arguments answer clearly and never raise."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.session import GameSetup
from tests.test_cheats import alone, held, said, type_lines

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
