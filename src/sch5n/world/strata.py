# Copyright (c) 2026 Schunche
"""Biome-flavoured ground deep under the surface (terrain version 11).

Before version 11 a biome only changed the top few rows of its ground; under
that every land was the same stone. Here each biome keeps its own rock far
down: sandstone and sand pockets under the deserts, banded rock under the
badlands, ice and snow in the tundra, mud in the swamp and the jungle, and a
few pockets of gravel and moss in the woods and on the plains.

Where two biomes meet the layers do not stop at a straight line: the biome a
tile takes its rock from is looked up at a column shifted by noise, and the
depth of every layer is shaken a little, so the rock of one land fingers into
the next.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from sch5n.world.noise import noise1, noise2

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sch5n.world.terrain import Terrain  # ruff: ignore[unused-import]


@dataclass(frozen=True, slots=True)
class Fill:
    """A band of stone that turns into another block."""

    top: int
    """Rows under the surface where the band starts."""
    bottom: int
    """Rows under the surface where it ends."""
    block: str


@dataclass(frozen=True, slots=True)
class Pocket:
    """Patches of stone, between two depths, that turn into another block."""

    top: int
    bottom: int
    block: str
    level: float
    """Noise above which a tile is part of a patch: lower means more."""
    wave: float
    """Wavelength of the noise, in tiles."""


@dataclass(frozen=True, slots=True)
class Bands:
    """Stripes of different rock that run along the land."""

    top: int
    bottom: int
    stripes: tuple[tuple[str, int], ...]
    """Block and rows of each stripe, from the top, repeated."""


Step = Fill | Pocket | Bands

STEPS: Mapping[str, tuple[Step, ...]] = {
    "desert": (
        Fill(10, 36, "sandstone"),
        Pocket(12, 44, "sand", 0.5, 11.0),
        Pocket(36, 120, "sandstone", 0.45, 14.0),
    ),
    "badlands": (
        Bands(
            11,
            70,
            (
                ("terracotta", 3),
                ("red_sandstone", 2),
                ("terracotta", 4),
                ("stone", 2),
                ("red_sandstone", 3),
                ("terracotta", 2),
                ("stone", 3),
                ("red_sandstone", 2),
            ),
        ),
        Pocket(70, 140, "terracotta", 0.5, 12.0),
    ),
    "tundra": (
        Pocket(8, 26, "snow", 0.2, 12.0),
        Pocket(8, 90, "ice", 0.25, 10.0),
        Pocket(8, 70, "gravel", 0.5, 9.0),
    ),
    "jungle": (
        Pocket(8, 100, "mud", 0.2, 11.0),
        Pocket(8, 80, "mossy_stone", 0.2, 9.0),
        Pocket(10, 60, "dirt", 0.4, 10.0),
    ),
    "swamp": (
        Fill(5, 24, "mud"),
        Pocket(24, 110, "mud", 0.15, 11.0),
        Pocket(8, 60, "dirt", 0.4, 10.0),
    ),
    "forest": (
        Pocket(10, 80, "mossy_stone", 0.35, 10.0),
        Pocket(10, 70, "gravel", 0.45, 12.0),
    ),
    "plains": (
        Pocket(8, 70, "gravel", 0.35, 12.0),
        Pocket(8, 50, "dirt", 0.4, 10.0),
    ),
}
"""What each biome's stone turns into, in order; later steps win."""

WALLS: Mapping[str, tuple[Fill, ...]] = {
    "desert": (Fill(3, 38, "sandstone_backwall"),),
    "badlands": (Fill(3, 34, "terracotta_backwall"),),
    "tundra": (Fill(10, 46, "ice_backwall"),),
    "jungle": (Fill(10, 44, "mud_backwall"),),
    "swamp": (Fill(3, 40, "mud_backwall"),),
}
"""The background wall behind each biome's deep rock, between two depths;
elsewhere the walls are dirt and then stone."""

DEEP_WALLS: Mapping[str, tuple[Step, ...]] = {
    "desert": (Pocket(38, 150, "sandstone_backwall", 0.0, 17.0),),
    "badlands": (
        Pocket(34, 130, "terracotta_backwall", -0.05, 11.0),
        Pocket(34, 100, "sandstone_backwall", 0.3, 15.0),
    ),
    "tundra": (Pocket(46, 130, "ice_backwall", 0.0, 16.0),),
    "jungle": (
        Pocket(44, 130, "mud_backwall", -0.05, 15.0),
        Pocket(44, 100, "dirt_backwall", 0.3, 12.0),
    ),
    "swamp": (Pocket(40, 150, "mud_backwall", -0.15, 16.0),),
    "forest": (Pocket(24, 110, "dirt_backwall", 0.25, 14.0),),
    "plains": (Pocket(24, 100, "dirt_backwall", 0.2, 14.0),),
}
"""Patches of the biome's own wall in the stone wall far down (terrain version
14), so the backdrop of the deep caves changes with the land as the rock
does."""

FLOORS = {
    "desert": "sand",
    "badlands": "red_sand",
    "tundra": "snow",
    "swamp": "mud",
    "jungle": "mud",
}
"""Block that lies on the floors of the caves under a biome."""

ROCK = {
    "desert": "sandstone",
    "badlands": "red_sandstone",
    "tundra": "ice",
    "swamp": "mud",
}
"""The rock the pillars and points of a cave are made of, under a biome."""

HOSTS = (
    "stone",
    "sandstone",
    "red_sandstone",
    "terracotta",
    "mud",
    "mossy_stone",
    "ice",
)
"""Blocks an ore vein may grow in: stone and the rock of the deep layers."""

