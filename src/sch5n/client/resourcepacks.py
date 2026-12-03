# Copyright (c) 2026 Schunche
"""Resource packs: folders and zip files that replace the game's art.

A pack mirrors the game's `assets` folder: `textures`, `sounds` and `music`
inside it replace the files of the same name. Whatever a pack leaves out
comes from the next pack down the list, and finally from the game itself.

`ResourceStack` is the layered file system the client reads its assets
through. It knows nothing about images or sound; it only finds files.
"""

from __future__ import annotations

import json
import logging
import lzma
import os
import stat
import subprocess  # ruff: ignore[suspicious-subprocess-import]
import sys
import threading
import zipfile
import zlib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

LOGGER = logging.getLogger(__name__)

META_FILE = "pack.json"
ICON_FILE = "pack.png"
FORMAT = 1
"""Version of the pack layout described in the documentation."""
ROOT_FOLDERS = ("textures", "sounds", "music", "fonts")
"""What a pack may hold; a folder with any of these is a pack."""
MAX_FILE_BYTES = 64 * 1024 * 1024
"""Larger files in a pack are ignored, so a broken or hostile archive
cannot fill the memory."""


MAX_FAULTS = 200
"""Most unusable files a stack remembers."""
JUNK = frozenset({"__MACOSX", ".DS_Store", "Thumbs.db", "desktop.ini"})
"""Names the file managers add beside the files of a pack."""
BAD_ARCHIVE = (
    OSError,
    zipfile.BadZipFile,
    NotImplementedError,
    EOFError,
    RuntimeError,
    ValueError,
    OverflowError,
    zlib.error,
    lzma.LZMAError,
)
"""What reading a zip file raises when it is damaged, cut off, encrypted or
made with a method this Python does not know."""


class PackKind(StrEnum):
    """How a pack is stored."""

    FOLDER = "folder"
    ZIP = "zip"


def clean(relative: str) -> str | None:
    """Normalise a path inside a pack.

    Returns:
        str | None: Forward slashes, nothing absolute and no `..`; `None`
        when the path leaves the pack.

    """
    parts = PurePosixPath(relative.replace("\\", "/")).parts
    if "\0" in relative or any(
        part in {"..", "/"} or ":" in part for part in parts
    ):
        return None
    return "/".join(p for p in parts if p != ".")


class Source(Protocol):
    """Somewhere files can be read from."""

    def read(self, relative: str) -> bytes | None:
        """Give the contents of a file, or `None` if it is not there."""
        ...

    def exists(self, relative: str) -> bool:
        """Whether a file is there."""
        ...

    def listdir(self, relative: str) -> list[str]:
        """Names of the files directly inside a folder, not folders."""
        ...


def _nonblocking(path: str, flags: int) -> int:
    """Open a file without waiting for a writer, if the system can.

    Returns:
        int: The file descriptor.

    """
    return os.open(path, flags | getattr(os, "O_NONBLOCK", 0))


class FolderSource:
    """Files of a folder on disk."""

    def __init__(self, root: Path) -> None:
        """Read files below `root`."""
        self.root = root

    def _file(self, relative: str) -> Path | None:
        name = clean(relative)
        if not name:
            return None
        file = self.root / name
        return file if file.is_file() else None

    def read(self, relative: str) -> bytes | None:
        """Give the contents of a file, or `None` if it is not there.

        Returns:
            bytes | None: The contents, or `None`.

        """
        name = clean(relative)
        if not name:
            return None
        file = self.root / name
        try:
            # One open for the size and the contents; the game reads
            # thousands of small textures at launch.
            # Not blocking, so that a pipe linked in as a file cannot hold
            # up the game; and only files of the disk count: a link to
            # `/dev/zero` has no size and never ends.
            with open(file, "rb", opener=_nonblocking) as handle:
                found = os.fstat(handle.fileno())
                if not stat.S_ISREG(found.st_mode):
                    return None
                if found.st_size > MAX_FILE_BYTES:
                    LOGGER.warning("%s is too large; ignored", file.name)
                    return None
                return handle.read(MAX_FILE_BYTES + 1)[:MAX_FILE_BYTES]
        except FileNotFoundError, NotADirectoryError, IsADirectoryError:
            return None
        except OSError as error:
            LOGGER.warning("Cannot read %s: %s", file.name, error)
            return None

    def exists(self, relative: str) -> bool:
        """Whether a file is there.

        Returns:
            bool: Whether the folder has the file.

        """
        return self._file(relative) is not None

    def listdir(self, relative: str) -> list[str]:
        """Names of the files directly inside a folder, not folders.

        Returns:
            list[str]: The file names, sorted; empty if it cannot be read.

        """
        name = clean(relative)
        if name is None:
            return []
        try:
            with os.scandir(self.root / name) as entries:
                return sorted(e.name for e in entries if e.is_file())
        except OSError:
            return []


