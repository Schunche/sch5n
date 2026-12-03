# Copyright (c) 2026 Schunche
"""Synthesized sounds: that each renders cleanly, and the volume settings."""

from __future__ import annotations

import time
from itertools import pairwise

import numpy as np
import pygame
import pytest

from sch5n.client.audio import (
    MIN_TRACK_SECONDS,
    Audio,
    Cue,
    Sounds,
    ambience_volume,
    bus_volume,
    effect_volume,
    music_volume,
    stereo_volumes,
    warm_up,
)
from sch5n.client.music import TRACKS, compose, pick_track
from sch5n.client.synth import (
    ACTIVE_SHARE,
    BED_SECONDS,
    BEDS,
    BLOWS,
    NAMES,
    PEAK,
    SAMPLE_RATE,
    SOUNDS,
    STEPS,
    TARGET_RMS,
    VARIANTS,
    VOICES,
    WATER_STEP,
    Bus,
    render,
    synthesize,
)
from sch5n.game.config import Settings
from sch5n.game.content import Surface

MAX_SECONDS = 0.9
"""Longest a sound that does not loop may be."""
LONG_SOUNDS = {"thunder": 3.0}
"""Sounds that last longer, with how long they may."""
HIGH_HZ = 8000
HARSH_SHARE = 0.12
"""Most of a sound's energy that may lie above `HIGH_HZ`."""
LOUD_ENOUGH = 0.4
"""Least share of its level a sound that is not limited by its peak reaches."""
SEAM_STEPS = 6
"""Times the usual step between samples that a loop's seam may jump."""
HALF = 0.5
BED_WAIT = 2.0
"""Seconds a faded bed may take to stop."""
TRACK_SPREAD = 1.15
"""Most the loudest track may stand over the quietest."""
MUSIC_LOUD = 8000
LOOP_SEAM = 4000
STEP_VARIANTS = VARIANTS
TICKS_ASKED = 10
PLAYS = 40
STARTS_OF_TEN = 4
"""Starts out of ten asks 16 ms apart, with 40 ms between starts."""


def active_rms(wave: np.ndarray) -> float:
    """Measure a sound the way the synthesis does.

    Returns:
        float: Root mean square of the part above a quiet tail.

    """
    peak = float(np.abs(wave).max())
    loud = np.nonzero(np.abs(wave) > peak * ACTIVE_SHARE)[0]
    return float(np.sqrt(np.mean(wave[: int(loud[-1]) + 1] ** 2)))


def all_renders() -> list[tuple[str, int]]:
    """List every sound with each of its variants.

    Returns:
        list[tuple[str, int]]: Name and variant number.

    """
    return [(n, v) for n in NAMES for v in range(SOUNDS[n].variants)]


@pytest.mark.parametrize(("name", "variant"), all_renders())
def test_every_sound_renders_audibly_without_clipping(
    name: str, variant: int
) -> None:
    """Each sound is audible, finite, brief unless a bed, and below `PEAK`."""
    wave = synthesize(name, variant)
    assert wave.dtype == np.int16
    assert int(np.abs(wave).max()) > 0
    assert int(np.abs(wave).max()) <= int(PEAK * 32767) + 1
    assert np.isfinite(render(name, variant)).all()
    if SOUNDS[name].loop:
        assert len(wave) == int(SAMPLE_RATE * BED_SECONDS)
    else:
        assert 0 < len(wave) < SAMPLE_RATE * LONG_SOUNDS.get(name, MAX_SECONDS)


@pytest.mark.parametrize(("name", "variant"), all_renders())
def test_sounds_start_and_end_without_a_click(name: str, variant: int) -> None:
    """A sound opens and closes on silence; a bed runs round without a seam."""
    wave = render(name, variant)
    if SOUNDS[name].loop:
        steps = float(np.std(np.diff(wave)))
        assert abs(wave[0] - wave[-1]) < SEAM_STEPS * steps
    else:
        assert wave[0] == 0
        assert wave[-1] == 0


@pytest.mark.parametrize(("name", "variant"), all_renders())
def test_nothing_is_harsh(name: str, variant: int) -> None:
    """Little of a sound's energy lies in the piercing top of the spectrum."""
    wave = render(name, variant)
    power = np.abs(np.fft.rfft(wave)) ** 2
    freqs = np.fft.rfftfreq(len(wave), 1.0 / SAMPLE_RATE)
    assert power[freqs > HIGH_HZ].sum() / power.sum() < HARSH_SHARE


