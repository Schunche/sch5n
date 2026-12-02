# Copyright (c) 2026 Schunche
"""The game's sounds, synthesized from noise and tones. No audio is stored.

Each sound is a recipe: a function of the variant number that makes mono
float samples. `synthesize` shapes them all the same way (softened, faded in
and out, brought to one loudness, never past `PEAK`), so the recipes only
decide what a sound is like and `Sound.level` how loud it is beside the
others. Footsteps and a few more have variants, which differ a little in
pitch and grain so a walk never repeats exactly.

The sounds are placeholders in the same sense as the music: replace freely
with resource packs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import partial
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

SAMPLE_RATE = 22050
PEAK = 0.6
"""Loudest sample of a sound, as a share of the full range."""
TARGET_RMS = 0.09
"""Loudness every sound is brought to before its `level` is applied."""
SOFTEN = 0.14
"""Share of the last sample a one pole filter keeps, which takes the
harshness off the top (about 7 kHz): 0 is no filter at all."""
DULL = 0.45
"""The same for rustles and scrapes, which are mostly noise (about 3.5 kHz)."""
FADE_IN, FADE_OUT = 0.002, 0.004
"""Seconds that open and close every sound that does not loop, so none
starts or ends with a click."""
ACTIVE_SHARE = 0.05
"""Part of the peak below which the tail of a sound is not counted when its
loudness is measured."""
MAX_CREST = 8.0
"""Most a sound's peak may stand over its loudness before it is rounded off.
A spiky take (the first of the sand and snow sounds) would otherwise be held
by `PEAK` and play quieter than its other versions."""
_SEED = 7
_PITCHES = (1.0, 0.92, 1.1, 0.96, 1.05)
"""Pitch of each variant, as a multiple."""
VARIANTS = len(_PITCHES)
"""Versions made of the sounds that repeat most: steps, blows and the rest."""
_EPSILON = 1e-9


class Bus(StrEnum):
    """Which volume slider a sound follows."""

    EFFECTS = "effects"
    AMBIENCE = "ambience"


type Recipe = Callable[[int], np.ndarray]
"""Makes the mono samples of a sound from its variant number."""


@dataclass(frozen=True, slots=True)
class Sound:
    """A sound the game can make."""

    make: Recipe
    variants: int = 1
    """How many versions there are; one is picked at random each time."""
    repitch: bool = False
    """Whether the versions are the one recipe played higher and lower, for
    sounds that have no grain of their own to vary."""
    level: float = 1.0
    """Loudness against the rest, up to 1."""
    bus: Bus = Bus.EFFECTS
    loop: bool = False
    """Whether it is a bed that plays on and on, seamlessly."""
    soften: float = SOFTEN
    """How much of the top is taken off, see `SOFTEN`; scrapes and rustles
    want more."""


def _envelope(count: int, decay: float) -> np.ndarray:
    return np.exp(-np.linspace(0.0, decay, count))


def _lowpass(wave: np.ndarray, keep: float) -> np.ndarray:
    # A one pole filter: each sample is `keep` of the last one, the rest new.
    if keep <= 0.0:
        return wave
    taps = min(len(wave), math.ceil(math.log(1e-3) / math.log(keep)))
    kernel = (1.0 - keep) * keep ** np.arange(taps)
    filtered: np.ndarray = np.convolve(wave, kernel)[: len(wave)]
    return filtered


def _band(wave: np.ndarray, *, below: float, above: float) -> np.ndarray:
    # Keep what lies between two filter settings: `below` is the `keep` of
    # the filter that takes the low end off, `above` of the one that takes
    # the high end off.
    narrowed: np.ndarray = _lowpass(wave, above)
    return narrowed - _lowpass(narrowed, below)


def _white(count: int, seed: int) -> np.ndarray:
    noise: np.ndarray = np.random.default_rng(seed).uniform(-1.0, 1.0, count)
    return noise


def _noise(
    seconds: float, decay: float, *, low: float, seed: int = _SEED
) -> np.ndarray:
    # Noise fading out; `low` near 1 keeps only the low rumble.
    count = int(SAMPLE_RATE * seconds)
    shaped: np.ndarray = _lowpass(_white(count, seed), low) * _envelope(
        count, decay
    )
    return shaped


def _softened(wave: np.ndarray, attack: float) -> np.ndarray:
    # Fade a sound in over `attack` seconds, so it starts without a click.
    count = min(int(SAMPLE_RATE * attack), len(wave))
    ramp = np.ones(len(wave))
    ramp[:count] = np.linspace(0.0, 1.0, count)
    shaped: np.ndarray = wave * ramp
    return shaped


def _faded(wave: np.ndarray, attack: float, release: float) -> np.ndarray:
    # Open and close a sound with short ramps, so it never clicks.
    rise = min(int(SAMPLE_RATE * attack), len(wave))
    fall = min(int(SAMPLE_RATE * release), len(wave))
    ramp = np.ones(len(wave))
    ramp[:rise] = np.linspace(0.0, 1.0, rise)
    ramp[len(wave) - fall :] *= np.linspace(1.0, 0.0, fall)
    shaped: np.ndarray = wave * ramp
    return shaped


def _tone(
    seconds: float, start: float, end: float, decay: float
) -> np.ndarray:
    # A sine gliding from `start` to `end` Hz, fading out.
    count = int(SAMPLE_RATE * seconds)
    freq = np.linspace(start, end, count)
    phase = np.cumsum(freq) * 2 * np.pi / SAMPLE_RATE
    shaped: np.ndarray = np.sin(phase) * _envelope(count, decay)
    return shaped


def _ring(
    seconds: float, freq: float, parts: Sequence[tuple[float, float, float]]
) -> np.ndarray:
    # A struck thing: partials of `freq`, each (ratio, loudness, decay).
    count = int(SAMPLE_RATE * seconds)
    t = np.arange(count) / SAMPLE_RATE
    wave = np.zeros(count)
    for ratio, loudness, decay in parts:
        wave += (
            loudness
            * np.sin(2 * np.pi * freq * ratio * t)
            * np.exp(-decay * t * (1.0 / seconds))
        )
    return wave


BELL = ((1.0, 1.0, 6.0), (2.76, 0.4, 9.0), (5.4, 0.15, 14.0))
"""Partials of a soft bell: ratio, loudness and decay of each."""


def _layers(*parts: tuple[float, np.ndarray]) -> np.ndarray:
    # Lay sounds over one another, each starting after its delay in seconds.
    end = max(int(delay * SAMPLE_RATE) + len(wave) for delay, wave in parts)
    out = np.zeros(end)
    for delay, wave in parts:
        start = int(delay * SAMPLE_RATE)
        out[start : start + len(wave)] += wave
    return out


def _grains(count: int, density: float, seed: int) -> np.ndarray:
    # A pattern of crackle, 0 to 1: `density` of the samples start a grain.
    rng = np.random.default_rng(seed)
    pulses = (rng.random(count) < density).astype(float)
    grains = _lowpass(pulses, 0.8)
    return grains / (float(np.max(grains)) or 1.0)


def _resampled(wave: np.ndarray, factor: float) -> np.ndarray:
    # Play a wave `factor` times faster, so higher and shorter.
    count = max(2, int(len(wave) / factor))
    shifted: np.ndarray = np.interp(
        np.arange(count) * factor, np.arange(len(wave)), wave
    )
    return shifted


def _pitch(variant: int) -> float:
    return _PITCHES[variant % len(_PITCHES)]


@dataclass(frozen=True, slots=True)
class _Step:
    """How a footstep on one kind of ground sounds."""

    thump: float = 0.0
    """Pitch of the dull knock of the foot, in Hz; 0 for none."""
    thump_gain: float = 0.0
    thump_decay: float = 16.0
    hiss: float = 0.1
    """Seconds of the rustle or crunch."""
    hiss_decay: float = 6.0
    hiss_gain: float = 1.0
    hiss_low: float = 0.5
    """Low pass of the rustle: nearer 1 is darker."""
    hiss_high: float = 0.8
    """High pass of the rustle: nearer 1 lets less low sound through."""
    grain: float = 0.0
    """Density of the grains the rustle is cut into: sand and snow crunch."""
    rings: tuple[tuple[float, float, float], ...] = ()
    """Pitch, loudness and decay of what rings: wood, metal and glass."""
    attack: float = 0.004
    thump_time: float = 0.1
    """Seconds the knock lasts."""
    ring_time: float = 0.12
    """Seconds the rings last."""


def _step(voice: _Step, variant: int) -> np.ndarray:
    pitch = _pitch(variant)
    seed = _SEED + 41 * variant
    parts: list[tuple[float, np.ndarray]] = []
    if voice.thump > 0:
        parts.append((
            0.0,
            _tone(
                voice.thump_time,
                voice.thump * pitch,
                voice.thump * pitch * 0.6,
                voice.thump_decay,
            )
            * voice.thump_gain,
        ))
    rustle = _band(
        _white(int(SAMPLE_RATE * voice.hiss), seed),
        below=voice.hiss_high,
        above=voice.hiss_low,
    )
    count = len(rustle)
    rustle *= _envelope(count, voice.hiss_decay)
    if voice.grain > 0:
        rustle *= 0.25 + 0.75 * _grains(count, voice.grain, seed)
    parts.append((0.0, _softened(rustle, voice.attack) * voice.hiss_gain * 4))
    parts.extend(
        (
            0.0,
            _ring(voice.ring_time, freq * pitch, ((1.0, gain, decay),)),
        )
        for freq, gain, decay in voice.rings
    )
    return _layers(*parts)


STEPS = {
    "grass": _Step(
        thump=95,
        thump_gain=0.25,
        hiss=0.12,
        hiss_decay=5.0,
        hiss_low=0.5,
        hiss_high=0.8,
        attack=0.018,
    ),
    "dirt": _Step(
        thump=70,
        thump_gain=0.9,
        thump_decay=15,
        hiss=0.07,
        hiss_decay=9.0,
        hiss_gain=0.45,
        hiss_low=0.78,
        hiss_high=0.93,
        attack=0.006,
    ),
    "stone": _Step(
        thump=130,
        thump_gain=0.3,
        thump_decay=30,
        hiss=0.035,
        hiss_decay=22.0,
        hiss_low=0.15,
        hiss_high=0.55,
        rings=((2100.0, 0.18, 40.0),),
        attack=0.001,
    ),
    "sand": _Step(
        hiss=0.17,
        hiss_decay=4.5,
        hiss_low=0.35,
        hiss_high=0.7,
        grain=0.05,
        attack=0.012,
    ),
    "snow": _Step(
        thump=60,
        thump_gain=0.2,
        hiss=0.15,
        hiss_decay=5.5,
        hiss_low=0.42,
        hiss_high=0.6,
        grain=0.09,
        rings=((1750.0, 0.05, 12.0),),
        attack=0.008,
    ),
    "wood": _Step(
        thump=150,
        thump_gain=1.0,
        thump_decay=20,
        hiss=0.03,
        hiss_decay=25.0,
        hiss_gain=0.3,
        hiss_low=0.3,
        hiss_high=0.6,
        rings=((310.0, 0.45, 26.0), (520.0, 0.2, 35.0)),
        attack=0.001,
    ),
    "metal": _Step(
        hiss=0.02,
        hiss_decay=30.0,
        hiss_gain=0.5,
        hiss_low=0.2,
        hiss_high=0.5,
        rings=(
            (830.0, 0.5, 13.0),
            (1330.0, 0.35, 18.0),
            (2190.0, 0.25, 24.0),
        ),
        attack=0.001,
    ),
    "glass": _Step(
        hiss=0.02,
        hiss_decay=30.0,
        hiss_gain=0.3,
        hiss_low=0.2,
        hiss_high=0.5,
        rings=(
            (1500.0, 0.5, 20.0),
            (2430.0, 0.35, 28.0),
            (3300.0, 0.15, 35.0),
        ),
        attack=0.001,
    ),
    "mud": _Step(
        thump=55,
        thump_gain=0.8,
        thump_decay=12,
        hiss=0.13,
        hiss_decay=6.0,
        hiss_gain=0.55,
        hiss_low=0.88,
        hiss_high=0.95,
        grain=0.02,
        rings=((190.0, 0.12, 14.0),),
        attack=0.02,
    ),
}
"""Footsteps by the kind of ground. Water is made apart, in `_wade`."""
NOISY_STEPS = ("grass", "stone", "sand", "snow", "mud")
"""Footsteps that are mostly noise and need a duller top."""
WATER_STEP = "water"
"""The surface of wading, which has its own recipe."""


@dataclass(frozen=True, slots=True)
class _Blow:
    """How a block sounds when it is broken, put down or hit.

    Every number is a multiple of what a footstep on the same stuff has.
    """

    length: float
    """Multiple of the rustle's length."""
    decay: float
    """Multiple of the rustle's decay: under 1 dies away more slowly."""
    thump: float
    """Multiple of the knock's loudness."""
    rings: float
    """Multiple of the rings' loudness."""
    ring_decay: float
    """Multiple of the rings' decay."""
    thump_time: float
    ring_time: float
    level: float
    """Loudness of the sound against the rest."""


