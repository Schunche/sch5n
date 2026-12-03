# Copyright (c) 2026 Schunche
"""Saying why an item did nothing, where the server stays silent.

Eating when full, shears on empty air, a bucket aimed at nothing it can
take, a hoe on stone, a bow without arrows and a fishing rod over dry land
all do nothing, and the server says nothing about it. The client mirrors
what the server tests (the same way `placement` does for building), so the
player can be told at the moment of the click what is wrong.

Only what the client can see is judged: a sheep that is already shorn or a
plant that is already grown cannot be told apart, so those stay silent
rather than risk a wrong message. Summoning items are explained by the
server's own announcements.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.content import AIR
from sch5n.game.effects import MIN_POTION_GAIN
from sch5n.game.mining import tool_power
from sch5n.game.vitals import MAX_HUNGER
from sch5n.i18n import tr
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from sch5n.game.content import ItemDef
    from sch5n.game.mobs import Mob
    from sch5n.game.player import Player
    from sch5n.net.client import ClientWorld

TILLABLE = ("dirt", "grass")
"""Blocks a hoe turns into farmland, as on the server."""
MILKERS = ("cow", "goat")
"""Animals a bucket takes milk from."""
HAMMER = "hammer"
"""The tool kind that hits the wall behind, so it is never judged here."""


def _mob_at(
    world: ClientWorld, target: tuple[int, int], *kinds: str
) -> list[Mob]:
    """Find the creatures standing in a tile, of some kinds (any if none).

    Returns:
        list[Mob]: The creatures there.

    """
    size = world.config.tile_size
    spot = Rect(target[0] * size, target[1] * size, size, size)
    return [
        mob
        for mob in world.mobs.values()
        if (not kinds or mob.kind.name in kinds)
        and mob.body.rect.collides(spot)
    ]


def _tile_hint(
    world: ClientWorld, item: ItemDef, target: tuple[int, int]
) -> str | None:
    """Tell why a plain item does nothing to a tile in reach.

    Returns:
        str | None: A sentence, or `None` when it works or may work.

    """
    spec = item.spec
    tilemap = world.tilemap
    block = tilemap.blocks.get(tilemap.get(*target))
    name = "" if block is None else block.name
    takes = {*spec.scoops_into, *([spec.scoops] if spec.scoops else ())}
    milkers = spec.milks is not None and _mob_at(world, target, *MILKERS)
    young = any(mob.baby for mob in _mob_at(world, target))
    if spec.shears and not _mob_at(world, target, "sheep"):
        return tr("There is no sheep there to shear")
    if spec.tills and (
        name not in TILLABLE or tilemap.is_solid(target[0], target[1] - 1)
    ):
        return tr("Only bare dirt or grass can be tilled")
    if spec.fertilizes and tilemap.get(*target) == AIR and not young:
        return tr("Aim it at a growing plant or a young animal")
    if takes and name not in takes and not milkers:
        return tr("Nothing there to fill it with")
    return None


def _in_reach(
    world: ClientWorld, player: Player, target: tuple[int, int]
) -> bool:
    """Tell whether the player can hit a tile's block from here.

    No creature may stand in it, as a blow would then be at the creature.

    Returns:
        bool: True when a blow at the tile is a blow on its block.

    """
    return player.can_reach(target, world.tilemap) and not _mob_at(
        world, target
    )


def _fishing_hint(
    world: ClientWorld, player: Player, target: tuple[int, int] | None
) -> str | None:
    """Tell why a rod aimed at a tile catches nothing.

    Returns:
        str | None: A sentence, or `None` when it works or is out of reach.

    """
    tilemap = world.tilemap
    if target is None or not player.can_reach(target, tilemap):
        return None
    if tilemap.get(*target) == tilemap.blocks.id_of("water"):
        return None
    return tr("Fishing needs water: aim the line at a lake")


def _bow_hint(world: ClientWorld, ammo: str) -> str | None:
    """Tell a shooter with nothing to shoot.

    Returns:
        str | None: A sentence, or `None` when there is ammunition.

    """
    inventory = world.inventory
    if inventory.endless or any(
        stack is not None and stack.item.name == ammo for stack in inventory
    ):
        return None
    name = tr(world.content.items[ammo].spec.name)
    return tr("You have no {ammo} to shoot", ammo=name)


def _food_hint(player: Player, item: ItemDef) -> str | None:
    """Tell a full player holding food clicking at nothing.

    Aimed at a block or a creature, the click means something else (a hand
    mines and picks), so it is only told when the hand has nothing to do.

    Returns:
        str | None: A sentence, or `None`.

    """
    spec = item.spec
    if spec.food <= 0 or spec.places is not None or spec.effect is not None:
        return None
    if player.vitals.hunger < MAX_HUNGER:
        return None
    return tr("You are not hungry")


def _potion_hint(
    world: ClientWorld, player: Player, item: ItemDef
) -> str | None:
    """Tell a player holding a potion that would add nothing to what runs.

    Returns:
        str | None: A sentence, or `None`.

    """
    spec = item.spec
    if spec.effect is None or player.vitals.effects.renews(
        spec.effect,
        spec.effect_seconds * world.config.tick_rate,
        spec.effect_strength,
        MIN_POTION_GAIN,
    ):
        return None
    return tr("A stronger or longer lasting effect is already running")


def _dig_hint(
    world: ClientWorld, item: ItemDef | None, target: tuple[int, int]
) -> str | None:
    """Tell why a blow at a block leaves it whole.

    A hand or tool that cannot dent the block does nothing: the server
    stays silent, so a stone that stays whole looks like a lag.

    Returns:
        str | None: A sentence, or `None` when the blow works, may work, or
        is not a blow on a block.

    """
    tilemap = world.tilemap
    block = tilemap.blocks.get(tilemap.get(*target))
    if block is None or world.inventory.endless:
        return None
    spec = block.spec
    if item is not None and (item.is_weapon or HAMMER in item.spec.tool_power):
        return None
    if spec.unbreakable:
        return tr("Nothing can break this block")
    if (
        spec.tool is None
        or spec.hand_pickup
        or spec.trim is not None
        or spec.hand_power > 0
        or tool_power(item, block) > 0
    ):
        return None
    kind = tr(spec.tool.title()).lower()
    if item is not None and spec.tool in item.spec.tool_power:
        return tr("Too hard: needs a stronger {tool}", tool=kind)
    return tr("This needs another tool: {tool}", tool=kind)


def unused_hint(
    world: ClientWorld,
    player: Player,
    *,
    use: bool,
    place: bool,
    target: tuple[int, int] | None,
) -> str | None:
    """Tell why the click just made does nothing, if it can be told.

    Call once for each press of the use or place button.

    Returns:
        str | None: A short sentence, or `None` when the click works, may
        work, or is not for the held item.

    """
    held = world.inventory.held
    if held is None:
        if use and target is not None and _in_reach(world, player, target):
            return _dig_hint(world, None, target)
        return None
    item = held.item
    spec = item.spec
    hint = None
    if place and spec.fishes:
        hint = _fishing_hint(world, player, target)
    elif use and spec.ammo is not None:
        hint = _bow_hint(world, spec.ammo)
    elif target is not None and player.can_reach(target, world.tilemap):
        if place:
            hint = _tile_hint(world, item, target)
        elif (
            use
            and world.tilemap.get(*target) == AIR
            and not _mob_at(world, target)
        ):
            hint = _food_hint(player, item) or _potion_hint(
                world, player, item
            )
        elif use and not _mob_at(world, target):
            hint = _dig_hint(world, item, target)
    return hint
