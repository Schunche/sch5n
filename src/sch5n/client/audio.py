# Copyright (c) 2026 Schunche
"""Sound effects, synthesized at start so no audio files are needed.

The sounds are placeholders: short noise bursts and tones. `Audio` plays
them through pygame's mixer at the master and effects volumes, and quietly
does nothing where there is no sound device.
"""

from __future__ import annotations

import logging
from collections import deque
from typing import TYPE_CHECKING, Any

import numpy as np

from sch5n.client.music import compose

if TYPE_CHECKING:
    from sch5n.game.config import Settings

LOGGER = logging.getLogger(__name__)

SAMPLE_RATE = 22050
PEAK = 0.6
"""Loudest sample of a sound, as a share of the full range."""
_SEED = 7


def _envelope(count: int, decay: float) -> np.ndarray:
    return np.exp(-np.linspace(0.0, decay, count))


def _noise(seconds: float, decay: float, *, low: float) -> np.ndarray:
    # Noise fading out; `low` near 1 keeps only the low rumble.
    count = int(SAMPLE_RATE * seconds)
    raw = np.random.default_rng(_SEED).uniform(-1.0, 1.0, count)
    out = np.empty(count)
    last = 0.0
    for index, value in enumerate(raw):
        last = low * last + (1.0 - low) * value
        out[index] = last
    return out * _envelope(count, decay)


def _tone(
    seconds: float, start: float, end: float, decay: float
) -> np.ndarray:
    # A sine gliding from `start` to `end` Hz, fading out.
    count = int(SAMPLE_RATE * seconds)
    freq = np.linspace(start, end, count)
    phase = np.cumsum(freq) * 2 * np.pi / SAMPLE_RATE
    return np.sin(phase) * _envelope(count, decay)


CHIRP_CUT = 0.3
"""Share of a cricket pulse that is silent."""


def _chirp() -> np.ndarray:
    # Three quick pulses of a high tone, like a cricket.
    count = int(SAMPLE_RATE * 0.3)
    t = np.arange(count) / SAMPLE_RATE
    pulses = (np.sin(2 * np.pi * 30 * t) > CHIRP_CUT).astype(float)
    return np.sin(2 * np.pi * 4200 * t) * pulses * _envelope(count, 2.0)


def _recipes() -> dict[str, np.ndarray]:
    return {
        "break": _noise(0.14, 6.0, low=0.5),
        "place": _noise(0.08, 7.0, low=0.8) + _tone(0.08, 180, 120, 7.0),
        "hit": _noise(0.1, 7.0, low=0.2) * 0.6 + _tone(0.1, 300, 100, 6.0),
        "hurt": _tone(0.22, 260, 90, 4.0),
        "splash": _noise(0.3, 3.5, low=0.45) * 0.8,
        "drip": _tone(0.16, 1500, 700, 9.0),
        "bubble": _tone(0.14, 180, 420, 8.0)
        + _noise(0.14, 9.0, low=0.5) * 0.3,
        "growl": _tone(0.45, 220, 120, 2.5) * 0.7 + _noise(0.45, 3.0, low=0.8),
        "cricket": _chirp(),
        "chat": _tone(0.1, 880, 1320, 5.0),
        "pickup": _tone(0.06, 600, 900, 8.0),
        "craft": _tone(0.12, 520, 780, 4.0) + _tone(0.12, 780, 1040, 4.0),
    }


NAMES = tuple(_recipes())
"""Every sound that can be played."""


def synthesize(name: str) -> np.ndarray:
    """Make a sound.

    Returns:
        np.ndarray: Signed 16 bit mono samples.

    """
    wave = _recipes()[name]
    peak = float(np.max(np.abs(wave))) or 1.0
    return (wave / peak * PEAK * 32767).astype(np.int16)


FADE_MS = 3000
"""Milliseconds over which one track gives way to the next."""
MUSIC_GAIN = 0.5
"""Music is kept quieter than effects at equal settings."""


def music_volume(settings: Settings) -> float:
    """Give the loudness of the music under the volume settings.

    Returns:
        float: From 0 to 1.

    """
    return (
        settings.master_volume / 100 * settings.music_volume / 100 * MUSIC_GAIN
    )


def effect_volume(settings: Settings) -> float:
    """Give the loudness of effects under the volume settings.

    Returns:
        float: From 0 to 1.

    """
    return settings.master_volume / 100 * settings.effects_volume / 100


class Audio:
    """Plays the effects. Without a sound device every call is a no-op."""

    def __init__(self, *, enabled: bool = True) -> None:
        """Open the mixer unless `enabled` is false."""
        self.sounds: dict[str, object] = {}
        self.played: deque[str] = deque(maxlen=64)
        """Names of the sounds played, for tests."""
        self.track: str | None = None
        """The music that is meant to be playing."""
        self._pieces: dict[str, object] = {}
        self._channels: list[object] = []
        self._turn = 0
        self._ready = False
        if not enabled:
            return
        try:
            from pygame import mixer  # ruff: ignore[import-outside-top-level]

            mixer.init(SAMPLE_RATE, -16, 1, 512)
            self._channels = self._reserve(mixer)
            for name in NAMES:
                self.sounds[name] = mixer.Sound(
                    buffer=synthesize(name).tobytes()
                )
        except (ImportError, OSError, RuntimeError) as error:
            LOGGER.info("No sound: %s", error)
            self.sounds.clear()
        except Exception as error:  # ruff: ignore[blind-except]
            LOGGER.info("No sound: %s", error)
            self.sounds.clear()
        else:
            self._ready = bool(self._channels)

    @staticmethod
    def _reserve(mixer: Any) -> list[object]:  # ruff: ignore[any-type]
        """Keep two channels for music, so effects never cut it off.

        Returns:
            list[object]: The two channels.

        """
        mixer.set_reserved(2)
        return [mixer.Channel(0), mixer.Channel(1)]

    def play(
        self, name: str, settings: Settings, *, gain: float = 1.0
    ) -> None:
        """Play a sound at the volume the settings give it."""
        volume = effect_volume(settings) * gain
        if volume <= 0:
            return
        self.played.append(name)
        sound = self.sounds.get(name)
        if sound is not None:
            sound.set_volume(min(1.0, volume))  # type: ignore[attr-defined]
            sound.play()  # type: ignore[attr-defined]

    def music(self, name: str | None, settings: Settings) -> None:
        """Play a track on a loop, fading from the one before; `None` stops.

        Does nothing when the track already plays, apart from following
        the volume settings.
        """
        volume = music_volume(settings)
        if name == self.track:
            self._set_music_volume(volume)
            return
        self.track = name
        if not self._ready:
            return
        old = self._channels[self._turn]
        old.fadeout(FADE_MS)  # type: ignore[attr-defined]
        if name is None:
            return
        piece = self._pieces.get(name)
        if piece is None:
            from pygame import mixer  # ruff: ignore[import-outside-top-level]

            piece = mixer.Sound(buffer=compose(name).tobytes())
            self._pieces[name] = piece
        self._turn = 1 - self._turn
        channel = self._channels[self._turn]
        channel.set_volume(volume)  # type: ignore[attr-defined]
        channel.play(piece, loops=-1, fade_ms=FADE_MS)  # type: ignore[attr-defined]

    def _set_music_volume(self, volume: float) -> None:
        if self._ready and self.track is not None:
            self._channels[self._turn].set_volume(volume)  # type: ignore[attr-defined]