BLOWS = {
    "break": _Blow(
        length=2.4,
        decay=0.45,
        thump=1.6,
        rings=1.3,
        ring_decay=0.5,
        thump_time=0.14,
        ring_time=0.22,
        level=1.0,
    ),
    "place": _Blow(
        length=1.0,
        decay=1.2,
        thump=2.2,
        rings=0.8,
        ring_decay=1.0,
        thump_time=0.08,
        ring_time=0.1,
        level=0.85,
    ),
    "hit": _Blow(
        length=1.4,
        decay=0.8,
        thump=1.4,
        rings=1.0,
        ring_decay=0.9,
        thump_time=0.1,
        ring_time=0.12,
        level=0.85,
    ),
}
"""The sounds a block makes, by what is done to it: `break_<ground>`,
`place_<ground>` and `hit_<ground>`. Stone, the plain ground, keeps the bare
names `break`, `place` and `hit`."""
PLAIN_BLOCK_SURFACE = "stone"
"""The ground whose block sounds have no suffix."""


def _blow(voice: _Step, blow: _Blow, variant: int) -> np.ndarray:
    # A step on the stuff, longer and heavier by what is done to it.
    return _step(
        replace(
            voice,
            hiss=voice.hiss * blow.length,
            hiss_decay=voice.hiss_decay * blow.decay,
            thump_gain=voice.thump_gain * blow.thump,
            thump_time=blow.thump_time,
            ring_time=blow.ring_time,
            rings=tuple(
                (freq, gain * blow.rings, decay * blow.ring_decay)
                for freq, gain, decay in voice.rings
            ),
        ),
        variant,
    )


def plain_of(name: str) -> str | None:
    """Find the plain sound a sound of one kind of ground stands for.

    A resource pack that only has `break` still changes `break_wood`.

    Returns:
        str | None: The bare name (`break`), or `None` for a sound that is
        not one of the block sounds.

    """
    action, _, ground = name.partition("_")
    return action if ground and action in BLOWS else None


