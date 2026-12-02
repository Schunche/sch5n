# Copyright (c) 2026 Schunche
"""Integer hashes and smooth noise that come out the same on every machine.

Everything is done with whole numbers and numpy, so a seed makes the same
world on any computer, with or without a graphics card.
"""

from __future__ import annotations

import math
from typing import cast

import numpy as np

_MASK = np.uint64(0xFFFFFFFF)
_SCALE = 2.0**32


def _mix(value: np.ndarray) -> np.ndarray:
    first = value ^ (value >> np.uint64(16))
    second = (first * np.uint64(0x7FEB352D)) & _MASK
    third = second ^ (second >> np.uint64(15))
    fourth = (third * np.uint64(0x846CA68B)) & _MASK
    shaped: np.ndarray = fourth ^ (fourth >> np.uint64(16))
    return shaped


def _mix32(value: np.ndarray) -> np.ndarray:
    """Do `_mix` on values below 2**32 in 32 bits, so nothing is masked.

    Returns:
        np.ndarray: The mixed values, as 32 bit numbers.

    """
    first = value ^ (value >> _SHIFT_16)
    third = first * _MIX_A
    third ^= third >> _SHIFT_15
    fourth = third * _MIX_B
    fourth ^= fourth >> _SHIFT_16
    return fourth


def _mix_int(value: int) -> int:
    """Do `_mix` on one whole number below 2**32, in plain Python.

    Returns:
        int: The mixed number.

    """
    value ^= value >> 16
    value = (value * 0x7FEB352D) & 0xFFFFFFFF
    value ^= value >> 15
    value = (value * 0x846CA68B) & 0xFFFFFFFF
    return value ^ (value >> 16)


_SHIFT_15 = np.uint32(15)
_SHIFT_16 = np.uint32(16)
_MIX_A = np.uint32(0x7FEB352D)
_MIX_B = np.uint32(0x846CA68B)
_HASH_A = np.uint32(0x9E3779B1)
_HASH_B = np.uint32(0x85EBCA6B)
_PLANE = 2
_FEW_CELLS = 24


def hash2(salt: int, a: np.ndarray | int, b: np.ndarray | int) -> np.ndarray:
    """Mix two whole numbers and a salt into 32 random bits.

    Returns:
        np.ndarray: uint64 values below 2**32, shaped like the inputs.

    """
    first = np.asarray(a)
    second = np.asarray(b)
    if first.dtype.kind in "iu" and second.dtype.kind in "iu":
        # Only the low 32 bits of the inputs matter, and 32 bit numbers
        # wrap around by themselves, which is what the masks are for.
        if not first.ndim:
            mixed = np.uint32(
                _mix_int((int(first) * 0x9E3779B1 + salt) & 0xFFFFFFFF)
            )
            if not second.ndim:
                other = (int(second) * 0x85EBCA6B) & 0xFFFFFFFF
                # Like any numpy sum of scalars, one number, not an array.
                return cast(
                    "np.ndarray", np.uint64(_mix_int(int(mixed) ^ other))
                )
        else:
            mixed = _mix32(
                first.astype(np.uint32) * _HASH_A
                + np.uint32(salt & 0xFFFFFFFF)
            )
        if second.ndim:
            other = second.astype(np.uint32) * _HASH_B
        else:
            other = np.uint32((int(second) * 0x85EBCA6B) & 0xFFFFFFFF)
        return _mix32(np.asarray(mixed ^ other)).astype(np.uint64)
    first = first.astype(np.uint64)
    second = second.astype(np.uint64)
    with np.errstate(over="ignore"):
        mixed = _mix(
            (first * np.uint64(0x9E3779B1) + np.uint64(salt & 0xFFFFFFFF))
            & _MASK
        )
        return _mix(
            (mixed ^ ((second * np.uint64(0x85EBCA6B)) & _MASK)) & _MASK
        )


def hash_int(salt: int, a: int, b: int) -> int:
    """Do `hash2` on three whole numbers in plain Python.

    Returns:
        int: The same 32 bits as `int(hash2(salt, a, b))`, faster for one
        place.

    """
    mixed = _mix_int((int(a) * 0x9E3779B1 + salt) & 0xFFFFFFFF)
    return _mix_int(mixed ^ ((int(b) * 0x85EBCA6B) & 0xFFFFFFFF))


