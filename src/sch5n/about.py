# Copyright (c) 2026 Schunche
"""Package name, version and authors."""

import contextlib
from importlib import metadata
from pathlib import Path

NAME = "sch5n"


def _read() -> tuple[str, list[str]]:
    """Read the installed package metadata.

    Returns:
        tuple[str, list[str]]: Version and authors. Placeholders when
        running from a source checkout that is not installed.

    """
    try:
        info = metadata.metadata(NAME)
    except metadata.PackageNotFoundError:
        return "0.0.0+source", ["Schunche"]
    authors = [
        author.strip()
        for author in (info["Author"] or "").split(",")
        if author.strip()
    ]
    return info["Version"], authors or ["Schunche"]


__version__, __authors__ = _read()
__author__ = __authors__[0]


SHORT_HASH = 7
"""Length of the commit hash shown in the build."""


def _git_dir(root: Path) -> Path | None:
    """Find the git directory of a checkout, plain or linked worktree.

    Args:
        root: Directory that may be the root of a checkout.

    Returns:
        Path | None: The directory holding HEAD, None outside git.

    """
    dot = root / ".git"
    if dot.is_dir():
        return dot
    try:
        text = dot.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    prefix = "gitdir:"
    if not text.startswith(prefix):
        return None
    return (root / text.removeprefix(prefix).strip()).resolve()


def _resolve(git_dir: Path, ref: str) -> str:
    """Resolve a ref name to a commit hash.

    Args:
        git_dir: Git directory of the checkout.
        ref: Ref such as `refs/heads/main`.

    Returns:
        str: The commit hash, empty when it cannot be found.

    """
    common = git_dir
    with contextlib.suppress(OSError):
        common = (
            git_dir
            / (git_dir / "commondir").read_text(encoding="utf-8").strip()
        ).resolve()
    for base in (git_dir, common):
        try:
            return (base / ref).read_text(encoding="utf-8").strip()
        except OSError:
            continue
    try:
        packed = (common / "packed-refs").read_text(encoding="utf-8")
    except OSError:
        return ""
    for line in packed.splitlines():
        commit, _, name = line.partition(" ")
        if name == ref:
            return commit
    return ""


def build_suffix(root: Path) -> str:
    """Describe the build of a git checkout.

    Reads the repository files directly, so it needs no git program.

    Args:
        root: Directory that may be the root of a checkout.

    Returns:
        str: `-dev (abc1234)` in a git checkout, an empty string
        otherwise or when the commit cannot be read.

    """
    git_dir = _git_dir(root)
    if git_dir is None:
        return ""
    try:
        head = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    prefix = "ref:"
    commit = (
        _resolve(git_dir, head.removeprefix(prefix).strip())
        if head.startswith(prefix)
        else head
    )
    return f"-dev ({commit[:SHORT_HASH]})" if commit else ""


__build__ = build_suffix(Path(__file__).resolve().parents[2])
"""Build suffix of the version, cached at startup. Empty outside git."""

__full_version__ = f"{__version__}{__build__}"
"""Version with the build, for display."""
