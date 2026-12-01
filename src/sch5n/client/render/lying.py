# Copyright (c) 2026 Schunche
"""Logs lying on their side: a fallen trunk, or a beam.

Trunk textures are drawn upright, with the grain running up and down. A log
that lies in a row with logs of its kind beside it, and none above or below,
is drawn with its textures turned a quarter, so the grain runs along it, and
where the row ends the log is cut, showing the pale wood and its rings.
These images are made from the upright ones when the atlas is packed.
"""

from __future__ import annotations

import numpy as np

ART = 16
"""Art pixels along a tile."""
ENDS = ("west", "east")
"""Which end of a lying log is cut, by index in the tables."""
FACE_TONE = np.array((236, 206, 160), dtype=np.float32)
"""Colour of fresh wood that the cut face leans towards."""
FACE_MIX = 0.5
"""How far the face moves from the bark's colour towards `FACE_TONE`."""
RIM_SHADE = 0.45
"""How much of the bark's colour the dark edge around the face keeps."""
RING_SHADE = 0.8
"""How much of the face's colour a ring keeps."""
HEART_SHADE = 0.62
"""How much of the face's colour the heart of the log keeps."""
FACE_COLUMNS = 4
"""Art columns of the cut face, its dark edge included."""


def lying_name(texture: str, end: str | None = None) -> str:
    """Name of a lying version of a trunk texture in the atlas.

    Returns:
        str: The name; `end` (one of `ENDS`) for a cut one.

    """
    return f"{texture}@lying" if end is None else f"{texture}@lying-{end}"


def turned(tile: np.ndarray) -> np.ndarray:
    """Turn an upright trunk tile on its side.

    Returns:
        np.ndarray: RGBA pixels, the grain running across.

    """
    return np.ascontiguousarray(np.rot90(tile))


def _face(art: np.ndarray) -> np.ndarray:
    """Draw the cut face over the west columns of a lying log.

    Args:
        art: RGB art grid of the turned log, float.

    Returns:
        np.ndarray: The grid with the face drawn.

    """
    bark = art.reshape(-1, 3).mean(axis=0)
    face = bark * (1 - FACE_MIX) + FACE_TONE * FACE_MIX
    rim = bark * RIM_SHADE
    out = art.copy()
    out[:, 1:FACE_COLUMNS] = face
    out[:, 0] = rim
    out[0, :FACE_COLUMNS] = rim
    out[-1, :FACE_COLUMNS] = rim
    # A ring around the heart, seen from the side: an arc open to the bark.
    out[ART // 4 : ART - ART // 4, 2] = face * RING_SHADE
    out[[ART // 4 - 1, ART - ART // 4], 3] = face * RING_SHADE
    out[ART // 2 - 1 : ART // 2 + 1, 3] = face * HEART_SHADE
    return out


def cut(tile: np.ndarray, end: str) -> np.ndarray:
    """Cut a lying log tile at one end, showing the wood.

    Args:
        tile: RGBA pixels of a turned log tile.
        end: One of `ENDS`.

    Returns:
        np.ndarray: RGBA pixels of the same size.

    """
    size = tile.shape[0]
    index = np.arange(ART) * size // ART
    art = tile[index][:, index].astype(np.float32)
    rgb = art[..., :3]
    rgb = _face(rgb) if end == "west" else _face(rgb[:, ::-1])[:, ::-1]
    art[..., :3] = rgb
    big = np.arange(size) * ART // size
    return np.rint(np.clip(art[big][:, big], 0, 255)).astype(np.uint8)


def lying_images(texture: str, tile: np.ndarray) -> dict[str, np.ndarray]:
    """Make the lying images of one upright trunk texture.

    Returns:
        dict[str, np.ndarray]: The turned tile, and the cut ones, by name.

    """
    flat = turned(tile)
    images = {lying_name(texture): flat}
    images.update({lying_name(texture, end): cut(flat, end) for end in ENDS})
    return images


def lying(centre: np.ndarray, around: tuple[np.ndarray, ...]) -> np.ndarray:
    """Find the logs that lie on their side, and which of their ends show.

    Args:
        centre: Block ids of the tiles, of blocks that can lie.
        around: Ids of the neighbours to the north, east, south and west.

    Returns:
        np.ndarray: Per tile -1 for a log that does not lie, `len(ENDS)`
        for one in the middle of a row, else the index in `ENDS` of its cut
        end. A log alone is not counted as lying: it may as well stand.

    """
    north, east, south, west = around
    flat = (north != centre) & (south != centre)
    joined_east, joined_west = east == centre, west == centre
    result = np.full(centre.shape, -1, dtype=np.int8)
    row = flat & (joined_east | joined_west)
    result[row & joined_east & joined_west] = len(ENDS)
    result[row & joined_east & ~joined_west] = ENDS.index("west")
    result[row & ~joined_east & joined_west] = ENDS.index("east")
    return result