def _wade(variant: int) -> np.ndarray:
    # A foot pushing through shallow water: a soft wash and a blip or two.
    seed = _SEED + 17 * variant
    pitch = _pitch(variant)
    wash = _softened(_noise(0.22, 4.0, low=0.85, seed=seed), 0.035) * 5.0
    rng = np.random.default_rng(seed)
    blips = [
        (
            float(rng.uniform(0.02, 0.12)),
            _tone(0.05, 260 * pitch, 640 * pitch, 7.0) * 0.5,
        )
        for _ in range(1 + variant % 2)
    ]
    return _layers((0.0, wash), *blips)


def _crunchy(seconds: float, density: float, seed: int) -> np.ndarray:
    # Crackling noise that dies away: paper, sand, claws on stone.
    count = int(SAMPLE_RATE * seconds)
    base = _band(_white(count, seed), below=0.6, above=0.3)
    crackle = base * (0.1 + _grains(count, density, seed + 1))
    shaped: np.ndarray = crackle * _envelope(count, 3.5)
    return shaped


def _jab(variant: int) -> np.ndarray:
    # A fist cutting the air: a short rise and fall of airy noise.
    count = int(SAMPLE_RATE * 0.13)
    air = _band(_white(count, 5 + variant), below=0.8, above=0.4)
    swell = np.sin(np.linspace(0.0, np.pi, count)) ** 2
    shaped: np.ndarray = air * swell
    return shaped * 4.0


def _thump(variant: int) -> np.ndarray:
    # A blow landing on a creature: a body thud and a short squelch.
    pitch = _pitch(variant)
    return _layers(
        (0.0, _tone(0.13, 170 * pitch, 70 * pitch, 9.0)),
        (0.0, _noise(0.1, 9.0, low=0.78, seed=21 + variant) * 0.7),
    )


def _thud(_variant: int) -> np.ndarray:
    # A blow on something that does not give: dull, deep, no ring.
    return _layers(
        (0.0, _tone(0.22, 96, 58, 7.0)),
        (0.0, _noise(0.12, 12.0, low=0.93, seed=23) * 1.5),
    )


def _crumple(_variant: int) -> np.ndarray:
    # Paper squeezed in a hand.
    return _softened(_crunchy(0.34, 0.06, 41), 0.015) * 5.0


def _sand_land(_variant: int) -> np.ndarray:
    # A heap of sand settling: a soft thump and a hush.
    return _layers(
        (0.0, _tone(0.12, 95, 60, 8.0) * 0.8),
        (
            0.0,
            _softened(
                _band(
                    _white(int(SAMPLE_RATE * 0.2), 29), below=0.85, above=0.6
                )
                * _envelope(int(SAMPLE_RATE * 0.2), 5.0),
                0.01,
            )
            * 4.0,
        ),
    )


def _crush(_variant: int) -> np.ndarray:
    # Something heavy coming down on something: thud, then a crunch.
    return _layers(
        (0.0, _tone(0.22, 85, 42, 6.0)),
        (0.0, _crunchy(0.22, 0.1, 47) * 2.0),
    )


def _glass_break(variant: int) -> np.ndarray:
    # Glass or obsidian giving way: a bright shatter and a few shards.
    pitch = _pitch(variant)
    rng = np.random.default_rng(53 + variant)
    shatter = _noise(0.2, 7.0, low=0.15, seed=53 + variant) * 0.7
    shards = [
        (
            float(rng.uniform(0.0, 0.16)),
            _ring(
                0.14,
                float(rng.uniform(1800, 3400)) * pitch,
                ((1.0, 0.25, 14.0), (2.3, 0.1, 18.0)),
            ),
        )
        for _ in range(5)
    ]
    return _layers((0.0, shatter), *shards)


def _shoot(variant: int) -> np.ndarray:
    # A bowstring let go: a plucked twang that falls a little, and a hiss.
    pitch = _pitch(variant)
    return _layers(
        (0.0, _tone(0.16, 300 * pitch, 210 * pitch, 11.0)),
        (0.0, _ring(0.16, 620 * pitch, ((1.0, 0.25, 12.0), (1.5, 0.1, 16.0)))),
        (0.0, _noise(0.05, 9.0, low=0.3, seed=151 + variant) * 0.4),
    )


def _throw(variant: int) -> np.ndarray:
    # Something thrown or slung: a short rush of air.
    count = int(SAMPLE_RATE * 0.1)
    air = _band(_white(count, 153 + variant), below=0.7, above=0.35)
    swell = np.sin(np.linspace(0.0, np.pi, count)) ** 1.5
    shaped: np.ndarray = air * swell
    return shaped * 4.0


def _arrow_hit(variant: int) -> np.ndarray:
    # An arrow biting into a block: a short knock and a quiver.
    pitch = _pitch(variant)
    return _layers(
        (0.0, _tone(0.08, 210 * pitch, 110 * pitch, 14.0)),
        (0.0, _ring(0.14, 700 * pitch, ((1.0, 0.3, 28.0), (2.2, 0.1, 30.0)))),
        (0.0, _noise(0.03, 8.0, low=0.5, seed=157 + variant) * 0.5),
    )


def _splat(variant: int) -> np.ndarray:
    # Something soft bursting on a wall: a wet slap and a blip.
    pitch = _pitch(variant)
    return _layers(
        (
            0.0,
            _softened(_noise(0.13, 8.0, low=0.82, seed=159 + variant), 0.004),
        ),
        (0.0, _tone(0.12, 260 * pitch, 90 * pitch, 10.0) * 0.7),
        (0.03, _tone(0.05, 320 * pitch, 520 * pitch, 8.0) * 0.3),
    )


def _deny(_variant: int) -> np.ndarray:
    # "Not that": two short low notes, the second lower.
    return _layers(
        (0.0, _tone(0.07, 230, 210, 14.0)),
        (0.08, _tone(0.09, 170, 140, 12.0)),
    )


def _tool_break(variant: int) -> np.ndarray:
    # A tool giving up: a sharp snap, a splintering crackle and a clunk.
    pitch = _pitch(variant)
    return _layers(
        (0.0, _noise(0.04, 14.0, low=0.2, seed=161 + variant) * 1.2),
        (0.0, _ring(0.12, 1400 * pitch, ((1.0, 0.4, 30.0), (1.7, 0.2, 34.0)))),
        (0.03, _crunchy(0.18, 0.12, 163 + variant) * 1.4),
        (0.05, _tone(0.14, 140 * pitch, 80 * pitch, 12.0) * 0.8),
    )


def _waypoint(_variant: int) -> np.ndarray:
    # A marker set down: two soft bell notes, the second higher.
    return _layers(
        (0.0, _ring(0.4, 660, BELL)),
        (0.1, _ring(0.4, 990, BELL) * 0.8),
    )


def _map_open(_variant: int) -> np.ndarray:
    # A map unfolded: rustle and a rising breath.
    return _layers(
        (0.0, _crunchy(0.24, 0.08, 61) * 1.5),
        (0.0, _softened(_tone(0.2, 300, 480, 7.0), 0.04) * 0.25),
    )


def _map_close(_variant: int) -> np.ndarray:
    # Folded again: shorter, falling.
    return _layers(
        (0.0, _crunchy(0.17, 0.08, 67) * 1.5),
        (0.0, _softened(_tone(0.14, 480, 300, 8.0), 0.03) * 0.25),
    )


def _ready(_variant: int) -> np.ndarray:
    # A world is ready: three gentle rising notes.
    return _layers(
        (0.0, _ring(0.34, 523, BELL)),
        (0.1, _ring(0.34, 659, BELL)),
        (0.2, _ring(0.46, 784, BELL)),
    )


