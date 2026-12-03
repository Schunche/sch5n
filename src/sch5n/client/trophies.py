# Copyright (c) 2026 Schunche
"""The player's achievements across every world, for the main menu.

A world keeps the achievements its players earned there; this keeps every
one this player has earned anywhere, so the list can be opened from the
main menu, and cleared.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from sch5n.log.logger import LOGGER
from sch5n.utility.files import set_aside, write_atomic

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

FILE_NAME = "achievements.json"
"""The file, next to the settings."""


class Trophies:
    """Achievement ids the player has earned, saved in a file."""

    def __init__(self, file: Path) -> None:
        """Load the earned achievements; none if the file is missing."""
        self.file = file
        self.earned: set[str] = set()
        self.started = file.is_file()
        """Whether the file existed, so worlds played before it was kept
        have already been counted, or the player cleared the list."""
        if self.started:
            try:
                data = json.loads(file.read_text(encoding="utf-8-sig"))
            except OSError as e:
                LOGGER.warning("Could not read %s: %s", file, e)
                return
            except (ValueError, RecursionError) as e:
                # Keep what is left of it, so the next save does not
                # write over it.
                LOGGER.warning("Could not read %s: %s", file, e)
                set_aside(file)
                # The worlds played so far are counted again.
                self.started = False
                return
            if isinstance(data, list):
                self.earned = {str(entry) for entry in data}
            else:
                # Valid JSON of another shape: kept too, not written over.
                LOGGER.warning("%s is not a list", file)
                set_aside(file)
                self.started = False

    def add(self, ids: Iterable[str]) -> list[str]:
        """Note newly earned achievements and save them.

        Returns:
            list[str]: The ones that were not earned before, sorted.

        """
        fresh = sorted(set(ids) - self.earned)
        if fresh or not self.started:
            self.earned.update(fresh)
            self._save()
        return fresh

    def clear(self) -> list[str]:
        """Forget every earned achievement.

        Returns:
            list[str]: The ones that were earned, sorted.

        """
        gone = sorted(self.earned)
        self.earned.clear()
        self._save()
        return gone

    def _save(self) -> None:
        try:
            write_atomic(
                self.file, json.dumps(sorted(self.earned), indent=2) + "\n"
            )
        except OSError as e:
            LOGGER.warning("Could not save %s: %s", self.file, e)
            return
        self.started = True
