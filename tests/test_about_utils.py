# Copyright (c) 2026 Schunche
# ruff: file-ignore[magic-value-comparison, compare-to-empty-string, float-equality-comparison]
"""Package metadata, small math helpers and decorators."""

from __future__ import annotations

import math
from importlib import metadata
from typing import TYPE_CHECKING

lazy import pytest

from sch5n import about
from sch5n.function.decorator import instant_call
from sch5n.math import vector
from sch5n.math.scalar import avg, clamp, sign_or_zero
from sch5n.utility import libraries

if TYPE_CHECKING:
    from pathlib import Path


def test_read_without_installed_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A source checkout gets placeholder metadata."""

    def missing(_name: str) -> None:
        raise metadata.PackageNotFoundError

    monkeypatch.setattr(about.metadata, "metadata", missing)
    assert about._read() == ("0.0.0+source", ["Schunche"])  # ruff: ignore[private-member-access]


def test_read_splits_authors(monkeypatch: pytest.MonkeyPatch) -> None:
    """Authors are comma separated; blanks are dropped."""
    monkeypatch.setattr(
        about.metadata,
        "metadata",
        lambda _n: {"Author": "A, B,, ", "Version": "1.2"},
    )
    assert about._read() == ("1.2", ["A", "B"])  # ruff: ignore[private-member-access]


def test_read_without_authors(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing authors fall back to the default."""
    monkeypatch.setattr(
        about.metadata,
        "metadata",
        lambda _n: {"Author": None, "Version": "3"},
    )
    assert about._read() == ("3", ["Schunche"])  # ruff: ignore[private-member-access]


def test_module_constants() -> None:
    """The exported names are consistent."""
    assert about.NAME == "sch5n"
    assert about.__author__ == about.__authors__[0]
    assert about.__full_version__ == about.__version__ + about.__build__


def test_build_suffix_outside_git(tmp_path: Path) -> None:
    """No `.git` means no suffix."""
    assert about.build_suffix(tmp_path) == ""


def test_build_suffix_detached_head(tmp_path: Path) -> None:
    """A detached HEAD holds the hash itself."""
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("abcdef0123456789\n", encoding="utf-8")
    assert about.build_suffix(tmp_path) == "-dev (abcdef0)"


def test_build_suffix_loose_ref(tmp_path: Path) -> None:
    """A branch ref file gives the commit."""
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/auto\n", encoding="utf-8")
    (git / "refs" / "heads" / "auto").write_text(
        "1234567890abcdef\n", encoding="utf-8"
    )
    assert about.build_suffix(tmp_path) == "-dev (1234567)"


def test_build_suffix_packed_ref(tmp_path: Path) -> None:
    """A ref only in packed-refs is still found."""
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("ref: refs/heads/auto\n", encoding="utf-8")
    (git / "packed-refs").write_text(
        "# pack-refs\nfedcba9876543210 refs/heads/auto\n", encoding="utf-8"
    )
    assert about.build_suffix(tmp_path) == "-dev (fedcba9)"


def test_build_suffix_unresolvable_ref(tmp_path: Path) -> None:
    """A ref that cannot be found, with or without packed-refs, is empty."""
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("ref: refs/heads/x\n", encoding="utf-8")
    assert about.build_suffix(tmp_path) == ""
    (git / "packed-refs").write_text(
        "aaaaaaaa refs/heads/other\n", encoding="utf-8"
    )
    assert about.build_suffix(tmp_path) == ""


def test_build_suffix_missing_head(tmp_path: Path) -> None:
    """A git directory without HEAD gives no suffix."""
    (tmp_path / ".git").mkdir()
    assert about.build_suffix(tmp_path) == ""


def test_linked_worktree(tmp_path: Path) -> None:
    """A `.git` file points at the worktree directory, which shares refs."""
    common = tmp_path / "main" / ".git"
    work = common / "worktrees" / "w"
    (common / "refs" / "heads").mkdir(parents=True)
    work.mkdir(parents=True)
    (common / "refs" / "heads" / "b").write_text(
        "9999999888\n", encoding="utf-8"
    )
    (work / "HEAD").write_text("ref: refs/heads/b\n", encoding="utf-8")
    (work / "commondir").write_text("../..\n", encoding="utf-8")
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / ".git").write_text(f"gitdir: {work}\n", encoding="utf-8")
    assert about.build_suffix(checkout) == "-dev (9999999)"


def test_git_file_without_prefix(tmp_path: Path) -> None:
    """A `.git` file that is not a gitdir pointer is ignored."""
    (tmp_path / ".git").write_text("garbage", encoding="utf-8")
    assert about._git_dir(tmp_path) is None  # ruff: ignore[private-member-access]
    assert about.build_suffix(tmp_path) == ""


def test_avg() -> None:
    """The mean of nothing is zero."""
    assert avg() == 0
    assert avg(1, 2, 3) == 2
    assert avg(1.5) == 1.5


def test_sign_or_zero() -> None:
    """Signs, zero and negative zero."""
    assert sign_or_zero(5) == 1
    assert sign_or_zero(-0.1) == -1
    assert sign_or_zero(0) == 0
    assert sign_or_zero(math.inf) == 1
    assert sign_or_zero(-math.inf) == -1


def test_clamp() -> None:
    """Values are limited; swapped bounds still work."""
    assert clamp(5, 0, 3) == 3
    assert clamp(-5, 0, 3) == 0
    assert clamp(2, 0, 3) == 2
    assert clamp(5, 3, 0) == 3
    assert clamp(-1, 3, 0) == 0


def test_instant_call() -> None:
    """The function runs once, and is returned unchanged."""
    calls: list[int] = []

    def func() -> None:
        calls.append(1)

    assert instant_call(func) is func
    assert calls == [1]


def test_vector_aliases() -> None:
    """The tuple aliases describe fixed-size tuples."""
    assert vector.IntTuple2.__value__ == tuple[int, int]
    assert vector.IntTuple3.__value__ == tuple[int, int, int]
    assert vector.IntTuple4.__value__ == tuple[int, int, int, int]
    assert vector.FloatTuple2.__value__ == tuple[float, float]
    assert vector.FloatTuple3.__value__ == tuple[float, float, float]
    assert vector.FloatTuple4.__value__ == tuple[float, float, float, float]


def test_find_library_import_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without ctypes.util nothing is found."""
    monkeypatch.setitem(__import__("sys").modules, "ctypes.util", None)
    monkeypatch.delattr("ctypes.util", raising=False)
    assert libraries.find_library("c") is None


def test_find_library_missing() -> None:
    """A library that does not exist is not found."""
    assert libraries.find_library("sch5n-no-such-library-xyz") is None
