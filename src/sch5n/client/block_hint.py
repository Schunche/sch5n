# Copyright (c) 2026 Schunche
"""What a right click does to the block under the mouse.

Chests, doors, beds, signs and the like change with a click, but nothing on
the block says so. The hint is shown beside the mouse while one is in reach,
so a player is not left to try every block.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.i18n import tr

if TYPE_CHECKING:
    from sch5n.game.content import BlockDef

OPEN_SUFFIX = "_open"
"""What the name of a door that stands open ends with."""


def block_hint(block: BlockDef | None, key: str) -> str | None:
    """Say what using a block does, with the name of the key to use it.

    Returns:
        str | None: A short sentence, or `None` for a block a click does
        nothing to.

    """
    if block is None:
        return None
    spec = block.spec
    if spec.door is not None:
        if block.name.endswith(OPEN_SUFFIX):
            return tr("{key}: close", key=key)
        return tr("{key}: open", key=key)
    if spec.container is not None:
        return tr("{key}: open", key=key)
    if spec.bed:
        return tr("{key}: set home, sleep at night", key=key)
    if spec.sign:
        return tr("{key}: read or write", key=key)
    if spec.rally:
        return tr("{key}: set the rally point", key=key)
    if spec.cooks:
        return tr("{key} with raw food: cook it", key=key)
    return None
