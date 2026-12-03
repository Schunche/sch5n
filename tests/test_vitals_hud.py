# Copyright (c) 2026 Schunche
"""The health, hunger and air meters warn while they are low."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from sch5n.client.hud import (
    BREATH_COLOR,
    LOW_SHARE,
    WARNING_COLOR,
    LineKind,
    draw_breath,
    draw_vitals,
    duration_text,
    effect_tooltip,
    name_fits,
    vital_boxes,
    vital_tooltip,
)
from sch5n.client.render.batch import rgba
from sch5n.client.style import Style
from sch5n.game.content import load_ui
from sch5n.game.effects import Effect, EffectKind
from sch5n.i18n import set_language
from sch5n.math.rect import Rect
from sch5n.utility import path

if TYPE_CHECKING:
    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.render.text import TextRenderer, TextStyle

FULL = 20
AREA = Rect(0, 0, 200, 20)
NARROW = Rect(0, 0, 60, 20)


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

    def measure(  # ruff: ignore[no-self-use]
        self, text: str, _size: float
    ) -> tuple[float, float]:
        """Give a text a width of seven pixels a letter.

        Returns:
            tuple[float, float]: Width and height.

        """
        return len(text) * 7.0, 12.0

    def ink_top(  # ruff: ignore[no-self-use]
        self, text: str, _size: float
    ) -> float:
        """Start a text's ink at its top if it opens with an accented capital.

        Returns:
            float: Pixels from the top of a 12 pixel high text.

        """
        return 0.0 if text[0] == "É" else 3.0

    def draw_shadowed(
        self,
        batch: Recorder,
        text: str,
        pos: tuple[float, float],
        style: TextStyle,
    ) -> None:
        """Remember a number that is drawn over the bar, with its shadow."""
        self.draw(batch, text, pos, style)

    def draw(
        self,
        _batch: Recorder,
        text: str,
        _pos: tuple[float, float],
        style: TextStyle,
    ) -> None:
        """Remember a number and its colour."""
        self.numbers.append((text, style.color))


def drawn(
    health: int, hunger: int, pulse: float, area: Rect = AREA
) -> Recorder:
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
        area,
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
    assert glowing.numbers[0][0].endswith(" 3")


def test_low_hunger_glows_too_and_the_edge_is_inclusive() -> None:
    """A bar at exactly the low share glows; one point above does not."""
    edge = int(FULL * LOW_SHARE)
    assert (
        drawn(FULL, edge, 1.0).borders[1] != drawn(FULL, edge, 0.0).borders[1]
    )
    above = edge + 1
    assert drawn(FULL, above, 1.0).borders == drawn(FULL, above, 0.0).borders


def test_each_bar_says_what_it_is() -> None:
    """A name comes with the number: the bars differ by a fill colour only."""
    health, hunger = (text for text, _color in drawn(7, 9, 0.0).numbers)
    assert health.startswith("Health")
    assert health.endswith("7")
    assert hunger.startswith("Hunger")
    assert hunger.endswith("9")


def test_a_bar_too_narrow_for_its_name_shows_the_number_only() -> None:
    """A small window or GUI scale keeps the number readable."""
    shown = [text for text, _color in drawn(7, 9, 0.0, NARROW).numbers]
    assert shown == ["7", "9"]


def test_a_name_with_an_accented_capital_is_left_off_a_low_bar() -> None:
    """On a low bar, "Élet" would stick out above it: the number alone."""
    recorder = cast("TextRenderer", Recorder())
    low, tall = Rect(0, 0, 200, 12), Rect(0, 0, 200, 20)
    assert not name_fits(recorder, "Élet 20", low, 12)
    assert name_fits(recorder, "Life 20", low, 12)
    assert name_fits(recorder, "Élet 20", tall, 12)


def test_the_bars_tooltips_name_the_bar_and_its_value() -> None:
    """Hovering a bar says what it is and how much is left."""
    lines = vital_tooltip("hunger", 11, 20)
    assert [line.text for line in lines] == ["Hunger", "11 / 20"]
    assert lines[0].kind is LineKind.TITLE


def test_an_effect_tooltip_names_it_with_strength_and_time() -> None:
    """The icon alone does not say which effect it is."""
    rate = 60
    plain = effect_tooltip(Effect(EffectKind.NIGHT_VISION, 90 * rate), rate)
    assert [line.text for line in plain] == ["Night Vision", "1:30 left"]
    strong = effect_tooltip(Effect(EffectKind.SWIFTNESS, 30 * rate, 2), rate)
    assert strong[0].text == "Swiftness 2"
    assert strong[1].text == "30s left"


def test_a_time_under_a_minute_takes_the_language_s_unit() -> None:
    """Hungarian writes seconds as "mp" here, as in the stat lines."""
    rate = 60
    short = Effect(EffectKind.SWIFTNESS, 45 * rate)
    set_language("hu")
    try:
        assert effect_tooltip(short, rate)[1].text == "45 mp van hátra"
        assert duration_text(150) == "2:30"
    finally:
        set_language("en")
    assert duration_text(45) == "45s"


def test_the_bar_boxes_sit_side_by_side_inside_the_area() -> None:
    """Health is on the left, hunger on the right, and they do not overlap."""
    health, hunger = vital_boxes(AREA, 1.0)
    assert health.x == AREA.x
    assert hunger.right == AREA.right
    assert health.right < hunger.x


def breath_colors(share: float, pulse: float) -> list[tuple[float, ...]]:
    """Draw the bubbles and see the colours they are given.

    Returns:
        list[tuple[float, ...]]: One colour for each bubble.

    """
    seen: list[tuple[float, ...]] = []

    class Batch:
        def shape(  # ruff: ignore[no-self-use]
            self,
            _rect: tuple[float, float, float, float],
            color: tuple[float, ...],
            **_other: float,
        ) -> None:
            seen.append(color)

    draw_breath(cast("SpriteBatch", Batch()), AREA, share, 1.0, pulse)
    return seen


def test_the_air_meter_glows_red_only_when_the_air_is_low() -> None:
    """Plenty of air stays blue; the last bubbles pulse towards red."""
    assert breath_colors(0.8, 0.0) == breath_colors(0.8, 1.0)
    assert breath_colors(0.8, 0.0)[0][:3] == rgba(BREATH_COLOR)[:3]
    low = breath_colors(LOW_SHARE, 1.0)
    assert low[0][:3] == rgba(WARNING_COLOR)[:3]
    assert low[0] != breath_colors(LOW_SHARE, 0.0)[0]