class ZipSource:
    """Files of a zip archive, optionally below one top level folder."""

    def __init__(self, file: Path, prefix: str = "") -> None:
        """Read files of the archive `file` below `prefix`."""
        self.file = file
        self.prefix = prefix
        self._lock = threading.Lock()
        self._zip: zipfile.ZipFile | None = None
        self._entries: dict[str, zipfile.ZipInfo] = {}
        self._folders: dict[str, list[str]] = {}
        with zipfile.ZipFile(file) as archive:
            for info in archive.infolist():
                self._add(info)

    def _add(self, info: zipfile.ZipInfo) -> None:
        if info.is_dir():
            return
        name = clean(info.filename)
        if not name or not name.startswith(self.prefix):
            return
        name = name.removeprefix(self.prefix)
        self._entries[name] = info
        folder, _, leaf = name.rpartition("/")
        self._folders.setdefault(folder, []).append(leaf)

    def _info(self, relative: str) -> zipfile.ZipInfo | None:
        name = clean(relative)
        return None if name is None else self._entries.get(name)

    def read(self, relative: str) -> bytes | None:
        """Give the contents of a file, or `None` if it is not there.

        Returns:
            bytes | None: The contents, or `None`.

        """
        info = self._info(relative)
        if info is None:
            return None
        if info.file_size > MAX_FILE_BYTES:
            LOGGER.warning("%s is too large; ignored", info.filename)
            return None
        with self._lock:
            try:
                if self._zip is None:
                    self._zip = zipfile.ZipFile(self.file)
                return self._zip.read(info)
            except BAD_ARCHIVE as error:
                LOGGER.warning("Cannot read %s: %s", info.filename, error)
                return None

    def exists(self, relative: str) -> bool:
        """Whether a file is there.

        Returns:
            bool: Whether the archive has the file.

        """
        return self._info(relative) is not None

    def listdir(self, relative: str) -> list[str]:
        """Names of the files directly inside a folder, not folders.

        Returns:
            list[str]: The file names, sorted.

        """
        name = clean(relative)
        if name is None:
            return []
        return sorted(self._folders.get(name, ()))

    def close(self) -> None:
        """Let go of the archive, so it can be changed or deleted."""
        with self._lock:
            if self._zip is not None:
                self._zip.close()
                self._zip = None


@dataclass(frozen=True, slots=True)
class PackInfo:
    """What is known of a pack without loading it."""

    id: str
    """The name of its file or folder; what the settings remember."""
    path: Path
    kind: PackKind
    name: str
    description: str = ""
    format: int = FORMAT
    problem: str = ""
    """Why the pack cannot be used, empty when it can."""
    warning: str = ""
    """Something wrong that does not stop the pack from being used, like a
    `pack.json` that cannot be read."""

    @property
    def usable(self) -> bool:
        """Whether the pack can be turned on."""
        return not self.problem


def _has_content(source: Source) -> bool:
    return any(
        source.listdir(folder) or _has_folder(source, folder)
        for folder in ROOT_FOLDERS
    ) or source.exists(META_FILE)


def _has_folder(source: Source, folder: str) -> bool:
    """Whether a folder of the pack holds anything, at any depth.

    Returns:
        bool: Whether the folder holds a file.

    """
    if isinstance(source, FolderSource):
        return (source.root / folder).is_dir()
    if isinstance(source, ZipSource):
        return any(name.startswith(f"{folder}/") for name in source._entries)  # ruff: ignore[private-member-access]
    return False


def _single_folder(names: Iterable[str]) -> str | None:
    """Find the one top level folder everything lies in, if there is one.

    Returns:
        str | None: The folder's name, or `None`.

    """
    # What macOS adds to a zip or a folder is not part of the pack.
    names = [
        name
        for name in names
        if name.split("/", 1)[0] not in JUNK and not name.startswith("._")
    ]
    tops = {name.split("/", 1)[0] for name in names if "/" in name}
    loose = [name for name in names if "/" not in name]
    if len(tops) == 1 and not loose:
        return tops.pop()
    return None


def _fallback_name(path: Path, kind: PackKind) -> str:
    """Name a pack that gives none: its file name without `.zip`.

    A folder keeps its whole name: the part after a dot ("Faithful 1.5")
    is no extension.

    Returns:
        str: The name to list it under.

    """
    return path.stem if kind is PackKind.ZIP else path.name


