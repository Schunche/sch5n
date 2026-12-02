# Copyright (c) 2026 Schunche
"""Hash noise and the save format of streamed worlds."""

import base64
import zlib
from typing import TYPE_CHECKING, Any

import numpy as np
import pytest

from sch5n.error.exceptions import ParseError
from sch5n.world import noise
from sch5n.world.io import terrain_from_json, terrain_to_json
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import CHUNK_SIZE, TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content


SEED = 42
LINE_STEP = 0.1
PLANE_STEP = 0.2


def pack(array: np.ndarray) -> str:
    """Pack an array the way saves do.

    Returns:
        str: Base64 of the zlib compressed bytes.

    """
    return base64.b64encode(zlib.compress(array.tobytes())).decode()


def test_hash2_paths_agree() -> None:
    """Scalar, array and signed inputs hash alike."""
    ints = np.arange(-5, 5, dtype=np.int64)
    fast = noise.hash2(7, ints, 3)
    both = noise.hash2(7, ints, ints)
    for index, value in enumerate(ints):
        assert int(noise.hash2(7, int(value), 3)) == int(fast[index])
        assert int(noise.hash2(7, int(value), int(value))) == int(both[index])
    # The same salt and inputs always give the same bits.
    assert (noise.hash2(7, ints, 3) == fast).all()
    assert (noise.hash2(8, ints, 3) != fast).any()
    # A scalar first and an array second goes through the mixed path.
    assert noise.hash2(1, 4, ints).shape == ints.shape


def test_hash2_float_inputs() -> None:
    """Non integer inputs take the slow 64 bit path."""
    floats = np.array([1.0, 2.0, 3.0])
    result = noise.hash2(3, floats, floats)
    assert result.shape == floats.shape
    assert (result < 2**32).all()


def test_unit_range() -> None:
    """Unit values stay in `[0, 1)`."""
    bits = noise.hash2(1, np.arange(1000), np.arange(1000))
    values = noise.unit(bits)
    assert values.min() >= 0.0
    assert values.max() < 1.0


def test_noise_is_smooth_and_bounded() -> None:
    """Noise is deterministic, in range, and continuous."""
    x = np.linspace(-50, 50, 2001)
    line = noise.noise1(5, x, 8.0)
    assert (np.abs(line) <= 1.0).all()
    assert (line == noise.noise1(5, x, 8.0)).all()
    assert np.abs(np.diff(line)).max() < LINE_STEP
    plane = noise.noise2(5, x, x[::-1], 16.0)
    assert (np.abs(plane) <= 1.0).all()
    assert np.abs(np.diff(plane)).max() < PLANE_STEP


