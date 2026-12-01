# Copyright (c) 2026 Schunche
"""Finding native libraries."""

from __future__ import annotations

import subprocess  # ruff: ignore[suspicious-subprocess-import]
import sys

from sch5n.utility.libraries import find_library

WITHOUT_CTYPES_UTIL = """
import sys

sys.modules["ctypes.util"] = None  # As on Android: it cannot be imported.
import sch5n.client.render.gles
import sch5n.client.window_sdl
from sch5n.utility.libraries import find_library

assert find_library("c") is None
"""


def test_a_library_is_found_by_its_short_name() -> None:
    """Where ctypes can search, the C library is found."""
    if sys.platform.startswith("linux"):
        assert find_library("c")


def test_without_ctypes_util_nothing_is_searched() -> None:
    """On Android ctypes.util cannot load; the game still imports."""
    subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
        [sys.executable, "-c", WITHOUT_CTYPES_UTIL], check=True
    )
