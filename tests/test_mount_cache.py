# Copyright (c) 2026 Schunche
"""The torches of buildings keep their pictures however full the cache is."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.mining import MOUNT_LEFT
from sch5n.world import terrain as terrain_module
from sch5n.world.terrain import Terrain

if TYPE_CHECKING:
    import pytest

    from sch5n.game.content import Content


def test_a_full_cache_is_not_cleared_in_the_middle_of_a_building(
    content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every torch of one building stays noted, so the chunk shows it."""
    monkeypatch.setattr(terrain_module, "MOUNTS_KEPT", 1)
    terrain = Terrain(content.blocks, 1)
    ids = terrain._ids  # ruff: ignore[private-member-access]
    plan = {
        (0, 0): ids["stone"],
        (1, 0): ids["torch"],
        (0, 5): ids["stone"],
        (1, 5): ids["torch"],
        (0, 9): ids["stone"],
        (1, 9): ids["torch"],
    }
    terrain._mount_torches(plan)  # ruff: ignore[private-member-access]
    assert terrain._mounts == {  # ruff: ignore[private-member-access]
        (1, 0): MOUNT_LEFT,
        (1, 5): MOUNT_LEFT,
        (1, 9): MOUNT_LEFT,
    }
