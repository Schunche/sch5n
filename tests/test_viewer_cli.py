# Copyright (c) 2026 Schunche
"""A map that cannot be read is refused on the command line, not crashed on."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.client.__main__ import main, viewer_main

if TYPE_CHECKING:
    from pathlib import Path


USAGE_ERROR = 2
"""Exit code argparse gives a bad command line."""


@pytest.mark.parametrize("program", [viewer_main, main])
@pytest.mark.parametrize(
    ("text", "words"),
    [("{bad", "cannot read the map"), ('{"x": 1}', "Invalid tile coordinate")],
)
def test_a_broken_map_is_refused_before_a_window_opens(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    program: object,
    text: str,
    words: str,
) -> None:
    """The message names the file and what is wrong with it."""
    path = tmp_path / "broken.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit) as stop:
        program(["--map", str(path), "--hidden"])  # type: ignore[operator]
    assert stop.value.code == USAGE_ERROR
    error = capsys.readouterr().err
    assert str(path) in error
    assert words in error


def test_a_folder_is_not_a_map(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The reason is the system's, not a traceback."""
    with pytest.raises(SystemExit):
        viewer_main(["--map", str(tmp_path), "--hidden"])
    assert "Is a directory" in capsys.readouterr().err
