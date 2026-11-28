# Copyright (c) 2026 Schunche
"""Particle textures keep the colour the game treats as transparent."""

from __future__ import annotations

from pathlib import Path

import pygame
import pytest

PARTICLES = Path(__file__).resolve().parent.parent / "assets/textures/particle"
KEY = (255, 0, 254)


@pytest.mark.parametrize("kind", ["leaf", "birch_leaf"])
def test_particles_have_a_transparent_background(kind: str) -> None:
    """Every frame's corner is the transparent colour."""
    for frame in sorted((PARTICLES / kind).glob("*.png")):
        image = pygame.image.load(frame)
        assert tuple(image.get_at((0, 0)))[:3] == KEY, frame.name
