# Copyright (c) 2026 Schunche
"""Rain, snow, fog and flashes queue the right shapes."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from sch5n.client.render import rain

SCREEN = (640, 360)


def test_dry_weather_draws_nothing() -> None:
    """Below the threshold no effect queues anything."""
    batch = MagicMock()
    rain.draw_rain(batch, SCREEN, 0.0, 0)
    rain.draw_snow(batch, SCREEN, 0.0, 0)
    rain.draw_fog(batch, SCREEN, 0.0, 0)
    rain.draw_cloud_gloom(batch, SCREEN, 0.0)
    rain.draw_flash(batch, SCREEN, 0.0)
    assert batch.method_calls == []


def test_rain_that_is_too_thin_for_a_streak_only_veils() -> None:
    """A drizzle in no wind gets the veil but no streaks."""
    batch = MagicMock()
    rain.draw_rain(batch, SCREEN, 0.02, 0, wind=(0.0, 0.0))
    assert batch.shape.call_count == 1
    batch.shapes.assert_not_called()


def test_rain_queues_a_veil_and_its_streaks() -> None:
    """Heavy rain queues one veil and a block of streaks."""
    batch = MagicMock()
    rain.draw_rain(batch, SCREEN, 1.0, 10, wind=(2.0, 2.0))
    assert batch.shape.call_count == 1
    (streaks, _color), _ = batch.shapes.call_args
    assert streaks.shape == (int(rain.MAX_STREAKS * 2.0), 4)


def test_snow_flakes_follow_the_amount() -> None:
    """Snow queues a veil and a flake per count."""
    batch = MagicMock()
    rain.draw_snow(batch, SCREEN, 0.5, 7, wind=1.0)
    assert batch.shape.call_count == 1
    (flakes, _color), _ = batch.shapes.call_args
    assert len(flakes) == int(rain.MAX_FLAKES * 0.5)


def test_fog_queues_haze_and_bands() -> None:
    """Fog is a veil plus its drifting, feathered bands."""
    batch = MagicMock()
    rain.draw_fog(batch, SCREEN, 1.0, 50)
    assert batch.shape.call_count == 1 + rain.FOG_BANDS * rain.FOG_LAYERS


@pytest.mark.parametrize("effect", [rain.draw_cloud_gloom, rain.draw_flash])
def test_gloom_and_flash_are_one_full_screen_shape(effect: object) -> None:
    """Both cover the whole screen with one rectangle."""
    batch = MagicMock()
    assert callable(effect)
    effect(batch, SCREEN, 1.0)
    (rect, _color), _ = batch.shape.call_args
    assert rect == (0, 0, *SCREEN)
