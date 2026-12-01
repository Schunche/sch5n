# Copyright (c) 2026 Schunche
"""The in-game text follows the language."""

import json

import pytest

from sch5n.client import hints
from sch5n.client.hints import Controls, readable, tip_text
from sch5n.client.player_list import place_text
from sch5n.i18n import DEFAULT_LANGUAGE, set_language, tr
from sch5n.utility import path


@pytest.fixture(autouse=True)
def _english():
    yield
    set_language(DEFAULT_LANGUAGE)


def test_play_catalog_is_valid_and_keeps_placeholders() -> None:
    import re

    file = path.DATA_DIR / "lang" / "hu" / "play.json"
    catalog = json.loads(file.read_text(encoding="utf-8"))
    names = re.compile(r"\{(\w+)")
    for english, hungarian in catalog.items():
        assert set(names.findall(english)) == set(names.findall(hungarian))


def test_death_and_pause_text_change_with_language() -> None:
    assert tr("You died") == "You died"
    set_language("hu")
    assert tr("You died") == "Meghaltál"
    assert tr("Settings") == "Beállítások"
    assert (
        tr("Sleeping... {asleep}/{total}", asleep=1, total=2) == "Alvás... 1/2"
    )


def test_tooltip_stats_translate() -> None:
    from sch5n.client.hud import _tags  # noqa: PLC2701

    assert tr("Damage {damage}", damage=7) == "Damage 7"
    set_language("hu")
    assert tr("Damage {damage}", damage=7) == "Sebzés 7"
    assert callable(_tags)


def test_tips_and_key_names_translate() -> None:
    english = tip_text(hints.BASICS)
    assert "Space jumps" in english
    set_language("hu")
    assert tip_text(hints.BASICS).startswith("A és D: mozgás. Szóköz: ugrás.")
    assert readable("Mouse Left") == "Bal klikk"
    assert tip_text(hints.BASICS, Controls(use="Holding")).count(
        "Nyomva tartás"
    )


def test_player_place_translates() -> None:
    assert place_text("forest", cave=False) == "Forest, surface"
    set_language("hu")
    assert place_text("forest", cave=True) == "Erdő, barlang"
    assert place_text("", cave=True) == "Barlang"