def unit(bits: np.ndarray) -> np.ndarray:
    """Turn hash bits into numbers in `[0, 1)`.

    Returns:
        np.ndarray: float64 values.

    """
    return bits.astype(np.float64) / _SCALE


def _smooth(t: np.ndarray) -> np.ndarray:
    shaped: np.ndarray = t * t * (3.0 - 2.0 * t)
    return shaped


def noise1(salt: int, x: np.ndarray, wavelength: float) -> np.ndarray:
    """Smooth noise along a line, between -1 and 1.

    Returns:
        np.ndarray: One value per position in `x`.

    """
    scaled = x.astype(np.float64) / wavelength
    cell = np.floor(scaled)
    t = _smooth(scaled - cell)
    first = int(cell.min()) if cell.size else 0
    last = int(cell.max()) if cell.size else 0
    if last - first + 2 < cell.size:
        # Long wavelengths: hash each cell once, then look the cells up,
        # which gives the very same numbers as hashing every position.
        if last - first < _FEW_CELLS:
            points = np.array([
                _line_point(salt, c) for c in range(first, last + 2)
            ])
        else:
            points = (
                2.0 * unit(hash2(salt, np.arange(first, last + 2), 0)) - 1.0
            )
        spot = (cell - first).astype(np.int64)
        steps = points[1:] - points[:-1]
        shaped: np.ndarray = points.take(spot) + steps.take(spot) * t
        return shaped
    index = cell.astype(np.int64)
    low = 2.0 * unit(hash2(salt, index, 0)) - 1.0
    high = 2.0 * unit(hash2(salt, index + 1, 0)) - 1.0
    result: np.ndarray = low + (high - low) * t
    return result


def _line_point(salt: int, cell: int) -> float:
    """Find the noise value at one lattice point of a line, in plain Python.

    Returns:
        float: The same number `noise1` finds there, between -1 and 1.

    """
    mixed = _mix_int((cell * 0x9E3779B1 + salt) & 0xFFFFFFFF)
    return 2.0 * (_mix_int(mixed) / _SCALE) - 1.0


def noise1_at(salt: int, x: int, wavelength: float) -> float:
    """Find `noise1` at one position, without going through numpy.

    Returns:
        float: The same number as `noise1(salt, np.array([x]), wavelength)[0]`.

    """
    scaled = x / wavelength
    cell = math.floor(scaled)
    t = scaled - cell
    t = t * t * (3.0 - 2.0 * t)
    low = _line_point(salt, cell)
    return low + (_line_point(salt, cell + 1) - low) * t


