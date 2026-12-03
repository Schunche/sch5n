# Copyright (c) 2026 Schunche
"""The wording of the text on touch screens, where there is no mouse.

Texts are written for the mouse: "Right click to open", "(shift click)".
With the touch controls on, `tr` passes them through here: a few whole
texts have their own touch wording (`VARIANTS`, with Hungarian in the
catalog like any text), and the rest get the clicks turned into taps
(`RULES`).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

VARIANTS: dict[str, str] = {
    "Hold the left mouse button to throw it at the cursor.": (
        "Hold a finger on the world to throw it there."
    ),
    "Hold the left mouse button to shoot arrows at the cursor.": (
        "Hold a finger on the world to shoot arrows there."
    ),
    "Hold the left mouse button to sling gravel at the cursor.": (
        "Hold a finger on the world to sling gravel there."
    ),
    "Laid by a chicken. Fry it for a better meal, or hold the left mouse"
    " button to throw it: it may hatch a chick.": (
        "Laid by a chicken. Fry it for a better meal, or hold a finger on"
        " the world to throw it: it may hatch a chick."
    ),
    "Click to shoot a hook at the cursor. It latches onto solid blocks in"
    " reach and pulls you in. Jump or click again to let go.": (
        "Touch the world to shoot a hook there. It latches onto solid"
        " blocks in reach and pulls you in. Jump or touch again to let go."
    ),
    "Click for a full stack. Shift click: backpack.": "Tap for a full stack.",
    "Point at a recipe": "Tap a recipe",
    "Point at a recipe, or click the title to filter by workstation": (
        "Tap a recipe, or tap the title to filter by workstation"
    ),
    "Outlines the block the mouse or cursor aims at.": (
        "Outlines the block a finger aims at."
    ),
    "Left click: next value. Right click: previous.": "Tap: next value.",
    "Click a pack to turn it on. Higher packs win; use Up and Down (or right"
    " click) to reorder.": (
        "Tap a pack to turn it on. Higher packs win; use Up and Down to"
        " reorder."
    ),
    "Click a slot, press a key. Right click clears.": (
        "Tap a slot, press a key."
    ),
    "Type, then press Enter. Esc cancels.": "Type, then press Enter.",
    "{left} and {right} move, {jump} jumps. {use} mines, {place} places.": (
        "The joystick moves you, {jump} jumps. Hold a finger on a block to"
        " mine it, tap to place."
    ),
    "You are hungry and cannot sprint. Eat bread, meat, fish or fruit:"
    " {use} eats what you hold.": (
        "You are hungry and cannot sprint. Eat bread, meat, fish or fruit:"
        " hold a finger on the world to eat what you hold."
    ),
    "Your stomach rumbles, and health no longer comes back by itself. Fruit,"
    " mushrooms, bread or meat fill it. {use} eats what you hold.": (
        "Your stomach rumbles, and health no longer comes back by itself."
        " Fruit, mushrooms, bread or meat fill it. Hold a finger on the"
        " world to eat what you hold."
    ),
    "{world_map} opens the map of where you have been.": (
        "Tap Map to see where you have been."
    ),
    "Back to the game. Esc does the same.": "Back to the game.",
    "Commands (type / to browse them, Tab to complete):": (
        "Commands (type / to browse them):"
    ),
    "No saved worlds yet. Press New World.": (
        "No saved worlds yet. Tap New World."
    ),
    "T, Enter or / opens the chat, Esc closes it.": (
        "Tap Chat to open the chat."
    ),
    "Write on the sign (Enter to save, Esc to cancel)": ("Write on the sign"),
    "Name the waypoint (Enter to save, Esc to cancel)": ("Name the waypoint"),
    "Drag: move   Wheel, {zoom_in} or {zoom_out}: zoom   "
    "Left click or {ping}: ping   "
    "Right click: waypoint (on one: remove)   "
    "{recenter}: recenter   {close} or Esc: close": (
        "Drag: move   Tap: ping   Hold: waypoint (on one: remove)"
    ),
}
"""English texts with their own wording for touch screens."""

type Rule = tuple[re.Pattern[str], Callable[[re.Match[str]], str]]


def _rules(*pairs: tuple[str, str]) -> list[Rule]:
    """Make rules that put in `new` (in lower case).

    The capital of the first letter of what they replace is kept.

    Returns:
        list[Rule]: The rules.

    """

    def keeping(new: str) -> Callable[[re.Match[str]], str]:
        def replace(found: re.Match[str]) -> str:
            # "Right click" starts a sentence; "right click" does not.
            return new[:1].upper() + new[1:] if found[0][:1].isupper() else new

        return replace

    return [(re.compile(pattern), keeping(new)) for pattern, new in pairs]


RULES: dict[str, list[Rule]] = {
    "en": _rules(
        # Moving a stack into a slot needs no shift on a touch screen.
        (r" \((?:or )?(?:shift|right) click\)", ""),
        # A tap on the map is a ping; a waypoint goes with a long press.
        (r"\bright click it on the map", "hold it on the map"),
        # A key to press, on a screen that has none.
        (r" \((?:F5|PgDn|PgUp)\)", ""),
        (r"\b(?:[Rr]ight|[Ll]eft) click\b", "tap"),
        (r"\b[Cc]lick\b", "tap"),
        (r"\b[Cc]licks\b", "taps"),
    ),
    "hu": _rules(
        (r" \(shift \+ kattintás\)", ""),
        (r" \((?:F5|PgDn|PgUp)\)", ""),
        (
            r"kattints rá jobb gombbal a térképen",
            "tartsd rajta az ujjad a térképen",
        ),
        (r" jobb gombbal", ""),
        (r"\b(?:[Jj]obb|[Bb]al) kattint", "koppint"),
        (r"[Kk]attint", "koppint"),
    ),
}
"""What turns clicks into taps in a language, applied one after the other."""


def for_touch(text: str, language: str) -> str:
    """Word a translated text for a touch screen.

    Returns:
        str: The text with its clicks as taps; as it was if it has none.

    """
    for pattern, replace in RULES.get(language, []):
        text = pattern.sub(replace, text)
    return text
