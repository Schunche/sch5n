# Copyright (c) 2026 Schunche
"""The in-game text follows the language."""

import json
import re

from sch5n.client import hints, keys
from sch5n.client.hints import Controls, readable, tip_text
from sch5n.client.hud import _tags  # ruff: ignore[import-private-name]
from sch5n.client.keybinds import Binding
from sch5n.client.player_list import place_text
from sch5n.client.scenes.play import container_title
from sch5n.i18n import load_catalog, set_language, tr
from sch5n.utility import path


def test_play_catalog_is_valid_and_keeps_placeholders() -> None:
    """The play catalog is valid JSON and keeps every placeholder."""
    file = path.DATA_DIR / "lang" / "hu" / "play.json"
    catalog = json.loads(file.read_text(encoding="utf-8"))
    names = re.compile(r"\{(\w+)")
    for english, hungarian in catalog.items():
        assert set(names.findall(english)) == set(names.findall(hungarian))


def test_death_and_pause_text_change_with_language() -> None:
    """The death and pause screens speak the language in use."""
    assert tr("You died") == "You died"
    set_language("hu")
    assert tr("You died") == "Meghaltál"
    assert tr("Settings") == "Beállítások"
    assert (
        tr("Sleeping... {asleep}/{total}", asleep=1, total=2) == "Alvás... 1/2"
    )


def test_tooltip_stats_translate() -> None:
    """The stat lines of a tooltip are translated."""
    assert tr("Damage {damage}", damage=7) == "Damage 7"
    set_language("hu")
    assert tr("Damage {damage}", damage=7) == "Sebzés 7"
    assert callable(_tags)


def test_tips_and_key_names_translate() -> None:
    """The tips and the names of keys are translated."""
    english = tip_text(hints.BASICS)
    assert "Space jumps" in english
    set_language("hu")
    assert tip_text(hints.BASICS).startswith("A és D: mozgás. Szóköz: ugrás.")
    assert readable("Mouse Left") == "Bal kattintás"
    left = Binding.mouse(keys.MOUSE_BUTTON_LEFT).label
    assert left == "Bal egérgomb"
    assert readable(left) == "Bal kattintás"
    assert readable(f"Ctrl+{left}") == "Ctrl+Bal kattintás"
    assert Binding.mouse(keys.MOUSE_BUTTON_MIDDLE).label == "Középső egérgomb"
    assert Binding.mouse(keys.MOUSE_BUTTON_4).label == "Egér 4"
    assert tip_text(hints.BASICS, Controls(use="Holding")).count(
        "Nyomva tartás"
    )


def test_player_place_translates() -> None:
    """The place shown in the player list is translated."""
    assert place_text("forest", cave=False) == "Forest, surface"
    set_language("hu")
    assert place_text("forest", cave=True) == "Erdő, barlang"
    assert place_text("", cave=True) == "Barlang"


def test_a_mouse_binding_reads_as_a_click_in_hungarian() -> None:
    """The label of a binding, already translated, still reads as a click."""
    set_language("hu")
    assert (
        readable(Binding.mouse(keys.MOUSE_BUTTON_LEFT).label)
        == "Bal kattintás"
    )
    assert (
        readable(Binding.mouse(keys.MOUSE_BUTTON_RIGHT).label)
        == "Jobb kattintás"
    )


def test_every_container_has_a_translated_title() -> None:
    """An open chest or furnace is named in Hungarian, lit or not."""
    data = json.loads((path.DATA_DIR / "blocks.json").read_text("utf-8"))
    containers = [
        name for name, spec in data["blocks"].items() if spec.get("container")
    ]
    assert "furnace_lit" in containers
    set_language("hu")
    translated = set(load_catalog("hu").values())
    titles = {name: container_title(name) for name in containers}
    assert titles["furnace_lit"] == titles["furnace"] == "Kemence"
    assert set(titles.values()) <= translated
