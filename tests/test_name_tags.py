# Copyright (c) 2026 Schunche
"""Where name tags of players close together go."""

from __future__ import annotations

from itertools import pairwise

import pytest

from sch5n.client.name_tags import stack_lifts

GAP = 2.0


def test_tags_that_do_not_touch_stay_where_they_are() -> None:
    """Apart sideways or above each other, nothing is lifted."""
    boxes = [(0.0, 100.0, 50.0, 20.0), (60.0, 100.0, 50.0, 20.0)]
    assert stack_lifts(boxes, GAP) == [0.0, 0.0]
    above = [(0.0, 100.0, 50.0, 20.0), (0.0, 60.0, 50.0, 20.0)]
    assert stack_lifts(above, GAP) == [0.0, 0.0]


def test_a_tag_on_another_is_lifted_over_it() -> None:
    """The nearest keeps its place; the next stands on top of it."""
    boxes = [(0.0, 100.0, 50.0, 20.0), (10.0, 104.0, 50.0, 20.0)]
    first, second = stack_lifts(boxes, GAP)
    assert not first
    # Its bottom (124 - lift) now clears the first's top (100) by the gap.
    assert 104 + 20 - second == pytest.approx(100 - GAP)


def test_a_pile_of_tags_stacks_without_overlap() -> None:
    """Five tags at one spot end up in a column."""
    boxes = [(0.0, 100.0, 50.0, 20.0)] * 5
    lifts = stack_lifts(boxes, GAP)
    tops = sorted(100.0 - lift for lift in lifts)
    for upper, lower in pairwise(tops):
        assert lower - upper >= 20.0 + GAP
