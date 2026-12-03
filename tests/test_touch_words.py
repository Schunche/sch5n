# Copyright (c) 2026 Schunche
"""Texts on a touch screen say tap, not click, and name no mouse or key."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest

from sch5n.client.chat import format_line
from sch5n.client.hints import BASICS, HUNGRY, PECKISH, RECIPES, tip_text
from sch5n.client.scenes.play import TOUCH_CONTROLS
from sch5n.game.chat import ChatKind
from sch5n.game.commands import HELP_CHAT
from sch5n.i18n import (
    LANGUAGES,
    load_catalog,
    set_language,
    set_touch,
    tr,
    translate_line,
)
from sch5n.net.protocol import ChatMessage
from sch5n.touch_words import VARIANTS, for_touch

if TYPE_CHECKING:
    from collections.abc import Iterator

MOUSE_WORDS = re.compile(
    r"click|mouse button|shift \+|kattint|egérgomb|jobb gomb|\(F5\)|PgDn|PgUp",
    re.IGNORECASE,
)
"""What no text on a touch screen says."""
REBINDING = (
    "Press a key, mouse button or wheel (modifiers allowed). Esc cancels,"
    " Backspace clears."
)
ASKS_FOR_A_KEYBOARD = {
    REBINDING,
    "{button} click",
    "Left click",
    "Right click",
    "Mouse Left",
    "Mouse Right",
    "Mouse Middle",
}
"""Texts left as they are: they come up only for a keyboard and a mouse."""


@pytest.fixture(autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def _touch() -> Iterator[None]:
    """Put the wording back to the mouse's after the test.

    Yields:
        None: Once.

    """
    yield
    set_touch(on=False)


@pytest.mark.parametrize("language", LANGUAGES)
def test_no_text_names_a_click_on_a_touch_screen(language: str) -> None:
    """Every text of the catalog, as it is shown with the touch controls."""
    set_language(language)
    set_touch(on=True)
    catalog = load_catalog("hu")
    wrong = {
        text: tr(text)
        for text in catalog
        if text not in ASKS_FOR_A_KEYBOARD and MOUSE_WORDS.search(tr(text))
    }
    assert not wrong


@pytest.mark.parametrize("language", LANGUAGES)
def test_lines_from_the_server_are_worded_for_touch_too(language: str) -> None:
    """The server's own replies say tap, whatever the language."""
    set_language(language)
    set_touch(on=True)
    wrong = {
        text: translate_line(text)
        for text in load_catalog("hu")
        if text not in ASKS_FOR_A_KEYBOARD | VARIANTS.keys()
        and MOUSE_WORDS.search(translate_line(text))
    }
    assert not wrong
    line = (
        "You have too many waypoints. Remove one first: right click it on"
        " the map."
    )
    if language == "en":
        assert translate_line(line).endswith("hold it on the map.")
    else:
        assert "tartsd rajta az ujjad a térképen" in translate_line(line)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_block_preview_hint_names_a_finger_not_a_mouse(
    language: str,
) -> None:
    """The setting's one line says what points at the block."""
    set_language(language)
    text = "Outlines the block the mouse or cursor aims at."
    assert "mouse" in text
    clicked = tr(text)
    set_touch(on=True)
    tapped = tr(text)
    assert tapped != clicked
    assert not re.search(r"mouse|egér", tapped, re.IGNORECASE)


def test_the_mouse_wording_stays_with_a_mouse() -> None:
    """Without the touch controls the texts keep their clicks."""
    assert tr("Right click it to store things.") == (
        "Right click it to store things."
    )
    set_language("hu")
    assert "kattint" in tr("Right click it to store things.")


@pytest.mark.parametrize(
    ("text", "tapped"),
    [
        (
            "Right click dirt or grass to till it.",
            "Tap dirt or grass to till it.",
        ),
        (
            "Place it and right click it. Whatever is put inside is gone.",
            "Place it and tap it. Whatever is put inside is gone.",
        ),
        (
            "Wear it in an armor slot of the inventory (shift click).",
            "Wear it in an armor slot of the inventory.",
        ),
        (
            "Click to open or close the recipes.",
            "Tap to open or close the recipes.",
        ),
        ("Click Again to Clear", "Tap Again to Clear"),
        ("Reload (F5)", "Reload"),
        ("{count} newer lines (PgDn)", "{count} newer lines"),
        ("Scroll up (PgUp) to read it", "Scroll up to read it"),
    ],
)
def test_clicks_become_taps_in_english(text: str, tapped: str) -> None:
    """The verb follows the sentence: a capital where one starts."""
    assert for_touch(text, "en") == tapped


