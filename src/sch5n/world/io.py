# Copyright (c) 2026 Schunche
"""Reading and writing tilemaps.

The format is the one of the original game: a JSON object mapping
`"x;y"` to `{"block": name, "variant": int}`. A tile may also name a
background wall, `"wall": name`; a tile with only a wall has no `"block"`.
Maps without walls are the same as ever.

Block names are what is saved, so a rename needs a migration. In blocks
format 1 `snow` was a grass block with a snow cap; in format 2 `snow` is a
block of solid snow and the old one is `snowy_grass`. Worlds say which
format they use with `blocks_format`, a map file with the extra key
`#blocks`; when they say nothing it is format 1.
"""

from __future__ import annotations

import base64
import binascii
import errno
import json
import operator
import zlib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from sch5n.error.exceptions import ParseError
from sch5n.log.logger import LOGGER
from sch5n.utility.path import MAPS_DIR, is_developing
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import CHUNK_SIZE, Chunk, TileMap

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sch5n.game.content import BlockRegistry
    from sch5n.vendor.json import Json


BLOCKS_FORMAT = 2
"""Version of the block names in saves, see the module docstring."""
LEGACY_BLOCKS: dict[str, str] = {"snow": "snowy_grass"}
"""Blocks of format 1 that are called something else now."""
MAP_FORMAT_KEY = "#blocks"
"""Key of a map file that holds its `BLOCKS_FORMAT`."""


def renames_for(blocks_format: object) -> dict[str, str]:
    """Names that blocks had in a save of the given blocks format.

    Returns:
        dict[str, str]: Old name to current name; empty for the current
        format.

    """
    if isinstance(blocks_format, int) and blocks_format >= BLOCKS_FORMAT:
        return {}
    return LEGACY_BLOCKS


DEFAULT_MAP = "map1"
"""Map played when none is chosen.

It also seeds new worlds and servers and is the main menu background, so
it is protected: it only changes while developing (see `is_developing`),
tools only overwrite it when asked to, and its previous version is backed
up first.
"""
BACKUP_DIR = "backups"
"""Folder next to a protected map holding its earlier versions, ignored by
git."""


READ_ONLY_REASON = "the default map is read-only"
"""What a refused save of a protected map says."""


class BackupError(OSError):
    """A protected map could not be backed up, so it was not saved."""


def map_file(name: str) -> Path:
    """Resolve a map argument: a path, or the name of a bundled map.

    Returns:
        Path: The map file.

    """
    candidate = Path(name)
    if candidate.suffix == ".json" or candidate.exists():
        return candidate
    return MAPS_DIR / f"{name}.json"


def is_protected(path: Path) -> bool:
    """Whether a file is the default map, however its path is written.

    Returns:
        bool: True for the default map.

    """
    default = MAPS_DIR / f"{DEFAULT_MAP}.json"
    if path.exists() and default.exists():
        return path.samefile(default)
    return path.resolve() == default.resolve()


def backup_map(path: Path) -> Path:
    """Copy a map into the backup folder next to it, never replacing one.

    Returns:
        Path: The new backup.

    """
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
    target = path.parent / BACKUP_DIR / f"{path.stem}-{stamp}.json"
    target.parent.mkdir(exist_ok=True)
    with target.open("xb") as file:
        file.write(path.read_bytes())
    return target


def _parse_key(key: str) -> tuple[int, int]:
    try:
        x, y = key.split(";")
        return int(x), int(y)
    except ValueError:
        msg = f"Invalid tile coordinate: {key!r}"
        raise ParseError(msg) from None


def _set_wall(tilemap: TileMap, x: int, y: int, wall: Json) -> None:
    if not isinstance(wall, str):
        msg = f"Invalid wall at {x};{y}: {wall!r}"
        raise ParseError(msg)
    try:
        tilemap.set_wall(x, y, tilemap.blocks.wall_id_of(wall))
    except KeyError as e:
        raise ParseError(str(e)) from None


