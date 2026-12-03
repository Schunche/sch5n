# Copyright (c) 2026 Schunche
"""Translations of the player-facing text.

The source text is English and is the key: `tr("Settings")` gives the
Hungarian word while the language is Hungarian, and the English text
otherwise or when no translation exists. Catalogs are the JSON files in
`data/lang/<code>/`, each a flat object of English text to translation;
all files of a language are merged.

Text with values uses named placeholders, `tr("{name} joined", name=n)`,
and the catalog key keeps the placeholders. `translate_line` translates a
finished line (a chat line the server sent in English) by matching it
against the catalog's templates.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import TYPE_CHECKING, Any

from sch5n.log.logger import LOGGER
from sch5n.plural import counted, singular_names
from sch5n.touch_words import VARIANTS, for_touch
from sch5n.utility import path

if TYPE_CHECKING:
    from pathlib import Path

LANGUAGES: dict[str, str] = {"en": "English", "hu": "Magyar"}
"""Language codes and their names in their own language."""
DEFAULT_LANGUAGE = "en"
CATALOG_DIR = "lang"
DECIMAL_COMMA = frozenset({"hu"})
"""Languages that write 0,5 where English writes 0.5."""

_language = DEFAULT_LANGUAGE
_touch = False
_catalog: dict[str, str] = {}
_templates: list[tuple[re.Pattern[str], str]] = []
_plurals: dict[str, str] = {}
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
NAMED_VALUES = frozenset({"mob", "boss", "detail"})
"""Placeholders that hold a creature's name, which a line's translation
translates too ("a zombie", "Slime Baron") instead of keeping it, or the
reason the system gave for a broken connection ("Broken pipe")."""
ITEM_VALUES = frozenset({"made", "source", "needs", "item"})
"""Placeholders that hold item names: of a recipe line, a name with an
amount ("2 Oak Planks") or names joined by "/", ", " and " = ", or the
one item of a line like "Gave 3 Stick"."""
DURATION_VALUES = frozenset({"duration"})
"""Placeholders that hold a time the server wrote in English ("45s"), which
a screen writes with its own unit word ("45 mp")."""
SECONDS_UNIT = "seconds, short"
"""The catalog's key for the short unit after a number of seconds."""
_SECONDS = re.compile(r"(\d+)s")
DECIMAL_VALUES = frozenset({"speed"})
"""Placeholders that hold a number the server wrote with a point ("0.5"),
which a language with a decimal comma writes with its comma."""
_ITEM_SEPARATORS = re.compile(r"(, |/| = )")
USAGE_VALUES = frozenset({"usage"})
"""Placeholders that hold how a command is used, `/kick <player> [reason]`:
its argument names in brackets are translated, the command and the words
the player types are not."""
_ARGUMENT = re.compile(r"[<\[][^<>\[\]]*[>\]]")


class _Decimal(float):
    """A number that is written with a decimal comma."""

    __slots__ = ()

    def __format__(self, spec: str) -> str:
        """Format like a float, with a comma for the point.

        Returns:
            str: The number as the format spec writes it.

        """
        return super().__format__(spec).replace(".", ",")


def language() -> str:
    """Return the code of the language in use.

    Returns:
        str: The language code.

    """
    return _language


def load_catalog(code: str, data_dir: Path | None = None) -> dict[str, str]:
    """Read and merge every catalog file of a language.

    Returns:
        dict[str, str]: English text to its translation; empty for English
            and for unknown codes.

    """
    folder = (data_dir or path.DATA_DIR) / CATALOG_DIR / code
    merged: dict[str, str] = {}
    if code == DEFAULT_LANGUAGE or not folder.is_dir():
        return merged
    for file in sorted(folder.glob("*.json")):
        # A file that was edited badly costs its texts, not the game.
        try:
            texts = json.loads(file.read_text(encoding="utf-8"))
        except OSError, ValueError, RecursionError:
            LOGGER.warning("Ignoring the unreadable language file %s", file)
            continue
        if not isinstance(texts, dict):
            LOGGER.warning(
                "Ignoring the language file %s: not an object", file
            )
            continue
        merged.update(
            (english, text)
            for english, text in texts.items()
            if isinstance(text, str)
        )
    return merged


def set_language(code: str, data_dir: Path | None = None) -> None:
    """Switch the language used by `tr`; unknown codes mean English."""
    global _language, _catalog, _templates, _plurals  # ruff: ignore[global-statement]
    _language = code if code in LANGUAGES else DEFAULT_LANGUAGE
    _catalog = load_catalog(_language, data_dir)
    _plurals = singular_names(list(_catalog))
    # The template with the most fixed text is the most specific one.
    ranked = sorted(
        (
            (len(_PLACEHOLDER.sub("", english)), english, translated)
            for english, translated in _catalog.items()
            if _PLACEHOLDER.search(english)
        ),
        key=lambda item: -item[0],
    )
    _templates = [
        (_template_pattern(english), translated)
        for _, english, translated in ranked
    ]


def plain(text: str) -> str:
    """Lower the case and drop the accents, so "tolgy" matches "Tölgy".

    Returns:
        str: The text to compare in a search.

    """
    return "".join(
        char
        for char in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(char)
    )