@pytest.mark.parametrize(
    ("text", "tapped"),
    [
        ("Jobb kattintás: nyit vagy zár.", "Koppintás: nyit vagy zár."),
        (
            "Helyezd le, majd jobb kattintás nyers étellel: megsüti.",
            "Helyezd le, majd koppintás nyers étellel: megsüti.",
        ),
        (
            "Helyezd le, és kattints rá jobb gombbal.",
            "Helyezd le, és koppints rá.",
        ),
        (
            "Viseld az eszköztár páncélhelyén (shift + kattintás).",
            "Viseld az eszköztár páncélhelyén.",
        ),
        ("Kattints újra a törléshez", "Koppints újra a törléshez"),
        ("{count} újabb sor (PgDn)", "{count} újabb sor"),
        ("görgess fel (PgUp), hogy", "görgess fel, hogy"),
    ],
)
def test_clicks_become_taps_in_hungarian(text: str, tapped: str) -> None:
    """The stem changes and the rest of the word keeps its ending."""
    assert for_touch(text, "hu") == tapped


def test_every_touch_variant_is_a_text_with_a_translation() -> None:
    """A variant replaces a real text, and is in the catalog itself."""
    catalog = load_catalog("hu")
    for text, variant in VARIANTS.items():
        assert variant in catalog, variant
        assert variant != text
        assert not MOUSE_WORDS.search(variant), variant
        assert text in catalog or "{" in text or text.startswith("Type,")


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_recipe_book_tip_says_tap_on_a_touch_screen(language: str) -> None:
    """The tip about the arrow beside the crafting grid."""
    set_language(language)
    clicked = tip_text(RECIPES)
    set_touch(on=True)
    tapped = tip_text(RECIPES)
    assert tapped != clicked
    assert not MOUSE_WORDS.search(tapped)
    assert tapped.startswith("Tap" if language == "en" else "Koppints")


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_sign_box_names_no_keys_on_a_touch_screen(
    language: str,
) -> None:
    """Writing on a sign names no Esc or Enter key: it has buttons."""
    set_language(language)
    set_touch(on=True)
    for title in (
        "Write on the sign (Enter to save, Esc to cancel)",
        "Name the waypoint (Enter to save, Esc to cancel)",
    ):
        assert "Esc" not in tr(title)
        assert "Enter" not in tr(title)


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_help_line_on_a_touch_screen_points_at_the_chat_button(
    language: str,
) -> None:
    """`/help` does not tell to press T or Esc where there is no keyboard."""
    set_language(language)
    set_touch(on=True)
    line = ChatMessage(kind=ChatKind.SYSTEM, text=HELP_CHAT)
    shown = format_line(line)
    assert shown == tr("Tap Chat to open the chat.")
    assert "Esc" not in shown


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_first_tip_names_the_stick_and_the_finger(language: str) -> None:
    """On a touch screen no key moves the player, and nothing "mines" alone."""
    set_language(language)
    set_touch(on=True)
    tip = tip_text(BASICS, TOUCH_CONTROLS)
    assert not MOUSE_WORDS.search(tip)
    assert "{" not in tip
    assert tip != tip_text(BASICS)
    assert ("Hold a finger" if language == "en" else "Tartsd az ujjad") in tip


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_hints_name_no_esc_or_tab_key_on_a_touch_screen(
    language: str,
) -> None:
    """The Resume hint and the command list: no Esc and no Tab to press."""
    set_language(language)
    set_touch(on=True)
    for text in (
        "Back to the game. Esc does the same.",
        "Commands (type / to browse them, Tab to complete):",
    ):
        shown = tr(text)
        assert translate_line(text) == shown
        assert not re.search(r"Esc|Tab", shown), shown


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_tips_about_food_tell_a_touch_player_how_to_eat(
    language: str,
) -> None:
    """Not `Holding eats what you hold`: the touch wording is a sentence."""
    set_language(language)
    set_touch(on=True)
    for tip in (HUNGRY, PECKISH):
        text = tip_text(tip, TOUCH_CONTROLS)
        assert "Holding" not in text
        assert "Nyomva tartás" not in text
