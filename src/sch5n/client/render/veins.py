# Copyright (c) 2026 Schunche
"""Ore veins drawn over the rock they sit in.

An ore texture is a vein on stone, so a vein in sandstone or ice would show a
grey square. Instead the vein is split off its texture (every pixel that is
not a colour of its host: `vein_image`) and drawn over the host's own
picture, and the host is read from the tiles around the ore (`host_ids`), so
every ore shows in every rock it can be in, with no art per pair.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sch5n.game.content import BlockRegistry

PREFIX = "vein/"
"""Start of the names of the vein images in the atlas."""
REACH = 2
"""Tiles around an ore its host is looked for in."""
_STEP = np.arange(-REACH, REACH + 1)
_WEIGHTS = np.where(
    (np.abs(_STEP)[:, None] <= 1) & (np.abs(_STEP)[None, :] <= 1), 3, 1
)
"""Rock next to the ore counts three times as much as rock a tile further."""
_WEIGHTS[REACH, REACH] = 0


def vein_name(texture: str) -> str:
    """Atlas name of the vein split off an ore texture.

    Returns:
        str: The name.

    """
    return f"{PREFIX}{texture}"


def vein_image(ore: np.ndarray, hosts: Sequence[np.ndarray]) -> np.ndarray:
    """Cut the vein out of an ore picture.

    Args:
        ore: Pixels of the ore tile, `(height, width, 4)`.
        hosts: Pixels of the tiles of its host rock.

    Returns:
        np.ndarray: The ore picture where its colour is none of the host's,
        transparent everywhere else.

    """
    colors = np.unique(
        np.concatenate([h.reshape(-1, 4) for h in hosts]), axis=0
    )
    flat = ore.reshape(-1, 4)
    same = (flat[:, None, :] == colors[None, :, :]).all(axis=2).any(axis=1)
    out = ore.copy()
    out[same.reshape(ore.shape[:2])] = 0
    return out


@dataclass(frozen=True, slots=True)
class VeinTable:
    """Which blocks are veins, where they may sit, and their pictures."""

    is_vein: np.ndarray
    """Whether a block is an ore drawn over a host."""
    hosts: np.ndarray
    """`hosts[block, k]`: the ids of the rocks a vein may sit in, the first
    being the default; 0 pads."""
    uvs: np.ndarray
    """`uvs[block, variant]`: texture coordinates of the vein pictures."""

    @classmethod
    def build(
        cls,
        blocks: BlockRegistry,
        uvs: np.ndarray,
    ) -> VeinTable:
        """Find the veins among the blocks.

        Args:
            blocks: Every block.
            uvs: `(blocks, variants, 4)` texture coordinates of the veins,
                zero for blocks that are none.

        Returns:
            VeinTable: The table.

        """
        count = len(blocks)
        most = max((len(b.spec.hosts) for b in blocks), default=0)
        is_vein = np.zeros(count, dtype=np.bool_)
        hosts = np.zeros((count, max(most, 1)), dtype=np.int64)
        for block in blocks:
            if block.spec.hosts:
                is_vein[block.id] = True
                for k, name in enumerate(block.spec.hosts):
                    hosts[block.id, k] = blocks.id_of(name)
        return cls(is_vein, hosts, uvs)


def host_ids(table: VeinTable, ids: np.ndarray) -> np.ndarray:
    """Replace every vein by the rock around it.

    The host is the one of the vein's rocks with most tiles in the `REACH`
    tiles around it (near ones count more); a vein with none around keeps the
    first, and ties go to the earlier one in the list. Tiles nearer than
    `REACH` to the border of `ids` have too little around them to be
    replaced.

    Args:
        table: The veins.
        ids: Block ids of an area.

    Returns:
        np.ndarray: A copy of `ids` with the veins away from its border
        turned into their host.

    """
    out = ids.copy()
    rows, columns = np.nonzero(table.is_vein[ids])
    height, width = ids.shape
    inside = (
        (rows >= REACH)
        & (rows < height - REACH)
        & (columns >= REACH)
        & (columns < width - REACH)
    )
    rows, columns = rows[inside], columns[inside]
    if len(rows) == 0:
        return out
    around = ids[
        rows[:, None, None] + _STEP[None, :, None],
        columns[:, None, None] + _STEP[None, None, :],
    ]
    options = table.hosts[ids[rows, columns]]
    counts = ((around[:, None] == options[:, :, None, None]) * _WEIGHTS).sum(
        axis=(2, 3)
    )
    # A padding slot is air, which the tiles around may be.
    counts[options == 0] = -1
    out[rows, columns] = options[np.arange(len(rows)), counts.argmax(axis=1)]
    return out


def vein_regions(
    tiles: Mapping[int, Sequence[tuple[float, float, float, float]]],
    count: int,
    variants: int,
) -> np.ndarray:
    """Lay the vein pictures out as `VeinTable.uvs`.

    Returns:
        np.ndarray: `(count, variants, 4)` texture coordinates.

    """
    uvs = np.zeros((count, variants, 4), dtype=np.float32)
    for block, regions in tiles.items():
        for variant in range(variants):
            uvs[block, variant] = regions[min(variant, len(regions) - 1)]
    return uvs