def tilemap_from_json(
    data: Json,
    blocks: BlockRegistry,
    renames: Mapping[str, str] | None = None,
) -> TileMap:
    """Build a tilemap from decoded JSON.

    `renames` maps names saved by older versions to current ones.

    Returns:
        TileMap: The map.

    Raises:
        ParseError: The data does not describe a tilemap.

    """
    if not isinstance(data, dict):
        msg = "A tilemap must be a JSON object."
        raise ParseError(msg)

    tilemap = TileMap(blocks)
    for key, tile in data.items():
        if key == MAP_FORMAT_KEY:
            continue
        x, y = _parse_key(key)
        if not isinstance(tile, dict):
            msg = f"Invalid tile at {key!r}: {tile!r}"
            raise ParseError(msg)
        if (wall := tile.get("wall")) is not None:
            _set_wall(tilemap, x, y, wall)
            if "block" not in tile:
                continue
        if not isinstance(name := tile.get("block"), str):
            msg = f"Invalid tile at {key!r}: {tile!r}"
            raise ParseError(msg)
        variant = tile.get("variant", 0)
        if not isinstance(variant, int):
            msg = f"Invalid variant at {key!r}: {variant!r}"
            raise ParseError(msg)
        try:
            block = blocks.id_of((renames or {}).get(name, name))
        except KeyError as e:
            raise ParseError(str(e)) from None
        tilemap.set(x, y, block, variant)
    return tilemap


def tilemap_to_json(tilemap: TileMap) -> dict[str, dict[str, str | int]]:
    """Encode a tilemap as JSON compatible data, sorted for stable diffs.

    Returns:
        dict[str, dict[str, str | int]]: The encoded map.

    """
    tiles: dict[tuple[int, int], dict[str, str | int]] = {}
    for x, y, block, variant in tilemap.iter_tiles():
        definition = tilemap.blocks.get(block)
        if definition is not None:
            tiles[x, y] = {"block": definition.name, "variant": variant}
    for x, y, wall in tilemap.iter_walls():
        definition = tilemap.blocks.wall(wall)
        if definition is not None:
            tiles.setdefault((x, y), {})["wall"] = definition.name
    return {
        f"{x};{y}": tiles[x, y]
        for x, y in sorted(tiles, key=operator.itemgetter(1, 0))
    }


def _pack(array: np.ndarray) -> str:
    return base64.b64encode(zlib.compress(array.tobytes(), 6)).decode("ascii")


def _unpack(text: str, dtype: str) -> np.ndarray:
    limit = CHUNK_SIZE * CHUNK_SIZE * np.dtype(dtype).itemsize
    try:
        # Bounded, so a broken or hostile save cannot inflate without end.
        raw = zlib.decompressobj().decompress(
            base64.b64decode(text), limit + 1
        )
        array = np.frombuffer(raw, dtype=dtype)
    except (binascii.Error, zlib.error, ValueError) as error:
        msg = "Corrupt chunk data"
        raise ParseError(msg) from error
    if array.size != CHUNK_SIZE * CHUNK_SIZE:
        msg = "Chunk data has the wrong size"
        raise ParseError(msg)
    return array.reshape(CHUNK_SIZE, CHUNK_SIZE).copy()


@dataclass(slots=True)
class _ChunkEntry:
    """One chunk of a `TerrainSnapshot`: what is saved of it, or what to save.

    `saved` is the packed chunk when nothing changed since it was made.
    Otherwise `arrays` holds copies of its blocks, variants and walls as
    they were, to be packed away from the game's thread while the game goes
    on changing the chunk.
    """

    chunk: Chunk
    revision: int
    saved: dict[str, Json] = field(default_factory=dict)
    arrays: tuple[np.ndarray, np.ndarray, np.ndarray | None] | None = None


