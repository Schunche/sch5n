# Copyright (c) 2026 Schunche
"""New player tips."""

from __future__ import annotations

from dataclasses import replace
from itertools import pairwise

from sch5n.client.hints import (
    AIM,
    AIM_SECONDS,
    BASICS,
    BASICS_SECONDS,
    DARK,
    FISH,
    MAP_FROM_SECONDS,
    MINIMAP,
    MINIMAP_FROM_SECONDS,
    NIGHT,
    PALETTE,
    PECKISH,
    QUIET_SECONDS,
    RECIPES,
    RESPAWN,
    SHOW_SECONDS,
    SORT,
    SPLIT,
    SPRINT,
    SPRINT_FROM_SECONDS,
    SPRINT_UNTIL_SECONDS,
    START,
    WORLD_MAP,
    Controls,
    Hints,
    Situation,
    pick,
    readable,
    tip_text,
)

RATE = 10
EMPTY_SECONDS = 90
"""How long the new player in the first minutes test owns nothing."""


def situation(**changes: object) -> Situation:
    """Make a calm daytime situation, with changes.

    Returns:
        Situation: The situation.

    """
    base = {
        "seconds_played": 1000.0,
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
    assert pick(situation(empty=True)) is START
    assert pick(situation(empty=True, night=True)) is NIGHT
    assert pick(situation(empty=False)) is None
    # A creative player has every item: nothing to punch leaves for.
    assert pick(situation(empty=True, survival=False)) is None


def test_a_creative_player_is_pointed_at_the_item_list() -> None:
    """With nothing yet, a creative player hears where the blocks are."""
    assert pick(situation(empty=True, survival=False, creative=True)) is (
        PALETTE
    )
    assert pick(situation(empty=False, survival=False, creative=True)) is None
    assert pick(situation(empty=True, survival=False)) is None
    text = tip_text(PALETTE, Controls(inventory="Tab", jump="Space"))
    assert text.startswith("Tab opens the Items list")
    assert "Space jumps again" in text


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
    assert second.tick(situation(seconds_played=1.0)) == AIM.key
    second = Hints(RATE, {BASICS.key, AIM.key})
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
    assert readable("Ctrl+Mouse Left") == "Ctrl+Left click"
    assert readable("Mouse 4") == "Mouse 4"
    keys = Controls(left="Left", right="Right", jump="W", use="Z", place="X")
    hints = Hints(RATE)
    hints.tick(situation(seconds_played=1.0, controls=keys))
    assert hints.text == ("Left and Right move, W jumps. Z mines, X places.")


def test_a_tip_never_names_an_action_that_has_no_key() -> None:
    """With jump unbound, the controls tip waits and the next one fits."""
    bare = Controls(jump="")
    early = situation(seconds_played=1.0, controls=bare)
    assert pick(early) is AIM
    assert pick(early, {AIM.key}) is None
    eating = situation(hungry=True, controls=Controls(use=""))
    assert pick(eating) is None


def test_quiet_follows_a_tip_but_danger_does_not_wait() -> None:
    """After a tip, the next calm one waits; one about danger comes now."""
    hints = Hints(RATE)
    early = situation(seconds_played=1.0, empty=True)
    assert hints.tick(early) == BASICS.key
    for _ in range(SHOW_SECONDS * RATE):
        assert hints.tick(early) is None
    for _ in range(QUIET_SECONDS * RATE - 1):
        assert hints.tick(situation(empty=True)) is None
    assert hints.tick(situation(empty=True)) == START.key

    hints = Hints(RATE)
    hints.tick(early)
    for _ in range(SHOW_SECONDS * RATE):
        hints.tick(early)
    assert hints.tick(situation(night=True)) == NIGHT.key


def test_a_new_player_gets_few_tips_at_first() -> None:
    """The first minutes of a new world hold a handful of tips, spaced."""
    hints = Hints(RATE)
    starts: list[tuple[float, str]] = []
    for tick in range(5 * 60 * RATE):
        seconds = tick / RATE
        key = hints.tick(
            situation(seconds_played=seconds, empty=seconds < EMPTY_SECONDS)
        )
        if key is not None:
            starts.append((seconds, key))
    assert [key for _, key in starts] == [
        BASICS.key,
        START.key,
        AIM.key,
        SPRINT.key,
    ]
    gaps = [b - a for (a, _), (b, _) in pairwise(starts)]
    assert all(gap >= SHOW_SECONDS + QUIET_SECONDS for gap in gaps)
    assert starts[-2][0] < BASICS_SECONDS + AIM_SECONDS
    assert starts[-1][0] >= SPRINT_FROM_SECONDS


def test_no_smart_cursor_tip_without_one() -> None:
    """Touch screens have no smart cursor key, so it is not suggested."""
    touch = Controls(smart_cursor=None)
    assert pick(situation(seconds_played=1.0, controls=touch)) is BASICS
    assert (
        pick(situation(seconds_played=30.0, controls=touch), {BASICS.key})
        is None
    )


def test_no_smart_cursor_tip_for_a_player_who_already_used_it() -> None:
    """Holding Ctrl over the world is the thing the tip would teach."""
    early = situation(seconds_played=30.0)
    assert pick(early, {BASICS.key}) is AIM
    assert pick(replace(early, aimed=True), {BASICS.key}) is None


def test_a_player_who_opened_the_bag_is_told_about_the_recipe_book() -> None:
    """The crafting arrow has no label, so a tip says what it opens."""
    assert pick(situation(browsing=True)) is RECIPES
    assert pick(situation(browsing=False)) is None
    assert pick(situation(browsing=True, survival=False)) is None
    assert pick(situation(browsing=True, night=True)) is NIGHT
    assert "recipe book" in tip_text(RECIPES)


def test_the_start_tip_names_the_key_that_opens_the_inventory() -> None:
    """Crafting starts in the inventory: the first tip says how to open it."""
    assert "Tab opens your inventory" in tip_text(START)
    keys = Controls(inventory="I")
    assert "I opens your inventory" in tip_text(START, keys)


def test_a_player_in_the_dark_is_told_how_to_make_a_torch() -> None:
    """Below ground with nothing to shine, the tip says what makes a torch."""
    assert pick(situation(dark=True)) is DARK
    assert pick(situation(dark=False)) is None
    assert pick(situation(dark=True, survival=False)) is None
    assert pick(situation(dark=True, night=True)) is NIGHT
    assert "torch" in tip_text(DARK)


def test_a_player_with_a_bed_is_not_told_the_spawn_point_is_the_start() -> (
    None
):
    """A set bed means respawning there.

    So no tip tells the player to set a home.
    """
    assert pick(situation(deaths=1, homed=False)) is RESPAWN
    assert pick(situation(deaths=1, homed=True)) is None
    assert pick(situation(deaths=1, homed=True, night=True)) is NIGHT


def test_a_player_whose_health_stops_coming_back_is_told_about_food() -> None:
    """The first bite of hunger gets a calm tip, before the urgent one."""
    from sch5n.client.hints import HUNGRY  # ruff: ignore[import-outside-top-level]

    assert pick(situation(peckish=True)) is PECKISH
    assert pick(situation(peckish=False)) is None
    assert pick(situation(peckish=True, survival=False)) is None
    assert pick(situation(peckish=True, night=True)) is NIGHT
    # Starving is the urgent tip, and the calm one then keeps quiet.
    assert pick(situation(peckish=True, hungry=True)) is HUNGRY
    assert pick(situation(peckish=True), {PECKISH.key}) is None
    # Being calm, it waits out the quiet after another tip.
    assert pick(situation(peckish=True), urgent_only=True) is None
    assert "stomach" in tip_text(PECKISH)


def test_a_crowded_open_inventory_is_told_how_to_sort() -> None:
    """The sort tip names the button, and is silent where there is none."""
    assert pick(situation(crowded=True)) is SORT
    assert pick(situation(crowded=False)) is None
    touch = Controls(sort=None)
    assert pick(situation(crowded=True, controls=touch)) is None
    assert (
        tip_text(SORT) == "Middle click over the backpack or a chest sorts it."
    )
    assert tip_text(SORT, Controls(sort="Q")).startswith("Q over")


def test_a_touch_player_in_the_inventory_is_told_to_hold_a_stack() -> None:
    """Only touch screens get a tip about splitting, and in the inventory."""
    touch = Controls(split="Long press")
    assert (
        pick(situation(bag_open=True, controls=touch), {RECIPES.key}) is SPLIT
    )
    assert pick(situation(bag_open=False, controls=touch)) is not SPLIT
    assert pick(situation(bag_open=True)) is not SPLIT
    assert tip_text(SPLIT, touch).startswith("Long press on a stack")


def test_a_player_who_never_sprints_is_told_how_once_the_start_is_over() -> (
    None
):
    """Sprinting has no cue on screen; the tip waits, a sprinter skips it."""
    walking = situation(seconds_played=SPRINT_FROM_SECONDS + 1.0)
    assert pick(situation(seconds_played=SPRINT_FROM_SECONDS - 1.0)) is None
    assert pick(walking, {AIM.key}) is SPRINT
    assert tip_text(SPRINT) == "Hold Shift while you walk to sprint."
    assert pick(situation(seconds_played=SPRINT_UNTIL_SECONDS + 1.0)) is None
    assert (
        pick(
            situation(seconds_played=SPRINT_FROM_SECONDS + 1.0, sprinted=True)
        )
        is None
    )
    touch = Controls(smart_cursor=None, sprint=None)
    assert (
        pick(
            situation(seconds_played=SPRINT_FROM_SECONDS + 1.0, controls=touch)
        )
        is None
    )
    assert (
        tip_text(SPRINT, Controls(sprint="Z"))
        == "Hold Z while you walk to sprint."
    )


def test_a_player_with_a_rod_in_hand_is_told_how_fishing_goes() -> None:
    """The line is only cast by holding the button over water."""
    assert pick(situation(rod=True, seconds_played=1.0)) is FISH
    assert pick(situation(rod=False, seconds_played=1000.0)) is None
    assert "hold Right click" in tip_text(FISH)


def test_a_player_who_never_opens_the_maps_is_told_the_keys() -> None:
    """The world map comes first, the corner map later; use silences them."""

    def walker(**changes: object) -> Situation:
        return situation(sprinted=True, aimed=True, **changes)

    late = MAP_FROM_SECONDS + 1.0
    assert pick(walker(seconds_played=late)) is None
    assert pick(walker(seconds_played=late, map_unused=True)) is WORLD_MAP
    assert (
        pick(walker(seconds_played=MAP_FROM_SECONDS - 1.0, map_unused=True))
        is None
    )
    assert pick(walker(seconds_played=late, minimap_unused=True)) is None
    both = walker(
        seconds_played=MINIMAP_FROM_SECONDS + 1.0,
        map_unused=True,
        minimap_unused=True,
    )
    assert pick(both) is WORLD_MAP
    assert pick(both, {WORLD_MAP.key}) is MINIMAP
    assert tip_text(WORLD_MAP) == "M opens the map of where you have been."
    assert tip_text(MINIMAP) == "N shows or hides a small map in the corner."
    # No key, no tip: the touch screens have a Map button but no corner map.
    touch = Controls(world_map="Map", minimap=None)
    assert (
        pick(
            both,
            {WORLD_MAP.key},
        )
        is MINIMAP
    )
    assert pick(replace(both, controls=touch), {WORLD_MAP.key}) is None
    assert pick(replace(both, controls=Controls(world_map=None))) is MINIMAP