@pytest.mark.parametrize("name", NAMES)
def test_loudness_is_balanced(name: str) -> None:
    """A sound reaches the loudness its level asks, unless its peak stops it.

    Never louder, so levels say what is loud and what is soft.
    """
    sound = SOUNDS[name]
    wave = render(name)
    wanted = TARGET_RMS * sound.level
    assert active_rms(wave) <= wanted * (1 + 1e-6)
    assert (
        active_rms(wave) >= LOUD_ENOUGH * wanted
        or float(np.abs(wave).max()) >= PEAK * 0.9
    )


def test_footsteps_are_quiet_and_varied() -> None:
    """Steps are softer than the rest and no two variants are alike."""
    steps = [f"step_{name}" for name in (*STEPS, WATER_STEP)]
    quiet = max(float(np.abs(render(name)).max()) for name in steps)
    for name in ("break", "place", "hit", "thump", "crush", "achievement"):
        assert float(np.abs(render(name)).max()) > quiet
    for name in steps:
        assert SOUNDS[name].variants == STEP_VARIANTS
        waves = [synthesize(name, v) for v in range(STEP_VARIANTS)]
        for first in range(STEP_VARIANTS):
            for second in range(first + 1, STEP_VARIANTS):
                assert not np.array_equal(waves[first], waves[second])


def test_every_kind_of_ground_has_a_step() -> None:
    """A step exists for each surface, and for wading."""
    for surface in Surface:
        assert f"step_{surface.value}" in NAMES
    assert f"step_{WATER_STEP}" in NAMES


def test_every_material_breaks_places_and_is_hit_in_its_own_way() -> None:
    """Each kind of ground has all three sounds, and no two are alike."""
    for action in BLOWS:
        names = [
            f"{action}_{ground}"
            for ground in STEPS
            if ground != "stone" and f"{action}_{ground}" != "break_glass"
        ]
        names.append(action)
        if action == "break":
            names.append("break_glass")
        assert all(name in NAMES for name in names)
        waves = [synthesize(name) for name in names]
        for first in range(len(waves)):
            for second in range(first + 1, len(waves)):
                assert not np.array_equal(waves[first], waves[second]), (
                    names[first],
                    names[second],
                )


def test_wood_knocks_lower_than_metal_rings() -> None:
    """A log is darker than ore: the centre of the sound's pitch differs."""

    def centre(name: str) -> float:
        wave = render(name)
        power = np.abs(np.fft.rfft(wave))
        freqs = np.fft.rfftfreq(len(wave), 1.0 / SAMPLE_RATE)
        return float((power * freqs).sum() / power.sum())

    assert centre("place_wood") < centre("place_metal") < centre("place_sand")
    assert centre("break_mud") < centre("break_dirt") < centre("break_sand")


def test_sounds_are_the_same_every_time() -> None:
    """The synthesis is deterministic."""
    for name, variant in all_renders():
        assert np.array_equal(
            synthesize(name, variant), synthesize(name, variant)
        )


def test_water_sounds_start_softly() -> None:
    """Splashes fade in, so they do not click; leaving the water is brief."""
    entering, leaving = synthesize("splash"), synthesize("splash_out")
    assert entering[0] == 0
    assert leaving[0] == 0
    assert len(leaving) < len(entering)


def test_beds_are_the_looping_sounds_of_the_ambience() -> None:
    """Wind, rain on open ground and on a roof, and rumble loop."""
    assert set(BEDS) == {"wind", "rain_open", "rain_roof", "rumble"}
    assert all(SOUNDS[name].bus is Bus.AMBIENCE for name in BEDS)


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


def test_ambience_has_a_slider_of_its_own() -> None:
    """Birds, crickets and drips follow Ambience, effects do not."""
    quiet = Settings(ambience_volume=0)
    loud = Settings(ambience_volume=100, effects_volume=0)
    assert ambience_volume(quiet) == 0
    assert bus_volume(Settings(), Bus.AMBIENCE) == ambience_volume(Settings())
    assert bus_volume(Settings(), Bus.EFFECTS) == effect_volume(Settings())
    audio = Audio(enabled=False)
    for name in ("bird", "cricket", "drip"):
        audio.play(name, quiet)
    audio.play("break", loud)
    assert not audio.played
    for name in ("bird", "cricket", "drip"):
        audio.play(name, loud)
    assert list(audio.played) == ["bird", "cricket", "drip"]
    assert ambience_volume(Settings(master_volume=0)) == 0
    assert ambience_volume(Settings(ambience_volume=100)) > ambience_volume(
        Settings(ambience_volume=50)
    )


