# Copyright (c) 2026 Schunche
"""Saved worlds: the blocks of a world and the inventories of its players.

A world file is JSON: `{"format": 1, "name": ..., "map": ...,
"inventories": {player name: inventory}}`, where `map` uses the map file
format of `sch5n.world.io`. Worlds live in the user's data directory,
apart from the maps that come with the game.
"""

from __future__ import annotations

import glob
import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, TypeGuard, cast

from sch5n.error.exceptions import ParseError
from sch5n.game.chat import sanitize
from sch5n.game.config import Difficulty, GameMode
from sch5n.game.effects import EffectKind
from sch5n.game.inventory import (
    ARMOR_PARTS,
    CRAFTING_SIDE,
    MAX_CRAFTING_SIDE,
    Inventory,
    ItemStack,
)
from sch5n.game.mobs import PetState
from sch5n.game.smelting import Furnace
from sch5n.game.vitals import MAX_HEALTH, MAX_HUNGER
from sch5n.game.worldmap import (
    MAX_COORDINATE,
    Explored,
    waypoints_from_json,
    waypoints_to_json,
)
from sch5n.log.logger import LOGGER
from sch5n.utility.files import (
    BACKUP_SUFFIX,
    DAMAGED_SUFFIX,
    set_aside,
    temporary_files,
    write_atomic,
)
from sch5n.utility.path import user_dirs
from sch5n.world.bans import bans_path
from sch5n.world.chatlog import chat_log_path
from sch5n.world.io import (
    BLOCKS_FORMAT,
    renames_for,
    snapshot_terrain,
    terrain_from_json,
    tilemap_from_json,
    tilemap_to_json,
)

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content, ItemRegistry
    from sch5n.game.inventory import Slot
    from sch5n.vendor.json import Json
    from sch5n.world.io import TerrainSnapshot
    from sch5n.world.tilemap import TileMap

WORLD_FORMAT = 1
SUFFIX = ".world.json"
FAVORITES_FILE = "favorites.json"
MAX_NAME_LENGTH = 40
TILE_FIELDS = 2
"""Numbers that make a saved tile: column and row."""
RENAMED_ACHIEVEMENTS = {
    "getting_wood": "first_log",
    "stone_age": "rock_collector",
    "hot_stuff": "fired_up",
    "suit_up": "well_dressed",
    "monster_hunter": "night_watch",
    "sweet_dreams": "lights_out",
    "king_of_slimes": "hats_off",
    "crown_toppled": "hats_off",
}
"""Achievements saved under an old id, by the id they have now."""
_UNSAFE = re.compile(r"[^\w\- ]+")
_DEVICE_NAMES = frozenset({
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(
        f"{device}{number}"
        for device in ("COM", "LPT")
        for number in "123456789¹²³"
    ),
})
"""Names Windows keeps for devices: a file of this name, with any extension,
cannot be made there."""


class DamagedWorldError(ParseError):
    """A world file is cut off or garbled, not just of another version."""


class NewerWorldError(ParseError):
    """A world file was written by a newer version of the game."""


def user_worlds_dir() -> Path:
    """Where the user's worlds are saved.

    Returns:
        Path: A directory in the per-user data directory.

    """
    return user_dirs().data / "worlds"


def clean_name(name: str) -> str:
    """Make a world name presentable: single spaces, limited length.

    Control and invisible characters go (a world file may be edited by
    hand); emoji and other scripts stay.

    Returns:
        str: The name, "World" if nothing is left.

    """
    return sanitize(name, MAX_NAME_LENGTH) or "World"


def world_path(directory: Path, name: str) -> Path:
    """File of a world, named after it.

    Only letters, digits, hyphens and spaces are kept, so a name cannot name
    a folder, a dot name or a file that ends in a dot or a space. A name
    that Windows keeps for a device ("CON", "nul", "COM1") gets an
    underscore in front of it.

    Returns:
        Path: The file, in `directory`.

    """
    stem = _UNSAFE.sub("", clean_name(name)).strip() or "world"
    if stem.upper() in _DEVICE_NAMES:
        stem = f"_{stem}"
    return directory / f"{stem}{SUFFIX}"


def unique_name(directory: Path, wanted: str) -> str:
    """Find a world name whose file does not exist yet.

    Returns:
        str: `wanted`, or `wanted` with a number.

    """
    base = clean_name(wanted)
    name, number = base, 2
    while world_path(directory, name).exists():
        name = f"{base} {number}"
        number += 1
    return name


