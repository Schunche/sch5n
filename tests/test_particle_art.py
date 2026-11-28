# Copyright (c) 2026 Schunche
"""Particle textures keep the colour the game treats as transparent."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pygame
import pytest

if TYPE_CHECKING:
    from sch5n.game.content import Content

PARTICLES = Path(__file__).resolve().parent.parent / "assets/textures/particle"
KEY = (255, 0, 254)


@pytest.mark.parametrize("kind", ["leaf", "birch_leaf", "pine_leaf"])
def test_particles_have_a_transparent_background(kind: str) -> None:
    """Every frame's corner is the transparent colour."""
    for frame in sorted((PARTICLES / kind).glob("*.png")):
        image = pygame.image.load(frame)
        assert tuple(image.get_at((0, 0)))[:3] == KEY, frame.name


def test_every_tree_type_has_its_own_planks_and_particles(
    content: Content,
) -> None:
    """Each wood has planks made from its log and its own leaf particle."""
    woods = {
        block.name.removesuffix("_leaf")
        for block in content.blocks
        if block.name.endswith("_leaf")
        and not block.name.endswith("_log_leaf")
        and block.spec.tree is not None
    }
    assert {"oak", "birch", "pine"} <= woods
    kinds = {}
    for wood in woods:
        for name in (f"{wood}_leaf", f"{wood}_log_leaf"):
            kinds[wood] = content.blocks.by_name(name).spec.particle
        assert f"{wood}_planks" in content.items, wood
        made = [
            r
            for r in content.recipes
            if list(r.ingredients) == [f"{wood}_log"]
        ]
        assert made, wood
        assert made[0].result.item == f"{wood}_planks", wood
    assert len(set(kinds.values())) == len(woods)
    for kind in kinds.values():
        assert kind in content.game.particles