REACH = 14
"""Most columns a tile's biome is looked up away from its own."""
SHIFT = ((10.0, 23.0), (3.0, 5.0))
"""Columns and wavelength of the two noises that shift the lookup."""
SHAKE = (2.5, 7.0)
"""Rows and wavelength of the noise that moves the edges of layers."""
FLOOR_FROM = 12
"""Rows under the surface before a cave floor is covered."""
FLOOR_DEEP = 0.15
"""Noise above which a cave floor is two tiles thick."""
FLOOR_WAVE = 9.0


def salts(base: int) -> dict[str, int]:
    """Give the noises of the deep layers their own salts.

    Returns:
        dict[str, int]: Salts by name, from the world's seed.

    """
    return {
        name: (base + index * 0x9E3779B1) & 0xFFFFFFFF
        for index, name in enumerate((
            "shift",
            "shift_fine",
            "shake",
            "band",
            "floor",
            *(f"step{index}" for index in range(8)),
            *(f"wall{index}" for index in range(4)),
        ))
    }


def kinds(
    first: int,
    gx: np.ndarray,
    gy: np.ndarray,
    salt: Mapping[str, int],
) -> np.ndarray:
    """Look up which biome each tile takes its deep rock from.

    Args:
        first: The column of the first name of the biome list that the
            index points into, `REACH` before the first tile.
        gx: Column of every tile.
        gy: Row of every tile.
        salt: The salts from `salts`.

    Returns:
        np.ndarray: Index into `wide` of the biome of each tile.

    """
    (amount, wave), (fine, fine_wave) = SHIFT
    shift = amount * noise2(salt["shift"], gx, gy, wave) + fine * noise2(
        salt["shift_fine"], gx, gy, fine_wave
    )
    shifted = gx + np.clip(np.round(shift), -REACH, REACH).astype(np.int64)
    return np.asarray(shifted - first)


def shake(
    depth: np.ndarray, gx: np.ndarray, gy: np.ndarray, salt: Mapping[str, int]
) -> np.ndarray:
    """Move the edges of the layers up and down by a few rows.

    Returns:
        np.ndarray: The depth of each tile, a little more or less.

    """
    amount, wave = SHAKE
    shaken: np.ndarray = depth + np.round(
        amount * noise2(salt["shake"], gx, gy, wave)
    ).astype(np.int64)
    return shaken


def walls(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    lands: np.ndarray,
    depth: np.ndarray,
    gx: np.ndarray,
    gy: np.ndarray,
    salt: Mapping[str, int],
    ids: Mapping[str, int],
    *,
    deep: bool = False,
) -> np.ndarray:
    """Pick the background wall of each tile where its biome has its own.

    With `deep` the patches of `DEEP_WALLS` go over the stone wall as well.

    Returns:
        np.ndarray: Wall ids, 0 where the usual dirt and stone walls stay.

    """
    shaken = shake(depth, gx, gy, salt)
    out = np.zeros(depth.shape, dtype=np.uint8)
    for name, steps in WALLS.items():
        mine = lands == name
        for step in steps:
            if step.block not in ids:
                continue
            inside = mine & (shaken >= step.top) & (shaken < step.bottom)
            out[inside] = ids[step.block]
    if not deep:
        return out
    for name, steps in DEEP_WALLS.items():
        mine = lands == name
        for index, step in enumerate(steps):
            if not isinstance(step, Pocket) or step.block not in ids:
                continue
            patch = noise2(salt[f"wall{index}"], gx, gy, step.wave)
            inside = mine & (shaken >= step.top) & (shaken < step.bottom)
            out[inside & (patch > step.level) & (out == 0)] = ids[step.block]
    return out


def layer(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    name: str,
    depth: np.ndarray,
    gx: np.ndarray,
    gy: np.ndarray,
    salt: Mapping[str, int],
    ids: Mapping[str, int],
) -> tuple[np.ndarray, np.ndarray]:
    """Work out the deep rock of one biome for a block of tiles.

    Returns:
        tuple[np.ndarray, np.ndarray]: The block id of each tile and
        whether the biome changes that tile at all.

    """
    shaken = shake(depth, gx, gy, salt)
    out = np.zeros(depth.shape, dtype=np.uint16)
    hit = np.zeros(depth.shape, dtype=bool)
    for index, step in enumerate(STEPS.get(name, ())):
        inside = (shaken >= step.top) & (shaken < step.bottom)
        if isinstance(step, Fill):
            mask = inside
            block = np.full(depth.shape, ids[step.block], dtype=np.uint16)
        elif isinstance(step, Pocket):
            patch = noise2(salt[f"step{index}"], gx, gy, step.wave)
            mask = inside & (patch > step.level)
            block = np.full(depth.shape, ids[step.block], dtype=np.uint16)
        else:
            warp = np.round(
                5.0 * noise1(salt["band"], gx, 41.0)
                + 2.0 * noise2(salt["band"] + 1, gx, gy, 7.0)
            ).astype(np.int64)
            total = sum(rows for _, rows in step.stripes)
            ends = np.cumsum([rows for _, rows in step.stripes])
            stripe = np.searchsorted(ends, (shaken + warp) % total, "right")
            table = np.array(
                [ids[block] for block, _ in step.stripes], dtype=np.uint16
            )
            mask = inside
            block = table[stripe]
        out[mask] = block[mask]
        hit |= mask
    return out, hit
