# Copyright (c) 2026 Schunche
"""Item links in chat."""

from __future__ import annotations

from sch5n.client.chat import (
    LINK_CELLS,
    ChatBox,
    item_token,
    link_label,
    show_links,
)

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
