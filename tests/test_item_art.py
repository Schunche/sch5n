# Copyright (c) 2026 Schunche
"""Every item has an icon of its own."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.game.content import Content

TEXTURES = Path(__file__).resolve().parent.parent / "assets/textures"


def test_no_two_items_share_an_icon(content: Content) -> None:
    """Items point at different icon files, with different pixels."""
    by_path: dict[str, str] = {}
    by_bytes: dict[str, str] = {}
    for item in content.items:
        icon = item.spec.icon
        if item.spec.places:  # Block items are drawn as their tile.
            continue
        assert icon not in by_path, (item.name, by_path.get(icon))
        by_path[icon] = item.name
        file = TEXTURES / f"{icon}.png"
        if not file.exists():
            continue
        digest = hashlib.sha256(file.read_bytes()).hexdigest()
        assert digest not in by_bytes, (item.name, by_bytes.get(digest))
        by_bytes[digest] = item.name
