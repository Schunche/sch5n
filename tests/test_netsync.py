# Copyright (c) 2026 Schunche
"""Three clients play in one world and must always agree with the server."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest

import sch5n
from sch5n.game.inventory import ItemStack
from sch5n.game.mobs import KINDS as MOB_KINDS
from sch5n.game.mobs import Mob
from sch5n.game.session import TickInput, longest_use_wait
from sch5n.net.client import ClientSession
from sch5n.net.protocol import InventoryAction
from sch5n.server.server import player_state
from tests.test_server import SURFACE, join, server, step

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.game.player import Player
    from sch5n.server.server import Server

__all__ = ["server"]

TILE = 32
BUILD_TICKS = 40
"""Long enough for one block to go up."""
MINE_TICKS = 200
SETTLE = 20
"""Ticks for the last changes to reach every client."""
IRON = 30
"""Ingots one player puts in a chest."""
SMELT_TICKS = 400
"""A little over the six seconds an ore takes."""
ROW = SURFACE - 1
OTHERS = 2
"""Players left when one of three goes."""
"""Row of the tiles above the ground."""


class Table:
    """A server and three joined clients."""

    def __init__(self, server: Server, content: Content) -> None:
        """Join Ann, Bob and Cat."""
        self.server = server
        self.content = content
        self.sessions = {
            name: join(server, content, name) for name in ("ann", "bob", "cat")
        }

    def step(self, ticks: int = 1) -> None:
        """Run the server and every client."""
        step(self.server, list(self.sessions.values()), ticks)

    def player(self, name: str) -> Player:
        """Find a player in the server's game.

        Returns:
            Player: The player.

        """
        world = self.sessions[name].world
        assert world is not None
        return self.server.game.players[world.local_id]

    def give(self, name: str, item: str, amount: int = 1) -> None:
        """Hand a player items and hold them, as the first hotbar slot."""
        inventory = self.player(name).inventory
        inventory.slots[0] = ItemStack(self.content.items[item], amount)
        inventory.select(0)
        self.step(2)

    def tile(self, name: str, dx: int) -> tuple[int, int]:
        """Name the tile `dx` columns from a player, on the ground's row.

        Returns:
            tuple[int, int]: Column and row.

        """
        column = int(self.player(name).body.center[0] // TILE)
        return column + dx, ROW

    def use(
        self, name: str, tile: tuple[int, int], ticks: int, *, place: bool
    ) -> None:
        """Hold the mouse button on a tile for a while."""
        session = self.sessions[name]
        for _ in range(ticks):
            session.send_input(
                TickInput(place=place, use=not place, target=tile)
            )
            self.step()
        session.send_input(TickInput())
        self.step(SETTLE)

    def disagreements(self) -> list[str]:
        """Compare every client's world with the server's.

        Returns:
            list[str]: What differs, empty when all agree.

        """
        found: list[str] = []
        game = self.server.game
        for name, session in self.sessions.items():
            world = session.world
            assert world is not None
            for key, chunk in world.tilemap.chunks.items():
                here = game.tilemap.chunks[key]
                found.extend(
                    f"{name} {key} {layer}"
                    for layer in ("blocks", "variants", "walls")
                    if not np.array_equal(
                        getattr(chunk, layer), getattr(here, layer)
                    )
                )
            if (world.clock, world.weather) != (game.clock, game.sky.override):
                found.append(f"{name} time or weather")
            if set(world.players) != set(game.players):
                found.append(f"{name} players")
            mine = [
                (s.item.name, s.amount) if s else None
                for s in world.inventory.slots
            ]
            theirs = [
                (s.item.name, s.amount) if s else None
                for s in self.player(name).inventory.slots
            ]
            if mine != theirs:
                found.append(f"{name} inventory")
        return found


@pytest.fixture
def table(server: Server, content: Content) -> Table:
    """Seat three players at a server.

    Returns:
        Table: The server and its clients.

    """
    return Table(server, content)


def count(table: Table, item: str) -> int:
    """Count an item everywhere: carried, in chests and on the ground.

    Returns:
        int: How many exist.

    """
    game = table.server.game
    stacks = [
        stack
        for player in game.players.values()
        for stack in (*player.inventory.slots, player.inventory.cursor)
    ]
    stacks += [
        stack
        for chest in game.chests.values()
        for stack in (*chest.slots, chest.cursor)
    ]
    stacks += [floating.stack for floating in game.floating_items]
    return sum(
        s.amount for s in stacks if s is not None and s.item.name == item
    )


def test_building_and_digging_together_keeps_every_world_equal(
    table: Table,
) -> None:
    """Blocks, doors and background walls built by three players agree."""
    table.give("ann", "stone_block", 8)
    for dx in (2, 3, 4):
        table.use("ann", table.tile("ann", dx), BUILD_TICKS, place=True)
    table.give("bob", "wooden_door", 2)
    table.use("bob", table.tile("bob", -3), BUILD_TICKS, place=True)
    table.give("cat", "dirt_backwall", 4)
    for dx in (-5, -4):
        table.use("cat", table.tile("cat", dx), BUILD_TICKS, place=True)
    assert table.disagreements() == []
    door = table.tile("bob", -3)
    for name in ("ann", "bob", "cat", "bob"):
        table.sessions[name].open_chest(*door)
        table.step(3)
    table.give("cat", "iron_pickaxe")
    table.use("cat", table.tile("cat", 3), MINE_TICKS, place=False)
    assert table.disagreements() == []


def test_two_players_racing_for_a_chest_slot_lose_nothing(
    table: Table,
) -> None:
    """The stack is taken by one of them and nothing is made or lost."""
    table.give("ann", "chest")
    spot = table.tile("ann", 3)
    table.use("ann", spot, BUILD_TICKS, place=True)
    table.player("ann").inventory.slots[1] = ItemStack(
        table.content.items["iron_ingot"], IRON
    )
    table.step(2)
    for name in ("ann", "bob"):
        table.sessions[name].open_chest(*spot)
    table.step(4)
    table.sessions["ann"].inventory(InventoryAction.LEFT_CLICK, 1)
    table.step(3)
    table.sessions["ann"].click_chest(0)
    table.step(4)
    chest = table.sessions["bob"].world and table.sessions["bob"].world.chest
    assert chest is not None
    assert chest.slots[0] is not None
    assert chest.slots[0].amount == IRON
    for name in ("ann", "bob"):
        table.sessions[name].click_chest(0)
    table.step(SETTLE)
    assert count(table, "iron_ingot") == IRON
    assert table.disagreements() == []


def test_a_furnace_shows_its_progress_to_everyone_who_looks(
    table: Table,
) -> None:
    """Two players at one furnace see the same fire, ore and ingots."""
    table.give("ann", "furnace")
    spot = table.tile("ann", 3)
    table.use("ann", spot, BUILD_TICKS, place=True)
    inventory = table.player("ann").inventory
    inventory.slots[1] = ItemStack(table.content.items["iron_ore"], 4)
    inventory.slots[2] = ItemStack(table.content.items["oak_log"], 2)
    table.step(2)
    for name in ("ann", "bob"):
        table.sessions[name].open_chest(*spot)
    table.step(4)
    table.sessions["ann"].fill_furnace("iron_ore", maximum=True)
    table.step(3)
    table.sessions["ann"].inventory(InventoryAction.LEFT_CLICK, 2)
    table.step(2)
    table.sessions["ann"].click_chest(1)
    table.step(SMELT_TICKS)
    ann, bob = (table.sessions[name].world for name in ("ann", "bob"))
    assert ann is not None
    assert bob is not None
    assert ann.furnace == bob.furnace
    assert ann.furnace[0] > 0
    assert ann.chest is not None
    assert bob.chest is not None
    assert [s and (s.item.name, s.amount) for s in ann.chest.slots] == [
        s and (s.item.name, s.amount) for s in bob.chest.slots
    ]
    assert table.disagreements() == []


def test_time_weather_and_chat_reach_everyone(table: Table) -> None:
    """The host's commands show in every client and in their chat."""
    table.server.host = "ann"
    ann = table.sessions["ann"]
    ann.say("/time set night")
    table.step(5)
    ann.say("/weather rain")
    table.step(5)
    assert table.disagreements() == []
    for session in table.sessions.values():
        assert session.world is not None
        assert session.world.weather == "rain"
        assert any("night" in line.text for line in session.chat)


