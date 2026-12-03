# Copyright (c) 2026 Schunche
"""The translation helpers and the language question."""

import json
from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n import i18n
from sch5n.i18n import set_language, tr, translate_line

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def data(tmp_path: Path) -> Path:
    """Write a small Hungarian catalog in two files.

    Returns:
        Path: The folder the language folder is in.

    """
    folder = tmp_path / "lang" / "hu"
    folder.mkdir(parents=True)
    (folder / "a.json").write_text(
        json.dumps({"Exit": "Kilépés", "{name} joined": "{name} csatlakozott"})
    )
    (folder / "b.json").write_text(json.dumps({"Hello": "Szia"}))
    return tmp_path


def test_english_is_the_source_text(data: Path) -> None:
    """English needs no catalog: the text is its own translation."""
    set_language("en", data)
    assert tr("Exit") == "Exit"
    assert tr("{name} joined", name="Bo") == "Bo joined"


def test_catalog_files_merge(data: Path) -> None:
    """Every file of a language is read into one catalog."""
    set_language("hu", data)
    assert (tr("Exit"), tr("Hello")) == ("Kilépés", "Szia")
    assert i18n.language() == "hu"


def test_missing_text_and_unknown_language_stay_english(data: Path) -> None:
    """Untranslated text and an unknown language stay English."""
    set_language("hu", data)
    assert tr("Nothing like it") == "Nothing like it"
    set_language("xx", data)
    assert (i18n.language(), tr("Exit")) == ("en", "Exit")


def test_placeholders_are_filled(data: Path) -> None:
    """The values go into the translated template."""
    set_language("hu", data)
    assert tr("{name} joined", name="Bo") == "Bo csatlakozott"


def test_finished_lines_match_templates(data: Path) -> None:
    """A line already filled in is matched back to its template."""
    set_language("hu", data)
    assert translate_line("Bo joined") == "Bo csatlakozott"
    assert translate_line("Exit") == "Kilépés"
    assert translate_line("something else") == "something else"


def test_hungarian_writes_a_decimal_comma() -> None:
    """A fraction has a comma in Hungarian, a point in English."""
    assert tr("{seconds:.2f} s", seconds=0.5) == "0.50 s"
    assert tr("Reaches {tiles:g} tiles", tiles=5.5) == "Reaches 5.5 tiles"
    set_language("hu")
    assert tr("{seconds:.2f} s", seconds=0.5) == "0,50 mp"
    assert tr("Reaches {tiles:g} tiles", tiles=5.5) == "Hatótáv: 5,5 mező"
    assert tr("Damage {damage}", damage=7) == "Sebzés 7"
    # A number from numpy is a float too.
    assert tr("{seconds:.2f} s", seconds=np.float64(0.5)) == "0,50 mp"


def test_the_download_and_map_status_use_the_decimal_comma() -> None:
    """Numbers made into text before `tr` would keep their point."""
    download = "Getting the world: {have:.1f} of {size:.1f} MB"
    assert tr(download, have=1.25, size=12.0) == (
        "Getting the world: 1.2 of 12.0 MB"
    )
    set_language("hu")
    assert tr(download, have=1.25, size=12.0) == (
        "A világ letöltése: 1,2 / 12,0 MB"
    )
    where = "{x}, {y}  zoom {zoom:.2f}  {tiles} tiles"
    assert tr(where, x=1, y=2, zoom=1.5, tiles=3) == (
        "1, 2  nagyítás 1,50  3 mező"
    )
