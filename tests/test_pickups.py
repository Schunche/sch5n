# Copyright (c) 2026 Schunche
"""The popups that show what the player picked up."""

from __future__ import annotations

import pytest

from sch5n.client.pickups import MAX_POPUPS, POPUP_SECONDS, PickupFeed

RATE = 60
THREE = 3
FADE_TAIL = 3
"""Ticks before the end of a popup's life, inside its fade."""


def test_a_gain_makes_a_popup() -> None:
    """More of an item than a tick ago shows what came in."""
    feed = PickupFeed(RATE)
    feed.update({"dirt": 5})
    feed.update({"dirt": 5 + THREE, "stick": 1})
    assert [(p.item, p.amount) for p in feed.popups] == [
        ("dirt", THREE),
        ("stick", 1),
    ]


def test_the_first_look_and_losses_show_nothing() -> None:
    """Joining with a full pack, throwing or eating make no popups."""
    feed = PickupFeed(RATE)
    feed.update({"dirt": 50})
    feed.update({"dirt": 40})
    assert not feed.popups


def test_gains_of_one_item_add_up() -> None:
    """Picking up one thing after another stacks the line."""
    feed = PickupFeed(RATE)
    feed.update({})
    for count in range(1, THREE + 1):
        feed.update({"dirt": count})
        feed.tick()
    assert [(p.item, p.amount) for p in feed.popups] == [("dirt", THREE)]


def test_shuffling_the_inventory_is_not_a_pickup() -> None:
    """With the inventory open nothing counts, and the baseline follows."""
    feed = PickupFeed(RATE)
    feed.update({"dirt": 5})
    feed.update({"dirt": 10}, moving=True)
    feed.update({"dirt": 10})
    assert not feed.popups


def test_popups_fade_and_go() -> None:
    """A popup fades out at the end of its time and is then removed."""
    feed = PickupFeed(RATE)
    feed.update({})
    feed.update({"dirt": 1})
    popup = feed.popups[0]
    assert feed.opacity(popup) == pytest.approx(1.0)
    for _ in range(round(POPUP_SECONDS * RATE) - FADE_TAIL):
        feed.tick()
    assert 0.0 < feed.opacity(popup) < 1.0
    for _ in range(FADE_TAIL):
        feed.tick()
    assert not feed.popups


def test_only_the_newest_popups_stay() -> None:
    """A rush of different items keeps the lines to a handful."""
    feed = PickupFeed(RATE)
    feed.update({})
    feed.update({f"item{n}": 1 for n in range(MAX_POPUPS + THREE)})
    assert len(feed.popups) == MAX_POPUPS
    assert feed.popups[-1].item == f"item{MAX_POPUPS + THREE - 1}"
