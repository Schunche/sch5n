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
from typing import TYPE_CHECKING, Any

from sch5n.utility import path

if TYPE_CHECKING:
    from pathlib import Path

LANGUAGES: dict[str, str] = {"en": "English", "hu": "Magyar"}
"""Language codes and their names in their own language."""
DEFAULT_LANGUAGE = "en"
CATALOG_DIR = "lang"

_language = DEFAULT_LANGUAGE
_catalog: dict[str, str] = {}
_templates: list[tuple[re.Pattern[str], str]] = []
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
NAMED_VALUES = frozenset({"mob", "boss"})
"""Placeholders that hold a creature's name, which a line's translation
translates too ("a zombie", "Slime Baron") instead of keeping it."""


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
        merged.update(json.loads(file.read_text(encoding="utf-8")))
    return merged


def set_language(code: str, data_dir: Path | None = None) -> None:
    """Switch the language used by `tr`; unknown codes mean English."""
    global _language, _catalog, _templates  # ruff: ignore[global-statement]
    _language = code if code in LANGUAGES else DEFAULT_LANGUAGE
    _catalog = load_catalog(_language, data_dir)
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
    result = _catalog.get(text, text)
    return result.format(**values) if values else result


def translate_line(line: str) -> str:
    """Translate a finished line by the catalog's exact texts and templates.

    For lines made elsewhere in English, like the server's chat replies.
    The values in a template's placeholders are kept as they are, except
    the names of creatures (`NAMED_VALUES`), which the catalog translates.

    Returns:
        str: The translation, or `line` when nothing matches.

    """
    if line in _catalog:
        return _catalog[line]
    for pattern, translated in _templates:
        if found := pattern.match(line):
            values = {
                name: _catalog.get(value, value)
                if name in NAMED_VALUES
                else value
                for name, value in found.groupdict().items()
            }
            return translated.format(**values)
    return line
