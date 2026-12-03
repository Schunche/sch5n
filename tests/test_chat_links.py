# Copyright (c) 2026 Schunche
"""Item links in chat."""

from __future__ import annotations

from types import SimpleNamespace

from sch5n.client.chat import (
    LINK_CELLS,
    ChatBox,
    achievement_titles,
    carry_titles,
    item_token,
    link_label,
    show_links,
    split_titles,
    wrap,
)
from sch5n.i18n import set_language

LABELS = {"oak_log": "Oak Log"}


def test_tokens_show_as_a_picture_only() -> None:
    """Known items are blank room for the picture, no name; unknown stay."""
    text = f"see {item_token("oak_log")} and {item_token("nope")}"
    shown = show_links(text, LABELS)
    assert "Oak" not in shown
    assert shown == f"see {link_label(0)} and {{item:nope}}"
    assert len(link_label(0)) == LINK_CELLS


def test_insert_opens_the_box_and_types_at_the_caret() -> None:
    """A link goes in at the caret, and opens the box if it was closed."""
    chat = ChatBox()
    chat.insert_item("oak_log")
    assert chat.open
    assert chat.text == "{item:oak_log} "
    chat.insert_item("oak_log")
    assert chat.text == "{item:oak_log} {item:oak_log} "


TITLES = {"first_log": "First Log", "oops": "Oops"}
UNLOCK = "ann unlocked {achievement:oops}"


def test_achievement_tokens_show_as_their_title() -> None:
    """A known achievement reads as its title, marked; unknown ones stay."""
    shown = show_links(f"{UNLOCK} {{achievement:nope}}", {}, TITLES)
    plain, found = split_titles(shown, list(TITLES))
    assert plain == "ann unlocked Oops {achievement:nope}"
    assert found == [(13, "Oops", "oops")]
    assert show_links(UNLOCK, {}, None) == UNLOCK


def test_a_wrapped_title_stays_a_link_on_both_lines() -> None:
    """Breaking a title over two lines leaves both halves hoverable."""
    shown = show_links("{achievement:first_log}", {}, TITLES)
    first_line, second_line = carry_titles(wrap(shown, len("First") + 1))
    first = split_titles(first_line, list(TITLES))
    second = split_titles(second_line, list(TITLES))
    assert first[1] == [(0, "First", "first_log")]
    assert second[1] == [(0, "Log", "first_log")]


def test_achievement_titles_follow_the_language() -> None:
    """A chat link shows the title in Hungarian, like the achievements list."""
    achievement = SimpleNamespace(id="first_log", title="First Log")
    assert achievement_titles([achievement]) == {"first_log": "First Log"}  # type: ignore[list-item]
    set_language("hu")
    assert achievement_titles([achievement]) == {"first_log": "Első rönk"}  # type: ignore[list-item]
