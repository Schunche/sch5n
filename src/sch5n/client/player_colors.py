# Copyright (c) 2026 Schunche
"""A colour for every player name, the same everywhere it is shown."""

from __future__ import annotations

import zlib

PALETTE: tuple[tuple[int, int, int], ...] = (
    (255, 138, 128),
    (255, 184, 82),
    (244, 224, 96),
    (176, 226, 104),
    (96, 214, 142),
    (84, 220, 208),
    (112, 190, 255),
    (152, 162, 255),
    (204, 152, 255),
    (246, 142, 226),
    (236, 190, 150),
    (170, 214, 196),
)
"""Bright colours that read on the dark chat panel and on the sky alike."""


def player_color(name: str) -> tuple[int, int, int]:
    """Pick the colour of a player.

    The same name always gets the same colour, on every machine and in every
    session, whatever the case it is written in.

    Returns:
        tuple[int, int, int]: Red, green and blue.

    """
    return PALETTE[zlib.crc32(name.casefold().encode()) % len(PALETTE)]