def test_the_beds_follow_the_ambience_and_master_sliders() -> None:
    """A bed is asked for its level times the ambience volume."""
    audio = Audio(enabled=False)
    settings = Settings(master_volume=100, ambience_volume=50)
    audio.ambience({"wind": 1.0, "rain_open": 0.5}, settings)
    assert audio.beds["wind"] == pytest.approx(ambience_volume(settings))
    assert audio.beds["rain_open"] == pytest.approx(
        ambience_volume(settings) * HALF
    )
    assert audio.beds["rumble"] == 0
    audio.ambience({"wind": 1.0}, Settings(master_volume=0))
    assert audio.beds["wind"] == 0
    audio.ambience({"wind": 7.0, "rumble": -1.0}, Settings())
    assert audio.beds["wind"] == pytest.approx(ambience_volume(Settings()))
    assert audio.beds["rumble"] == 0
    audio.ambience({}, Settings())
    assert not any(audio.beds.values())


def test_sounds_are_placed_between_the_speakers() -> None:
    """Middle is the same on both sides; panning quietens the far side."""
    assert stereo_volumes(0.5, 0.0) == (0.5, 0.5)
    left, right = stereo_volumes(0.5, 0.6)
    assert left < right <= HALF
    left, right = stereo_volumes(0.5, -0.6)
    assert right < left <= HALF
    assert stereo_volumes(0.5, 5.0) == (0.0, 0.5)
    assert stereo_volumes(2.0, 0.0) == (1.0, 1.0)
    assert stereo_volumes(0.0, 0.3) == (0.0, 0.0)


def test_music_is_composed_and_follows_the_settings() -> None:
    """Every track loops and is audible; the player picks by place and time."""
    for name in TRACKS:
        wave = compose(name)
        assert wave.dtype == np.int16
        assert np.abs(wave).max() > MUSIC_LOUD
        assert abs(int(wave[0]) - int(wave[-1])) < LOOP_SEAM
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


def test_a_track_is_not_cut_off_by_a_quick_change_of_mind() -> None:
    """Music hovering between two tracks stays on the one that plays."""
    audio = Audio(enabled=False)
    clock = [100.0]
    audio._now = lambda: clock[0]  # ruff: ignore[private-member-access]
    settings = Settings()
    audio.music("day", settings)
    clock[0] += 1.0
    audio.music("cave", settings)
    assert audio.track == "day"
    clock[0] += MIN_TRACK_SECONDS
    audio.music("cave", settings)
    assert audio.track == "cave"
    # Silence is never held back.
    audio.music(None, settings)
    assert audio.track is None
    audio.music("day", settings)
    assert audio.track == "day"


def test_the_tracks_are_about_as_loud() -> None:
    """Music fades from one track to the next, so none may stand out."""
    levels = [
        float(np.sqrt(np.mean((compose(name) / 32767.0) ** 2)))
        for name in TRACKS
    ]
    assert max(levels) < min(levels) * TRACK_SPREAD


def test_the_mixer_plays_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    """On a device, every sound loads, beds start and stop, panning works."""
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    audio = Audio()
    if not audio.sounds:
        pytest.skip("No audio device, not even a dummy one")
    try:
        assert set(audio.sounds) == set(NAMES)
        for name in NAMES:
            assert len(audio.sounds[name]) == SOUNDS[name].variants
        settings = Settings()
        for name in NAMES:
            if not SOUNDS[name].loop:
                audio.play(name, settings, pan=-0.5)
        audio.ambience({"wind": 0.7, "rain_roof": 0.4}, settings)
        assert audio.beds["wind"] > 0
        audio.ambience({}, settings)
        assert not any(audio.beds.values())
        audio.music("cave", settings)
        audio.use_resources(None)
        assert audio.track is None
    finally:
        pygame.mixer.quit()