def _achievement(_variant: int) -> np.ndarray:
    # A little fanfare: a rising arpeggio ending on a shimmering chord.
    notes = (523.0, 659.0, 784.0, 1047.0)
    parts = [
        (index * 0.075, _ring(0.4, freq, BELL))
        for index, freq in enumerate(notes)
    ]
    shimmer = (1319, 0.7), (1568, 0.5)
    parts.extend(
        (0.3, _ring(0.5, freq, BELL) * gain) for freq, gain in shimmer
    )
    return _layers(*parts)


def _hook_fire(_variant: int) -> np.ndarray:
    # A hook flung out on its line: a twang and a short rising rush.
    return _layers(
        (0.0, _tone(0.12, 380, 1100, 14.0) * 0.5),
        (
            0.0,
            _softened(
                _band(
                    _white(int(SAMPLE_RATE * 0.14), 71), below=0.7, above=0.3
                )
                * np.linspace(0.2, 1.0, int(SAMPLE_RATE * 0.14))
                * _envelope(int(SAMPLE_RATE * 0.14), 4.0),
                0.01,
            )
            * 3.0,
        ),
    )


def _hook_latch(_variant: int) -> np.ndarray:
    # The hook biting into stone: a metal tick and a dull knock.
    return _layers(
        (0.0, _ring(0.12, 1800, ((1.0, 0.5, 22.0), (1.5, 0.3, 26.0)))),
        (0.0, _tone(0.1, 130, 80, 9.0) * 0.9),
        (0.0, _noise(0.02, 25.0, low=0.2, seed=73) * 1.2),
    )


def _hook_release(_variant: int) -> np.ndarray:
    # The line going slack: a soft rattle falling away.
    return _layers(
        (0.0, _tone(0.12, 620, 300, 11.0) * 0.4),
        (0.0, _noise(0.1, 12.0, low=0.3, seed=79) * 0.9),
        (0.05, _ring(0.1, 900, ((1.0, 0.25, 20.0),))),
    )


def _claw(variant: int) -> np.ndarray:
    # Claws dragged down a wall: a rough scrape that fades.
    return _softened(_crunchy(0.2, 0.18, 83 + variant), 0.02) * 4.0


def _clang(_variant: int) -> np.ndarray:
    # A hammer on an anvil, twice, the second blow softer.
    anvil = ((1.0, 1.0, 7.0), (2.5, 0.6, 10.0), (4.25, 0.35, 14.0))
    return _layers(
        (0.0, _ring(0.45, 520, anvil)),
        (0.0, _noise(0.02, 25.0, low=0.15, seed=89) * 1.5),
        (0.2, _ring(0.3, 470, anvil) * 0.6),
    )


def _clack(_variant: int) -> np.ndarray:
    # A shuttle thrown through a loom: two quick wooden knocks.
    knock = _layers(
        (0.0, _tone(0.05, 320, 190, 12.0)),
        (0.0, _noise(0.03, 15.0, low=0.4, seed=97)),
    )
    return _layers((0.0, knock), (0.07, _tone(0.05, 380, 230, 12.0) * 0.8))


def _blip(freq: float, rise: float, seconds: float = 0.07) -> np.ndarray:
    # A bubble rising to the top: a short sweep up.
    return _tone(seconds, freq, freq * rise, 9.0) * 0.6


def _brew(_variant: int) -> np.ndarray:
    # Liquid bubbling in a glass still: a handful of rising bubbles.
    rng = np.random.default_rng(101)
    bubbles = [
        (
            float(rng.uniform(0.0, 0.34)),
            _blip(float(rng.uniform(260, 520)), 1.8),
        )
        for _ in range(6)
    ]
    steam = _softened(_noise(0.42, 4.0, low=0.5, seed=103) * 0.25, 0.06)
    return _layers((0.0, steam), *bubbles)


def _simmer(_variant: int) -> np.ndarray:
    # A pot on the boil, low: soft pops over a gentle hiss.
    rng = np.random.default_rng(107)
    pops = [
        (
            float(rng.uniform(0.0, 0.4)),
            _blip(float(rng.uniform(140, 260)), 1.5, seconds=0.05) * 0.8,
        )
        for _ in range(7)
    ]
    hush = _softened(_noise(0.46, 3.0, low=0.6, seed=109) * 0.4, 0.08)
    return _layers((0.0, hush), *pops)


def _chisel(_variant: int) -> np.ndarray:
    # A mason's chisel on stone: three sharp taps.
    tap = _layers(
        (0.0, _noise(0.02, 18.0, low=0.15, seed=113) * 1.2),
        (0.0, _ring(0.06, 2600, ((1.0, 0.4, 30.0),))),
        (0.0, _tone(0.04, 150, 110, 12.0) * 0.4),
    )
    return _layers((0.0, tap), (0.09, tap * 0.8), (0.19, tap * 0.9))


def _chirp_wave(
    seconds: float, start: float, end: float, vibrato: float
) -> np.ndarray:
    # One bird note: a sweep with a flutter, swelling and fading smoothly.
    count = int(SAMPLE_RATE * seconds)
    t = np.arange(count) / SAMPLE_RATE
    freq = np.linspace(start, end, count) * (
        1.0 + 0.04 * np.sin(2 * np.pi * vibrato * t)
    )
    phase = np.cumsum(freq) * 2 * np.pi / SAMPLE_RATE
    swell = np.sin(np.linspace(0.0, np.pi, count)) ** 2
    shaped: np.ndarray = np.sin(phase) * swell
    return shaped


BIRD_SONGS = 6
"""How many different bird calls there are."""


def _bird(variant: int) -> np.ndarray:
    # Six songs: rising chirps, a falling and rising call, a trill, a pair
    # of slurs, a long whistle and a stuttering chatter.
    match variant % BIRD_SONGS:
        case 0:
            parts = [
                (i * 0.1, _chirp_wave(0.07, 2900 + 120 * i, 3700, 30))
                for i in range(3)
            ]
        case 1:
            parts = [
                (0.0, _chirp_wave(0.14, 3500, 2800, 18)),
                (0.17, _chirp_wave(0.1, 2800, 3900, 24)),
            ]
        case 2:
            parts = [
                (i * 0.045, _chirp_wave(0.035, 3300 + 600 * (i % 2), 3600, 0))
                for i in range(6)
            ]
        case 3:
            parts = [
                (0.0, _chirp_wave(0.09, 2600, 3300, 22)),
                (0.12, _chirp_wave(0.09, 3300, 2400, 22)),
                (0.26, _chirp_wave(0.12, 2400, 3000, 26)),
            ]
        case 4:
            parts = [(0.0, _chirp_wave(0.3, 2300, 2900, 9))]
        case _:
            parts = [
                (i * 0.07, _chirp_wave(0.04, 3800 - 150 * i, 3400, 20))
                for i in range(4)
            ]
    return _layers(*parts) * 0.8


CHIRP_CUT = 0.3
"""Share of a cricket pulse that is silent."""


def _cricket(variant: int) -> np.ndarray:
    # Three quick pulses of a high tone, like a cricket.
    count = int(SAMPLE_RATE * 0.3)
    t = np.arange(count) / SAMPLE_RATE
    gate = np.sin(2 * np.pi * 30 * t) > CHIRP_CUT
    pulses = _lowpass(gate.astype(float), 0.8)
    pitch = (1.0, 0.95, 1.04, 0.98, 1.07)[variant % 5]
    shaped: np.ndarray = (
        np.sin(2 * np.pi * 3900 * pitch * t) * pulses * _envelope(count, 2.0)
    )
    return shaped