def test_leaving_and_coming_back_keeps_the_inventory(table: Table) -> None:
    """Others see a player go, and the same player returns with its items."""
    table.give("cat", "oak_log", 7)
    table.sessions["cat"].close()
    table.step(5)
    others = [table.sessions[name].world for name in ("ann", "bob")]
    assert all(
        world is not None and len(world.players) == OTHERS for world in others
    )
    del table.sessions["cat"]
    table.sessions["cat"] = back = join(table.server, table.content, "cat")
    table.step(SETTLE)
    assert isinstance(back, ClientSession)
    held = table.player("cat").inventory.slots[0]
    assert held is not None
    assert (held.item.name, held.amount) == ("oak_log", 7)
    assert table.disagreements() == []


def test_places_go_out_in_hundredths_of_a_pixel_except_the_own(
    table: Table,
) -> None:
    """Float noise is cut from what others and creatures show, not the own.

    A player's own client replays its inputs from the place it is told, so
    that must be exact; for everything else a hundredth of a pixel is
    invisible and the noise digits made most of a crowded snapshot.
    """
    kind = MOB_KINDS["slime"]
    table.server.game.mobs[0] = Mob(kind, (100.123456789, 200.987654321))
    ann = table.player("ann")
    ann.body.x = 321.123456789012
    ann.body.vx = 0.1234567
    table.step(SETTLE)
    own = table.sessions["bob"].world
    seen = table.sessions["ann"].world
    assert own is not None
    assert seen is not None
    # Ann sees herself as the server has her, Bob sees her rounded.
    assert seen.player is not None
    assert seen.player.body.x == table.player("ann").body.x
    other = own.players[seen.local_id]
    assert other.body.x == round(table.player("ann").body.x, 2)
    assert other.body.vx == round(table.player("ann").body.vx, 2)
    # The creature is rounded for everyone.
    slime = own.mobs[0]
    truth = table.server.game.mobs[0].body
    assert (slime.body.x, slime.body.y) == pytest.approx(
        (truth.x, truth.y), abs=0.005
    )
    assert slime.body.x == round(slime.body.x, 2)
    assert slime.body.y == round(slime.body.y, 2)


