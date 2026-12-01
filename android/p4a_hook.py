# Copyright (c) 2026 Schunche
"""python-for-android build hook: puts the game into the APK.

Buildozer copies only `android/app` (the entry point, `main.py`) into
the app folder. Before the APK is packed, this copies the `sch5n`
package from `src/`, and `assets/` and `data/` from the repository, next
to it, and writes the package metadata the game reads its version from.

The game finds `assets` and `data` by walking up from its package, so the
layout in the APK is the one of a checkout: `sch5n/`, `assets/` and
`data/` side by side.
"""

from __future__ import annotations

import shutil
import tomllib
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
"""The repository root."""
COPIED = {
    "sch5n": REPO / "src" / "sch5n",
    "assets": REPO / "assets",
    "data": REPO / "data",
}
"""What goes into the app folder, by name there."""
SKIPPED = shutil.ignore_patterns("__pycache__", "*.pyc", "backups")
"""Left out: bytecode and the map editor's backups."""


def stage(app_dir: Path) -> None:
    """Copy the game into `app_dir`, replacing an earlier copy.

    Args:
        app_dir: The app folder python-for-android packs into the APK.

    """
    for name, source in COPIED.items():
        target = app_dir / name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target, ignore=SKIPPED)
    write_metadata(app_dir)


def write_metadata(app_dir: Path) -> None:
    """Write `sch5n-<version>.dist-info`, as an installed package has.

    `sch5n.about` reads the version and authors from it; without it the
    game would call itself `0.0.0+source`.

    Args:
        app_dir: The app folder, which is on the app's `sys.path`.

    """
    with (REPO / "pyproject.toml").open("rb") as f:
        project = tomllib.load(f)["project"]
    for old in app_dir.glob(f"{project["name"]}-*.dist-info"):
        shutil.rmtree(old)
    authors = ", ".join(author["name"] for author in project["authors"])
    info = app_dir / f"{project["name"]}-{project["version"]}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.4\n"
        f"Name: {project["name"]}\n"
        f"Version: {project["version"]}\n"
        f"Author: {authors}\n",
        encoding="utf-8",
    )


def before_apk_build(toolchain: Any) -> None:  # ruff: ignore[any-type]
    """Stage the game; python-for-android packs the app folder next."""
    stage(Path(toolchain.args.private))
