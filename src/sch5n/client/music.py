# Copyright (c) 2026 Schunche
"""Background music, composed from a few rules so no audio files are needed.

Each track is a slow loop of soft chords with a wandering melody over a
pentatonic scale. They are placeholders: replace freely.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SAMPLE_RATE = 22050
BAR = 4.0
"""Seconds of one bar."""
BARS = 8
PEAK = 0.5
"""Loudest sample, as a share of the full range."""
RMS = 0.1
"""Loudness every track is brought to (the day track, whose peaks reach
`PEAK` first, is the loudest). Without it the cave's sustained low chords
played 3 dB over the day track, a jump when one fades into the other."""


@dataclass(frozen=True, slots=True)
class Track:
    """How one piece of music is made."""

    root: float
    """Frequency of the lowest note, in Hz."""
    scale: tuple[int, ...]
    """Semitones above the root that the melody may use."""
    chords: tuple[tuple[int, ...], ...]
    """Semitones of the notes of each bar's chord, repeating."""
    notes: tuple[int, int]
    """Fewest and most melody notes in a bar."""
    sparse: float
    """Chance that a bar has no melody."""
    pad: float
    """Loudness of the chords."""
    lead: float
    """Loudness of the melody."""


TRACKS = {
    "day": Track(
        262.0,
        (0, 2, 4, 7, 9, 12, 14),
        ((0, 4, 7), (9, 12, 16), (5, 9, 12), (7, 11, 14)),
        (2, 4),
        0.1,
        0.5,
        0.6,
    ),
    "night": Track(
        220.0,
        (0, 3, 5, 7, 10, 12),
        ((0, 3, 7), (-4, 0, 3), (-2, 2, 5), (-5, -1, 2)),
        (1, 2),
        0.35,
        0.55,
        0.45,
    ),
    "cave": Track(
        73.4,
        (0, 7, 12, 19, 24),
        ((0, 7, 12), (0, 7, 14)),
        (0, 1),
        0.6,
        0.7,
        0.3,
    ),
}
"""Every track by name."""


def _note(
    out: np.ndarray, start: float, length: float, freq: float, amp: float
) -> None:
    """Add one soft note, fading in and out, to a float buffer."""
    first = int(start * SAMPLE_RATE)
    count = min(int(length * SAMPLE_RATE), len(out) - first)
    if count <= 0:
        return
    t = np.arange(count) / SAMPLE_RATE
    wave = (
        np.sin(2 * np.pi * freq * t)
        + 0.3 * np.sin(4 * np.pi * freq * t)
        + 0.1 * np.sin(6 * np.pi * freq * t)
    )
    attack = np.minimum(1.0, t / min(0.6, length / 3))
    release = np.minimum(1.0, (length - t) / (length / 2))
    out[first : first + count] += amp * wave * attack * np.maximum(release, 0)


def _frequency(root: float, semitones: int) -> float:
    return root * float(2.0 ** (semitones / 12.0))


def _levelled(wave: np.ndarray) -> np.ndarray:
    # Scale a track to the common loudness, short of `PEAK`.
    peak = float(np.max(np.abs(wave))) or 1.0
    loudness = float(np.sqrt(np.mean(wave**2))) or 1.0
    levelled: np.ndarray = wave * min(PEAK / peak, RMS / loudness)
    return levelled


def compose(name: str) -> np.ndarray:
    """Make a track, ready to loop.

    Returns:
        np.ndarray: Signed 16 bit mono samples.

    """
    track = TRACKS[name]
    rng = np.random.default_rng(sum(map(ord, name)))
    total = int(BAR * BARS * SAMPLE_RATE)
    tail = int(6 * SAMPLE_RATE)
    out = np.zeros(total + tail)
    for bar in range(BARS):
        start = bar * BAR
        chord = track.chords[bar % len(track.chords)]
        for semitones in chord:
            freq = _frequency(track.root / 2, semitones)
            _note(out, start, BAR + 1.5, freq, track.pad * 0.3)
        if rng.random() < track.sparse:
            continue
        low, high = track.notes
        for _ in range(int(rng.integers(low, high + 1))):
            when = start + float(rng.uniform(0, BAR - 1))
            semitones = int(rng.choice(track.scale))
            length = float(rng.uniform(1.0, 2.6))
            _note(
                out,
                when,
                length,
                _frequency(track.root * 2, semitones),
                track.lead * 0.25,
            )
    out[:tail] += out[total:]  # wrap the tails round so the loop is smooth
    out = out[:total]
    return (_levelled(out) * 32767).astype(np.int16)


def pick_track(*, underground: bool, daylight: float) -> str:
    """Choose what plays.

    Returns:
        str: A name in `TRACKS`.

    """
    if underground:
        return "cave"
    return "day" if daylight >= 0.35 else "night"  # ruff: ignore[magic-value-comparison]
