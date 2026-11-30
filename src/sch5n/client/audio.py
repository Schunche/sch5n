# Copyright (c) 2026 Schunche
"""Sound effects, synthesized at start so no audio files are needed.

The sounds are placeholders: short noise bursts and tones. `Audio` plays
them through pygame's mixer at the master and effects volumes, and quietly
does nothing where there is no sound device.
"""

from __future__ import annotations

import logging
import random
from collections import deque
from io import BytesIO
from typing import TYPE_CHECKING, Any

import numpy as np

from sch5n.client.music import compose

if TYPE_CHECKING:
    from sch5n.client.resourcepacks import ResourceStack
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
    shaped: np.ndarray = out * _envelope(count, decay)
    return shaped


def _softened(wave: np.ndarray, attack: float) -> np.ndarray:
    # Fade a sound in over `attack` seconds, so it starts without a click.
    count = min(int(SAMPLE_RATE * attack), len(wave))
    ramp = np.ones(len(wave))
    ramp[:count] = np.linspace(0.0, 1.0, count)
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


CHIRP_CUT = 0.3
"""Share of a cricket pulse that is silent."""


def _chirp() -> np.ndarray:
    # Three quick pulses of a high tone, like a cricket.
    count = int(SAMPLE_RATE * 0.3)
    t = np.arange(count) / SAMPLE_RATE
    pulses = (np.sin(2 * np.pi * 30 * t) > CHIRP_CUT).astype(float)
    shaped: np.ndarray = (
        np.sin(2 * np.pi * 4200 * t) * pulses * _envelope(count, 2.0)
    )
    return shaped


def _recipes() -> dict[str, np.ndarray]:
    return {
        "break": _noise(0.14, 6.0, low=0.5),
        "place": _noise(0.08, 7.0, low=0.8) + _tone(0.08, 180, 120, 7.0),
        "hit": _noise(0.1, 7.0, low=0.2) * 0.6 + _tone(0.1, 300, 100, 6.0),
        "hurt": _tone(0.22, 260, 90, 4.0),
        "splash": _softened(_noise(0.26, 4.5, low=0.7), 0.025),
        "splash_out": _softened(
            _noise(0.16, 7.0, low=0.78) * 0.6
            + _tone(0.16, 1100, 650, 12.0) * 0.3,
            0.02,
        ),
        "drip": _tone(0.16, 1500, 700, 9.0),
        "bubble": _tone(0.14, 180, 420, 8.0)
        + _noise(0.14, 9.0, low=0.5) * 0.3,
        "growl": _tone(0.45, 220, 120, 2.5) * 0.7 + _noise(0.45, 3.0, low=0.8),
        "cricket": _chirp(),
        "chat": _tone(0.1, 880, 1320, 5.0),
        "pickup": _tone(0.06, 600, 900, 8.0),
        "ping": np.concatenate((
            _tone(0.1, 990, 990, 6.0),
            _tone(0.2, 1480, 1480, 6.0),
        )),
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


AUDIO_SUFFIXES = (".ogg", ".wav", ".flac", ".mp3")
"""Formats a resource pack may use, the first found wins."""
SOUNDS_FOLDER = "sounds"
MUSIC_FOLDER = "music"


def find_audio(
    resources: ResourceStack | None, folder: str, name: str
) -> bytes | None:
    """Look for a replacement of a sound or track in the resource packs.

    Returns:
        bytes | None: The audio file, if a pack has one. The game's own
        sounds are made, not stored, so only packs can have it.

    """
    if resources is None:
        return None
    for suffix in AUDIO_SUFFIXES:
        data = resources.read(f"{folder}/{name}{suffix}")
        if data is not None:
            return data
    return None


MAX_VARIANTS = 16


def find_variants(
    resources: ResourceStack | None, folder: str, name: str
) -> list[bytes]:
    """Look for a sound and its variants: `hit`, `hit2`, `hit3`...

    Returns:
        list[bytes]: The audio files, empty if no pack has any. Numbers
        count on until one is missing.

    """
    found: list[bytes] = []
    first = find_audio(resources, folder, name)
    if first is not None:
        found.append(first)
    for number in range(2, MAX_VARIANTS + 1):
        data = find_audio(resources, folder, f"{name}{number}")
        if data is None:
            break
        found.append(data)
    return found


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

    def __init__(
        self,
        *,
        enabled: bool = True,
        resources: ResourceStack | None = None,
    ) -> None:
        """Open the mixer unless `enabled` is false.

        Sounds and music that the packs of `resources` have replace the
        made ones.
        """
        self.resources = resources
        self.replaced: set[str] = set()
        """Names of the sounds and tracks taken from a pack, for tests."""
        self.sounds: dict[str, list[object]] = {}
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
            self._load_sounds()
        except (ImportError, OSError, RuntimeError) as error:
            LOGGER.info("No sound: %s", error)
            self.sounds.clear()
        except Exception as error:  # ruff: ignore[blind-except]
            LOGGER.info("No sound: %s", error)
            self.sounds.clear()
        else:
            self._ready = bool(self._channels)

    def _load_sounds(self) -> None:
        from pygame import mixer  # ruff: ignore[import-outside-top-level]

        self.sounds.clear()
        for name in NAMES:
            files = find_variants(self.resources, SOUNDS_FOLDER, name)
            decoded: list[object] = [
                sound
                for data in files
                if (sound := self._decode(mixer, data, f"sound {name}"))
                is not None
            ]
            if decoded:
                self.replaced.add(f"sounds/{name}")
            else:
                decoded = [mixer.Sound(buffer=synthesize(name).tobytes())]
            self.sounds[name] = decoded

    @staticmethod
    def _decode(
        mixer: Any,  # ruff: ignore[any-type]
        data: bytes | None,
        what: str,
    ) -> object | None:
        """Make a sound of a file's bytes.

        Returns:
            object | None: The sound, or `None` when there is no file or it
            cannot be played, so the made one is used.

        """
        if data is None:
            return None
        try:
            sound: object = mixer.Sound(file=BytesIO(data))
        except Exception as error:  # ruff: ignore[blind-except]
            LOGGER.warning(
                "Cannot play %s of a resource pack: %s", what, error
            )
            return None
        return sound

    def use_resources(self, resources: ResourceStack | None) -> None:
        """Switch to the sounds and music of other resource packs.

        Music that plays stops; the scene asks for it again.
        """
        self.resources = resources
        self.replaced.clear()
        self._pieces.clear()
        if not self._ready:
            self.track = None
            return
        for channel in self._channels:
            channel.stop()  # type: ignore[attr-defined]
        self.track = None
        self._load_sounds()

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
        variants = self.sounds.get(name)
        if variants:
            sound = random.choice(variants)  # ruff: ignore[suspicious-non-cryptographic-random-usage]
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

            data = find_audio(self.resources, MUSIC_FOLDER, name)
            piece = self._decode(mixer, data, f"track {name}")
            if piece is not None:
                self.replaced.add(f"music/{name}")
            else:
                piece = mixer.Sound(buffer=compose(name).tobytes())
            self._pieces[name] = piece
        self._turn = 1 - self._turn
        channel = self._channels[self._turn]
        channel.set_volume(volume)  # type: ignore[attr-defined]
        channel.play(piece, loops=-1, fade_ms=FADE_MS)  # type: ignore[attr-defined]

    def _set_music_volume(self, volume: float) -> None:
        if self._ready and self.track is not None:
            self._channels[self._turn].set_volume(volume)  # type: ignore[attr-defined]