def set_touch(*, on: bool) -> None:
    """Word texts for a touch screen (taps, no right clicks), or not."""
    global _touch  # ruff: ignore[global-statement]
    _touch = on


def _template_pattern(template: str) -> re.Pattern[str]:
    parts = _PLACEHOLDER.split(template)
    body = "".join(
        f"(?P<{part}>.+?)" if index % 2 else re.escape(part)
        for index, part in enumerate(parts)
    )
    return re.compile(f"^{body}$", re.DOTALL)


def tr(text: str, /, **values: Any) -> str:  # ruff: ignore[any-type]
    """Translate `text` and fill its `{placeholders}` with `values`.

    Returns:
        str: The text in the language in use.

    """
    if _touch:
        text = VARIANTS.get(text, text)
    result = _catalog.get(text, text)
    if _touch:
        result = for_touch(result, _language)
    if _language in DECIMAL_COMMA:
        values = {
            key: _Decimal(value) if isinstance(value, float) else value
            for key, value in values.items()
        }
    return result.format(**values) if values else result


def localized_duration(text: str) -> str:
    """Put the unit of a time like `45s` in the language in use.

    Returns:
        str: `45 mp` in Hungarian; a time with minutes (`2:30`) and any
        other text as it is.

    """
    unit = tr(SECONDS_UNIT)
    if (found := _SECONDS.fullmatch(text)) and unit != SECONDS_UNIT:
        return f"{found[1]} {unit}"
    return text


def counted_name(amount: int, name: str) -> str:
    """Write an amount of an item: `3 Iron Ingots`, or `3 Vasrúd`.

    Returns:
        str: The number and the name; in the plural in English, while
        Hungarian keeps the singular after a number.

    """
    return (
        f"{amount} {_catalog[name]}"
        if name in _catalog
        else counted(amount, name)
    )


def translate_usage(usage: str) -> str:
    """Translate the argument names of a command's usage.

    Only the names the catalog has, whole with their brackets, change:
    `<player>` but not the words in `[clear|cloudy|rain]`, which are typed.

    Returns:
        str: The usage with the argument names in the language in use.

    """
    return _ARGUMENT.sub(lambda m: _catalog.get(m.group(0), m.group(0)), usage)


def _item_key(name: str) -> str:
    """Find the catalog's name of an item given in the singular or plural.

    Returns:
        str: The name as the catalog has it, or `name` if it has none.

    """
    return name if name in _catalog else _plurals.get(name, name)


def _translated_value(name: str, value: str) -> str:
    """Translate what a line's placeholder holds, if it holds names.

    Returns:
        str: The value with its creature or item names translated, or its
        decimal point made a comma; any other value as it is.

    """
    if name in NAMED_VALUES:
        return _catalog.get(value, value)
    if name in USAGE_VALUES:
        return translate_usage(value)
    if name in DURATION_VALUES:
        return localized_duration(value)
    if name in DECIMAL_VALUES and _language in DECIMAL_COMMA:
        return value.replace(".", ",")
    if name not in ITEM_VALUES:
        return value
    parts = _ITEM_SEPARATORS.split(value)
    for index in range(0, len(parts), 2):
        amount, _, item = parts[index].partition(" ")
        if not amount.isdigit():
            amount, item = "", parts[index]
        else:
            amount += " "
        parts[index] = amount + _catalog.get(_item_key(item), item)
    return "".join(parts)


def _shapeless_recipe(line: str) -> str | None:
    """Translate a recipe line of items put together, "4 Torch: 1 Stick".

    Only a line whose every name is an item of the catalog counts, so no
    other line with a colon is touched.

    Returns:
        str | None: The translated line, `None` if it is not such a line.

    """
    made, colon, needs = line.partition(": ")
    if not colon:
        return None
    names = [
        part.partition(" ")[2] if part.split(" ")[0].isdigit() else part
        for part in (made, *needs.split(", "))
    ]
    if not all(_item_key(name) in _catalog for name in names):
        return None
    made = _translated_value("made", made)
    return f"{made}: {_translated_value("needs", needs)}"


def _translate_line(line: str) -> str:
    """Translate a finished line by the catalog's exact texts and templates.

    For lines made elsewhere in English, like the server's chat replies.
    The values in a template's placeholders are kept as they are, except
    the names of creatures (`NAMED_VALUES`), which the catalog translates.

    Returns:
        str: The translation, or `line` when nothing matches.

    """
    if line in _catalog:
        return _catalog[line]
    if recipe := _shapeless_recipe(line):
        return recipe
    for pattern, translated in _templates:
        if found := pattern.match(line):
            values = {
                name: _translated_value(name, value)
                for name, value in found.groupdict().items()
            }
            return translated.format(**values)
    return line


def translate_line(line: str) -> str:
    """Translate a finished line, worded for a touch screen when it is one.

    Like `tr`, the clicks of a line made by the server ("right click it
    on the map") become taps with the touch controls on.

    Returns:
        str: The translation, or `line` when nothing matches.

    """
    if _touch:
        line = VARIANTS.get(line, line)
    result = _translate_line(line)
    return for_touch(result, _language) if _touch else result