def test_counters_nobody_reads_are_not_sent(table: Table) -> None:
    """A tick counter that no one reads is not put on the wire.

    `action_age` changed every tick, so it was a tenth of what a quiet
    server sent each player.
    """
    table.step(SETTLE)
    ann = table.player("ann")
    ann.action_age = SETTLE
    state = player_state(0, ann)
    assert state.action_age == 0
    snapshot = table.server._snapshot()  # ruff: ignore[private-member-access]
    assert {p.action_age for p in snapshot.players} == {0}


def test_time_since_the_last_use_is_told_only_as_far_as_it_matters(
    table: Table,
) -> None:
    """A player who stood still for minutes tells the same number each tick.

    The ticks since an item was last used are only compared with the waits
    of using one; beyond the longest of them they changed every tick for
    nothing, in the state of every player sent to every other.
    """
    ann = table.player("ann")
    wait = longest_use_wait(table.content)
    assert wait >= max(i.spec.use_time for i in table.content.items)
    ann.use_cooldown = wait - 1
    assert table.server._snapshot().players[0].use_cooldown == wait - 1  # ruff: ignore[private-member-access]
    ann.use_cooldown = wait + 1000
    assert table.server._snapshot().players[0].use_cooldown == wait  # ruff: ignore[private-member-access]


def test_every_wait_a_use_is_compared_with_is_counted_in_the_longest() -> None:
    """A new wait must be added to `longest_use_wait`, or it could be cut.

    Reads the game's source for what `use_cooldown` is compared with.
    """
    allowed = {
        "spec.use_time",
        "item.spec.use_time",
        "held.item.spec.use_time",
        "COOK_TICKS",
        "PET_SIT_WAIT",
        "wait",
        "round(tuning.punch_seconds * rate)",
    }
    found: set[str] = set()
    pattern = re.compile(
        r"use_cooldown\s*(?:<|>=)\s*([^\n:]+?)\s*(?::|\n|\s+or\b|\s+and\b|\)$)"
    )
    for source in Path(sch5n.__file__).parent.rglob("*.py"):
        found.update(pattern.findall(source.read_text(encoding="utf-8")))
    assert found
    assert found <= allowed, found - allowed


def test_use_cooldown_is_only_ever_compared_set_or_counted() -> None:
    """Any other way of reading `use_cooldown` could see the cut number.

    The comparison test above only knows `<` and `>=` with the counter on the
    left; a flipped comparison, arithmetic or `==` would slip past it.
    """
    right = re.compile(r"use_cooldown\s*([<>=!+\-*/%]+)")
    left = re.compile(r"(?:<|>|==|!=|[+\-*/%])\s*[\w.]*use_cooldown")
    operators: set[str] = set()
    for source in Path(sch5n.__file__).parent.rglob("*.py"):
        text = source.read_text(encoding="utf-8")
        operators.update(right.findall(text))
        assert not left.findall(text), source
    # Compared (as above), set, or counted.
    assert operators <= {"<", ">=", "=", "+="}, operators