def test_changed_volume_settings_reach_what_already_plays(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The sliders act on the music and the beds that keep playing.

    The settings page is a scene of its own, so they cannot wait for the
    game to ask again.
    """
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    audio = Audio()
    if not audio.sounds:
        pytest.skip("No audio device, not even a dummy one")
    try:
        loud = Settings(master_volume=100, music_volume=100)
        audio.ambience({"wind": 1.0}, loud)
        audio.music("day", loud)
        bed = audio._bed_channels["wind"]  # ruff: ignore[private-member-access]
        music = audio._channels[audio._turn]  # ruff: ignore[private-member-access]
        assert bed.get_volume() == pytest.approx(
            ambience_volume(loud), abs=0.01
        )
        # Asking for the same track again leaves its fade in alone.
        music.set_volume(0.1)
        audio.music("day", loud)
        assert music.get_volume() == pytest.approx(0.1, abs=0.01)
        half = Settings(master_volume=50, music_volume=100)
        audio.follow(half)
        assert bed.get_volume() == pytest.approx(
            ambience_volume(half), abs=0.01
        )
        assert music.get_volume() == pytest.approx(
            music_volume(half), abs=0.01
        )
        # Muted, the bed dies away instead of being cut off, and stops;
        # the next slider position starts it again.
        audio.follow(Settings(master_volume=0))
        assert bed.get_busy()
        assert music.get_volume() == 0
        deadline = time.monotonic() + BED_WAIT
        while bed.get_busy() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert not bed.get_busy()
        audio.follow(loud)
        assert bed.get_busy()
        assert bed.get_volume() == pytest.approx(
            ambience_volume(loud), abs=0.01
        )
    finally:
        pygame.mixer.quit()


class _Voice:
    """Stands in for a loaded sound and counts how often it was started."""

    def __init__(self) -> None:
        """Start unplayed."""
        self.started = 0

    def play(self) -> None:
        """Count a start; a real sound gives a channel, this gives none."""
        self.started += 1


def test_the_same_sound_is_not_started_every_tick() -> None:
    """A blip asked for tick after tick plays once per short while."""
    audio = Audio(enabled=False)
    voice, other = _Voice(), _Voice()
    audio.sounds["pickup"] = [voice]  # pyright: ignore[reportAttributeAccessIssue, reportArgumentType]
    audio.sounds["place"] = [other]  # pyright: ignore[reportAttributeAccessIssue, reportArgumentType]
    clock = [0.0]
    audio._now = lambda: clock[0]  # ruff: ignore[private-member-access]
    settings = Settings()
    for _ in range(TICKS_ASKED):
        audio.play("pickup", settings)
        clock[0] += 0.016
    assert voice.started == STARTS_OF_TEN
    clock[0] += 1.0
    audio.play("pickup", settings)
    assert voice.started == STARTS_OF_TEN + 1
    audio.play("place", settings)
    assert other.started == 1


def _play_order(seed: int) -> list[int]:
    # Which version of a sound each of 40 spaced out plays started.
    audio = Audio(enabled=False, seed=seed)
    voices = [_Voice() for _ in range(VARIANTS)]
    audio.sounds["hurt"] = voices  # pyright: ignore[reportAttributeAccessIssue, reportArgumentType]
    clock = [0.0]
    audio._now = lambda: clock[0]  # ruff: ignore[private-member-access]
    order: list[int] = []
    for _ in range(PLAYS):
        before = [voice.started for voice in voices]
        audio.play("hurt", Settings())
        order.append(
            next(i for i, v in enumerate(voices) if v.started > before[i])
        )
        clock[0] += 0.1
    return order


def test_a_sound_asked_for_again_takes_another_version() -> None:
    """Never the version played last, and a seed fixes the order."""
    order = _play_order(3)
    assert order == _play_order(3)
    assert all(a != b for a, b in pairwise(order))
    assert len(set(order)) == VARIANTS


def test_a_cue_can_ask_for_one_version_of_a_sound() -> None:
    """A creature's call keeps its pitch: the asked version, every time."""
    audio = Audio(enabled=False, seed=5)
    voices = [_Voice() for _ in range(VARIANTS)]
    audio.sounds["voice_moo"] = voices  # pyright: ignore[reportAttributeAccessIssue, reportArgumentType]
    clock = [0.0]
    audio._now = lambda: clock[0]  # ruff: ignore[private-member-access]
    for _ in range(4):
        audio.cue(Cue("voice_moo", 0.5, 0.0, 3), Settings())
        clock[0] += 0.1
    assert [voice.started for voice in voices] == [0, 0, 0, 4, 0]
    # A number past the last version counts round.
    audio.cue(Cue("voice_moo", 0.5, 0.0, VARIANTS + 1), Settings())
    assert voices[1].started == 1
    assert audio.cues[-1].variant == VARIANTS + 1


def test_creature_voices_are_quiet_short_and_come_in_pitches() -> None:
    """Every family has a cry and a last cry, softer than the loud effects."""
    for family in VOICES:
        for name in (f"voice_{family}", f"voice_{family}_death"):
            sound = SOUNDS[name]
            assert sound.variants == VARIANTS
            assert sound.bus is Bus.EFFECTS
            assert sound.level <= HALF
            waves = [synthesize(name, v) for v in range(VARIANTS)]
            assert len({len(wave) for wave in waves}) > 1
        # The last cry is the longer one.
        assert len(render(f"voice_{family}_death")) >= len(
            render(f"voice_{family}")
        )


def test_repeating_sounds_have_versions_at_other_pitches() -> None:
    """Repeated sounds come in several takes of different length or grain."""
    for name in (
        "break",
        "place",
        "hit",
        "hurt",
        "pickup",
        "chat",
        "thud",
        "bird",
        "step_grass",
        "break_wood",
        "voice_moo",
        "voice_squelch_death",
    ):
        assert SOUNDS[name].variants >= VARIANTS
        waves = [synthesize(name, v) for v in range(SOUNDS[name].variants)]
        assert len({len(wave) for wave in waves}) > 1 or name.startswith((
            "step",
            "break_",
            "bird",
        ))
        for first in range(len(waves)):
            for second in range(first + 1, len(waves)):
                assert not np.array_equal(waves[first], waves[second])


TAKE_SPREAD = 1.25
"""Most the loudest take of a sound may stand over the quietest."""


def test_takes_of_a_sound_are_about_as_loud() -> None:
    """A spiky take is rounded off, not played quietly under the peak limit."""
    for name in ("hit_sand", "place_snow", "break_sand", "crumple", "chisel"):
        loudness = [
            float(np.sqrt(np.mean(render(name, v) ** 2)))
            for v in range(SOUNDS[name].variants)
        ]
        assert max(loudness) / min(loudness) < TAKE_SPREAD, name


def test_a_sound_that_fails_ahead_is_not_lost() -> None:
    """The thread that makes sounds ahead leaves a failure to be asked for."""
    tries: list[str] = []

    def make(name: str) -> list[pygame.mixer.Sound]:
        tries.append(name)
        if name == "b" and tries.count("b") == 1:
            raise ValueError(name)
        return []

    sounds = Sounds(make)
    sounds.defer(["a", "b", "c"])
    warm_up(sounds)
    # The others were made; `b` waits, and is made when it is asked for.
    assert tries == ["a", "b", "c"]
    assert sorted(sounds) == ["a", "b", "c"]
    assert sounds["b"] == []
    assert tries == ["a", "b", "c", "b"]
    assert not sounds.warm()


def test_a_sound_asked_for_early_is_made_once() -> None:
    """Asking for a sound before its turn makes it, and the thread skips it."""
    tries: list[str] = []

    def make(name: str) -> list[pygame.mixer.Sound]:
        tries.append(name)
        return []

    sounds = Sounds(make)
    sounds.defer(["a", "b"])
    assert sounds["b"] == []
    warm_up(sounds)
    assert tries == ["b", "a"]
    sounds.clear()
    assert not sounds.warm()
    assert sounds.get("a") is None


def test_the_music_is_composed_ahead_not_at_the_first_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A thread composes the tracks, so starting one does not hold the game."""
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    audio = Audio()
    composer = audio._composer  # ruff: ignore[private-member-access]
    if composer is None:
        pytest.skip("No audio device, not even a dummy one")
    try:
        composer.join(timeout=60)
        assert not composer.is_alive()
        made = audio._composed  # ruff: ignore[private-member-access]
        assert set(made) == set(TRACKS)

        def refuse(name: str) -> None:
            raise AssertionError(name)

        monkeypatch.setattr("sch5n.client.audio.compose", refuse)
        audio.music("day", Settings())
        assert audio.track == "day"
        assert audio._pieces["day"] is made["day"]  # ruff: ignore[private-member-access]
    finally:
        pygame.mixer.quit()
