# Copyright (c) 2026 Schunche
"""Audit what players are told about items: descriptions, tooltips, Hungarian.

Not a test (pytest does not collect it), but the tests import its checks. From
the repo root:

    PYTHONPATH=. uv run python tests/text_audit.py [--only CHECK ...]

It walks every item of `data/items.json` and lists, by check:

- `missing`: an item with no name, description or flavour line;
- `hygiene`: double spaces, a missing final stop, a lower case sentence, a
  repeated word, the wrong spelling variant, a flavour that is too long;
- `typos`: words a spell checker does not know (needs `pyspellchecker`;
  skipped without it);
- `siblings`: items of one kind (every pickaxe, every helmet) whose
  description or tooltip stats differ from the rest;
- `ore`, `cooking`, `drops`: descriptions that say something the data
  contradicts (the pickaxe an ore needs, where food can be cooked, what
  drops an item);
- `numbers`: stat lines whose number format is unstable between items;
- `hungarian`, `stale`: texts with no Hungarian, one left as English, one
  with a different number of sentences, and Hungarian for text that is gone.

Each finding is `(check, subject, message)`; the functions return them, so
`tests/test_text_audit.py` can pin the ones that must stay empty.
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
from collections import Counter, defaultdict
from typing import TYPE_CHECKING

from sch5n import i18n
from sch5n.client.hud import item_tooltip
from sch5n.game.content import Content
from sch5n.game.inventory import ItemStack
from sch5n.game.mobs import KINDS
from sch5n.touch_words import VARIANTS
from sch5n.utility import path

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.game.content import ItemDef

type Finding = tuple[str, str, str]

RATE = 60
FLAVOUR_LIMIT = 50
"""Most characters of a flavour line (`tests/test_tooltips.py`)."""
HU_RATIO = 2.6
"""Times longer than its English a Hungarian text may run before it is
reported: such lines wrap more than the layout was tried with."""
SPELLING = {"colour": "color", "armour": "armor", "grey": "gray"}
"""The wrong spelling of words, and the one the game uses."""
SAME_DESCRIPTION = frozenset({
    "pickaxe",
    "axe",
    "shovel",
    "lopper",
    "hammer",
    "sword",
    "hoe",
    "helmet",
    "cap",
    "chestplate",
    "tunic",
    "leggings",
    "pants",
    "boots",
})
"""Kinds whose items differ by material only, so they read alike. The
others (ores, potions, walls) each say what is their own."""
GENERIC = re.compile(r"\b(most|other|any)\b")
"""Words with which a description says it names only some of them."""
SIBLING_TAILS = (
    "pickaxe",
    "axe",
    "shovel",
    "lopper",
    "hammer",
    "sword",
    "hoe",
    "helmet",
    "cap",
    "chestplate",
    "tunic",
    "leggings",
    "pants",
    "boots",
    "ingot",
    "ore",
    "sapling",
    "planks",
    "log",
    "backwall",
    "potion",
    "bucket",
    "blade",
)
"""Endings of item ids that make a group of like items."""
KNOWN_WORDS = {
    "alembic",
    "backwall",
    "backwalls",
    "bog",
    "cattail",
    "cobweb",
    "dripstone",
    "featherfall",
    "fletches",
    "frostbone",
    "furnace",
    "gravel",
    "hag",
    "hoe",
    "loom",
    "lopper",
    "mason",
    "pharaoh",
    "respawn",
    "platinum",
    "sandstone",
    "sigil",
    "sling",
    "smithy",
    "terracotta",
    "till",
    "tilled",
    "tungsten",
    "undead",
    "unsettling",
    "wolves",
    "wyrm",
}
"""Words of the game that a spell checker does not know."""


def load() -> Content:
    """Load the game data.

    Returns:
        Content: Everything in the data directory.

    """
    return Content.load(path.DATA_DIR)


def _items(content: Content) -> list[ItemDef]:
    return list(content.items)


def _tooltip(content: Content, item: ItemDef) -> list[str]:
    """Pick the stat lines of an item's tooltip.

    Returns:
        list[str]: What `item_tooltip` shows below the text.

    """
    lines = item_tooltip(ItemStack(item, 1, 0), RATE, content)
    stats = [line.text for line in lines if line.kind.name == "STAT"]
    if stats and item.spec.tier is not None:
        trait = content.items.traits.get(item.spec.tier)
        if trait is not None:  # a trait differs by material, by design
            stats = [
                s
                for s in stats
                if not s.startswith("Trait:") and s != trait.description
            ]
    return stats


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?]) +", text.strip()) if s]


def missing(content: Content) -> list[Finding]:
    """Find items with no name, description or flavour.

    Returns:
        list[Finding]: One for each hole.

    """
    found: list[Finding] = []
    for item in _items(content):
        spec = item.spec
        found.extend(
            ("missing", item.name, f"no {field}")
            for field in ("name", "description", "flavour")
            if not getattr(spec, field).strip()
        )
    return found


def hygiene(content: Content) -> list[Finding]:
    """Find stray spaces, stops, capitals, repeats and spellings.

    Returns:
        list[Finding]: One for each slip.

    """
    found: list[Finding] = []
    for item in _items(content):
        spec = item.spec
        for field in ("name", "description", "flavour"):
            text: str = getattr(spec, field)
            if not text:
                continue
            where = f"{item.name}.{field}"
            problems = []
            if text != text.strip() or "  " in text:
                problems.append("stray space")
            if re.search(r"\s[.,;:!?]", text):
                problems.append("space before a stop")
            if field != "name" and text[-1] not in ".!?":
                problems.append("does not end in a stop")
            if field != "name" and any(
                s[0].islower() for s in _sentences(text)
            ):
                problems.append("a sentence starts in lower case")
            if re.search(r"\b(\w+) \1\b", text, re.IGNORECASE):
                problems.append("a word twice in a row")
            problems.extend(
                f"{wrong} for {right}"
                for wrong, right in SPELLING.items()
                if wrong in text.lower()
            )
            if field == "flavour" and len(text) > FLAVOUR_LIMIT:
                problems.append(f"{len(text)} characters")
            found.extend(("hygiene", where, p) for p in problems)
    return found


def typos(content: Content) -> list[Finding]:
    """Find words a spell checker does not know.

    Returns:
        list[Finding]: One for each word; none without `pyspellchecker`.

    """
    try:
        spellchecker = importlib.import_module("spellchecker")
    except ImportError:
        return []
    checker = spellchecker.SpellChecker()
    names = {
        word.lower()
        for item in _items(content)
        for word in re.findall(r"[A-Za-z]+", item.spec.name)
    }
    found: list[Finding] = []
    for item in _items(content):
        for field in ("description", "flavour"):
            text: str = getattr(item.spec, field)
            words = re.findall(r"[A-Za-z]+(?:'[a-z]+)?", text)
            for word in checker.unknown([w.lower() for w in words]):
                bare = word.removesuffix("'s")
                if (
                    bare in KNOWN_WORDS
                    or bare in names
                    or checker.known([bare])
                ):
                    continue
                found.append(("typos", f"{item.name}.{field}", word))
    return found


def _kind(item: ItemDef) -> str | None:
    for tail in SIBLING_TAILS:
        if item.name.endswith("_" + tail):
            return tail
    return None


def _shape(line: str) -> str:
    return re.sub(r"[\d.:/]+", "#", line)


def siblings(content: Content) -> list[Finding]:
    """Find like items that are described or measured differently.

    Descriptions: a kind with several descriptions, where one is held by
    fewer than half of the items. Stats: a stat line (by its label) that a
    minority of a kind lacks or that only a minority has.

    Returns:
        list[Finding]: One for each odd one out.

    """
    groups: dict[str, list[ItemDef]] = defaultdict(list)
    for item in _items(content):
        kind = _kind(item)
        if kind is not None:
            groups[kind].append(item)
    found: list[Finding] = []
    for kind, members in sorted(groups.items()):
        if len(members) < 3:
            continue
        counts = Counter(m.spec.description for m in members)
        found.extend(
            (
                "siblings",
                member.name,
                f"description differs from most {kind}s:"
                f" {member.spec.description!r}",
            )
            for member in members
            if kind in SAME_DESCRIPTION
            and len(counts) > 1
            and counts[member.spec.description] * 2 < len(members)
        )
        labels = {
            m.name: {_shape(s) for s in _tooltip(content, m)} for m in members
        }
        tally = Counter(label for s in labels.values() for label in s)
        for member in members:
            for label, count in tally.items():
                has = label in labels[member.name]
                if has and count * 2 < len(members):
                    found.append((
                        "siblings",
                        member.name,
                        f"only has {label!r}",
                    ))
                if not has and count * 2 > len(members):
                    found.append((
                        "siblings",
                        member.name,
                        f"lacks {label!r}",
                    ))
    return found


def _tiers_that_dig(content: Content, power: int) -> list[str]:
    """Name the tiers whose pickaxe has at least `power`, weakest first.

    Returns:
        list[str]: Tier names such as `stone`.

    """
    tiers = [
        (item.spec.tool_power.get("pickaxe", 0), item.name[: -len("_pickaxe")])
        for item in _items(content)
        if item.name.endswith("_pickaxe")
        and item.spec.tool_power.get("pickaxe", 0) >= power
    ]
    return [tier for _, tier in sorted(tiers)]


def ore_claims(content: Content) -> list[Finding]:
    """Check each "Needs a ... pickaxe" against the power its block asks.

    The tiers a description names must all dig the block, and the weakest
    tier that does must be named.

    Returns:
        list[Finding]: One for each wrong or missing tier.

    """
    found: list[Finding] = []
    for item in _items(content):
        match = re.search(r"Needs an? (.+?) pickaxe", item.spec.description)
        block_name = item.spec.places or item.name.removesuffix("_ore")
        block = next((b for b in content.blocks if b.name == block_name), None)
        if match is None or block is None:
            continue
        named = [n for n in re.split(r", | or ", match.group(1)) if n]
        able = _tiers_that_dig(content, block.spec.min_power)
        found.extend(
            ("claims", item.name, f"{tier} cannot dig it")
            for tier in named
            if tier not in able
        )
        if able and able[0] not in named:
            found.append(("claims", item.name, f"{able[0]} can dig it too"))
    return found


def cooking_claims(content: Content) -> list[Finding]:
    """Check where descriptions say food is cooked.

    A campfire cooks whatever a furnace turns into food, so no description
    of such an item or its result may name only the furnace.

    Returns:
        list[Finding]: One for each food that names a furnace alone.

    """
    found: list[Finding] = []
    for raw, smelt in content.smelting.items():
        cooked = smelt.result.item
        if not content.items[cooked].spec.food:
            continue
        for name in (raw, cooked):
            text = content.items[name].spec.description
            if "furnace" in text and "fire" not in text:
                found.append((
                    "claims",
                    name,
                    f"only a furnace cooks it: {text!r}",
                ))
    return found


def drop_claims(content: Content) -> list[Finding]:
    """Check "from a ..." descriptions against what creatures drop.

    Returns:
        list[Finding]: One for each item whose description names some
        creatures that drop it but not all.

    """
    droppers: dict[str, set[str]] = defaultdict(set)
    for kind in KINDS.values():
        if kind.boss:
            continue
        for item in (kind.drop, kind.extra_drop):
            if item:
                droppers[item].add(kind.name.replace("_", " "))
    found: list[Finding] = []
    for name, mobs in sorted(droppers.items()):
        if name not in content.items:
            continue
        text = content.items[name].spec.description.lower()
        named = {m for m in mobs if re.search(rf"\b{re.escape(m)}s?\b", text)}
        left = sorted(mobs - named)
        if named and left and " from " in text and not GENERIC.search(text):
            found.append((
                "claims",
                name,
                f"names {sorted(named)} but {left} drop it too",
            ))
    return found


def numbers(content: Content) -> list[Finding]:
    """Check that a stat's number looks the same on every item.

    Returns:
        list[Finding]: One for each stat label whose numbers sometimes have
        decimals and sometimes not.

    """
    shapes: dict[str, dict[str, list[str]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for item in _items(content):
        for line in _tooltip(content, item):
            match = re.search(r"(\d+(?:\.\d+)?)", line)
            if match is None:
                continue
            kind = "decimal" if "." in match.group(1) else "whole"
            shapes[_shape(line)][kind].append(item.name)
    return [
        ("numbers", label, f"both whole and decimal: {kinds}")
        for label, kinds in shapes.items()
        if len(kinds) > 1
    ]


def _english(content: Content) -> dict[str, str]:
    """Collect every player-facing text of the items, with where it is.

    Returns:
        dict[str, str]: Where each text comes from, by text.

    """
    texts: dict[str, str] = {}
    for item in _items(content):
        for field in ("name", "description", "flavour"):
            text: str = getattr(item.spec, field)
            if text:
                texts[text] = f"{item.name}.{field}"
    for tier, trait in content.items.traits.items():
        texts[trait.title] = f"trait {tier}"
        texts[trait.description] = f"trait {tier}"
    return texts


def hungarian(content: Content) -> list[Finding]:
    """Check the Hungarian of the item texts.

    Returns:
        list[Finding]: Missing, unchanged, oddly long or oddly split
        translations.

    """
    catalog = i18n.load_catalog("hu")
    found: list[Finding] = []
    for text, where in _english(content).items():
        hu = catalog.get(text, "")
        if not hu.strip():
            found.append(("hungarian", where, f"no Hungarian for {text!r}"))
            continue
        if hu == text and " " in text:
            found.append(("hungarian", where, f"left in English: {text!r}"))
        if hu != hu.strip() or "  " in hu:
            found.append(("hungarian", where, f"stray space in {hu!r}"))
        if len(hu) > HU_RATIO * max(len(text), 12):
            found.append((
                "hungarian",
                where,
                f"{len(hu)} characters against {len(text)}",
            ))
        if len(_sentences(text)) != len(_sentences(hu)):
            found.append(("hungarian", where, f"sentences differ: {hu!r}"))
    return found


def stale_hungarian(content: Content) -> list[Finding]:
    """Find Hungarian data texts whose English is gone.

    Returns:
        list[Finding]: One for each key of the data catalog that no data
        file has any more.

    """
    from tests.test_i18n_data import _english_strings

    del content
    catalog = path.DATA_DIR / "lang" / "hu" / "data.json"
    kept = _english_strings() | set(VARIANTS.values())
    return [
        ("stale", "hu/data.json", f"unused entry {text!r}")
        for text in json.loads(catalog.read_text("utf-8"))
        # `touch.py` looks its buttons up as `"{label} button"`.
        if text not in kept and not text.endswith(" button")
    ]


CHECKS: dict[str, Callable[[Content], list[Finding]]] = {
    "missing": missing,
    "hygiene": hygiene,
    "typos": typos,
    "siblings": siblings,
    "ore": ore_claims,
    "cooking": cooking_claims,
    "drops": drop_claims,
    "numbers": numbers,
    "hungarian": hungarian,
    "stale": stale_hungarian,
}


def main() -> None:
    """Print the findings of the chosen checks."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="*", choices=sorted(CHECKS))
    args = parser.parse_args()
    content = load()
    total = 0
    for name, check in CHECKS.items():
        if args.only and name not in args.only:
            continue
        findings = check(content)
        total += len(findings)
        print(f"== {name}: {len(findings)}")
        for _, subject, message in findings:
            print(f"  {subject}: {message}")
    print(f"{total} findings")


if __name__ == "__main__":
    main()
