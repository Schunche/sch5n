# Copyright (c) 2026 Schunche
"""Image loading through pygame-ce. Produces plain RGBA pixel arrays."""

from __future__ import annotations

import struct
import sys
from io import BytesIO
from typing import TYPE_CHECKING

import numpy as np
import pygame

if TYPE_CHECKING:
    from pathlib import Path


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
RGBA = 4
"""Bytes of a pixel."""
HEADER_BYTES = 24
"""Bytes of a PNG that hold its signature and its size."""
IHDR_BYTES = 13
"""Bytes of the header chunk that follows a PNG's signature."""
NOT_A_PICTURE = "This is not a valid picture"
"""Said of a file that starts like a PNG and is not one."""
MAX_SIDE = 4096
MAX_PIXELS = 4096 * 2048
"""Most a picture may be across, and in all. A resource pack can hold a PNG
that is a few kilobytes and claims to be tens of thousands of pixels wide,
which would take gigabytes of memory to unpack."""


def check_size(header: bytes) -> None:
    """Refuse a PNG whose header claims an absurd size, before unpacking it.

    Other formats, and headers that are not PNG, pass: the decoder deals
    with those. A file that starts like a PNG but has no size where a PNG
    keeps it is not a picture, and is said to be that, not "too big".

    Raises:
        ValueError: The header is not a PNG's, or the picture is wider or
            taller than `MAX_SIDE`, or has more than `MAX_PIXELS` pixels.

    """
    if len(header) < HEADER_BYTES or not header.startswith(PNG_SIGNATURE):
        return
    length, kind = struct.unpack(">I4s", header[8:16])
    width, height = struct.unpack(">II", header[16:HEADER_BYTES])
    if length != IHDR_BYTES or kind != b"IHDR" or 0 in {width, height}:
        raise ValueError(NOT_A_PICTURE)
    if max(width, height) > MAX_SIDE or width * height > MAX_PIXELS:
        msg = f"The picture is {width} x {height} pixels, which is too big"
        raise ValueError(msg)


def surface_to_rgba(surface: pygame.Surface) -> np.ndarray:
    """Copy a surface into an array.

    Returns:
        np.ndarray: uint8 array with shape `(height, width, 4)`, top row first.

    """
    width, height = surface.get_size()
    data = pygame.image.tobytes(surface, "RGBA")
    pixels = np.frombuffer(data, dtype=np.uint8).reshape(height, width, 4)
    pixels = pixels.copy()
    if surface.get_colorkey() is not None:
        # Palette images keep their transparent entry as a colorkey, which
        # the bytes leave out. Compared by palette index, so an opaque entry
        # of the same color stays.
        opaque = pygame.mask.from_surface(surface).to_surface(
            setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 255)
        )
        mask = np.frombuffer(
            pygame.image.tobytes(opaque, "RGBA"), dtype=np.uint8
        ).reshape(height, width, 4)[..., 0]
        pixels[mask == 0] = 0
    return pixels


def apply_colorkey(
    pixels: np.ndarray, key: tuple[int, int, int]
) -> np.ndarray:
    """Make every pixel of color `key` fully transparent, in place.

    Returns:
        np.ndarray: `pixels`.

    """
    if (
        sys.byteorder == "little"
        and pixels.dtype == np.uint8
        and pixels.shape[-1] == RGBA
        and pixels.flags.c_contiguous
    ):
        # One compare per pixel, on its red, green and blue bytes together.
        packed = np.uint32(key[0] | key[1] << 8 | key[2] << 16)
        whole = pixels.view(np.uint32)[..., 0]
        whole[(whole & np.uint32(0xFFFFFF)) == packed] = 0
        return pixels
    mask = np.all(pixels[..., :3] == np.asarray(key, dtype=np.uint8), axis=-1)
    pixels[mask] = 0
    return pixels


def load_rgba(
    path: Path | bytes,
    colorkey: tuple[int, int, int] | None = None,
    size: tuple[int, int] | None = None,
) -> np.ndarray:
    """Load an image file or its bytes, optionally resized.

    Resizing repeats pixels (nearest neighbour), never blends them.

    Returns:
        np.ndarray: uint8 array with shape `(height, width, 4)`.

    """
    if isinstance(path, bytes):
        check_size(path[:HEADER_BYTES])
        surface = pygame.image.load(BytesIO(path), "image.png")
    else:
        with path.open("rb") as file:
            check_size(file.read(HEADER_BYTES))
        surface = pygame.image.load(str(path))
    if size is not None and surface.get_size() != size:
        surface = pygame.transform.scale(surface, size)
    pixels = surface_to_rgba(surface)
    if colorkey is not None:
        apply_colorkey(pixels, colorkey)
    return pixels