def _corners(
    salt: int, ix: np.ndarray, iy: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Find the noise values at the four lattice corners around positions.

    Returns:
        tuple[np.ndarray, ...]: The corners at `(0, 0)`, `(1, 0)`, `(0, 1)`
        and `(1, 1)` from every position's cell, each shaped like the
        broadcast of `ix` and `iy`.

    """
    if ix.size and iy.size:
        x_first, y_first = int(ix.min()), int(iy.min())
        wide = int(ix.max()) - x_first + 2
        tall = int(iy.max()) - y_first + 2
        if wide * tall < 4 * np.broadcast(ix, iy).size:
            # Long wavelengths: hash the lattice once and look the corners
            # up, which gives the very same numbers as hashing every one.
            lattice = (
                2.0
                * unit(
                    hash2(
                        salt,
                        np.arange(x_first, x_first + wide)[None, :],
                        np.arange(y_first, y_first + tall)[:, None],
                    )
                )
                - 1.0
            )
            px, py = ix - x_first, iy - y_first
            return (
                lattice[py, px],
                lattice[py, px + 1],
                lattice[py + 1, px],
                lattice[py + 1, px + 1],
            )

    def corner(dx: int, dy: int) -> np.ndarray:
        return 2.0 * unit(hash2(salt, ix + dx, iy + dy)) - 1.0

    # Each corner is hashed once: two of the sums use it.
    return corner(0, 0), corner(1, 0), corner(0, 1), corner(1, 1)


def noise2(
    salt: int, x: np.ndarray, y: np.ndarray, wavelength: float
) -> np.ndarray:
    """Smooth noise over a plane, between -1 and 1.

    Returns:
        np.ndarray: Values shaped like the broadcast of `x` and `y`.

    """
    sx = x.astype(np.float64) / wavelength
    sy = y.astype(np.float64) / wavelength
    cx, cy = np.floor(sx), np.floor(sy)
    tx, ty = _smooth(sx - cx), _smooth(sy - cy)
    ix, iy = cx.astype(np.int64), cy.astype(np.int64)

    if x.ndim == y.ndim == _PLANE and x.shape[0] == 1 == y.shape[1]:
        # A row of columns and a column of rows, the usual grid.
        shaped = _grid(salt, ix[0], iy[:, 0], tx[0], ty)
        if shaped is not None:
            return shaped
    return _blend(_corners(salt, ix, iy), tx, ty)


def _blend(
    corners: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray],
    tx: np.ndarray,
    ty: np.ndarray,
) -> np.ndarray:
    """Blend the corners of each cell by how far across a tile is.

    Returns:
        np.ndarray: One value per tile.

    """
    c00, c10, c01, c11 = corners
    top = c00 + (c10 - c00) * tx
    bottom = c01 + (c11 - c01) * tx
    result: np.ndarray = top + (bottom - top) * ty
    return result


_BLOCK = 32
"""Lattice points across the pieces the lattice is made in."""
_BLOCKS_KEPT = 256
_blocks: dict[tuple[int, int, int], np.ndarray] = {}


def _hashed(
    salt: int, x_first: int, y_first: int, wide: int, tall: int
) -> np.ndarray:
    """Find the noise values of a box of lattice points.

    Returns:
        np.ndarray: Shape `(tall, wide)`, from the `hash2` of every point,
        kept as 32 bit numbers on the way.

    """
    mixed = _mix32(
        np.arange(x_first, x_first + wide, dtype=np.int64)[None, :].astype(
            np.uint32
        )
        * _HASH_A
        + np.uint32(salt & 0xFFFFFFFF)
    )
    other = (
        np.arange(y_first, y_first + tall, dtype=np.int64)[:, None].astype(
            np.uint32
        )
        * _HASH_B
    )
    return 2.0 * (_mix32(mixed ^ other).astype(np.float64) / _SCALE) - 1.0


def _lattice(
    salt: int, x_first: int, y_first: int, wide: int, tall: int
) -> np.ndarray:
    """Find the noise values of a box of lattice points, from a kept piece.

    Pieces twice `_BLOCK` points across start every `_BLOCK` points, so any
    box up to `_BLOCK` across lies in one. The same numbers as `_hashed`,
    which many small boxes next to each other need not work out again.

    Returns:
        np.ndarray: Shape `(tall, wide)`; do not change it.

    """
    if wide > _BLOCK or tall > _BLOCK:
        return _hashed(salt, x_first, y_first, wide, tall)
    block_x, block_y = x_first // _BLOCK, y_first // _BLOCK
    key = (salt, block_x, block_y)
    block = _blocks.get(key)
    if block is None:
        if len(_blocks) > _BLOCKS_KEPT:
            _blocks.clear()
        block = _blocks[key] = _hashed(
            salt, block_x * _BLOCK, block_y * _BLOCK, 2 * _BLOCK, 2 * _BLOCK
        )
    x, y = x_first - block_x * _BLOCK, y_first - block_y * _BLOCK
    return block[y : y + tall, x : x + wide]


def _grid(
    salt: int, ix: np.ndarray, iy: np.ndarray, tx: np.ndarray, ty: np.ndarray
) -> np.ndarray | None:
    """Do `noise2` over the grid of some columns and rows.

    The same numbers as the general way, but the sides of each lattice row
    are blended once for the row, not once for every tile in it.

    Returns:
        np.ndarray | None: One value per tile, or `None` if the wavelength
        is too short for a lattice to pay.

    """
    if not (ix.size and iy.size):
        return None
    x_first, y_first = int(ix.min()), int(iy.min())
    wide = int(ix.max()) - x_first + 2
    tall = int(iy.max()) - y_first + 2
    if wide * tall >= 4 * ix.size * iy.size:
        return None
    lattice = _lattice(salt, x_first, y_first, wide, tall)
    px = ix - x_first
    low = lattice.take(px, axis=1)
    rows = low + (lattice.take(px + 1, axis=1) - low) * tx
    py = iy - y_first
    top = rows.take(py, axis=0)
    bottom = rows.take(py + 1, axis=0)
    shaped: np.ndarray = top + (bottom - top) * ty
    return shaped