def _drip(variant: int) -> np.ndarray:
    pitch = _pitch(variant)
    return _tone(0.16, 1500 * pitch, 700 * pitch, 9.0)


def _bed(
    seconds: float,
    shape: Callable[[np.ndarray], np.ndarray],
    seed: int,
    *,
    sparse: float = 0.0,
) -> np.ndarray:
    # Noise with the spectrum `shape` gives, made in the frequency domain, so
    # its end runs into its beginning with no seam. `sparse` swaps the noise
    # for that many random taps a second.
    count = int(SAMPLE_RATE * seconds)
    rng = np.random.default_rng(seed)
    freqs = np.fft.rfftfreq(count, 1.0 / SAMPLE_RATE)
    if sparse > 0:
        taps = np.zeros(count)
        at = rng.integers(0, count, int(sparse * seconds))
        taps[at] = rng.uniform(0.3, 1.0, len(at))
        source = np.fft.rfft(taps)
    else:
        source = np.fft.rfft(rng.normal(size=count))
    wave: np.ndarray = np.fft.irfft(source * shape(freqs), n=count)
    return wave / (float(np.std(wave)) or 1.0)


def _swell(count: int, *cycles: tuple[int, float, float]) -> np.ndarray:
    # Slow ups and downs that come round to where they began: a sum of
    # (whole cycles over the bed, depth, phase) around 1, kept above zero.
    x = np.arange(count) / count
    level = np.ones(count)
    for whole, depth, phase in cycles:
        level += depth * np.sin(2 * np.pi * whole * x + phase)
    shaped: np.ndarray = np.maximum(level, 0.1)
    return shaped


BED_SECONDS = 6.0
"""Length of a bed that loops."""


def _wind(_variant: int) -> np.ndarray:
    # A low rolling roar with a hiss riding on it, both swelling in gusts.
    count = int(SAMPLE_RATE * BED_SECONDS)
    low = _bed(
        BED_SECONDS,
        lambda f: (f / (f + 50.0)) / (1.0 + (f / 380.0) ** 2),
        201,
    )
    hiss = _bed(
        BED_SECONDS,
        lambda f: (
            ((f / 700.0) / (1.0 + (f / 700.0) ** 2))
            / (1.0 + (f / 2500.0) ** 2)
        ),
        202,
    )
    return low * _swell(
        count, (1, 0.35, 0.3), (3, 0.15, 1.1)
    ) + 0.45 * hiss * _swell(count, (2, 0.5, 0.9), (5, 0.2, 2.0))


def _rain_open(_variant: int) -> np.ndarray:
    # Rain on open ground: a broad hiss with fine drops in it.
    count = int(SAMPLE_RATE * BED_SECONDS)
    hiss = _bed(
        BED_SECONDS,
        lambda f: (
            ((f / 1300.0) ** 2 / (1.0 + (f / 1300.0) ** 2))
            / (1.0 + (f / 4500.0) ** 2)
        ),
        211,
    )
    drops = _bed(
        BED_SECONDS,
        lambda f: (f / 2500.0) / (1.0 + (f / 2500.0) ** 2),
        212,
        sparse=220.0,
    )
    return (0.7 * hiss + 0.45 * drops) * _swell(count, (2, 0.08, 0.4))


def _rain_roof(_variant: int) -> np.ndarray:
    # Rain heard from under a roof: a muffled drumming of fat drops.
    count = int(SAMPLE_RATE * BED_SECONDS)
    drumming = _bed(
        BED_SECONDS,
        lambda f: 1.0 / (1.0 + ((f - 380.0) / 170.0) ** 2),
        221,
        sparse=75.0,
    )
    muffled = _bed(
        BED_SECONDS,
        lambda f: (f / (f + 80.0)) / (1.0 + (f / 900.0) ** 2),
        222,
    )
    return (0.8 * drumming + 0.5 * muffled) * _swell(count, (2, 0.1, 1.3))


def _rumble(_variant: int) -> np.ndarray:
    # Deep underground: a very low, slowly shifting rumble.
    count = int(SAMPLE_RATE * BED_SECONDS)
    deep = _bed(
        BED_SECONDS,
        lambda f: (f / (f + 18.0)) / (1.0 + (f / 70.0) ** 3),
        231,
    )
    return deep * _swell(count, (1, 0.3, 0.2), (2, 0.15, 2.4))


def _eat(variant: int) -> np.ndarray:
    # A few bites of something crisp: crunches with a soft knock under each.
    pitch = _pitch(variant)
    bite = _layers(
        (0.0, _crunchy(0.09, 0.16, 131 + variant) * 1.6),
        (0.0, _tone(0.07, 150 * pitch, 90 * pitch, 14.0) * 0.5),
    )
    return _layers((0.0, bite), (0.15, bite * 0.8), (0.29, bite * 0.9))


def _drink(variant: int) -> np.ndarray:
    # Gulps: a few quick low blips falling in pitch, with a wet hush.
    pitch = _pitch(variant)
    gulps = [
        (
            0.14 * index,
            _tone(0.09, (330 - 30 * index) * pitch, 160 * pitch, 11.0) * 0.6,
        )
        for index in range(3)
    ]
    hush = _softened(_noise(0.4, 3.5, low=0.8, seed=137 + variant) * 0.3, 0.05)
    return _layers((0.0, hush), *gulps)


def _boss_windup(_variant: int) -> np.ndarray:
    # A boss gathering itself: a low swelling moan with a growl in it.
    count = int(SAMPLE_RATE * 0.7)
    rise = np.sin(np.linspace(0.0, np.pi / 2, count)) ** 2
    moan = _tone(0.7, 70, 150, 0.0) * rise
    growl = _noise(0.7, 0.0, low=0.9, seed=139) * rise * 0.8
    return moan + growl


def _boss_volley(_variant: int) -> np.ndarray:
    # A boss letting go: a heavy rush that opens and dies away.
    count = int(SAMPLE_RATE * 0.4)
    rush = _band(_white(count, 141), below=0.8, above=0.35)
    swell = np.sin(np.linspace(0.0, np.pi, count)) ** 2 * _envelope(count, 2.0)
    return _layers(
        (0.0, rush * swell * 3.0),
        (0.0, _tone(0.3, 200, 90, 6.0) * 0.6),
    )


def _boss_roar(_variant: int) -> np.ndarray:
    # A boss going down: a long low roar sinking to a rumble.
    count = int(SAMPLE_RATE * 0.85)
    t = np.arange(count) / SAMPLE_RATE
    freq = np.linspace(150, 45, count) * (
        1.0 + 0.06 * np.sin(2 * np.pi * 9 * t)
    )
    voice = np.sin(np.cumsum(freq) * 2 * np.pi / SAMPLE_RATE)
    swell = np.sin(np.linspace(0.0, np.pi, count)) ** 0.8 * _envelope(
        count, 2.0
    )
    grit = _noise(0.85, 0.0, low=0.85, seed=143)
    return (voice + 0.6 * grit) * swell


def _boss_spawn(_variant: int) -> np.ndarray:
    # A boss arriving: a low fifth that swells like a horn and a deep boom.
    count = int(SAMPLE_RATE * 0.8)
    swell = np.sin(np.linspace(0.0, np.pi, count)) ** 1.5
    horn = (
        _tone(0.8, 98, 104, 0.0)
        + 0.7 * _tone(0.8, 147, 156, 0.0)
        + 0.3 * _tone(0.8, 196, 208, 0.0)
    )
    return _layers(
        (0.0, horn * swell),
        (0.0, _tone(0.5, 70, 40, 5.0) * 0.8),
    )


