# Copyright (c) 2026 Schunche
"""The Android app shows its crashes, since a phone shows no log."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from typing import Any

import pytest

ENTRY = Path(__file__).resolve().parents[1] / "android" / "app" / "main.py"


def load_entry() -> Any:  # ruff: ignore[any-type]
    """Import the Android entry point as a module.

    Returns:
        Any: The module.

    """
    spec = importlib.util.spec_from_file_location("android_main", ENTRY)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakePygame:
    """Notes the dialogs shown and the text copied."""

    def __init__(self, pressed: int) -> None:
        """Answer every dialog with the button `pressed`."""
        self.shown: list[str] = []
        self.copied: list[str] = []
        self.display = types.SimpleNamespace(
            init=lambda: None, message_box=self._box
        )
        self.scrap = types.SimpleNamespace(put_text=self.copied.append)
        self.pressed = pressed

    def _box(self, title: str, message: str, **_: object) -> int:
        self.shown.append(f"{title}\n{message}")
        return self.pressed


@pytest.fixture
def entry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:  # ruff: ignore[any-type]
    """Load the entry point with its crash file in a temporary folder.

    Returns:
        Any: The module.

    """
    module = load_entry()
    monkeypatch.setattr(module, "CRASH_FILE", tmp_path / "native-crash.txt")
    return module


def use_pygame(monkeypatch: pytest.MonkeyPatch, pressed: int) -> FakePygame:
    """Stand in for pygame's dialogs and clipboard.

    Returns:
        FakePygame: What was shown and copied.

    """
    fake = FakePygame(pressed)
    monkeypatch.setitem(sys.modules, "pygame", fake)
    return fake


def test_a_python_crash_is_shown_and_can_be_copied(
    entry: Any,  # ruff: ignore[any-type]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The traceback appears in a dialog, and its button copies it."""
    fake = use_pygame(monkeypatch, pressed=0)

    def explode(_: list[str]) -> None:
        msg = "no OpenGL here"
        raise RuntimeError(msg)

    game = types.SimpleNamespace(main=explode)
    monkeypatch.setitem(sys.modules, "sch5n.__main__", game)
    monkeypatch.setattr(entry, "watch_native_crashes", lambda: None)
    with pytest.raises(RuntimeError):
        entry.run()
    assert "no OpenGL here" in fake.shown[0]
    assert "no OpenGL here" in fake.copied[0]


def test_closing_the_dialog_copies_nothing(
    entry: Any,  # ruff: ignore[any-type]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only the copy button touches the clipboard."""
    fake = use_pygame(monkeypatch, pressed=1)
    entry.show_crash("sch5n crashed", "trace")
    assert fake.shown
    assert not fake.copied


def test_a_native_crash_is_shown_on_the_next_start(
    entry: Any,  # ruff: ignore[any-type]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Where Python was when it died is shown once, then cleared."""
    fake = use_pygame(monkeypatch, pressed=1)
    entry.CRASH_FILE.write_text("Fatal Python error: Segmentation fault")
    monkeypatch.setattr(entry.faulthandler, "enable", lambda *_, **__: None)
    entry.watch_native_crashes()
    assert "Segmentation fault" in fake.shown[0]
    assert not entry.CRASH_FILE.read_text()
