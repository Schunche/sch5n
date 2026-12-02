# Copyright (c) 2026 Schunche
"""Packing many small images into one texture."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

import numpy as np
lazy import moderngl

if TYPE_CHECKING:
    from collections.abc import Hashable, Mapping


@dataclass(frozen=True, slots=True)
class Region:
    """Part of a texture, in normalized coordinates (v grows downwards)."""

    u0: float
    v0: float
    u1: float
    v1: float
    width: int
    """Size in pixels."""
    height: int

    @property
    def uv(self) -> tuple[float, float, float, float]:
        """`(u0, v0, u1, v1)`."""
        return (self.u0, self.v0, self.u1, self.v1)

    @property
    def size(self) -> tuple[int, int]:
        """Width and height in pixels."""
        return (self.width, self.height)

    def crop(self, width: int, height: int) -> Region:
        """Keep the middle of the region, at most `width` by `height`.

        Returns:
            Region: The part, or all of a region that is small enough.

        """
        w, h = min(width, self.width), min(height, self.height)
        if (w, h) == (self.width, self.height):
            return self
        u = (self.u1 - self.u0) / self.width
        v = (self.v1 - self.v0) / self.height
        u0 = self.u0 + (self.width - w) // 2 * u
        v0 = self.v0 + (self.height - h) // 2 * v
        return Region(u0, v0, u0 + w * u, v0 + h * v, w, h)

    def drawn_at(self, width: int, height: int) -> Region:
        """Give the same pixels another size to be drawn at.

        Returns:
            Region: The resized region.

        """
        return replace(self, width=width, height=height)


FULL = Region(0.0, 0.0, 1.0, 1.0, 1, 1)
"""The whole texture."""


def next_power_of_two(value: int) -> int:
    """Smallest power of two that is at least `value`.

    Returns:
        int: A power of two, at least 1.

    """
    return 1 << max(value - 1, 0).bit_length()


def pack_shelves[K: Hashable](
    sizes: Mapping[K, tuple[int, int]], width: int, padding: int = 1
) -> tuple[dict[K, tuple[int, int]], int]:
    """Place rectangles on horizontal shelves, tallest first.

    Args:
        sizes: Width and height of each rectangle.
        width: Width of the target area.
        padding: Free border around every rectangle.

    Returns:
        tuple[dict[K, tuple[int, int]], int]: Top left corner of each
        rectangle (inside its padding) and the total height used.

    Raises:
        ValueError: A rectangle is wider than the target area.

    """
    positions: dict[K, tuple[int, int]] = {}
    x = y = shelf_height = 0
    order = sorted(sizes, key=lambda k: (-sizes[k][1], -sizes[k][0]))
    for key in order:
        w, h = sizes[key]
        padded_w, padded_h = w + 2 * padding, h + 2 * padding
        if padded_w > width:
            msg = f"Image {key!r} ({w}px) does not fit in {width}px"
            raise ValueError(msg)
        if x + padded_w > width:
            x, y = 0, y + shelf_height
            shelf_height = 0
        positions[key] = (x + padding, y + padding)
        x += padded_w
        shelf_height = max(shelf_height, padded_h)
    return positions, y + shelf_height


def _blit_extruded(
    target: np.ndarray, image: np.ndarray, x: int, y: int, padding: int
) -> None:
    """Copy `image` and repeat its edge pixels into the padding.

    Prevents neighbouring images bleeding in when sampling at edges.
    """
    h, w = image.shape[:2]
    target[y : y + h, x : x + w] = image
    # Edge pixels first along the rows, then the columns of the result, so
    # the corners take the corner pixel (np.pad's "edge" mode, without its
    # per call set up).
    target[y - padding : y, x : x + w] = image[:1]
    target[y + h : y + h + padding, x : x + w] = image[-1:]
    rows = slice(y - padding, y + h + padding)
    target[rows, x - padding : x] = target[rows, x : x + 1]
    target[rows, x + w : x + w + padding] = target[rows, x + w - 1 : x + w]


class AtlasBuilder[K: Hashable]:
    """Collects images, then packs them into one RGBA pixel array."""

    def __init__(
        self,
        width: int = 1024,
        padding: int = 1,
        max_size: int | None = None,
    ) -> None:
        """Create an empty builder.

        Args:
            width: Width of the atlas to try first.
            padding: Free border around every image.
            max_size: Largest side the graphics card takes in a texture
                (`GL_MAX_TEXTURE_SIZE`; OpenGL ES 3.0 only promises 2048).
                `None` puts no limit on the atlas.

        """
        self.width = width
        self.padding = padding
        self.max_size = max_size
        self.images: dict[K, np.ndarray] = {}

    def add(self, key: K, pixels: np.ndarray) -> None:
        """Add an image with shape `(height, width, 4)`."""
        self.images[key] = pixels

    def build(self) -> tuple[np.ndarray, dict[K, Region]]:
        """Pack all images.

        The height is a power of two while that fits `max_size`, else just
        what is used; if even that is too tall, the atlas is made wider.

        Returns:
            tuple[np.ndarray, dict[K, Region]]: Atlas pixels and the region
            of every image.

        Raises:
            ValueError: The images do not fit in `max_size` by `max_size`.

        """
        sizes = {
            k: (img.shape[1], img.shape[0]) for k, img in self.images.items()
        }
        limit = self.max_size or 0
        width = min(self.width, limit) if limit else self.width
        while True:
            try:
                positions, used = pack_shelves(sizes, width, self.padding)
            except ValueError:
                # An image wider than the atlas: only a wider one helps.
                if not limit or width >= limit:
                    raise
                width = min(width * 2, limit)
                continue
            height = next_power_of_two(max(used, 1))
            if not limit or height <= limit:
                break
            if used <= limit:
                height = used
                break
            if width >= limit:
                msg = f"The images do not fit in a {limit}px texture"
                raise ValueError(msg)
            width = min(width * 2, limit)
        pixels = np.zeros((height, width, 4), dtype=np.uint8)
        regions: dict[K, Region] = {}
        for key, (x, y) in positions.items():
            w, h = sizes[key]
            _blit_extruded(pixels, self.images[key], x, y, self.padding)
            regions[key] = Region(
                x / width,
                y / height,
                (x + w) / width,
                (y + h) / height,
                w,
                h,
            )
        return pixels, regions


def create_texture(
    ctx: moderngl.Context, pixels: np.ndarray
) -> moderngl.Texture:
    """Upload an RGBA array as a texture, top row at v = 0.

    Returns:
        moderngl.Texture: The texture.

    """
    height, width = pixels.shape[:2]
    texture = ctx.texture(
        (width, height), 4, np.ascontiguousarray(pixels).tobytes()
    )
    texture.filter = (moderngl.NEAREST, moderngl.NEAREST)
    texture.repeat_x = texture.repeat_y = False
    return texture
