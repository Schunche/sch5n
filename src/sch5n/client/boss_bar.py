# Copyright (c) 2026 Schunche
"""Which boss the boss bar is about, and how much of it is left."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.mobs import KINDS

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sch5n.game.mobs import Mob


def family_of(kind: str) -> str:
    """Name the boss a creature belongs to: its heirs count as it.

    Returns:
        str: The kind of the boss that splits into `kind`, else `kind`.

    """
    for name, other in KINDS.items():
        if other.splits_into == kind:
            return name
    return kind


def boss_bar(
    bosses: Iterable[Mob],
    near: tuple[float, float],
    health_factor: float,
) -> tuple[str, float] | None:
    """Work out the boss bar: the family of the boss closest to `near`.

    Args:
        bosses: The bosses around, heirs too.
        near: Where the player is, in world pixels.
        health_factor: What the difficulty makes of a boss's health.

    Returns:
        tuple[str, float] | None: The kind of the boss whose bar it is, and
        the share of its health that is left of all its family; `None`
        without a boss.

    """
    found = list(bosses)
    if not found:
        return None
    closest = min(
        found,
        key=lambda boss: (
            (boss.body.center[0] - near[0]) ** 2
            + (boss.body.center[1] - near[1]) ** 2
        ),
    )
    family = family_of(closest.kind.name)
    whole = max(1, round(KINDS[family].health * health_factor))
    health = sum(
        boss.health for boss in found if family_of(boss.kind.name) == family
    )
    return family, max(0.0, min(1.0, health / whole))
