# Copyright (c) 2026 Schunche
"""Random building and breaking: dropped items never stay in blocks or go."""

# ruff: file-ignore[suspicious-non-cryptographic-random-usage]

from __future__ import annotations

import math
import random
from collections import Counter
from typing import TYPE_CHECKING

import pytest

from sch5n.game.content import AIR
from sch5n.game.floating_item import FREE_EVERY
from sch5n.game.inventory import ItemStack
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.game.floating_item import FloatingItem

TILE = 32
GROUND = 30
"""Top row of the dirt."""
TOP = 5
"""Highest row that is built on."""
WIDTH = 15
"""Columns built on."""
TICKS = 900
"""A run: edits for the first 600, then time to settle."""
EDIT_TICKS = 600
EDIT_EVERY = 15
SECOND = 60
"""Ticks an item may not rest inside blocks for."""
BLOCKS = (
    "stone",
    "dirt",
    "gravel",
    "sand",
    "torch",
    "ladder",
    "wooden_door",
    "chest",
    "sign",
    "oak_sapling",
    "water",
    "lava",
    "oak_log",
    "oak_leaf",
    "lantern",
    "campfire",
    "glow_vine",
    "glow_crystal",
    "dandelion",
    "cactus",
    "trapdoor",
    "large_chest",
    "furnace",
    "mushroom",
    "tall_grass",
    "cobweb",
    "snow",
    "ice",
    "glass",
    "fence",
    "oak_planks",
)
"""What the runs build, falling blocks, liquids and hanging things too."""
PLACE_SHARE = 0.45
"""Share of the edits that build, the rest breaks."""
SEEDS = (0, 1, 2, 3, 4, 5)


class Run:
    """A game on a strip of dirt, watched for what happens to dropped items."""

    def __init__(self, content: Content, seed: int) -> None:
        """Start a game on `seed` that edits with the random numbers of it."""
        tilemap = TileMap(content.blocks)
        dirt = content.blocks.id_of("dirt")
        for x in range(-40, 60):
            for y in range(GROUND, GROUND + 10):
                tilemap.set(x, y, dirt)
        self.game = Game(
            content, tilemap, GameSetup(seed=seed, spawn=(0.0, 0.0))
        )
        # The player stands far from the builds, so nothing is picked up.
        body = self.game.player.body
        body.x, body.y = -38 * TILE, GROUND * TILE - body.h
        self.content = content
        self.rng = random.Random(seed)
        self.dropped: Counter[str] = Counter()
        self.burned: Counter[str] = Counter()
        self.inside: dict[int, int] = {}
        self.longest = 0
        """Most ticks in a row any item rested in blocks."""
        self.fell_out = 0
        self._watch()

    def _watch(self) -> None:
        """Count every drop, and every item lava takes."""
        game = self.game
        drop, burns = game.drop, game._burns  # ruff: ignore[private-member-access]

        def counted_drop(
            stack: ItemStack,
            tile: tuple[int, int],
            owner: object = None,
        ) -> FloatingItem:
            self.dropped[stack.item.name] += stack.amount
            return drop(stack, tile, owner)  # type: ignore[arg-type]

        def counted_burns(floating: FloatingItem) -> bool:
            gone = burns(floating)
            if gone:
                self.burned[floating.stack.item.name] += floating.stack.amount
            return gone

        game.drop = counted_drop  # type: ignore[method-assign]
        game._burns = counted_burns  # type: ignore[method-assign] # ruff: ignore[private-member-access]

    def edit(self) -> None:
        """Place or break a few blocks, as building and mining would."""
        game = self.game
        blocks = self.content.blocks
        for _ in range(self.rng.randint(1, 20)):
            x = self.rng.randrange(WIDTH)
            y = self.rng.randrange(TOP, GROUND)
            tile = game.tilemap.get(x, y)
            if self.rng.random() < PLACE_SHARE:
                if tile == AIR:
                    block = blocks.by_name(self.rng.choice(BLOCKS))
                    variant = game._placed_variant(block, x, y)  # ruff: ignore[private-member-access]
                    game.tilemap.set(x, y, block.id, variant)
                continue
            block = blocks.get(tile)
            if block and not block.spec.liquid and not block.spec.unbreakable:
                game.tilemap.set(x, y, AIR)
                game._broken(block, (x, y))  # ruff: ignore[private-member-access]

    def step(self) -> None:
        """Tick once and note which items rest in blocks."""
        game = self.game
        game.tick(TickInput())
        resting: dict[int, int] = {}
        for floating in game.floating_items:
            body = floating.body
            if body.y > game.void_y:
                self.fell_out += 1
            if game.tilemap.any_solid(
                math.floor(body.x / TILE),
                math.floor(body.y / TILE),
                math.ceil((body.x + body.w) / TILE),
                math.ceil((body.y + body.h) / TILE),
            ):
                resting[id(floating)] = self.inside.get(id(floating), 0) + 1
        self.inside = resting
        self.longest = max([self.longest, *resting.values()])

    def left(self) -> Counter[str]:
        """Count what lies in the world now, merged stacks and all.

        Returns:
            Counter[str]: The amount of each item.

        """
        total: Counter[str] = Counter()
        for floating in self.game.floating_items:
            total[floating.stack.item.name] += floating.stack.amount
        return total


@pytest.mark.parametrize("seed", SEEDS)
def test_dropped_items_neither_stay_in_blocks_nor_get_lost(
    content: Content, seed: int
) -> None:
    """After any pattern of building and breaking, every drop is accounted."""
    run = Run(content, seed)
    for tick in range(TICKS):
        if tick < EDIT_TICKS and tick % EDIT_EVERY == 0:
            run.edit()
        run.step()
    assert run.dropped
    assert run.longest < SECOND
    assert not run.fell_out
    # Only lava takes an item; stacks that merged still add up.
    assert run.dropped - run.burned == run.left()


def test_an_item_a_block_lands_on_is_out_of_it_within_a_moment(
    content: Content,
) -> None:
    """Sand falling onto a torch it breaks, and a block built on an item."""
    run = Run(content, 1)
    game = run.game
    blocks = content.blocks
    torch = blocks.by_name("torch")
    stone, sand = blocks.id_of("stone"), blocks.id_of("sand")
    # Sand over a torch in a pocket with a roof of rock; the torch it
    # breaks drops into the tile the sand takes.
    column, pocket = 3, GROUND - 1
    game.tilemap.set(column, pocket - 3, stone)
    game.tilemap.set(column, pocket, torch.id, 0)
    game.tilemap.set(column, pocket - 1, sand)
    # A stick with rock built on it, over a roof in turn.
    other = 8
    game.tilemap.set(other, pocket - 1, stone)
    game.drop(ItemStack(content.items["stick"], 1), (other, pocket))
    game.tilemap.set(other, pocket, stone)
    for _ in range(SECOND * 2):
        run.step()
    assert game.tilemap.get(column, pocket) == sand
    assert run.dropped["torch"] == 1
    assert run.longest < FREE_EVERY + 2
    assert not run.fell_out
    assert run.dropped - run.burned == run.left()
