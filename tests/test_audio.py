# Copyright (c) 2026 Schunche
"""Synthesized sound effects and their volume."""

from __future__ import annotations

import numpy as np
import pytest

from sch5n.client.audio import (
    NAMES,
    PEAK,
    SAMPLE_RATE,
    Audio,
    effect_volume,
    synthesize,
)
from sch5n.game.config import Settings

MAX_SECONDS = 0.5
HALF = 0.5


def test_every_sound_is_short_and_not_clipped() -> None:
    """Sounds are audible, brief, and below full scale."""
    for name in NAMES:
        wave = synthesize(name)
        assert wave.dtype == np.int16
        assert 0 < len(wave) < SAMPLE_RATE * MAX_SECONDS
        assert int(np.abs(wave).max()) <= int(PEAK * 32767) + 1
        assert int(np.abs(wave).max()) > 0


def test_sounds_are_the_same_every_time() -> None:
    """The synthesis is deterministic."""
    assert np.array_equal(synthesize("break"), synthesize("break"))


def test_volume_follows_the_sliders() -> None:
    """Master and effects volume multiply; zero silences."""
    loud = Settings(master_volume=100, effects_volume=100)
    half = Settings(master_volume=50, effects_volume=100)
    mute = Settings(master_volume=0, effects_volume=100)
    assert effect_volume(loud) == pytest.approx(1.0)
    assert effect_volume(half) == pytest.approx(HALF)
    audio = Audio(enabled=False)
    audio.play("hit", mute)
    assert not audio.played
    audio.play("hit", half)
    assert list(audio.played) == ["hit"]


def test_music_is_composed_and_follows_the_settings() -> None:
    """Every track loops and is audible; the player picks by place and time."""
    import numpy as np  # ruff: ignore[import-outside-top-level]

    from sch5n.client.audio import Audio, music_volume  # ruff: ignore[import-outside-top-level]
    from sch5n.client.music import TRACKS, compose, pick_track  # ruff: ignore[import-outside-top-level]
    from sch5n.game.config import Settings  # ruff: ignore[import-outside-top-level]

    for name in TRACKS:
        wave = compose(name)
        assert wave.dtype == np.int16
        assert np.abs(wave).max() > 8000  # ruff: ignore[magic-value-comparison]
        assert abs(int(wave[0]) - int(wave[-1])) < 4000  # ruff: ignore[magic-value-comparison]
    assert pick_track(underground=True, daylight=1.0) == "cave"
    assert pick_track(underground=False, daylight=1.0) == "day"
    assert pick_track(underground=False, daylight=0.0) == "night"
    assert music_volume(Settings(music_volume=0)) == 0
    assert music_volume(Settings(master_volume=0)) == 0
    audio = Audio(enabled=False)
    audio.music("day", Settings())
    assert audio.track == "day"
    audio.music(None, Settings())
    assert audio.track is None


def test_water_sounds_start_softly() -> None:
    """Splashes fade in, so they do not click; leaving the water is brief."""
    entering, leaving = synthesize("splash"), synthesize("splash_out")
    assert entering[0] == 0
    assert leaving[0] == 0
    assert len(leaving) < len(entering)
