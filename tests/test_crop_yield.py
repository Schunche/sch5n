# Copyright (c) 2026 Schunche
"""Wheat, carrots and potatoes feed about alike for a plant and the wait.

The yield is worked out from the blocks and items, never shown to players:
the hunger a ripe plant brings once cooked, less what has to be planted
again, over the seconds it takes to grow. Crops are harvested with a lopper;
bare hands take the plant whole and no more.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from sch5n.game.content import Content

CROPS = ("wheat", "carrot", "potato")
SPREAD = 1.25
"""Most that the best crop may feed over the worst, per plant and per
second."""
LOAF = 3
"""Wheat in a loaf of bread."""
STAGES = ("seedling", "sprout", "growing")


def expected(content: Content, crop: str, item: str) -> float:
    """Work out how many of an item a ripe plant of a crop gives.

    Returns:
        float: The average amount of the item over its drops.

    """
    spec = content.blocks.by_name(f"{crop}_ripe").spec
    total = 1.0 if spec.drop == item else 0.0
    for extra in spec.extra_drops:
        if extra.item == item:
            total += extra.chance * (extra.min_amount + extra.max_amount) / 2
    return total


def seed_of(content: Content, crop: str) -> str:
    """Name what a crop is planted from.

    Returns:
        str: The item that places the crop's seedling.

    """
    return next(
        item.name
        for item in content.items
        if item.spec.places == f"{crop}_seedling"
    )


def hunger(content: Content, crop: str) -> float:
    """Work out the hunger a plant feeds, net of what is planted again.

    Returns:
        float: Hunger points of the best way to cook the crop.

    """
    harvest = content.blocks.by_name(f"{crop}_ripe").spec.drop
    assert harvest is not None
    seed = seed_of(content, crop)
    # Whatever is planted again is lost, a crop of its own seed or not.
    food = expected(content, crop, harvest) - (1 if seed == harvest else 0)
    if harvest == "wheat":
        return food / LOAF * content.items["bread"].spec.food
    baked = content.smelting[harvest].result.item
    return food * content.items[baked].spec.food


def seconds(content: Content, crop: str) -> float:
    """Work out the average seconds a seedling takes to ripen.

    Returns:
        float: The mean wait over every stage.

    """
    total = 0.0
    for stage in STAGES:
        wait = content.blocks.by_name(f"{crop}_{stage}").spec.grows_after
        assert wait is not None
        total += sum(wait) / 2
    return total


@pytest.mark.parametrize("crop", CROPS)
def test_a_crop_gives_back_the_seed_it_needs(
    content: Content, crop: str
) -> None:
    """A harvest brings at least one plant's worth of seed."""
    assert expected(content, crop, seed_of(content, crop)) >= 1


def test_crops_feed_about_alike_for_a_plant(content: Content) -> None:
    """No crop feeds much more than another for the same plant."""
    fed = [hunger(content, crop) for crop in CROPS]
    assert max(fed) <= SPREAD * min(fed)


def test_crops_feed_about_alike_for_the_wait(content: Content) -> None:
    """Nor for the same time spent growing."""
    rates = [hunger(content, crop) / seconds(content, crop) for crop in CROPS]
    assert max(rates) <= SPREAD * min(rates)


def main() -> None:
    """Print what a plant of each crop feeds."""
    from sch5n.game.content import Content  # ruff: ignore[import-outside-top-level]
    from sch5n.utility import path  # ruff: ignore[import-outside-top-level]

    content = Content.load(path.DATA_DIR)
    for crop in CROPS:
        fed, wait = hunger(content, crop), seconds(content, crop)
        sys.stdout.write(f"{crop:8} {fed:5.1f} hunger  {wait:5.1f}s\n")


if __name__ == "__main__":
    main()
