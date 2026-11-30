# Copyright (c) 2026 Schunche
"""The text box of a sign."""

from __future__ import annotations

import glfw

from sch5n.client.signbox import SignBox
from sch5n.client.window import CharEvent, KeyEvent


def key(code: int) -> KeyEvent:
    """Press a key.

    Returns:
        KeyEvent: The event.

    """
    return KeyEvent(key=code, action=glfw.PRESS, mods=0)


def test_enter_gives_the_text_and_escape_cancels() -> None:
    """Typing fills the box; Enter hands over the sign and text."""
    box = SignBox()
    assert not box.open
    box.start((4, 5), "old")
    assert box.open
    assert box.edit.text == "old"
    box.handle(key(glfw.KEY_BACKSPACE), lambda: "")
    box.handle(CharEvent(char="!"), lambda: "")
    done = box.handle(key(glfw.KEY_ENTER), lambda: "")
    assert done == ((4, 5), "ol!")
    assert not box.open
    box.start((1, 1))
    assert box.handle(key(glfw.KEY_ESCAPE), lambda: "") is None
    assert not box.open