@dataclass(frozen=True, slots=True)
class WorldInfo:
    """A saved world, for listing."""

    name: str
    path: Path
    modified: float
    """Last save, as a timestamp."""
    favorite: bool = False
    mode: GameMode = GameMode.SURVIVAL
    difficulty: Difficulty = Difficulty.NORMAL
    cheats: bool = False
    damaged: bool = False
    """Whether the file could not be read. It is listed all the same, so the
    world does not seem to have vanished, and can be deleted."""


def _difficulty_from_json(value: Json) -> Difficulty:
    """Read a saved difficulty; worlds saved without one are normal.

    Returns:
        Difficulty: The difficulty; normal if it is missing or unknown.

    """
    try:
        return Difficulty(value)
    except ValueError:
        return Difficulty.NORMAL


def _mode_from_json(value: Json) -> GameMode:
    """Read a saved game mode; worlds saved without one are survival.

    Returns:
        GameMode: The mode; survival if it is missing or unknown.

    """
    try:
        return GameMode(value)
    except ValueError:
        return GameMode.SURVIVAL


def _read_favorites(directory: Path) -> set[str]:
    try:
        data = json.loads(
            (directory / FAVORITES_FILE).read_text(encoding="utf-8-sig")
        )
    except OSError, ValueError, RecursionError:
        return set()
    if not isinstance(data, list):
        return set()
    return {entry for entry in data if isinstance(entry, str)}


