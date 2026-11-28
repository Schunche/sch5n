# Copyright (c) 2026 Schunche
"""Item links in chat."""

from __future__ import annotations

from sch5n.client.chat import ChatBox, item_token, show_links

LABELS = {"oak_log": "Oak Log"}


def test_tokens_show_as_item_names() -> None:
    """Known items read as `[Name]`; unknown ones stay as typed."""
    text = f"see {item_token("oak_log")} and {item_token("nope")}"
    assert show_links(text, LABELS) == "see [  Oak Log] and {item:nope}"


def test_insert_opens_the_box_and_types_at_the_caret() -> None:
    """A link goes in at the caret, and opens the box if it was closed."""
    chat = ChatBox()
    chat.insert_item("oak_log")
    assert chat.open
    assert chat.text == "{item:oak_log} "
    chat.insert_item("oak_log")
    assert chat.text == "{item:oak_log} {item:oak_log} "
