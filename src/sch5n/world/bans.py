# Copyright (c) 2026 Schunche
"""The players banned from a world, kept in a file next to it.

The file is JSON: `{"bans": [{"name": ..., "reason": ...}]}`. Bans are by
player name, ignoring case and extra spaces. A name is no proof of who
joins, so a ban only keeps out honest players; it is not a lock.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.log.logger import LOGGER
from sch5n.utility.files import set_aside

if TYPE_CHECKING:
    from pathlib import Path


def bans_path(world_file: Path) -> Path:
    """Where the bans of a world file are kept.

    Returns:
        Path: The ban list, next to the world file.

    """
    return world_file.with_suffix(".bans.json")


def fold(name: str) -> str:
    """Reduce a name to what bans compare: one space, no case.

    Returns:
        str: The folded name.

    """
    return " ".join(name.split()).casefold()


@dataclass(frozen=True, slots=True)
class Ban:
    """A banned name and why."""

    name: str
    """The name as it was typed when banning."""
    reason: str = ""


class BanList:
    """Banned names, saved to `path` whenever they change."""

    def __init__(self, path: Path | None = None) -> None:
        """Read the bans in `path`, if it exists.

        An unreadable file is logged and treated as empty; it is set aside
        as `.bad` so the next ban does not write over it.
        """
        self.path = path
        self._bans: dict[str, Ban] = {}
        self._unreadable = False
        """The file exists but could not be read, so it is not written over."""
        if path is not None:
            self._load(path)

    def _load(self, path: Path) -> None:
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            entries = data["bans"]
        except FileNotFoundError:
            return
        except OSError:
            # Not set aside: it may be a passing failure, and the list
            # kept in the file must not be rewritten from nothing.
            self._unreadable = True
            LOGGER.warning("Ignoring the unreadable ban list %s", path)
            return
        except ValueError, KeyError, TypeError, RecursionError:
            LOGGER.warning("Ignoring the unreadable ban list %s", path)
            set_aside(path)
            return
        if not isinstance(entries, list):
            LOGGER.warning("Ignoring the unreadable ban list %s", path)
            set_aside(path)
            return
        for entry in entries:
            # One odd entry costs only itself, so the other bans hold.
            if (
                isinstance(entry, dict)
                and isinstance(name := entry.get("name"), str)
                and (key := fold(name))
            ):
                reason = entry.get("reason", "")
                self._bans[key] = Ban(
                    name, reason if isinstance(reason, str) else ""
                )
            else:
                LOGGER.warning("Skipping the odd ban %r in %s", entry, path)

    def _save(self) -> None:
        if self.path is None or self._unreadable:
            return
        data = {
            "bans": [
                {"name": ban.name, "reason": ban.reason}
                for ban in self._bans.values()
            ]
        }
        temporary = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
            temporary.replace(self.path)
        except OSError as error:
            LOGGER.warning("Cannot save the ban list %s: %s", self.path, error)

    @property
    def bans(self) -> list[Ban]:
        """Every ban, oldest first."""
        return list(self._bans.values())

    def get(self, name: str) -> Ban | None:
        """Look a name up.

        Returns:
            Ban | None: The ban, `None` if the name is not banned.

        """
        return self._bans.get(fold(name))

    def ban(self, name: str, reason: str = "") -> bool:
        """Ban a name.

        Returns:
            bool: `False` if it was banned already.

        """
        key = fold(name)
        if not key or key in self._bans:
            return False
        self._bans[key] = Ban(" ".join(name.split()), reason)
        self._save()
        return True

    def unban(self, name: str) -> Ban | None:
        """Lift a ban.

        Returns:
            Ban | None: The ban that was lifted, `None` if there was none.

        """
        ban = self._bans.pop(fold(name), None)
        if ban is not None:
            self._save()
        return ban