def _boss_phase(_variant: int) -> np.ndarray:
    # A boss changing: a sharp falling stab of two clashing notes.
    stab = _tone(0.4, 330, 300, 5.0) + 0.8 * _tone(0.4, 466, 420, 5.0)
    return _layers(
        (0.0, stab * 0.6),
        (0.0, _noise(0.08, 10.0, low=0.5, seed=191) * 0.8),
        (0.0, _tone(0.3, 110, 55, 7.0) * 0.8),
    )


def _thunder(variant: int) -> np.ndarray:
    # A crack that rolls away: a dull knock, then rumble that swells again
    # once or twice as it dies down.
    seed = 151 + 7 * variant
    crack = _softened(_noise(0.25, 9.0, low=0.5, seed=seed), 0.01)
    roll = _softened(_noise(2.4, 2.6, low=0.9, seed=seed + 1), 0.08)
    echo = _softened(_noise(1.6, 3.2, low=0.93, seed=seed + 2), 0.2)
    return _layers((0.0, crack * 0.5), (0.0, roll), (0.7, echo * 0.7))


def _creak(
    seconds: float, start: float, end: float, seed: int, *, rasp: float
) -> np.ndarray:
    # A hinge or a board giving: a low tone sliding between two pitches, with
    # a flutter in it and some rasp, swelling and dying away smoothly.
    count = int(SAMPLE_RATE * seconds)
    t = np.arange(count) / SAMPLE_RATE
    freq = np.linspace(start, end, count) * (
        1.0 + 0.05 * np.sin(2 * np.pi * 23 * t)
    )
    tone = np.sin(np.cumsum(freq) * 2 * np.pi / SAMPLE_RATE)
    grit = _band(_white(count, seed), below=0.7, above=0.4)
    swell = np.sin(np.linspace(0.0, np.pi, count)) ** 1.5
    shaped: np.ndarray = (tone + rasp * grit) * swell
    return shaped


def _latch(pitch: float) -> np.ndarray:
    # A small wooden click: a tick of noise and a short knock.
    return _layers(
        (0.0, _noise(0.015, 20.0, low=0.3, seed=167) * 1.0),
        (0.0, _tone(0.05, 260 * pitch, 160 * pitch, 14.0) * 0.6),
    )


def _ui_hover(_variant: int) -> np.ndarray:
    # The mouse coming onto a button: a very small, soft tick.
    return _layers(
        (0.0, _tone(0.03, 1900, 1500, 12.0)),
        (0.0, _noise(0.01, 10.0, low=0.5, seed=193) * 0.3),
    )


def _ui_click(_variant: int) -> np.ndarray:
    # A button pressed: a soft, low, rounded click that falls a little.
    return _layers(
        (0.0, _tone(0.06, 900, 560, 10.0)),
        (0.0, _noise(0.012, 12.0, low=0.6, seed=197) * 0.35),
    )


def _door_open(variant: int) -> np.ndarray:
    # A door swung open: the latch lets go, then the hinge creaks.
    return _layers(
        (0.0, _latch(1.0)),
        (0.04, _creak(0.24, 170, 230, 169 + variant, rasp=0.35) * 0.35),
    )


def _door_close(variant: int) -> np.ndarray:
    # A door pushed to: a dull knock of wood on wood and the latch catching.
    return _layers(
        (0.0, _tone(0.12, 150, 80, 12.0)),
        (0.0, _noise(0.05, 12.0, low=0.6, seed=173 + variant) * 0.8),
        (0.05, _latch(0.8) * 0.7),
    )


def _chest_open(variant: int) -> np.ndarray:
    # A lid lifted: the latch, and a hinge creaking upwards.
    return _layers(
        (0.0, _latch(0.9)),
        (0.03, _creak(0.26, 240, 360, 179 + variant, rasp=0.3) * 0.3),
    )


def _chest_close(variant: int) -> np.ndarray:
    # A lid dropped: a hollow wooden thud, a soft rattle inside.
    return _layers(
        (0.0, _tone(0.14, 120, 70, 11.0)),
        (0.0, _noise(0.06, 12.0, low=0.7, seed=181 + variant) * 0.8),
        (0.0, _ring(0.12, 310, ((1.0, 0.3, 26.0), (1.9, 0.12, 30.0)))),
    )


VOICES = (
    "groan",
    "rattle",
    "hiss",
    "squelch",
    "howl",
    "moo",
    "bleat",
    "squeak",
    "cluck",
    "tweet",
    "croak",
)
"""The calls of creatures, by family: `voice_<family>` for a cry of pain or
an idle call, `voice_<family>_death` for the last one."""
DYING_STRETCH, DYING_FALL = 1.7, 0.6
"""How much longer a dying cry is, and how far its pitch sinks."""


def _vocal(
    span: tuple[float, float, float],
    *,
    harmonics: Sequence[float] = (1.0, 0.4, 0.2),
    flutter: tuple[float, float] = (5.0, 0.03),
    tremolo: tuple[float, float] = (0.0, 0.0),
    grit: tuple[float, int] = (0.0, 0),
) -> np.ndarray:
    # A voice: a glide with overtones, a flutter in the pitch, an optional
    # tremor in the loudness and some breath, swelling and fading smoothly.
    seconds, start, end = span
    count = int(SAMPLE_RATE * seconds)
    t = np.arange(count) / SAMPLE_RATE
    freq = np.linspace(start, end, count) * (
        1.0 + flutter[1] * np.sin(2 * np.pi * flutter[0] * t)
    )
    phase = np.cumsum(freq) * 2 * np.pi / SAMPLE_RATE
    wave: np.ndarray = np.sum(
        [
            gain * np.sin((index + 1) * phase)
            for index, gain in enumerate(harmonics)
        ],
        axis=0,
    )
    if tremolo[1] > 0:
        wave *= (
            1.0 - tremolo[1] + tremolo[1] * np.sin(2 * np.pi * tremolo[0] * t)
        )
    if grit[0] > 0:
        wave += grit[0] * _band(_white(count, grit[1]), below=0.7, above=0.3)
    swell = np.sin(np.linspace(0.0, np.pi, count)) ** 0.7
    shaped: np.ndarray = wave * swell
    return shaped


def _stretched(
    seconds: float, start: float, end: float, *, dying: bool
) -> tuple[float, float, float]:
    # The length and pitches of a cry: a dying one is longer and sinks.
    if not dying:
        return seconds, start, end
    return seconds * DYING_STRETCH, start, end * DYING_FALL


def _groan(*, dying: bool) -> np.ndarray:
    # Undead: a low moan with a rasp in it.
    sec, a, b = _stretched(0.4, 140, 95, dying=dying)
    return _vocal((sec, a, b), flutter=(4.0, 0.04), grit=(0.5, 201))


def _rattle(*, dying: bool) -> np.ndarray:
    # Bones: a run of dry clicks, spread out and slower when dying.
    rng = np.random.default_rng(203)
    stretch = DYING_STRETCH if dying else 1.0
    fall = DYING_FALL if dying else 1.0
    taps = 7 if dying else 4
    return _layers(*[
        (
            index * 0.05 * stretch + float(rng.uniform(0.0, 0.015)),
            _ring(
                0.05,
                float(rng.uniform(700, 1100)) * fall ** (index / taps),
                ((1.0, 0.5, 20.0), (2.4, 0.2, 26.0)),
            ),
        )
        for index in range(taps)
    ])


