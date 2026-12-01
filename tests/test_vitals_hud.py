# Copyright (c) 2026 Schunche
"""The health and hunger bars warn while they are low."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from sch5n.client.hud import LOW_SHARE, WARNING_COLOR, draw_vitals
from sch5n.client.render.batch import rgba
from sch5n.client.style import Style
from sch5n.game.content import load_ui
from sch5n.math.rect import Rect
from sch5n.utility import path

if TYPE_CHECKING:
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.render.text import TextRenderer, TextStyle

FULL = 20
AREA = Rect(0, 0, 200, 20)


@dataclass
class Recorder:
    """Stands in for the batch and the text: remembers what it is given."""

    borders: list[tuple[float, ...]] = field(default_factory=list)
    numbers: list[tuple[str, tuple[float, ...]]] = field(default_factory=list)

    def shape(
        self,
        _rect: tuple[float, float, float, float],
        color: tuple[float, ...],
        *,
        border: float = 0.0,
        **_other: float,
    ) -> None:
        """Remember the outline of a bar."""
        if border:
            self.borders.append(color)

    def draw(
        self,
        _batch: Recorder,
        text: str,
        _pos: tuple[float, float],
        style: TextStyle,
    ) -> None:
        """Remember a number and its colour."""
        self.numbers.append((text, style.color))


def drawn(health: int, hunger: int, pulse: float) -> Recorder:
    """Draw the bars and see what was asked of the batch.

    Returns:
        Recorder: Health's border and number, then hunger's.

    """
    config = load_ui(path.DATA_DIR)
    style = Style(config, config.default_theme)
    seen = Recorder()
    draw_vitals(
        cast("SpriteBatch", seen),
        cast("TextRenderer", seen),
        style,
        AREA,
        (health, FULL),
        (hunger, FULL),
        1.0,
        pulse,
    )
    return seen


def test_bars_that_are_not_low_do_not_glow() -> None:
    """Full bars look the same however the pulse is."""
    assert drawn(FULL, FULL, 0.0).borders == drawn(FULL, FULL, 1.0).borders
    assert drawn(FULL, FULL, 0.0).numbers == drawn(FULL, FULL, 1.0).numbers


def test_a_low_bar_glows_red_and_only_that_bar() -> None:
    """Low health turns its border and number red at the top of the pulse."""
    calm, glowing = drawn(3, FULL, 0.0), drawn(3, FULL, 1.0)
    target = rgba(WARNING_COLOR)
    assert glowing.borders[0][:3] == target[:3]
    assert glowing.numbers[0][1][:3] == target[:3]
    assert calm.borders[0] != glowing.borders[0]
    # Hunger is fine: it stays put.
    assert glowing.borders[1] == calm.borders[1]
    assert glowing.numbers[1] == calm.numbers[1]
    assert glowing.numbers[0][0] == "3"


def test_low_hunger_glows_too_and_the_edge_is_inclusive() -> None:
    """A bar at exactly the low share glows; one point above does not."""
    edge = int(FULL * LOW_SHARE)
    assert (
        drawn(FULL, edge, 1.0).borders[1] != drawn(FULL, edge, 0.0).borders[1]
    )
    above = edge + 1
    assert drawn(FULL, above, 1.0).borders == drawn(FULL, above, 0.0).borders
