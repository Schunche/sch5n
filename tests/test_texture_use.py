# Copyright (c) 2026 Schunche
"""Every picture under the textures folder belongs to something."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client.assets import SLOT_HINTS
from sch5n.client.render.scenery import BIOMES
from sch5n.game.effects import EffectKind
from sch5n.game.mobs import KINDS
from tests.test_art_style import TEXTURES, relative

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content

ROOT = TEXTURES.parent.parent
LAYERS = ("distant", "far", "mid", "hill", "near")
"""Scenery bands, as `background/<biome>_<layer>`."""
CODE_AND_DATA = ("data", "src")
"""Folders whose text may name a texture."""
BODY_COPIES = ("mob/player/armless/", "mob/player/bare/")
"""Copies of the player clips, found by the clip's own name."""


def sources() -> str:
    """Join the text of every data file and Python module.

    Returns:
        str: The text.

    """
    parts: list[str] = []
    for folder in CODE_AND_DATA:
        for pattern in ("*.json", "*.py"):
            parts.extend(
                file.read_text(encoding="utf-8")
                for file in (ROOT / folder).rglob(pattern)
            )
    return "\n".join(parts)


def derived(content: Content) -> set[str]:
    """Names of pictures that the loaders build out of a registry.

    Returns:
        set[str]: Texture names without the extension.

    """
    names = {
        f"background/{biome}_{layer}" for biome in BIOMES for layer in LAYERS
    }
    names |= {f"effect/{kind.value}" for kind in EffectKind}
    names |= {f"gui/slot_{name}" for name in SLOT_HINTS}
    names |= {f"projectile/{item.name}" for item in content.items}
    names |= {f"mob/{name}" for name in KINDS}
    return names


def used(file: Path, text: str, built: set[str]) -> bool:
    """Whether something refers to a picture.

    Returns:
        bool: True if a registry builds its name or a file names it (frames
        of a clip are named by their folder).

    """
    name = relative(file).removesuffix(".png")
    folder, _, last = name.rpartition("/")
    if name in built or (last.isdigit() and folder in text):
        return True
    if name.startswith(BODY_COPIES):
        clip = name.split("/", 3)[3].rpartition("/")[0]
        return f"mob/player/{clip}" in text
    return name in text


def test_every_picture_belongs_to_something(content: Content) -> None:
    """No picture sits unused: an item, block, creature, effect or screen."""
    text = sources()
    built = derived(content)
    orphans = [
        relative(file)
        for file in sorted(TEXTURES.rglob("*.png"))
        if not used(file, text, built)
    ]
    assert not orphans