def _hiss(*, dying: bool) -> np.ndarray:
    # Chitin: a breath of air through the teeth, swelling and fading.
    count = int(SAMPLE_RATE * 0.3 * (DYING_STRETCH if dying else 1.0))
    air = _band(_white(count, 205), below=0.75, above=0.3)
    swell = np.sin(np.linspace(0.0, np.pi, count)) ** 1.2
    shaped: np.ndarray = air * swell * 3.0
    return shaped


def _squelch(*, dying: bool) -> np.ndarray:
    # A slime: a wet blip that sinks, with bubbles popping after it.
    sec, a, b = _stretched(0.16, 260, 110, dying=dying)
    blob = _vocal(
        (sec, a, b),
        harmonics=(1.0, 0.2),
        flutter=(28.0, 0.12),
        grit=(0.3, 207),
    )
    stretch = DYING_STRETCH if dying else 1.0
    pops = [
        (0.1 * (index + 1) * stretch, _blip(210 + 40 * index, 1.5, 0.05))
        for index in range(3 if dying else 1)
    ]
    return _layers((0.0, blob), *pops)


def _howl(*, dying: bool) -> np.ndarray:
    # A wolf: a yelp when hurt, a thin whine that falls when dying.
    if dying:
        sec, a, b = _stretched(0.4, 560, 520, dying=True)
        return _vocal((sec, a, b), harmonics=(1.0, 0.3), flutter=(6.0, 0.03))
    return _vocal((0.2, 650, 430), harmonics=(1.0, 0.3), flutter=(14.0, 0.04))


def _moo(*, dying: bool) -> np.ndarray:
    # A cow: a long low lowing.
    sec, a, b = _stretched(0.45, 130, 115, dying=dying)
    return _vocal((sec, a, b), harmonics=(1.0, 0.7, 0.4), flutter=(5.0, 0.02))


def _bleat(*, dying: bool) -> np.ndarray:
    # A sheep or goat: a nasal quaver, falling a little.
    sec, a, b = _stretched(0.32, 420, 330, dying=dying)
    return _vocal(
        (sec, a, b),
        harmonics=(1.0, 0.6, 0.4),
        flutter=(7.0, 0.03),
        tremolo=(32.0, 0.5),
    )


def _squeak(*, dying: bool) -> np.ndarray:
    # Something small: a thin rising squeak that breaks off.
    sec, a, b = _stretched(0.1, 1500, 2000, dying=dying)
    return _vocal((sec, a, b), harmonics=(1.0, 0.2), flutter=(18.0, 0.04))


def _cluck(*, dying: bool) -> np.ndarray:
    # A hen: quick short clucks, one more of them when dying.
    sec, a, b = _stretched(0.06, 560, 420, dying=dying)
    call = _vocal((sec, a, b), harmonics=(1.0, 0.6, 0.3), grit=(0.3, 209))
    stretch = DYING_STRETCH if dying else 1.0
    return _layers(*[
        (index * 0.09 * stretch, call * (1.0 - 0.15 * index))
        for index in range(3 if dying else 2)
    ])


def _tweet(*, dying: bool) -> np.ndarray:
    # A bird: a pair of short notes, one long falling one when dying.
    if dying:
        return _chirp_wave(0.3, 3800, 2200, 14)
    return _layers(
        (0.0, _chirp_wave(0.06, 3300, 4000, 20)),
        (0.08, _chirp_wave(0.07, 4000, 3200, 20)),
    )


def _croak(*, dying: bool) -> np.ndarray:
    # A frog: a low throaty croak, pulsed.
    sec, a, b = _stretched(0.22, 170, 130, dying=dying)
    return _vocal(
        (sec, a, b),
        harmonics=(1.0, 0.6, 0.3),
        flutter=(3.0, 0.02),
        tremolo=(45.0, 0.6),
        grit=(0.2, 211),
    )


_CALLS: dict[str, Callable[..., np.ndarray]] = {
    "groan": _groan,
    "rattle": _rattle,
    "hiss": _hiss,
    "squelch": _squelch,
    "howl": _howl,
    "moo": _moo,
    "bleat": _bleat,
    "squeak": _squeak,
    "cluck": _cluck,
    "tweet": _tweet,
    "croak": _croak,
}


def _voice(family: str, dying: bool, _variant: int) -> np.ndarray:  # ruff: ignore[boolean-type-hint-positional-argument]
    # What a creature of a family sounds like when it is hurt (or calls out
    # of its own accord), or dies.
    return _CALLS[family](dying=dying)


