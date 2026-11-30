# Copyright (c) 2026 Schunche
"""New player tips."""

from __future__ import annotations

from sch5n.client.hints import (
    AIM,
    BASICS,
    BASICS_SECONDS,
    NIGHT,
    RESPAWN,
    SHOW_SECONDS,
    Controls,
    Hints,
    Situation,
    pick,
    readable,
    tip_text,
)

RATE = 10


def situation(**changes: object) -> Situation:
    """Make a calm daytime situation, with changes.

    Returns:
        Situation: The situation.

    """
    base = {
        "seconds_played": 100.0,
        "night": False,
        "deaths": 0,
        "armed": False,
    }
    return Situation(**{**base, **changes})  # type: ignore[arg-type]


def test_the_most_urgent_tip_wins() -> None:
    """Respawn beats night, which beats the basics; calm days are silent."""
    assert pick(situation()) is None
    assert pick(situation(seconds_played=BASICS_SECONDS + 1.0)) is AIM
    assert pick(situation(seconds_played=1.0)) is BASICS
    assert pick(situation(seconds_played=1.0, night=True)) is NIGHT
    assert pick(situation(night=True, armed=True)) is None
    assert pick(situation(night=True, deaths=1)) is RESPAWN
    assert BASICS_SECONDS > 1


def test_each_tip_shows_once_for_a_while() -> None:
    """A tip stays for its time, then never comes back."""
    hints = Hints(RATE)
    early = situation(seconds_played=1.0)
    hints.tick(early)
    assert hints.text == tip_text(BASICS)
    for _ in range(SHOW_SECONDS * RATE):
        hints.tick(early)
    assert not hints.text
    hints.tick(early)
    assert not hints.text
    hints.tick(situation(night=True))
    assert hints.text == tip_text(NIGHT)


def test_an_empty_handed_player_is_told_where_to_start() -> None:
    """With nothing in the inventory, the first steps are suggested."""
    from sch5n.client.hints import START  # ruff: ignore[import-outside-top-level]

    assert pick(situation(empty=True)) is START
    assert pick(situation(empty=True, night=True)) is NIGHT
    assert pick(situation(empty=False)) is None


def test_a_hungry_player_is_told_to_eat() -> None:
    """Low hunger shows the eating tip, but night danger still comes first."""
    from sch5n.client.hints import HUNGRY  # ruff: ignore[import-outside-top-level]

    assert pick(situation(hungry=True)) is HUNGRY
    assert pick(situation(hungry=True, night=True)) is NIGHT


def test_tips_shown_in_an_earlier_game_do_not_come_back() -> None:
    """A tip is told once, however many worlds are played."""
    first = Hints(RATE)
    assert first.tick(situation(seconds_played=1.0)) == BASICS.key
    assert first.tick(situation(seconds_played=1.0)) is None
    second = Hints(RATE, first.shown)
    assert second.tick(situation(seconds_played=1.0)) is None
    assert not second.text
    assert second.tick(situation(night=True)) == NIGHT.key


def test_the_controls_tip_names_the_keys_that_are_set() -> None:
    """Rebound keys and buttons are called by their own names."""
    assert tip_text(BASICS) == (
        "A and D move, Space jumps. Left click mines, Right click places."
    )
    assert readable("Mouse Left") == "Left click"
    assert readable("Space") == "Space"
    keys = Controls(left="Left", right="Right", jump="W", use="Z", place="X")
    hints = Hints(RATE)
    hints.tick(situation(seconds_played=1.0, controls=keys))
    assert hints.text == ("Left and Right move, W jumps. Z mines, X places.")