@dataclass(slots=True)
class TerrainSnapshot:
    """A streamed world as it was when `snapshot_terrain` looked at it.

    Taking it is quick: it copies only the chunks that changed since they
    were last packed. `pack` does the slow part (compressing) and can run
    on another thread while the game goes on.
    """

    seed: int
    version: int
    names: list[str]
    wall_names: list[str]
    lookup: np.ndarray
    palette: int
    generated: list[tuple[int, int]]
    entries: dict[tuple[int, int], _ChunkEntry]

    def pack(self) -> dict[str, Json]:
        """Compress what changed and encode the whole world.

        Each chunk it packs is remembered on the chunk (`Chunk.written`),
        so the next save only packs the chunks changed after this snapshot.

        Returns:
            dict[str, Json]: The `terrain` of a world file.

        """
        chunks: dict[str, Json] = {}
        for (cx, cy), entry in sorted(self.entries.items()):
            if entry.arrays is not None:
                blocks, variants, walls = entry.arrays
                entry.saved = {
                    "blocks": _pack(self.lookup[blocks]),
                    "variants": _pack(variants),
                }
                if walls is not None:
                    # Wall ids are palette indices: `wall_palette[id - 1]`.
                    entry.saved["walls"] = _pack(walls)
                entry.arrays = None
                entry.chunk.written = (
                    entry.revision,
                    self.palette,
                    entry.saved,
                )
            chunks[f"{cx};{cy}"] = entry.saved
        result: dict[str, Json] = {"seed": self.seed}
        result["terrain_version"] = self.version
        result["palette"] = list(self.names)
        result["wall_palette"] = list(self.wall_names)
        result["generated"] = [
            f"{cx};{cy}" for cx, cy in sorted(self.generated)
        ]
        result["chunks"] = chunks
        return result


def snapshot_terrain(tilemap: TileMap) -> TerrainSnapshot | None:
    """Look at a streamed world, to save it later.

    Blocks are saved as indices into a list of names, so saves survive
    blocks being renumbered.

    Returns:
        TerrainSnapshot | None: `None` for a map without terrain.

    """
    terrain = tilemap.terrain
    if terrain is None:
        return None
    names = [block.name for block in tilemap.blocks]
    ids = {block.id: index + 1 for index, block in enumerate(tilemap.blocks)}
    lookup = np.zeros(max(ids, default=0) + 1, dtype="<u2")
    for block_id, index in ids.items():
        lookup[block_id] = index
    # What the palette maps to, so a chunk written for another one is redone.
    palette = hash(lookup.tobytes())
    entries: dict[tuple[int, int], _ChunkEntry] = {}
    for key, chunk in list(tilemap.chunks.items()):
        written = chunk.written
        if written is not None and written[:2] == (chunk.revision, palette):
            entries[key] = _ChunkEntry(chunk, chunk.revision, written[2])
        else:
            entries[key] = _ChunkEntry(
                chunk,
                chunk.revision,
                arrays=(
                    chunk.blocks.copy(),
                    chunk.variants.copy(),
                    chunk.walls.copy() if chunk.walled else None,
                ),
            )
    return TerrainSnapshot(
        seed=terrain.seed,
        version=terrain.version,
        names=names,
        wall_names=[wall.name for wall in tilemap.blocks.walls],
        lookup=lookup,
        palette=palette,
        generated=list(tilemap.generated),
        entries=entries,
    )


def terrain_to_json(tilemap: TileMap) -> dict[str, Json] | None:
    """Encode a streamed world: its seed and every chunk made so far.

    Returns:
        dict[str, Json] | None: `None` for a map without terrain.

    """
    snapshot = snapshot_terrain(tilemap)
    return None if snapshot is None else snapshot.pack()


def _block_lookup(
    palette: list[Json], blocks: BlockRegistry, renames: Mapping[str, str]
) -> np.ndarray:
    """Map the palette indices of a save to block ids.

    Returns:
        np.ndarray: The id of each palette entry, shifted by one so that
        index 0 stays air; names the game no longer has are air. Old
        names and aliases work like in a map file.

    """
    ids = [0]
    unknown: list[str] = []
    for name in palette:
        try:
            ids.append(blocks.id_of(renames.get(str(name), str(name))))
        except KeyError:
            ids.append(0)
            unknown.append(str(name))
    if unknown:
        LOGGER.warning("Blocks this game lacks became air: %s", unknown)
    return np.array(ids, dtype=np.uint16)


