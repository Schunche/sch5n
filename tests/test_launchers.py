# Copyright (c) 2026 Schunche
"""The launcher scripts say why they cannot start the game."""

from __future__ import annotations

import os
import shutil
import subprocess  # ruff: ignore[suspicious-subprocess-import]
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASIC_TOOLS = ("sh", "dirname", "uname", "cat", "mkdir", "printf", "touch")


def _run(
    tmp_path: Path, *, curl_fails: bool, folder: Path = ROOT
) -> subprocess.CompletedProcess[str]:
    """Run `play.sh` with no uv on the path, and a curl that may fail.

    Returns:
        subprocess.CompletedProcess[str]: How it ended.

    """
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in BASIC_TOOLS:
        found = shutil.which(name)
        assert found
        (tools / name).symlink_to(found)
    if curl_fails:
        curl = tools / "curl"
        curl.write_text("#!/bin/sh\nexit 6\n", encoding="utf-8")
        curl.chmod(0o755)
    script = folder / "play.sh"
    return subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
        [str(tools / "sh"), str(script)],
        env={"PATH": str(tools), "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or not os.access("/bin/sh", os.X_OK),
    reason="needs a POSIX shell",
)


def test_play_sh_without_curl_says_what_to_install(tmp_path: Path) -> None:
    """No download tool: the message names the way out, not 'not found'."""
    done = _run(tmp_path, curl_fails=False)
    assert done.returncode == 1
    assert "neither curl nor wget" in done.stderr


def test_play_sh_says_when_uv_could_not_be_installed(tmp_path: Path) -> None:
    """A failed download ends with advice, not 'uv: command not found'."""
    done = _run(tmp_path, curl_fails=True)
    assert done.returncode == 1
    assert "uv could not be installed" in done.stderr
    assert "GETTING_STARTED.md" in done.stderr


def test_play_sh_outside_the_game_folder_says_to_extract_the_zip(
    tmp_path: Path,
) -> None:
    """A script copied out of its folder points at the ZIP."""
    folder = tmp_path / "alone"
    folder.mkdir()
    shutil.copy(ROOT / "play.sh", folder)
    done = _run(tmp_path, curl_fails=False, folder=folder)
    assert done.returncode == 1
    assert "Extract the whole ZIP" in done.stderr