def _favorites_to_change(directory: Path) -> set[str] | None:
    """Read the favorites before a change is written over them.

    A file that is broken (not a list, not JSON) is set aside as
    `favorites.json.bad` first, so the change does not erase what was in it.

    Returns:
        set[str] | None: The favorites; `None` if the file exists but
        cannot be read now, so it must not be written over.

    """
    file = directory / FAVORITES_FILE
    try:
        data = json.loads(file.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return set()
    except OSError as error:
        LOGGER.warning("Could not read %s: %s", file, error)
        return None
    except ValueError, RecursionError:
        LOGGER.warning("The favorites in %s are broken", file)
        set_aside(file)
        return set()
    if not isinstance(data, list):
        LOGGER.warning("The favorites in %s are not a list", file)
        set_aside(file)
        return set()
    return {entry for entry in data if isinstance(entry, str)}


def set_favorite(path: Path, *, favorite: bool) -> bool:
    """Mark a world as a favorite, or not.

    Favorites are kept beside the worlds, so saving a world never
    changes them. A favorites file that is broken is kept as
    `favorites.json.bad`; one that cannot be read at the moment is left
    alone and nothing changes.

    Returns:
        bool: False if nothing changed because the favorites cannot be
        read; an `OSError` means they cannot be written.

    """
    directory = path.parent
    names = _favorites_to_change(directory)
    if names is None:
        return False
    if favorite:
        names.add(path.name)
    else:
        names.discard(path.name)
    write_atomic(directory / FAVORITES_FILE, json.dumps(sorted(names)))
    return True


def delete_world(path: Path) -> None:
    """Delete a world file. Favorites are protected.

    Raises:
        PermissionError: The world is a favorite. Unfavorite it first.

    """
    if path.name in _read_favorites(path.parent):
        msg = f"{path.name} is a favorite"
        raise PermissionError(msg)
    path.unlink(missing_ok=True)
    # What a save or a failed read leaves beside it: the backup, the files
    # being written, and the unreadable copies set aside.
    for name in (BACKUP_SUFFIX, BACKUP_SUFFIX + ".new"):
        path.with_name(path.name + name).unlink(missing_ok=True)
    for stray in temporary_files(path):
        stray.unlink(missing_ok=True)
    for owner in (path, bans_path(path)):
        for stray in path.parent.glob(
            f"{glob.escape(owner.name)}{DAMAGED_SUFFIX}*"
        ):
            stray.unlink(missing_ok=True)
    chat_log_path(path).unlink(missing_ok=True)
    bans_path(path).unlink(missing_ok=True)
    bans_path(path).with_suffix(".tmp").unlink(missing_ok=True)
    LOGGER.info("Deleted world %s", path)


def list_worlds(directory: Path) -> list[WorldInfo]:
    """List the saved worlds: favorites first, then most recently played.

    Returns:
        list[WorldInfo]: The worlds. A file that cannot be read is listed
        as damaged, under its file name, unless it is a stray file.

    """
    worlds: list[WorldInfo] = []
    if not directory.is_dir():
        return worlds
    favorites = _read_favorites(directory)
    for file in directory.glob(f"*{SUFFIX}"):
        info = _world_info(file, file.name in favorites)
        if info is not None:
            worlds.append(info)
    # Worlds saved at the same moment keep a fixed order, by name, not the
    # one the folder happens to list them in.
    return sorted(
        worlds,
        key=lambda w: (
            not w.favorite,
            w.damaged,
            -w.modified,
            w.name.casefold(),
            w.path.name,
        ),
    )


@dataclass(frozen=True, slots=True)
class _Header:
    """What the list shows of a world file."""

    name: str | None
    """`None` for a file that holds JSON but no world with a name."""
    mode: GameMode = GameMode.SURVIVAL
    difficulty: Difficulty = Difficulty.NORMAL
    cheats: bool = False
    damaged: bool = False


_HEADERS: dict[Path, tuple[tuple[int, int, int], _Header]] = {}
"""What listing read of each world file, with how the file looked (modified
time in ns, size, inode), kept while the file stays as it was, so opening
the menu does not parse every big world again."""
MAX_CACHED_HEADERS = 512


def _read_header(file: Path) -> _Header | None:
    """Read the world file for the list.

    Returns:
        _Header | None: What it holds; `None` if it cannot be opened now
        (which may pass).

    """
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        name = data["name"]
    except OSError:
        return None
    except ValueError, KeyError, TypeError, RecursionError:
        return _Header(None, damaged=True)
    if not isinstance(name, str):
        return _Header(None)
    return _Header(
        # Edited by hand it may be empty, huge or hold control characters.
        clean_name(name),
        _mode_from_json(data.get("mode")),
        _difficulty_from_json(data.get("difficulty")),
        data.get("cheats") is True,
    )


def _world_info(file: Path, favorite: bool) -> WorldInfo | None:  # ruff: ignore[boolean-type-hint-positional-argument]
    """Describe a world file for the list.

    A file is read again only when its time, size or inode changed.

    Returns:
        WorldInfo | None: The world; damaged if it could not be read,
        `None` if there is not even a file.

    """
    try:
        status = file.stat()
    except OSError:
        return None
    stamp = (status.st_mtime_ns, status.st_size, status.st_ino)
    cached = _HEADERS.get(file)
    if cached is not None and cached[0] == stamp:
        header = cached[1]
    else:
        read = _read_header(file)
        if read is None:
            # Not kept: a file that cannot be opened now may open later.
            header = _Header(None, damaged=True)
        else:
            header = read
            if len(_HEADERS) >= MAX_CACHED_HEADERS:
                _HEADERS.clear()
            _HEADERS[file] = (stamp, header)
    if header.damaged:
        LOGGER.warning("Listing the unreadable world %s as damaged", file)
        return WorldInfo(
            file.name.removesuffix(SUFFIX),
            file,
            status.st_mtime,
            favorite,
            damaged=True,
        )
    if header.name is None:
        return None
    return WorldInfo(
        header.name,
        file,
        status.st_mtime,
        favorite,
        header.mode,
        header.difficulty,
        header.cheats,
    )


def inventory_to_json(inventory: Inventory) -> dict[str, Json]:
    """Encode an inventory.

    Returns:
        dict[str, Json]: Slots and crafting grid as `[item, amount]` or
        `null`, the selected hotbar slot and, if any, the ids of the
        unlocked achievements.

    """
    data: dict[str, Json] = {
        "selected": inventory.selected,
        "slots": [_slot_to_json(slot) for slot in inventory],
        "crafting": [_slot_to_json(slot) for slot in inventory.crafting],
        "armor": [_slot_to_json(slot) for slot in inventory.armor],
        "home": None if inventory.home is None else list(inventory.home),
        "health": inventory.vitals.health,
        "hunger": inventory.vitals.hunger,
        "effects": [
            [effect.kind.value, effect.ticks, effect.strength]
            for effect in inventory.vitals.effects
        ],
    }
    if inventory.cursor is not None:
        data["cursor"] = _slot_to_json(inventory.cursor)
    if inventory.achievements:
        data["achievements"] = [*sorted(inventory.achievements)]
    data["seen"] = [*sorted(inventory.seen)]
    if inventory.death is not None:
        data["death"] = list(inventory.death)
    if inventory.waypoints:
        data["waypoints"] = waypoints_to_json(inventory.waypoints)
    if inventory.explored:
        data["explored"] = inventory.explored.pack()
    return data


def _slot_to_json(slot: Slot) -> Json:
    if slot is None:
        return None
    if slot.wear:
        return [slot.item.name, slot.amount, slot.wear]
    return [slot.item.name, slot.amount]


def _slot_from_json(data: Json, items: ItemRegistry) -> Slot:
    """Decode a saved slot.

    Returns:
        Slot: The stack, `None` if the slot is empty, holds an item the
        game no longer has, or cannot be read (that slot alone is lost, not
        the world). A stack larger than the item allows today is kept, as
        stacks once held more.

    """
    match data:
        case None:
            return None
        case [str(name), int(amount), int(wear)] if amount > 0 and wear >= 0:
            pass
        case [str(name), int(amount)] if amount > 0:
            wear = 0
        case _:
            LOGGER.warning("Dropping unreadable slot %r", data)
            return None
    if name not in items:
        LOGGER.warning("Dropping unknown item %r", name)
        return None
    return ItemStack(items[name], amount, wear)


def _restore_map(inventory: Inventory, data: dict[str, Json]) -> None:
    """Put back the death point, waypoints and explored land of a player.

    Unreadable parts are dropped: the player just sees less of the map.
    """
    match data.get("death"):
        case [int(dx), int(dy)]:
            inventory.death = (dx, dy)
        case _:
            pass
    inventory.waypoints = waypoints_from_json(data.get("waypoints"))
    explored = data.get("explored")
    if isinstance(explored, str):
        try:
            inventory.explored = Explored.unpack(explored)
        except ValueError:
            LOGGER.warning("Dropping an unreadable explored map")


def _restore_worn(
    inventory: Inventory, data: dict[str, Json], items: ItemRegistry
) -> None:
    """Put back the armor, bed and achievements of a saved inventory."""
    match data.get("home"):
        case [int(hx), int(hy)]:
            inventory.home = (hx, hy)
        case _:
            pass
    _restore_map(inventory, data)
    achievements = data.get("achievements")
    if isinstance(achievements, list):
        inventory.achievements = {
            RENAMED_ACHIEVEMENTS.get(entry, entry)
            for entry in achievements
            if isinstance(entry, str)
        }
    seen = data.get("seen")
    if isinstance(seen, list):
        inventory.seen = {entry for entry in seen if isinstance(entry, str)}
    else:
        # Saves from before the game kept what a player had held show the
        # whole recipe book, as it always was.
        inventory.seen = {item.name for item in items}
    armor = data.get("armor", [])
    if isinstance(armor, list):
        for index, slot in enumerate(armor[: len(inventory.armor)]):
            stack = _slot_from_json(slot, items)
            if stack is None or stack.item.spec.armor == ARMOR_PARTS[index]:
                inventory.armor[index] = stack
            else:
                # An item that is not armor of that kind any more goes into
                # the bag instead of being lost.
                inventory.add(stack)


def _restore_effects(inventory: Inventory, data: dict[str, Json]) -> None:
    """Put back the status effects of a saved player; odd ones are skipped."""
    saved = data.get("effects", [])
    if not isinstance(saved, list):
        return
    kinds = {kind.value: kind for kind in EffectKind}
    for entry in saved:
        match entry:
            case [str(name), int(ticks), int(strength)] if (
                name in kinds and ticks > 0
            ):
                inventory.vitals.effects.apply(kinds[name], ticks, strength)
            case _:
                LOGGER.warning("Dropping unreadable effect %r", entry)


def inventory_from_json(
    data: Json, items: ItemRegistry, size: int
) -> Inventory:
    """Decode an inventory. Items the game no longer has are dropped.

    Returns:
        Inventory: The inventory, `size` slots big.

    Raises:
        ParseError: The data is not an inventory.

    """
    slots = data.get("slots") if isinstance(data, dict) else None
    if not isinstance(data, dict) or not isinstance(slots, list):
        msg = "An inventory needs a list of slots"
        raise ParseError(msg)
    crafting = data.get("crafting", [])
    if not isinstance(crafting, list):
        msg = "The crafting grid must be a list of slots"
        raise ParseError(msg)
    inventory = Inventory(size)
    for index, slot in enumerate(slots[:size]):
        inventory.slots[index] = _slot_from_json(slot, items)
    if len(crafting) > CRAFTING_SIDE**2:
        inventory.resize_crafting(MAX_CRAFTING_SIDE)
    for index, slot in enumerate(crafting[: len(inventory.crafting)]):
        inventory.crafting[index] = _slot_from_json(slot, items)
    inventory.cursor = _slot_from_json(data.get("cursor"), items)
    _restore_worn(inventory, data, items)
    selected = data.get("selected", 0)
    inventory.select(selected if isinstance(selected, int) else 0)
    health, hunger = data.get("health"), data.get("hunger")
    if isinstance(health, int) and isinstance(hunger, int):
        inventory.vitals.health = min(max(health, 1), MAX_HEALTH)
        inventory.vitals.hunger = min(max(hunger, 0), MAX_HUNGER)
    _restore_effects(inventory, data)
    return inventory


@dataclass(slots=True)
class World:
    """A loaded world."""

    name: str
    tilemap: TileMap
    inventories: dict[str, Inventory]
    """Inventories of the players who played here, by name."""
    owner: str | None = None
    """The player whose single player world it is, if any."""
    chests: dict[tuple[int, int], Inventory] = field(default_factory=dict)
    """Contents of the storage blocks, by tile."""
    clock: int = 0
    """Ticks the day and night had counted when it was saved."""
    slime_kills: int = 0
    """Slimes killed since the Slime Baron last came."""
    boss_day: int = -1
    """The day whose night the Slime Baron last came in."""
    boss_counts: dict[str, int] = field(default_factory=dict)
    """Kills towards the coming of each later boss, by boss name."""
    furnaces: dict[tuple[int, int], Furnace] = field(default_factory=dict)
    """Fuel left and progress of each furnace that was working."""
    pets: list[PetState] = field(default_factory=list)
    """Tamed wolves: position and health of each."""
    signs: dict[tuple[int, int], str] = field(default_factory=dict)
    """Text written on the sign blocks, by tile."""
    rally: tuple[int, int] | None = None
    """Tile of the rally banner players gather at, if one was set."""
    friends_open: bool = True
    """Whether Steam friends may join while it is hosted, as the host
    last chose."""
    mode: GameMode = GameMode.SURVIVAL
    """How the world is played, chosen when it was made."""
    difficulty: Difficulty = Difficulty.NORMAL
    """How hard the creatures and hunger are, as the host last set it."""
    cheats: bool = False
    """Whether the host may use cheat commands, chosen when it was made."""
    recovered: bool = False
    """Whether the world file was damaged and the save before it was read."""

    def play_mode(self, override: GameMode) -> GameMode:
        """Tell the mode to play in, with the command line's say.

        Returns:
            GameMode: `override` unless it is the plain survival default,
            else the world's own mode.

        """
        return self.mode if override is GameMode.SURVIVAL else override

    def hand_over(self, player: str) -> None:
        """Make `player` the owner, taking over the owner's inventory.

        The owner may have renamed itself since the world was saved; its
        inventory follows it, unless the new name already has one.
        """
        old = self.owner
        if (
            old is not None
            and old != player
            and player not in self.inventories
        ):
            inventory = self.inventories.pop(old, None)
            if inventory is not None:
                self.inventories[player] = inventory
        self.owner = player


@dataclass(slots=True)
class WorldSnapshot:
    """A world as it was when `snapshot_world` looked at it.

    Everything that the game keeps changing is copied by then; `write`
    does the slow part (compressing, writing, waiting for the disk) and
    may run on another thread while the game goes on.
    """

    name: str
    data: dict[str, Json]
    terrain: TerrainSnapshot | None = None

    def write(self, path: Path) -> None:
        """Write the snapshot as a world file; a crash leaves the old whole.

        The save before stays beside it (`.bak`), for when this one turns
        out to be damaged: `load_world` falls back to it. A file that
        cannot be written raises `OSError`, with the old one as it was.
        """
        data = self.data
        if self.terrain is not None:
            data = {**data, "terrain": self.terrain.pack()}
        write_atomic(path, json.dumps(data, indent=1), backup=True)
        LOGGER.info("Saved world %r to %s", self.name, path)


def snapshot_world(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    name: str,
    tilemap: TileMap,
    inventories: dict[str, Inventory],
    owner: str | None = None,
    chests: dict[tuple[int, int], Inventory] | None = None,
    clock: int = 0,
    slime_kills: int = 0,
    boss_day: int = -1,
    pets: list[PetState] | None = None,
    signs: dict[tuple[int, int], str] | None = None,
    rally: tuple[int, int] | None = None,
    *,
    friends_open: bool = True,
    mode: GameMode = GameMode.SURVIVAL,
    difficulty: Difficulty = Difficulty.NORMAL,
    cheats: bool = False,
    boss_counts: dict[str, int] | None = None,
    furnaces: dict[tuple[int, int], Furnace] | None = None,
) -> WorldSnapshot:
    """Copy a world as a world file will have it, quickly.

    The arguments are those of `save_world`. Call it on the thread that
    changes the world; the result is the only thing another thread needs.

    Returns:
        WorldSnapshot: The world, to `write` when it suits.

    """
    data: dict[str, Json] = {
        "format": WORLD_FORMAT,
        "blocks_format": BLOCKS_FORMAT,
        "name": clean_name(name),
        "owner": owner,
        "clock": clock,
        "slime_kills": slime_kills,
        "boss_day": boss_day,
        "boss_counts": dict(boss_counts or {}),
        "furnaces": {
            f"{x};{y}": asdict(fire)
            for (x, y), fire in (furnaces or {}).items()
        },
        "pets": [asdict(pet) for pet in pets or []],
        "signs": {f"{x};{y}": text for (x, y), text in (signs or {}).items()},
        "rally": None if rally is None else list(rally),
        "friends_open": friends_open,
        "mode": mode.value,
        "difficulty": difficulty.value,
        "cheats": cheats,
        "inventories": {
            player: inventory_to_json(inventory)
            for player, inventory in inventories.items()
        },
        "chests": {
            f"{x};{y}": inventory_to_json(chest)
            for (x, y), chest in (chests or {}).items()
        },
    }
    terrain = snapshot_terrain(tilemap)
    # The terrain is added when writing, after the map it replaces by one
    # that holds nothing.
    data["map"] = (
        {}
        if terrain is not None
        else cast("dict[str, Json]", tilemap_to_json(tilemap))
    )
    return WorldSnapshot(name, data, terrain)


def save_world(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
    path: Path,
    name: str,
    tilemap: TileMap,
    inventories: dict[str, Inventory],
    owner: str | None = None,
    chests: dict[tuple[int, int], Inventory] | None = None,
    clock: int = 0,
    slime_kills: int = 0,
    boss_day: int = -1,
    pets: list[PetState] | None = None,
    signs: dict[tuple[int, int], str] | None = None,
    rally: tuple[int, int] | None = None,
    *,
    friends_open: bool = True,
    mode: GameMode = GameMode.SURVIVAL,
    difficulty: Difficulty = Difficulty.NORMAL,
    cheats: bool = False,
    boss_counts: dict[str, int] | None = None,
    furnaces: dict[tuple[int, int], Furnace] | None = None,
) -> None:
    """Write a world file. A crash while saving leaves the old file whole.

    The save before stays beside it (`.bak`), for when this one turns out
    to be damaged: `load_world` falls back to it.

    `owner` is the player whose single player world it is, if any.
    `friends_open` is whether Steam friends may join it, `mode` how it is
    played, `difficulty` how hard it is and `cheats` whether cheat commands
    work in it.
    """
    snapshot_world(
        name,
        tilemap,
        inventories,
        owner,
        chests,
        clock,
        slime_kills,
        boss_day,
        pets,
        signs,
        rally,
        friends_open=friends_open,
        mode=mode,
        difficulty=difficulty,
        cheats=cheats,
        boss_counts=boss_counts,
        furnaces=furnaces,
    ).write(path)


def describe_save_error(error: BaseException) -> str:
    """Say why a world could not be written, in a few words.

    A failed write is an `OSError` whose number the system worded ("No
    space left on device", "Permission denied"); the file's path and the
    error number around it help nobody at the screen.

    Returns:
        str: The reason, without a final period.

    """
    if isinstance(error, OSError) and error.strerror:
        return error.strerror
    return str(error) or type(error).__name__


def load_world(path: Path, content: Content) -> World:
    """Read a world file.

    A file that is cut off or garbled is replaced by the save before it
    (`.bak`) when there is one: the damaged file is set aside (`.bad`) and
    the world comes back with `recovered` set.

    Returns:
        World: The world.

    A file that is damaged with no earlier save to stand in for it raises
    `DamagedWorldError`.

    """
    try:
        return _load_world(path, content)
    except DamagedWorldError as error:
        return _recover(path, content, error)


def _recover(path: Path, content: Content, error: DamagedWorldError) -> World:
    """Read the save before a damaged one, and put it in its place.

    Returns:
        World: The world as the earlier save had it; `error` is raised
        again if there is none, or it is no good either.

    """
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if not backup.is_file():
        raise error
    try:
        world = _load_world(backup, content)
    except ParseError:
        raise error from None
    LOGGER.warning("%s; read the save before it", error)
    if set_aside(path) is not None:
        try:
            shutil.copyfile(backup, path)
        except OSError as problem:
            LOGGER.warning("Could not restore %s: %s", path.name, problem)
    world.recovered = True
    return world


def _load_world(path: Path, content: Content) -> World:
    """Read a world file as it is.

    Returns:
        World: The world.

    Raises:
        DamagedWorldError: The file is cut off, or its content is not as
            this game writes it.
        NewerWorldError: A newer version of the game wrote the file.
        ParseError: The file is not a world this game can read.

    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, RecursionError) as error:
        msg = f"{path.name} is damaged: {error}"
        raise DamagedWorldError(msg) from error
    except OSError as error:
        msg = f"Cannot read {path.name}: {error.strerror or error}"
        raise ParseError(msg) from error
    if not isinstance(data, dict) or "format" not in data:
        msg = f"{path.name} is not a world file"
        raise DamagedWorldError(msg)
    saved_as = data["format"]
    if saved_as != WORLD_FORMAT:
        if isinstance(saved_as, int) and saved_as > WORLD_FORMAT:
            msg = (
                f"{path.name} was saved by a newer version of the game; "
                "update the game to open it"
            )
            raise NewerWorldError(msg)
        msg = f"{path.name} is not a world file this game can read"
        raise DamagedWorldError(msg)
    try:
        return _world_from_json(path, data, content)
    except (
        ParseError,
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        IndexError,
        OverflowError,
    ) as error:
        msg = f"{path.name} is damaged: {type(error).__name__}: {error}"
        raise DamagedWorldError(msg) from error


def _world_from_json(
    path: Path, data: dict[str, Json], content: Content
) -> World:
    """Build a world from its file's content.

    Returns:
        World: The world.

    Raises:
        ParseError: The inventories are not an object.

    """
    inventories = data.get("inventories", {})
    if not isinstance(inventories, dict):
        msg = "Inventories must be an object"
        raise ParseError(msg)
    size = content.game.inventory.size
    renames = renames_for(data.get("blocks_format"))
    return World(
        name=clean_name(str(data.get("name", path.stem))),
        tilemap=(
            terrain_from_json(data["terrain"], content.blocks, renames)
            if "terrain" in data
            else tilemap_from_json(data.get("map"), content.blocks, renames)
        ),
        inventories={
            str(player): inventory_from_json(inventory, content.items, size)
            for player, inventory in inventories.items()
        },
        owner=owner if isinstance(owner := data.get("owner"), str) else None,
        chests=_chests_from_json(data.get("chests"), content),
        clock=clock if isinstance(clock := data.get("clock"), int) else 0,
        slime_kills=_whole(data.get("slime_kills"), 0),
        boss_day=_whole(data.get("boss_day"), -1),
        boss_counts=_counts_from_json(data.get("boss_counts")),
        furnaces=_furnaces_from_json(data.get("furnaces")),
        pets=_pets_from_json(data.get("pets")),
        signs=_signs_from_json(data.get("signs")),
        rally=_tile_from_json(data.get("rally")),
        friends_open=data.get("friends_open") is not False,
        mode=_mode_from_json(data.get("mode")),
        difficulty=_difficulty_from_json(data.get("difficulty")),
        cheats=data.get("cheats") is True,
    )


def _counts_from_json(data: Json) -> dict[str, int]:
    """Decode saved boss kill counts, leaving out anything odd.

    Returns:
        dict[str, int]: Kills by boss name.

    """
    if not isinstance(data, dict):
        return {}
    return {
        str(name): count
        for name, count in data.items()
        if isinstance(count, int)
        and not isinstance(count, bool)
        and count >= 0
    }


def _furnaces_from_json(data: Json) -> dict[tuple[int, int], Furnace]:
    """Decode saved furnace fires. Entries that cannot be read are skipped.

    Returns:
        dict[tuple[int, int], Furnace]: The fire of each furnace, by tile.

    """
    fires: dict[tuple[int, int], Furnace] = {}
    if not isinstance(data, dict):
        return fires
    for key, value in data.items():
        x, _, y = str(key).partition(";")
        if not (
            isinstance(value, dict)
            and x.lstrip("-").isdigit()
            and y.lstrip("-").isdigit()
        ):
            continue
        fire = Furnace(
            burning=max(0, _whole(value.get("burning"), 0)),
            progress=max(0, _whole(value.get("progress"), 0)),
            burn_total=max(0, _whole(value.get("burn_total"), 0)),
            total=max(0, _whole(value.get("total"), 0)),
        )
        fire.burn_total = max(fire.burn_total, fire.burning)
        fires[int(x), int(y)] = fire
    return fires


def _tile_from_json(data: Json) -> tuple[int, int] | None:
    """Decode a saved tile.

    Returns:
        tuple[int, int] | None: Column and row, `None` if there is none or
        it cannot be read.

    """
    if isinstance(data, list) and len(data) == TILE_FIELDS:
        column, row = data
        if (
            isinstance(column, int)
            and isinstance(row, int)
            and not isinstance(column, bool)
            and not isinstance(row, bool)
        ):
            return (column, row)
    return None


def _is_place(value: Json) -> TypeGuard[float]:
    """Whether a saved position is a number a creature can stand at.

    Returns:
        bool: A real number within reach of the world; not NaN, infinity
        or a size no player has walked to.

    """
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and abs(value) <= MAX_COORDINATE
    )


def _pets_from_json(data: Json) -> list[PetState]:
    """Decode saved tamed wolves. Entries that cannot be read are skipped.

    Returns:
        list[PetState]: Place, health, mood and age of each.

    """
    pets: list[PetState] = []
    if not isinstance(data, list):
        return pets
    for entry in data:
        if not isinstance(entry, dict):
            LOGGER.warning("Skipping unreadable pet %r", entry)
            continue
        x, y = entry.get("x"), entry.get("y")
        if not _is_place(x) or not _is_place(y):
            LOGGER.warning("Skipping unreadable pet %r", entry)
            continue
        pets.append(
            PetState(
                float(x),
                float(y),
                _whole(entry.get("health"), 1),
                entry.get("sitting") is True,
                _whole(entry.get("baby"), 0),
            )
        )
    return pets


def _whole(value: Json, default: int) -> int:
    """Read a saved whole number, `default` if it is missing or odd.

    Returns:
        int: The number.

    """
    return (
        value
        if isinstance(value, int) and not isinstance(value, bool)
        else default
    )


def _signs_from_json(data: Json) -> dict[tuple[int, int], str]:
    """Decode saved sign text. Entries that cannot be read are skipped.

    Returns:
        dict[tuple[int, int], str]: Text by tile.

    """
    signs: dict[tuple[int, int], str] = {}
    if not isinstance(data, dict):
        return signs
    for key, value in data.items():
        x, _, y = str(key).partition(";")
        if (
            isinstance(value, str)
            and x.lstrip("-").isdigit()
            and y.lstrip("-").isdigit()
        ):
            signs[int(x), int(y)] = value
    return signs


def _chests_from_json(
    data: Json, content: Content
) -> dict[tuple[int, int], Inventory]:
    """Decode saved storage. Entries that cannot be read are skipped.

    Returns:
        dict[tuple[int, int], Inventory]: Contents by tile.

    """
    chests: dict[tuple[int, int], Inventory] = {}
    if not isinstance(data, dict):
        return chests
    for key, value in data.items():
        x, _, y = str(key).partition(";")
        try:
            tile = (int(x), int(y))
            slots = value["slots"] if isinstance(value, dict) else None
            size = len(slots) if isinstance(slots, list) else 0
            chests[tile] = inventory_from_json(value, content.items, size)
            # Only players have held things; a chest has seen nothing.
            chests[tile].seen = set()
        except ValueError, KeyError, TypeError, ParseError:
            LOGGER.warning("Skipping unreadable chest %r", key)
    return chests