def _recipes() -> dict[str, Sound]:
    sounds = {
        "break": Sound(
            lambda _v: _noise(0.14, 6.0, low=0.5),
            variants=VARIANTS,
            repitch=True,
        ),
        "place": Sound(
            lambda _v: _noise(0.08, 7.0, low=0.8) + _tone(0.08, 180, 120, 7.0),
            level=0.85,
            variants=VARIANTS,
            repitch=True,
        ),
        "hit": Sound(
            lambda _v: (
                _noise(0.1, 7.0, low=0.2) * 0.6 + _tone(0.1, 300, 100, 6.0)
            ),
            level=0.85,
            variants=VARIANTS,
            repitch=True,
        ),
        "hurt": Sound(
            lambda _v: _tone(0.22, 260, 90, 4.0),
            variants=VARIANTS,
            repitch=True,
        ),
        "splash": Sound(
            lambda _v: _softened(_noise(0.26, 4.5, low=0.7), 0.025),
            variants=VARIANTS,
            repitch=True,
        ),
        "splash_out": Sound(
            lambda _v: _softened(
                _noise(0.16, 7.0, low=0.78) * 0.6
                + _tone(0.16, 1100, 650, 12.0) * 0.3,
                0.02,
            ),
            variants=VARIANTS,
            repitch=True,
        ),
        "drip": Sound(_drip, variants=VARIANTS, level=0.7, bus=Bus.AMBIENCE),
        "bubble": Sound(
            lambda _v: (
                _tone(0.14, 180, 420, 8.0) + _noise(0.14, 9.0, low=0.5) * 0.3
            ),
            level=0.8,
            variants=VARIANTS,
            repitch=True,
        ),
        "growl": Sound(
            lambda _v: (
                _tone(0.45, 220, 120, 2.5) * 0.7 + _noise(0.45, 3.0, low=0.8)
            ),
            variants=VARIANTS,
            repitch=True,
        ),
        "cricket": Sound(
            _cricket, variants=VARIANTS, level=0.45, bus=Bus.AMBIENCE
        ),
        "chat": Sound(
            lambda _v: _tone(0.1, 880, 1320, 5.0),
            level=0.8,
            variants=VARIANTS,
            repitch=True,
        ),
        "pickup": Sound(
            lambda _v: _tone(0.06, 600, 900, 8.0),
            level=0.7,
            variants=VARIANTS,
            repitch=True,
        ),
        "ping": Sound(
            lambda _v: np.concatenate((
                _tone(0.1, 990, 990, 6.0),
                _tone(0.2, 1480, 1480, 6.0),
            )),
            level=0.8,
            variants=VARIANTS,
            repitch=True,
        ),
        "whisper": Sound(
            lambda _v: np.concatenate((
                _softened(_tone(0.07, 1760, 1760, 7.0), 0.01),
                _softened(_tone(0.12, 2350, 2350, 6.0), 0.01),
            )),
            level=0.7,
            variants=VARIANTS,
            repitch=True,
        ),
        "craft": Sound(
            lambda _v: (
                _tone(0.12, 520, 780, 4.0) + _tone(0.12, 780, 1040, 4.0)
            ),
            variants=VARIANTS,
            repitch=True,
        ),
        "jab": Sound(_jab, variants=VARIANTS, level=0.5, soften=DULL),
        "thump": Sound(_thump, variants=VARIANTS),
        "thud": Sound(_thud, level=0.9, variants=VARIANTS, repitch=True),
        "crumple": Sound(
            _crumple, level=0.6, soften=DULL, variants=VARIANTS, repitch=True
        ),
        "sand_land": Sound(
            _sand_land, level=0.6, soften=DULL, variants=VARIANTS, repitch=True
        ),
        "crush": Sound(_crush, variants=VARIANTS, repitch=True),
        "break_glass": Sound(_glass_break, variants=VARIANTS, level=0.9),
        "waypoint": Sound(
            _waypoint, level=0.7, variants=VARIANTS, repitch=True
        ),
        "map_open": Sound(
            _map_open, level=0.5, soften=DULL, variants=VARIANTS, repitch=True
        ),
        "map_close": Sound(
            _map_close,
            level=0.45,
            soften=DULL,
            variants=VARIANTS,
            repitch=True,
        ),
        "ready": Sound(_ready, level=0.65),
        "achievement": Sound(_achievement, level=0.8),
        "hook_fire": Sound(_hook_fire, level=0.7, soften=DULL),
        "hook_latch": Sound(
            _hook_latch, level=0.85, variants=VARIANTS, repitch=True
        ),
        "hook_release": Sound(
            _hook_release, level=0.5, variants=VARIANTS, repitch=True
        ),
        "claw": Sound(_claw, variants=VARIANTS, level=0.4, soften=DULL),
        "clang": Sound(_clang, variants=VARIANTS, repitch=True),
        "clack": Sound(_clack, level=0.9, variants=VARIANTS, repitch=True),
        "brew": Sound(_brew, level=0.7),
        "simmer": Sound(_simmer, level=0.6),
        "chisel": Sound(_chisel, level=0.85, variants=VARIANTS, repitch=True),
        "eat": Sound(_eat, variants=VARIANTS, level=0.55, soften=DULL),
        "drink": Sound(_drink, variants=VARIANTS, level=0.55),
        "deny": Sound(_deny, level=0.5, variants=VARIANTS, repitch=True),
        "tool_break": Sound(_tool_break, variants=VARIANTS, level=0.85),
        "shoot": Sound(_shoot, variants=VARIANTS, level=0.6),
        "throw": Sound(_throw, variants=VARIANTS, level=0.45, soften=DULL),
        "arrow_hit": Sound(_arrow_hit, variants=VARIANTS, level=0.7),
        "splat": Sound(_splat, variants=VARIANTS, level=0.7),
        "ui_hover": Sound(
            _ui_hover, level=0.22, variants=VARIANTS, repitch=True
        ),
        "ui_click": Sound(
            _ui_click, level=0.35, variants=VARIANTS, repitch=True
        ),
        "door_open": Sound(
            _door_open, level=0.6, soften=DULL, variants=VARIANTS, repitch=True
        ),
        "door_close": Sound(
            _door_close, level=0.7, variants=VARIANTS, repitch=True
        ),
        "chest_open": Sound(
            _chest_open,
            level=0.55,
            soften=DULL,
            variants=VARIANTS,
            repitch=True,
        ),
        "chest_close": Sound(
            _chest_close, level=0.65, variants=VARIANTS, repitch=True
        ),
        "boss_windup": Sound(_boss_windup, level=0.8),
        "boss_volley": Sound(_boss_volley, level=0.8, soften=DULL),
        "boss_roar": Sound(_boss_roar, level=0.95),
        "boss_spawn": Sound(_boss_spawn, level=0.6),
        "boss_phase": Sound(_boss_phase, level=0.6),
        "thunder": Sound(
            _thunder,
            variants=VARIANTS,
            repitch=True,
            level=0.9,
            bus=Bus.AMBIENCE,
        ),
        "bird": Sound(
            _bird,
            variants=BIRD_SONGS,
            repitch=True,
            level=0.35,
            bus=Bus.AMBIENCE,
        ),
        "wind": Sound(_wind, level=0.55, bus=Bus.AMBIENCE, loop=True),
        "rain_open": Sound(_rain_open, level=0.5, bus=Bus.AMBIENCE, loop=True),
        "rain_roof": Sound(
            _rain_roof, level=0.55, bus=Bus.AMBIENCE, loop=True
        ),
        "rumble": Sound(_rumble, level=0.6, bus=Bus.AMBIENCE, loop=True),
    }
    for name, voice in STEPS.items():
        sounds[f"step_{name}"] = Sound(
            partial(_step, voice),
            variants=VARIANTS,
            level=0.22,
            soften=DULL if name in NOISY_STEPS else SOFTEN,
        )
    for family in VOICES:
        for dying in (False, True):
            sounds[f"voice_{family}{"_death" if dying else ""}"] = Sound(
                partial(_voice, family, dying),
                variants=VARIANTS,
                repitch=True,
                level=0.5 if dying else 0.4,
                soften=DULL if family in {"hiss", "rattle"} else SOFTEN,
            )
    sounds[f"step_{WATER_STEP}"] = Sound(_wade, variants=VARIANTS, level=0.3)
    for action, blow in BLOWS.items():
        for name, voice in STEPS.items():
            if name == PLAIN_BLOCK_SURFACE or (
                action == "break" and name == "glass"
            ):
                continue  # stone is the bare name; glass shatters apart
            sounds[f"{action}_{name}"] = Sound(
                partial(_blow, voice, blow),
                variants=VARIANTS,
                level=blow.level,
                soften=DULL if name in NOISY_STEPS else SOFTEN,
            )
    return sounds


SOUNDS = _recipes()
"""Every sound there is, by name."""
NAMES = tuple(SOUNDS)
"""The name of every sound that can be played."""
BEDS = tuple(name for name, sound in SOUNDS.items() if sound.loop)
"""The sounds that loop: the ambience beds."""


def _measure(wave: np.ndarray) -> float:
    # The loudness of the sound while it lasts, not counting a quiet tail.
    peak = float(np.max(np.abs(wave)))
    loud = np.nonzero(np.abs(wave) > peak * ACTIVE_SHARE)[0]
    last = int(loud[-1]) + 1 if len(loud) else len(wave)
    return float(np.sqrt(np.mean(wave[:last] ** 2)))


def _rounded(wave: np.ndarray) -> np.ndarray:
    # Round off peaks that stand more than `MAX_CREST` times over the
    # loudness, softly, leaving the rest of the wave as it was.
    knee = MAX_CREST * _measure(wave)
    if knee <= 0 or float(np.max(np.abs(wave))) <= knee:
        return wave
    rounded: np.ndarray = np.tanh(wave / knee) * knee
    return rounded


def render(name: str, variant: int = 0) -> np.ndarray:
    """Make a sound as float samples, shaped and at its loudness.

    Returns:
        np.ndarray: Mono samples, never louder than `PEAK`.

    """
    sound = SOUNDS[name]
    wave = np.asarray(sound.make(variant), dtype=float)
    if sound.repitch:
        wave = _resampled(wave, _pitch(variant))
    wave -= float(np.mean(wave))
    if not sound.loop:
        wave = _lowpass(wave, sound.soften)
        wave = _faded(wave, FADE_IN, FADE_OUT)
        wave = _rounded(wave)
    loudness = _measure(wave) or _EPSILON
    peak = float(np.max(np.abs(wave))) or _EPSILON
    scale = min(TARGET_RMS * sound.level / loudness, PEAK / peak)
    return wave * scale


def synthesize(name: str, variant: int = 0) -> np.ndarray:
    """Make a sound.

    Returns:
        np.ndarray: Signed 16 bit mono samples.

    """
    return (render(name, variant) * 32767).astype(np.int16)
