# Copyright (c) 2026 Schunche
"""`/recipes` lines name the items in the language of the player."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.commands import recipes_for
from sch5n.i18n import set_language, translate_line

if TYPE_CHECKING:
    from sch5n.game.content import Content


def hungarian(content: Content, query: str) -> list[str]:
    """Ask for recipes and translate the lines as the client does.

    Returns:
        list[str]: The lines in Hungarian.

    """
    set_language("hu")
    return [translate_line(line) for line in recipes_for(query, content)]


def test_a_grid_recipe_names_its_items_in_hungarian(content: Content) -> None:
    """The result and each choice of a grid recipe are translated."""
    lines = hungarian(content, "chest")
    assert "Láda: 3x3 rács, P = Tölgy deszka/Nyír deszka" in lines[0]
    assert "Oak" not in lines[0]


def test_a_recipe_of_loose_items_is_translated(content: Content) -> None:
    """A shapeless recipe keeps its amounts."""
    lines = hungarian(content, "torch")
    assert "4 Fáklya: 1 Bot, 1 Nyálkagolyó" in lines
    assert not any("Stick" in line for line in lines)


def test_smelting_is_translated(content: Content) -> None:
    """The furnace's result and its input are translated."""
    assert hungarian(content, "iron ingot") == [
        "Vasrúd: kemencében olvasztva: Vasérc"
    ]


def test_other_lines_with_a_colon_are_left_alone(content: Content) -> None:
    """Chat that merely looks like a recipe is not changed."""
    del content
    set_language("hu")
    assert translate_line("Ann: 2 Stick") == "Ann: 2 Stick"
    assert translate_line("Stick: hello") == "Stick: hello"
