# Copyright (c) 2026 Schunche
"""The translation helpers and the language question."""

import json
from pathlib import Path

import pytest

from sch5n import i18n
from sch5n.i18n import DEFAULT_LANGUAGE, set_language, tr, translate_line


@pytest.fixture(autouse=True)
def _english():
    yield
    set_language(DEFAULT_LANGUAGE)


@pytest.fixture
def data(tmp_path: Path) -> Path:
    folder = tmp_path / "lang" / "hu"
    folder.mkdir(parents=True)
    (folder / "a.json").write_text(
        json.dumps({"Exit": "Kilépés", "{name} joined": "{name} csatlakozott"})
    )
    (folder / "b.json").write_text(json.dumps({"Hello": "Szia"}))
    return tmp_path


def test_english_is_the_source_text(data: Path) -> None:
    set_language("en", data)
    assert tr("Exit") == "Exit"
    assert tr("{name} joined", name="Bo") == "Bo joined"


def test_catalog_files_merge(data: Path) -> None:
    set_language("hu", data)
    assert (tr("Exit"), tr("Hello")) == ("Kilépés", "Szia")
    assert i18n.language() == "hu"


def test_missing_text_and_unknown_language_stay_english(data: Path) -> None:
    set_language("hu", data)
    assert tr("Nothing like it") == "Nothing like it"
    set_language("xx", data)
    assert (i18n.language(), tr("Exit")) == ("en", "Exit")


def test_placeholders_are_filled(data: Path) -> None:
    set_language("hu", data)
    assert tr("{name} joined", name="Bo") == "Bo csatlakozott"


def test_finished_lines_match_templates(data: Path) -> None:
    set_language("hu", data)
    assert translate_line("Bo joined") == "Bo csatlakozott"
    assert translate_line("Exit") == "Kilépés"
    assert translate_line("something else") == "something else"