def open_pack(path: Path) -> tuple[Source, PackInfo]:
    """Open a folder or zip file as a pack.

    A pack that was zipped or unpacked with an extra folder around it,
    like the downloads of code hosting sites, is found all the same.

    Returns:
        tuple[Source, PackInfo]: Where its files are, and what it is. A
        pack that is no good still gives its info, with `problem` set.

    """
    kind = PackKind.ZIP if path.is_file() else PackKind.FOLDER
    pack_id = path.name
    try:
        source = _open_source(path, kind)
    except BAD_ARCHIVE as error:
        info = PackInfo(
            pack_id,
            path,
            kind,
            _fallback_name(path, kind),
            problem=f"Cannot open: {error}",
        )
        return FolderSource(path), info
    if not _has_content(source):
        info = PackInfo(
            pack_id,
            path,
            kind,
            _fallback_name(path, kind),
            problem="No textures, sounds, music or fonts folder inside",
        )
        return source, info
    return source, _read_info(path, kind, source)


def _open_source(path: Path, kind: PackKind) -> Source:
    if kind is PackKind.FOLDER:
        source: Source = FolderSource(path)
        if not _has_content(source):
            inner = _single_folder(
                entry.name + "/x" for entry in path.iterdir() if entry.is_dir()
            )
            files = [
                entry
                for entry in path.iterdir()
                if entry.is_file() and entry.name not in JUNK
            ]
            if inner is not None and not files:
                source = FolderSource(path / inner)
        return source
    archive = ZipSource(path)
    if not _has_content(archive):
        inner = _single_folder(archive._entries)  # ruff: ignore[private-member-access]
        if inner is not None:
            archive = ZipSource(path, f"{inner}/")
    return archive


def _parse_meta(raw: bytes) -> tuple[str, str, int]:
    """Read the name, description and format out of `pack.json`.

    Returns:
        tuple[str, str, int]: Name (empty if it has none), description and
        format. Anything of the wrong kind counts as missing.

    Raises:
        TypeError: The file is not a JSON object.

    """
    meta = json.loads(raw)
    if not isinstance(meta, dict):
        msg = "pack.json is not an object"
        raise TypeError(msg)
    # Keys of the wrong kind are skipped one by one: a bad `format` must not
    # cost the pack its name.
    found = meta.get("name")
    text = meta.get("description")
    version = meta.get("format", FORMAT)
    return (
        " ".join(found.split())[:64] if isinstance(found, str) else "",
        " ".join(text.split())[:200] if isinstance(text, str) else "",
        version if type(version) is int else FORMAT,
    )


def _read_info(path: Path, kind: PackKind, source: Source) -> PackInfo:
    name, description, version, warning = (
        _fallback_name(path, kind),
        "",
        FORMAT,
        "",
    )
    raw = source.read(META_FILE)
    if raw is not None:
        try:
            found, description, version = _parse_meta(raw)
        except (ValueError, TypeError, OverflowError, RecursionError) as error:
            LOGGER.warning("%s: bad %s: %s", path.name, META_FILE, error)
            warning = f"Cannot read {META_FILE}: {error}"
        else:
            name = found or name
    if version > FORMAT:
        LOGGER.warning(
            "%s is made for a newer game (format %s)", path.name, version
        )
        warning = "Made for a newer version of the game"
    return PackInfo(
        path.name, path, kind, name, description, version, "", warning
    )


def discover(folder: Path) -> list[PackInfo]:
    """List the packs in a folder: sub folders and `.zip` files.

    Returns:
        list[PackInfo]: Every pack, by name. Empty if the folder is missing.

    """
    try:
        entries = sorted(folder.iterdir(), key=lambda p: p.name.casefold())
    except OSError:
        return []
    found = []
    for entry in entries:
        if entry.name.startswith("."):
            continue
        if entry.is_dir() or entry.suffix.lower() == ".zip":
            source, info = open_pack(entry)
            close = getattr(source, "close", None)
            if close is not None:
                close()
            found.append(info)
    return found


def pack_name(folder: Path, pack_id: str) -> str:
    """Find the name a pack goes by, for a message about it.

    Returns:
        str: The name in its `pack.json`, else the file or folder's name.

    """
    path = folder / pack_id
    if clean(pack_id) != pack_id or "/" in pack_id or not path.exists():
        return pack_id
    source, info = open_pack(path)
    close = getattr(source, "close", None)
    if close is not None:
        close()
    return info.name


