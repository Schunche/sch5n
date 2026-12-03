# Copyright (c) 2026 Schunche
"""Small signs that something did not work, or went.

A refused block, a full inventory, a tool giving out.

The server decides all of it and says nothing; the client works out the same
from what it mirrors, as the rules are the ones the server's own are written
from.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.client.placement import placement_refusal
from sch5n.client.use_hint import unused_hint

if TYPE_CHECKING:
    from sch5n.game.content import ItemDef
    from sch5n.game.player import Player
    from sch5n.game.session import TickInput
    from sch5n.net.client import ClientWorld

REFUSED_TICKS = 14
"""Ticks the tile of a refused block glows red."""
FULL_TICKS = 24
"""Ticks an item must lie within reach of a full inventory before the
player is told: a tick or two on a dropped item is not the news."""
TOOL_WARN = 0.1
"""Share of its life a tool has left when it is said to be about to break."""
TOOL_MARGIN = 3
"""Uses a tool may have left when it vanishes for it to count as broken:
digging may spend more than one at once."""


def _nearly_gone(uses: int, wear: int) -> bool:
    """Tell whether a tool has so little life left that it is a warning.

    Returns:
        bool: True from `TOOL_WARN` of its life left, and not yet gone.

    """
    return 0 < uses - wear <= max(1.0, uses * TOOL_WARN)


def _builds(
    world: ClientWorld, player: Player, item: ItemDef, target: tuple[int, int]
) -> bool:
    """Tell whether the click puts a block or wall where it is judged.

    Nothing is built out of reach.

    Returns:
        bool: True for a block or wall in reach that placement allows.

    """
    spec = item.spec
    if not player.can_reach(target, world.tilemap):
        return False
    return spec.places_wall is not None or spec.places is not None


@dataclass(frozen=True, slots=True)
class HeldTool:
    """The tool in hand, as of a tick ago."""

    slot: int
    item: str
    wear: int
    uses: int


class Feedback:
    """Watches the own player for what deserves a sign."""

    def __init__(self) -> None:
        """Start with nothing to show."""
        self.refused: tuple[tuple[int, int], int] | None = None
        """The tile a block was refused at, and ticks of glow left."""
        self._placing = False
        self._told = False
        self.accepted = False
        """Whether a block or wall was just asked for where it may go, after
        a refusal was told: what ends the sign of that refusal."""
        self.fine = False
        """Whether a click was just made that the held item may act on, after
        one that did nothing: what ends the notice of that."""
        self._hint_use = False
        self._hint_place = False
        self._near_full = 0
        self._warned = False
        self._tool: HeldTool | None = None
        self._chest: tuple[int, int] | None = None
        self._deaths = 0
        self.tool_name = ""
        """The item that `tool_broke` last saw go, or that has just worn so
        far that it is about to."""
        self.tool_worn = False

    def tick(self) -> None:
        """Let the red glow fade."""
        if self.refused is not None:
            tile, left = self.refused
            self.refused = (tile, left - 1) if left > 1 else None

    def glow(self) -> float:
        """Tell how strongly the refused tile glows.

        Returns:
            float: 0 to 1.

        """
        return 0.0 if self.refused is None else self.refused[1] / REFUSED_TICKS

    def placement(
        self, world: ClientWorld, player: Player, inp: TickInput
    ) -> str | None:
        """Notice a click to build where building is turned down.

        Only the press counts, not holding the button down. Once a refusal
        has been told, the first tick a build is asked for where it may go
        (a press, or the button held while the mouse moves on) sets
        `accepted`, so the notice of the refusal can be taken down.

        Returns:
            str | None: The reason the tick a refused build is asked for.

        """
        pressed = inp.place and not self._placing
        self._placing = inp.place
        self.accepted = False
        item = world.inventory.held
        if not inp.place or inp.target is None or item is None:
            return None
        if not pressed and not self._told:
            return None
        reason = placement_refusal(world, player, item.item, inp.target)
        if reason is not None:
            if pressed:
                self.refused = (inp.target, REFUSED_TICKS)
                self._told = True
                return reason
            return None
        if self._told and _builds(world, player, item.item, inp.target):
            self._told = False
            self.accepted = True
        return None

    def unused(
        self, world: ClientWorld, player: Player, inp: TickInput
    ) -> str | None:
        """Notice a click with an item that does nothing, and say why.

        Returns:
            str | None: A sentence the tick a button is pressed, if the
            held item has no effect where it was aimed.

        """
        use = inp.use and not self._hint_use
        place = inp.place and not self._hint_place
        self._hint_use, self._hint_place = inp.use, inp.place
        self.fine = False
        if not use and not place:
            return None
        reason = unused_hint(
            world, player, use=use, place=place, target=inp.target
        )
        self.fine = reason is None
        return reason

    def full(self, world: ClientWorld, player: Player, reach: float) -> bool:
        """Notice items lying at the feet of a player with no room for them.

        Returns:
            bool: True once, after they have lain there a while; again only
            after the player has been clear of such items.

        """
        inventory = world.inventory
        if inventory.endless:
            return False
        body = player.body.rect.inflated(reach)
        stuck = any(
            body.collides(floating.body.rect)
            and inventory.room_for(floating.stack.item) == 0
            for floating in world.floating_items
        )
        if not stuck:
            self._near_full = 0
            self._warned = False
            return False
        self._near_full += 1
        if self._near_full < FULL_TICKS or self._warned:
            return False
        self._warned = True
        return True

    def chest_left(self, world: ClientWorld, player: Player) -> bool:
        """Notice an open chest or furnace closing because the player left.

        The server shuts a container its player has moved out of reach of;
        one shut by a click, or broken, is not that. Nor is one left by a
        death: the respawn is the walk away, and has its own screen.

        Returns:
            bool: True the tick the container goes while its block still
            stands out of reach.

        """
        before, self._chest = self._chest, world.chest_tile
        died, self._deaths = self._deaths != player.deaths, player.deaths
        if died or before is None or world.chest_tile is not None:
            return False
        tilemap = world.tilemap
        block = tilemap.blocks.get(tilemap.get(*before))
        return (
            block is not None
            and block.spec.container is not None
            and not player.can_reach(before, tilemap)
        )

    def tool_broke(self, world: ClientWorld, *, moving: bool) -> bool:
        """Notice the tool in hand wearing out and going.

        `moving` says the inventory is open: stacks that go from the
        selected slot then were put away, not broken. Besides, `tool_worn`
        says whether the tool has just worn down to its last tenth, and
        `tool_name` names the item either happened to.

        Returns:
            bool: True the tick it goes.

        """
        inventory = world.inventory
        now = inventory.slots[inventory.selected]
        before, self._tool = self._tool, None
        self.tool_worn = False
        if now is not None and now.item.spec.uses is not None:
            self._tool = HeldTool(
                inventory.selected, now.item.name, now.wear, now.item.spec.uses
            )
            self.tool_name = now.item.name
            self.tool_worn = (
                before is not None
                and before.slot == inventory.selected
                and before.item == now.item.name
                and not _nearly_gone(before.uses, before.wear)
                and _nearly_gone(now.item.spec.uses, now.wear)
            )
        if before is None or moving or inventory.cursor is not None:
            return False
        if inventory.selected != before.slot or (
            now is not None and now.item.name == before.item
        ):
            return False
        # A tool dropped, not broken, lies on the ground.
        if any(f.stack.item.name == before.item for f in world.floating_items):
            return False
        if before.wear + TOOL_MARGIN < before.uses:
            return False
        self.tool_name = before.item
        return True
