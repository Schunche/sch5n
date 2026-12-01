# Copyright (c) 2026 Schunche
"""Creature pictures sit on the ground line the same way in every frame."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pygame
import pytest

from sch5n.game.content import load_animations
from sch5n.game.mobs import KINDS, MobKind
from sch5n.utility import path

TEXTURES = Path(__file__).resolve().parent.parent / "assets/textures"
MOST_LIFTED = 2
"""Rows of empty picture a foot lifted in mid stride may leave below."""


def kind_of(name: str) -> MobKind:
    """Find the kind a creature name (a colour variant too) belongs to.

    Returns:
        MobKind: The creature the pictures are for.

    Raises:
        KeyError: If no creature has this name.

    """
    if name in KINDS:
        return KINDS[name]
    for kind in sorted(KINDS, key=len, reverse=True):
        if name.startswith(f"{kind}_"):
            return KINDS[kind]
    raise KeyError(name)


def empty_rows_below(file: Path) -> int:
    """Count the rows of nothing under the lowest visible pixel.

    Returns:
        int: Rows of a picture that show nothing, at its bottom.

    """
    image = pygame.image.load(file)
    data = np.frombuffer(pygame.image.tobytes(image, "RGBA"), np.uint8)
    seen = data.reshape(image.get_height(), image.get_width(), 4)[..., 3] > 0
    return image.get_height() - 1 - int(np.flatnonzero(seen.any(axis=1))[-1])


def grounded_clips() -> list[tuple[str, str, Path]]:
    """List every clip of a creature that stands, walks or hops on the ground.

    Returns:
        list[tuple[str, str, Path]]: Creature, action and folder.

    """
    clips = load_animations(path.DATA_DIR).mobs
    return [
        (name, action, TEXTURES / clip.path)
        for name, actions in clips.items()
        if name != "player" and not kind_of(name).flying
        for action, clip in actions.items()
    ]


@pytest.mark.parametrize(
    ("name", "action", "folder"),
    grounded_clips(),
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_feet_stay_on_the_ground_line(
    name: str, action: str, folder: Path
) -> None:
    """No clip floats: only a foot lifted in a stride may leave a gap.

    A creature is drawn with the bottom of its picture on the ground.
    """
    gaps = [empty_rows_below(file) for file in sorted(folder.glob("*.png"))]
    assert gaps, f"{name}/{action} has no frames"
    assert max(gaps) <= (0 if action == "idle" else MOST_LIFTED), gaps
    assert min(gaps) == 0, f"{name}/{action} floats above the ground: {gaps}"