def pack_icon(info: PackInfo) -> bytes | None:
    """Read the picture a pack shows in the list.

    Returns:
        bytes | None: PNG data, if the pack has an icon.

    """
    source, _ = open_pack(info.path)
    try:
        return source.read(ICON_FILE)
    finally:
        close = getattr(source, "close", None)
        if close is not None:
            close()


class ResourceStack:
    """Files looked up through packs in priority order, then the game."""

    def __init__(
        self,
        base: Path,
        packs: Sequence[tuple[PackInfo, Source]] = (),
    ) -> None:
        """Create a stack.

        `packs` are listed from the most to the least important; `base`
        is the game's own `assets` folder, last of all.
        """
        self.base = FolderSource(base)
        self.packs = tuple(packs)
        self.layers: tuple[tuple[str, Source], ...] = (
            *((info.id, source) for info, source in packs),
            ("", self.base),
        )
        self.faults: dict[tuple[str, str], str] = {}
        """Files of packs that could not be used, so the game's own were:
        (pack id, file) to the reason."""

    def report(self, pack_id: str, relative: str, error: object) -> None:
        """Note that a pack's file could not be used.

        The first reason for each file is kept, and the log gets it once.
        """
        key = (pack_id, relative)
        if key in self.faults or len(self.faults) >= MAX_FAULTS:
            return
        reason = " ".join(str(error).split())[:120] or type(error).__name__
        self.faults[key] = reason
        LOGGER.warning("%s: cannot use %s: %s", pack_id, relative, reason)

    @classmethod
    def plain(cls, base: Path) -> ResourceStack:
        """Make a stack of the game's own files only.

        Returns:
            ResourceStack: A stack without packs.

        """
        return cls(base)

    @property
    def pack_ids(self) -> tuple[str, ...]:
        """Ids of the packs in use, most important first."""
        return tuple(info.id for info, _ in self.packs)

    def read(self, relative: str) -> bytes | None:
        """Read a file from the first layer that has it.

        Returns:
            bytes | None: The contents, or `None` if no layer has it.

        """
        for _, source in self.layers:
            data = source.read(relative)
            if data is not None:
                return data
        return None

    def exists(self, relative: str) -> bool:
        """Whether any layer has a file.

        Returns:
            bool: Whether some layer has the file.

        """
        return any(source.exists(relative) for _, source in self.layers)

    def origin(self, relative: str) -> str | None:
        """Tell which layer a file comes from.

        Returns:
            str | None: The pack's id, an empty string for the game, or
            `None` when there is no such file.

        """
        for pack_id, source in self.layers:
            if source.exists(relative):
                return pack_id
        return None

    def names(self, folder: str, suffix: str = "") -> list[str]:
        """Names of the files in a folder, over every layer.

        Returns:
            list[str]: Each name once, sorted.

        """
        found = {
            name
            for _, source in self.layers
            for name in source.listdir(folder)
            if name.lower().endswith(suffix)
        }
        return sorted(found)

    def close(self) -> None:
        """Let go of every archive."""
        for _, source in self.layers:
            close = getattr(source, "close", None)
            if close is not None:
                close()


def open_stack(
    base: Path, packs_dir: Path, ids: Sequence[str]
) -> ResourceStack:
    """Open the packs the settings list.

    A pack that is gone or broken is left out, with a note in the log.

    Returns:
        ResourceStack: The packs found, in the order given, over `base`.

    """
    opened: list[tuple[PackInfo, Source]] = []
    for pack_id in dict.fromkeys(ids):
        path = packs_dir / pack_id
        if clean(pack_id) != pack_id or "/" in pack_id or not path.exists():
            LOGGER.warning("Resource pack %r is missing; skipped", pack_id)
            continue
        source, info = open_pack(path)
        if not info.usable:
            LOGGER.warning("Resource pack %r: %s", pack_id, info.problem)
            close = getattr(source, "close", None)
            if close is not None:
                close()
            continue
        opened.append((info, source))
    return ResourceStack(base, opened)


def _show_in_file_manager(folder: Path) -> None:
    """Start the system's file manager on a folder."""
    if sys.platform == "win32":
        os.startfile(folder)  # ruff: ignore[start-process-with-no-shell]
    else:
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([opener, str(folder)])  # ruff: ignore[subprocess-without-shell-equals-true]


def open_folder(folder: Path) -> bool:
    """Show a folder in the system's file manager, making it if needed.

    Returns:
        bool: Whether a file manager was started.

    """
    try:
        folder.mkdir(parents=True, exist_ok=True)
        _show_in_file_manager(folder)
    except OSError as error:
        LOGGER.info("Cannot open %s: %s", folder.name, error)
        return False
    return True
