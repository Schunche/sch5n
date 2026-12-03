# Copyright (c) 2026 Schunche
"""What a right click does to the block under the mouse.

Chests, doors, beds, signs and the like change with a click, but nothing on
the block says so. The hint is shown beside the mouse while one is in reach,
so a player is not left to try every block. Ladders and crafting stations
are not used with a click: their hint names the key that does.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client.hints import Controls
from sch5n.i18n import tr

if TYPE_CHECKING:
    from sch5n.game.content import BlockDef, BlockSpec

OPEN_SUFFIX = "_open"
"""What the name of a door that stands open ends with."""


def block_hint(
    block: BlockDef | None, key: str, controls: Controls | None = None
) -> str | None:
    """Say what using a block does, with the name of the key to use it.

    `key` is the one that uses a block, already translated; `controls`
    names the jump and inventory keys, which a ladder and a crafting
    station need.

    Returns:
        str | None: A short sentence, or `None` for a block a click does
        nothing to, or when the key it needs is not set.

    """
    if block is None:
        return None
    spec = block.spec
    clicks = (
        spec.door is not None
        or spec.container is not None
        or spec.bed
        or spec.sign
        or spec.rally
        or spec.cooks
    )
    if not key and clicks:
        return None  # an unbound button names nothing
    if spec.door is not None and block.name.endswith(OPEN_SUFFIX):
        return tr("{key}: close", key=key)
    if spec.door is not None or spec.container is not None:
        return tr("{key}: open", key=key)
    clicked = (
        (spec.bed, tr("{key}: set home, sleep at night", key=key)),
        (spec.sign, tr("{key}: read or write", key=key)),
        (spec.rally, tr("{key}: set the rally point", key=key)),
        (spec.cooks, tr("{key} with raw food: cook it", key=key)),
    )
    for applies, text in clicked:
        if applies:
            return text
    return _keyboard_hint(spec, controls or Controls())


def _keyboard_hint(spec: BlockSpec, controls: Controls) -> str | None:
    """Say which key uses a crafting station or climbs a ladder.

    Returns:
        str | None: A short sentence, or `None` for any other block.

    """
    if spec.station is not None and controls.inventory:
        return tr("{key}: craft here", key=tr(controls.inventory))
    if spec.climbable and controls.jump:
        return tr("Hold {key}: climb", key=tr(controls.jump))
    return None
