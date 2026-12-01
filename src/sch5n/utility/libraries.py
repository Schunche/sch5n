# Copyright (c) 2026 Schunche
"""Finding native libraries to open with ctypes."""

from __future__ import annotations


def find_library(short: str) -> str | None:
    """Search for a library by its short name, where that can be done.

    python-for-android's `ctypes.util` needs its own `android` package,
    which this app does not ship, so on Android there is no search; the
    libraries open there by their file names.

    Returns:
        str | None: The library's name or path, `None` if not found.

    """
    try:
        from ctypes import util  # ruff: ignore[import-outside-top-level]
    except ImportError:
        return None
    return util.find_library(short)