def _wall_lookup(palette: Json, blocks: BlockRegistry) -> np.ndarray:
    """Map the wall palette indices of a save to wall ids.

    Returns:
        np.ndarray: The id of each palette entry, shifted by one so that
        index 0 stays no wall; walls the game lacks are no wall. Saves
        before walls have no palette.

    """
    saved = palette if isinstance(palette, list) else []
    known = {wall.name: wall.id for wall in blocks.walls}
    if lost := [str(name) for name in saved if str(name) not in known]:
        LOGGER.warning("Walls this game lacks were taken down: %s", lost)
    return np.array(
        [0, *(known.get(str(name), 0) for name in saved)], dtype=np.uint8
    )


def terrain_from_json(
    data: Json,
    blocks: BlockRegistry,
    renames: Mapping[str, str] | None = None,
) -> TileMap:
    """Rebuild a streamed world.

    `renames` maps names saved by older versions to current ones.

    Returns:
        TileMap: The map, with its terrain ready to make more.

    Raises:
        ParseError: The data does not describe a streamed world.

    """
    if (
        not isinstance(data, dict)
        or not isinstance(seed := data.get("seed"), int)
        or not isinstance(palette := data.get("palette"), list)
        or not isinstance(chunks := data.get("chunks"), dict)
        or not isinstance(generated := data.get("generated"), list)
    ):
        msg = "Invalid terrain data"
        raise ParseError(msg)
    lookup = _block_lookup(palette, blocks, renames or {})
    wall_lookup = _wall_lookup(data.get("wall_palette"), blocks)
    tilemap = TileMap(blocks)
    version = data.get("terrain_version", 1)  # Saves before biomes say none.
    tilemap.terrain = Terrain(
        blocks, seed, version=version if isinstance(version, int) else 1
    )
    tilemap.generated = {_parse_key(str(key)) for key in generated}
    for key, packed in chunks.items():
        if not isinstance(packed, dict):
            msg = f"Invalid chunk {key!r}"
            raise ParseError(msg)
        indices = _unpack(str(packed.get("blocks")), "<u2")
        if indices.size and int(indices.max()) >= len(lookup):
            msg = f"Chunk {key!r} has unknown blocks"
            raise ParseError(msg)
        ids = lookup[indices]
        filled = int(np.count_nonzero(ids))
        walls = None
        if "walls" in packed:  # Saves before walls have none.
            saved = _unpack(str(packed["walls"]), "u1")
            if int(saved.max()) >= len(wall_lookup):
                msg = f"Chunk {key!r} has unknown walls"
                raise ParseError(msg)
            walls = wall_lookup[saved]
            if not walls.any():
                walls = None
        if filled or walls is not None:
            chunk = Chunk(
                ids, _unpack(str(packed.get("variants")), "u1"), filled
            )
            if walls is not None:
                chunk.walls = walls
                chunk.count_walls()
            tilemap.chunks[_parse_key(key)] = chunk
    return tilemap


def load_tilemap(path: Path, blocks: BlockRegistry) -> TileMap:
    """Read a tilemap file.

    Returns:
        TileMap: The map.

    """
    data = json.loads(path.read_text(encoding="utf-8"))
    format_ = data.get(MAP_FORMAT_KEY) if isinstance(data, dict) else None
    return tilemap_from_json(data, blocks, renames_for(format_))


def save_tilemap(path: Path, tilemap: TileMap) -> None:
    """Write a tilemap file, creating parent directories.

    A protected map is backed up before it changes. If that fails, the map
    is left as it was.

    Raises:
        PermissionError: The map is protected and this is not development.
        BackupError: The map is protected and could not be backed up.

    """
    if is_protected(path) and not is_developing():
        raise PermissionError(errno.EACCES, READ_ONLY_REASON, str(path))
    text = json.dumps(
        {MAP_FORMAT_KEY: BLOCKS_FORMAT, **tilemap_to_json(tilemap)},
        separators=(",", ":"),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    if (
        is_protected(path)
        and path.exists()
        and path.read_bytes() != text.encode()
    ):
        try:
            backup = backup_map(path)
        except OSError as error:
            raise BackupError(
                error.errno, error.strerror, error.filename
            ) from error
        LOGGER.info("Backed up %s to %s", path.name, backup)
    path.write_text(text, encoding="utf-8")
