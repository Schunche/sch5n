# Copyright (c) 2026 Schunche
"""English plurals of the item names, for lines that count them.

Item names are written for one, "Iron Ingot". A line that says "Gave 5 Iron
Ingot" reads wrong, so the server counts them with `counted` instead. Other
languages need nothing: Hungarian keeps the singular after a number, and
`i18n` finds the singular again with `singular_names`.
"""

from __future__ import annotations

import re

UNCOUNTABLE = frozenset({
    "bread",
    "charcoal",
    "cloth",
    "cobblestone",
    "compost",
    "dirt",
    "dripstone",
    "fish",
    "glass",
    "gravel",
    "ice",
    "leather",
    "meal",
    "meat",
    "mud",
    "obsidian",
    "sand",
    "sandstone",
    "stone",
    "string",
    "terracotta",
    "wheat",
})
"""Last words of names that say the same for one and for many."""
IRREGULAR = {"leaf": "leaves", "cactus": "cacti"}
"""Last words with a plural of their own."""
VOWELS = "aeiou"
SIBILANTS = ("ch", "sh", "x", "z")
"""Endings that take "es"."""
OF = " of "
"""Names like "Potion of Regeneration" count the thing before it."""
_NAME = re.compile(r"^[A-Z][a-z']*( ([A-Z][a-z']*|of))*$")


def _plural_word(word: str) -> str:
    """Put one word in the plural.

    Returns:
        str: The word, kept in the case it had.

    """
    low = word.lower()
    if low in IRREGULAR:
        many = IRREGULAR[low]
        return many.capitalize() if word[:1].isupper() else many
    # "Planks", "Leggings" and "Glass" are plural or say the same already.
    if low in UNCOUNTABLE or low.endswith("s"):
        return word
    consonant = low[-2:-1] not in VOWELS
    if low.endswith(SIBILANTS) or (low.endswith("o") and consonant):
        return f"{word}es"
    if low.endswith("y") and consonant:
        return f"{word[:-1]}ies"
    return f"{word}s"


def plural_name(name: str) -> str:
    """Put an item name in the plural: `Iron Ingot` is `Iron Ingots`.

    Returns:
        str: The name for many; the same where it needs no change.

    """
    head, of, tail = name.partition(OF)
    first, space, last = head.rpartition(" ")
    return f"{first}{space}{_plural_word(last)}{of}{tail}"


def counted(amount: int, name: str) -> str:
    """Write an amount of an item: `1 Iron Ingot`, `5 Iron Ingots`.

    Returns:
        str: The number and the name, in the plural unless it is one.

    """
    return f"{amount} {name if amount == 1 else plural_name(name)}"


def singular_names(names: list[str]) -> dict[str, str]:
    """Map each plural form back to the name it came from.

    Only names that look like an item's (words in capitals, an "of") are
    taken, so no sentence is mistaken for one.

    Returns:
        dict[str, str]: The plural of each name that changes in the plural,
        to the name.

    """
    found = {plural_name(name): name for name in names if _NAME.match(name)}
    return {plural: name for plural, name in found.items() if plural != name}