def test_noise2_hits_corner_values() -> None:
    """On a lattice point the noise is the hashed corner value."""
    x = np.array([0, 4, 8])
    value = noise.noise2(2, x, x, 4.0)
    corner = 2.0 * noise.unit(noise.hash2(2, x // 4, x // 4)) - 1.0
    assert np.allclose(value, corner)


@pytest.fixture
def world(content: Content) -> TileMap:
    """Create a streamed world with one generated chunk.

    Returns:
        TileMap: A map with terrain.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, SEED)
    tilemap.ensure(0, 0)
    return tilemap


def test_terrain_roundtrip(world: TileMap) -> None:
    """A streamed world saves and loads with the same tiles."""
    data = terrain_to_json(world)
    assert data is not None
    loaded = terrain_from_json(data, world.blocks)
    assert loaded.terrain is not None
    assert loaded.terrain.seed == SEED
    assert loaded.generated == world.generated
    for y in range(CHUNK_SIZE):
        for x in range(CHUNK_SIZE):
            assert loaded.get(x, y) == world.get(x, y)


def test_plain_map_has_no_terrain(tilemap: TileMap) -> None:
    """A map without terrain encodes to nothing."""
    assert terrain_to_json(tilemap) is None


def test_renamed_blocks_and_missing_extras(world: TileMap) -> None:
    """Old names map through renames; old saves lack version and walls."""
    data: Any = terrain_to_json(world)
    assert data is not None
    data["palette"] = ["old_" + str(name) for name in data["palette"]]
    del data["terrain_version"]
    data.pop("wall_palette")
    for chunk in data["chunks"].values():
        chunk.pop("walls", None)
    renames = {"old_" + block.name: block.name for block in world.blocks}
    loaded = terrain_from_json(data, world.blocks, renames)
    assert loaded.terrain is not None
    assert loaded.terrain.version == 1
    assert loaded.get(0, 0) == world.get(0, 0)
    # Without renames, unknown names turn into air.
    blank = terrain_from_json(data, world.blocks)
    assert all(
        blank.get(x, y) == 0
        for x in range(CHUNK_SIZE)
        for y in range(CHUNK_SIZE)
    )


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"seed": "x", "palette": [], "chunks": {}, "generated": []},
        {"seed": 1, "palette": {}, "chunks": {}, "generated": []},
        {"seed": 1, "palette": [], "chunks": [], "generated": []},
        {"seed": 1, "palette": [], "chunks": {}, "generated": {}},
        {"seed": 1, "palette": [], "chunks": {"0;0": 5}, "generated": []},
        {"seed": 1, "palette": [], "chunks": {}, "generated": ["bad"]},
    ],
)
def test_invalid_terrain(tilemap: TileMap, data: object) -> None:
    """Malformed terrain data is a parse error."""
    with pytest.raises(ParseError):
        terrain_from_json(data, tilemap.blocks)  # type: ignore[arg-type]


def test_corrupt_chunk_data(tilemap: TileMap) -> None:
    """Broken base64, zlib or sizes are rejected, not trusted."""

    def attempt(blocks: object) -> None:
        data = {
            "seed": 1,
            "palette": ["stone"],
            "generated": [],
            "chunks": {"0;0": {"blocks": blocks}},
        }
        with pytest.raises(ParseError):
            terrain_from_json(data, tilemap.blocks)

    attempt("!!!not base64!!!")
    attempt(base64.b64encode(b"not zlib").decode())
    attempt(pack(np.zeros(3, dtype="<u2")))
    # A bomb is cut off at the size limit instead of inflating.
    attempt(pack(np.zeros(CHUNK_SIZE * CHUNK_SIZE * 50, dtype="<u2")))
    # Palette index beyond the palette.
    attempt(pack(np.full(CHUNK_SIZE**2, 9, dtype="<u2")))


def test_unknown_walls_rejected(tilemap: TileMap) -> None:
    """A wall index beyond the palette is a parse error."""
    flat = np.ones(CHUNK_SIZE**2, dtype="<u2")
    data = {
        "seed": 1,
        "palette": ["stone"],
        "generated": [],
        "wall_palette": [],
        "chunks": {
            "0;0": {
                "blocks": pack(flat),
                "variants": pack(flat.astype("u1")),
                "walls": pack(np.full(CHUNK_SIZE**2, 5, dtype="u1")),
            }
        },
    }
    with pytest.raises(ParseError):
        terrain_from_json(data, tilemap.blocks)


def test_empty_chunks_are_dropped(tilemap: TileMap) -> None:
    """A chunk of only air is not kept."""
    zero = np.zeros(CHUNK_SIZE**2, dtype="<u2")
    data = {
        "seed": 1,
        "palette": ["stone"],
        "generated": ["0;0"],
        "chunks": {"0;0": {"blocks": pack(zero)}},
    }
    loaded = terrain_from_json(data, tilemap.blocks)
    assert not loaded.chunks


smooth = noise._smooth  # ruff: ignore[private-member-access]


def _plain_noise2(
    salt: int, x: np.ndarray, y: np.ndarray, wavelength: float
) -> np.ndarray:
    """Noise the slow way, hashing every corner of every position.

    Returns:
        np.ndarray: The noise.

    """
    sx = x.astype(np.float64) / wavelength
    sy = y.astype(np.float64) / wavelength
    cx, cy = np.floor(sx), np.floor(sy)
    tx, ty = smooth(sx - cx), smooth(sy - cy)
    ix, iy = cx.astype(np.int64), cy.astype(np.int64)

    def corner(dx: int, dy: int) -> np.ndarray:
        return 2.0 * noise.unit(noise.hash2(salt, ix + dx, iy + dy)) - 1.0

    c00, c10, c01, c11 = corner(0, 0), corner(1, 0), corner(0, 1), corner(1, 1)
    top = c00 + (c10 - c00) * tx
    bottom = c01 + (c11 - c01) * tx
    return top + (bottom - top) * ty


def _plain_noise1(salt: int, x: np.ndarray, wavelength: float) -> np.ndarray:
    """Line noise the slow way, hashing every position.

    Returns:
        np.ndarray: The noise.

    """
    scaled = x.astype(np.float64) / wavelength
    cell = np.floor(scaled)
    t = smooth(scaled - cell)
    index = cell.astype(np.int64)
    low = 2.0 * noise.unit(noise.hash2(salt, index, 0)) - 1.0
    high = 2.0 * noise.unit(noise.hash2(salt, index + 1, 0)) - 1.0
    return low + (high - low) * t


def test_looking_cells_up_gives_the_same_noise() -> None:
    """Long and short wavelengths, negative and wide ranges, any shape."""
    rng = np.random.default_rng(3)
    for wavelength in (0.7, 1.0, 4.0, 19.0, 240.0):
        for shape in ((1, 33), (80, 1), (17, 23)):
            start = int(rng.integers(-5000, 5000))
            x = np.arange(start, start + shape[1])[None, :]
            y = np.arange(start // 3, start // 3 + shape[0])[:, None]
            assert (
                noise.noise2(5, x, y, wavelength)
                == _plain_noise2(5, x, y, wavelength)
            ).all()
        full_x = rng.integers(-900, 900, (9, 11))
        full_y = rng.integers(-900, 900, (9, 11))
        assert (
            noise.noise2(5, full_x, full_y, wavelength)
            == _plain_noise2(5, full_x, full_y, wavelength)
        ).all()
        line = np.arange(-70, 70)
        assert (
            noise.noise1(9, line, wavelength)
            == _plain_noise1(9, line, wavelength)
        ).all()


def test_hash_int_matches_hash2() -> None:
    """The plain Python hash of one place gives the array hash's bits."""
    rng = np.random.default_rng(8)
    for _ in range(300):
        salt = int(rng.integers(0, 2**32))
        a, b = (int(v) for v in rng.integers(-(2**31), 2**31, 2))
        assert noise.hash_int(salt, a, b) == int(noise.hash2(salt, a, b))


def test_noise1_at_matches_noise1() -> None:
    """One position in plain Python gives the array noise's number."""
    rng = np.random.default_rng(12)
    for wavelength in (1.5, 8.0, 25.0, 70.0, 240.0):
        for _ in range(100):
            x = int(rng.integers(-20000, 20000))
            salt = int(rng.integers(0, 2**32))
            plain = noise.noise1_at(salt, x, wavelength)
            array = float(noise.noise1(salt, np.array([x]), wavelength)[0])
            # Down to the last bit.
            assert plain.hex() == array.hex()
