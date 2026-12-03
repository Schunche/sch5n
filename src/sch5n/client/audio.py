# Copyright (c) 2026 Schunche
"""Sounds and music, played through pygame's mixer.

The sounds are synthesized at start (`synth`, `music`) so no audio files are
needed. `Audio` plays them at the volumes the settings give, places them
between the speakers, keeps the ambience beds (wind, rain, rumble) going on
channels of their own, and quietly does nothing where there is no sound
device.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import MutableMapping
from dataclasses import dataclass
from io import BytesIO
from typing import TYPE_CHECKING, override

import numpy as np
import pygame
from pygame import mixer

from sch5n.client.music import TRACKS, compose
from sch5n.client.synth import (
    BEDS,
    NAMES,
    SAMPLE_RATE,
    SOUNDS,
    Bus,
    plain_of,
    synthesize,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping

    from sch5n.client.resourcepacks import ResourceStack
    from sch5n.game.config import Settings

LOGGER = logging.getLogger(__name__)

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
MIN_TRACK_SECONDS = 2 * FADE_MS / 1000
"""Shortest time a track plays before another may take over. Only two
channels crossfade, so a third track started while one still fades out would
cut it off, as happens when a player digs to and fro across the depth where
the cave music begins."""
MUSIC_GAIN = 0.5
"""Music is kept quieter than effects at equal settings."""
AMBIENCE_GAIN = 0.8
"""Ambience sits a little under effects at equal settings."""
CHANNELS = 24
"""Channels the mixer mixes at once; some are kept for music and beds."""
VOLUME_JITTER = 0.08
"""How far, as a share, the loudness of a sound with variants wanders from
play to play, so a run of footsteps is never even."""
RETRIGGER_SECONDS = 0.04
"""Shortest time between two plays of the same sound. A magnet pulling in a
stack of items or a fast build asks for the same blip every tick, which
stacked on itself into a buzz and used up the channels."""
MIN_CHOICE = 2
"""Versions under which the last one played may not be left out."""
BED_SILENCE = 0.002
"""Volume under which a bed is stopped instead of played inaudibly."""
BED_FADE_MS = 200
"""Milliseconds a bed takes to stop, so one that is cut off while it is
loud (leaving the world, muting) does not end with a click."""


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


def ambience_volume(settings: Settings) -> float:
    """Give the loudness of the ambience under the volume settings.

    Returns:
        float: From 0 to 1.

    """
    return (
        settings.master_volume
        / 100
        * settings.ambience_volume
        / 100
        * AMBIENCE_GAIN
    )


def bus_volume(settings: Settings, bus: Bus) -> float:
    """Give the loudness of a kind of sound under the volume settings.

    Returns:
        float: From 0 to 1.

    """
    if bus is Bus.AMBIENCE:
        return ambience_volume(settings)
    return effect_volume(settings)


def stereo_volumes(volume: float, pan: float) -> tuple[float, float]:
    """Split a volume between the left and right speaker.

    A sound in the middle is at full volume on both sides; panning to one
    side lets the far side fade out, never louder than `volume` on either.

    Returns:
        tuple[float, float]: Left and right volume, each 0 to 1.

    """
    pan = max(-1.0, min(1.0, pan))
    return (
        max(0.0, min(1.0, volume * min(1.0, 1.0 - pan))),
        max(0.0, min(1.0, volume * min(1.0, 1.0 + pan))),
    )


@dataclass(frozen=True, slots=True)
class Cue:
    """A sound to play: its name, how loud and where."""

    name: str
    gain: float = 1.0
    """Loudness as a multiple of the volume setting; distance lowers it."""
    pan: float = 0.0
    """Where it is heard, -1 far left to 1 far right."""
    variant: int | None = None
    """Which version to play, for a voice that keeps its pitch; `None` lets
    the version be picked at random."""


def _stereo(wave: np.ndarray) -> bytes:
    # The mixer plays two channels; the sounds are mono, so both get a copy.
    return np.repeat(wave, 2).tobytes()


class Sounds(MutableMapping[str, list[mixer.Sound]]):
    """The sounds by name, the made ones synthesized when first asked for.

    Making them all takes a quarter of a second, which a game does not need
    to wait for: a thread makes the rest in the background, and a sound
    asked for before its turn is made on the spot.
    """

    def __init__(self, make: Callable[[str], list[mixer.Sound]]) -> None:
        """Make sounds with `make`, as they are wanted."""
        self._make = make
        self._made: dict[str, list[mixer.Sound]] = {}
        self._pending: list[str] = []
        self._failed: set[str] = set()
        """Names the thread could not make; asking for one tries again, and
        the error reaches whoever asked."""
        self._lock = threading.RLock()
        self.closed = False
        """Set when the sounds are replaced, so the thread stops."""

    def defer(self, names: Iterable[str]) -> None:
        """Add names whose sounds are made later."""
        with self._lock:
            self._pending.extend(n for n in names if n not in self._made)

    def warm(self) -> bool:
        """Make the next sound nobody has asked for yet.

        Returns:
            bool: `False` when there is nothing left to make.

        """
        with self._lock:
            if self.closed:
                return False
            name = next(
                (n for n in self._pending if n not in self._failed), None
            )
            if name is None:
                return False
            # Left in the queue until made, so that a failure loses nothing.
            try:
                made = self._make(name)
            except Exception:
                self._failed.add(name)
                raise
            self._pending.remove(name)
            self._made[name] = made
            return True

    def __getitem__(self, name: str) -> list[mixer.Sound]:
        """Give the versions of a sound, making them if they are not yet.

        Returns:
            list[mixer.Sound]: The versions.

        """
        known = self._made.get(name)
        if known is not None:
            return known
        with self._lock:
            if name in self._pending:
                self._made[name] = self._make(name)
                self._pending.remove(name)
            return self._made[name]

    def __setitem__(self, name: str, sounds: list[mixer.Sound]) -> None:
        """Keep the versions of a sound, replacing any."""
        with self._lock:
            if name in self._pending:
                self._pending.remove(name)
            self._made[name] = sounds

    def __delitem__(self, name: str) -> None:
        """Forget a sound.

        Raises:
            KeyError: When there is no such sound.

        """
        with self._lock:
            if name in self._pending:
                self._pending.remove(name)
            elif name in self._made:
                del self._made[name]
            else:
                raise KeyError(name)

    @override
    def clear(self) -> None:
        """Forget every sound, made or not."""
        with self._lock:
            self.closed = True
            self._made.clear()
            self._pending.clear()

    def __iter__(self) -> Iterator[str]:
        """Go over the names, made or not.

        Returns:
            Iterator[str]: The names.

        """
        with self._lock:
            return iter([*self._made, *self._pending])

    def __len__(self) -> int:
        """Count the names, made or not.

        Returns:
            int: How many.

        """
        with self._lock:
            return len(self._made) + len(self._pending)


def warm_up(sounds: Sounds) -> None:
    """Make the rest of the sounds, one after another, in a thread."""
    while True:
        try:
            if not sounds.warm():
                return
        except Exception as error:  # ruff: ignore[blind-except]
            # The sound stays queued: asked for, it is made again on the spot.
            LOGGER.warning("Could not make a sound ahead: %s", error)


class Audio:
    """Plays the sounds. Without a sound device every call is a no-op."""

    failed = False
    """Whether the sound device could not be opened, so the game is silent;
    `False` too when sound was left off on purpose."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        resources: ResourceStack | None = None,
        seed: int | None = None,
    ) -> None:
        """Open the mixer unless `enabled` is false.

        Sounds and music that the packs of `resources` have replace the
        made ones. `seed` fixes which version and loudness each play gets,
        for tests.
        """
        self.resources = resources
        self.replaced: set[str] = set()
        """Names of the sounds and tracks taken from a pack, for tests."""
        self.sounds = Sounds(self._synthesize)
        self.played: deque[str] = deque(maxlen=64)
        """Names of the sounds played, for tests."""
        self.cues: deque[Cue] = deque(maxlen=64)
        """The same with the loudness and place of each, for tests."""
        self.beds: dict[str, float] = dict.fromkeys(BEDS, 0.0)
        """The volume each ambience bed is asked to play at."""
        self._levels: dict[str, float] = dict.fromkeys(BEDS, 0.0)
        """The level, 0 to 1, each bed was last asked for, before the
        volume settings scale it."""
        self.track: str | None = None
        """The music that is meant to be playing."""
        self._music_level = 0.0
        """The volume the music was last set to."""
        self._music_since = -MIN_TRACK_SECONDS
        """When the track that plays now began, on the clock `_now` reads."""
        self.paused = False
        """Whether everything holds, while the app is in the background."""
        self._pieces: dict[str, mixer.Sound] = {}
        self._composed: dict[str, mixer.Sound] = {}
        """The tracks the game makes itself, by name. They do not depend on
        the resource packs, so they are kept when those change."""
        self._compose_lock = threading.Lock()
        self._composer: threading.Thread | None = None
        self._channels: list[mixer.Channel] = []
        self._bed_channels: dict[str, mixer.Channel] = {}
        self._turn = 0
        self._ready = False
        self._now = time.monotonic
        self._last_played: dict[str, float] = {}
        self._rng = np.random.default_rng(seed)
        self._last_variant: dict[str, int] = {}
        if not enabled:
            return
        try:
            mixer.init(SAMPLE_RATE, -16, 2, 512)
            mixer.set_num_channels(CHANNELS)
            self._reserve()
            self._load_sounds()
        except (ImportError, OSError, RuntimeError, pygame.error) as error:
            LOGGER.info("No sound: %s", error)
            self.failed = True
            self.sounds.clear()
        else:
            self._ready = bool(self._channels)
            if self._ready:
                # A track takes a tenth to a fifth of a second to compose: a
                # hitch in the game, if made when the music first changes.
                own = [
                    name
                    for name in TRACKS
                    if find_audio(resources, MUSIC_FOLDER, name) is None
                ]
                self._composer = threading.Thread(
                    target=self._compose_ahead,
                    args=(own,),
                    name="sch5n-music",
                    daemon=True,
                )
                self._composer.start()

    def _composed_track(self, name: str) -> mixer.Sound:
        """Give the game's own track of a name, composing it if not yet.

        Returns:
            mixer.Sound: The track.

        """
        with self._compose_lock:
            piece = self._composed.get(name)
            if piece is None:
                piece = mixer.Sound(buffer=_stereo(compose(name)))
                self._composed[name] = piece
            return piece

    def _compose_ahead(self, names: list[str]) -> None:
        """Compose tracks nobody has asked for yet, one after another."""
        for name in names:
            try:
                self._composed_track(name)
            except (pygame.error, RuntimeError) as error:
                # The mixer closed meanwhile; asked for, it is made again.
                LOGGER.info("Could not compose %s ahead: %s", name, error)
                return

    @staticmethod
    def _synthesize(name: str) -> list[mixer.Sound]:
        """Make the sound of a name, all of its versions.

        Returns:
            list[mixer.Sound]: The versions.

        """
        return [
            mixer.Sound(buffer=_stereo(synthesize(name, variant)))
            for variant in range(SOUNDS[name].variants)
        ]

    def _load_sounds(self) -> None:
        self.sounds.closed = True
        self.sounds = sounds = Sounds(self._synthesize)
        later = []
        for name in NAMES:
            files = find_variants(self.resources, SOUNDS_FOLDER, name)
            plain = plain_of(name)
            stem = name
            if not files and plain is not None:
                # The pack's plain `break` serves every ground it has no
                # sound of its own for.
                files = find_variants(self.resources, SOUNDS_FOLDER, plain)
                stem = plain
            # The files are `hit`, `hit2`, `hit3`...
            stems = [stem, *(f"{stem}{n}" for n in range(2, len(files) + 1))]
            decoded = [
                sound
                for data, file in zip(files, stems, strict=False)
                if (
                    sound := self._decode(
                        data, f"sound {name}", f"{SOUNDS_FOLDER}/{file}"
                    )
                )
                is not None
            ]
            if decoded:
                self.replaced.add(f"sounds/{name}")
                sounds[name] = decoded
            else:
                later.append(name)
        sounds.defer(later)
        if later:
            threading.Thread(
                target=warm_up,
                args=(sounds,),
                name="sch5n-sounds",
                daemon=True,
            ).start()

    def _decode(
        self, data: bytes | None, what: str, stem: str
    ) -> mixer.Sound | None:
        """Make a sound of a file's bytes.

        `stem` is the file's path inside the pack, without extension; a
        file that cannot be played is reported to the packs by it.

        Returns:
            mixer.Sound | None: The sound, or `None` when there is no file
            or it cannot be played, so the made one is used.

        """
        if data is None:
            return None
        try:
            return mixer.Sound(file=BytesIO(data))
        except (pygame.error, OSError, ValueError, TypeError) as error:
            LOGGER.warning(
                "Cannot play %s of a resource pack: %s", what, error
            )
            self._blame(stem, error)
            return None

    def _blame(self, stem: str, error: object) -> None:
        """Tell the packs which of their audio files cannot be played."""
        if self.resources is None:
            return
        for suffix in AUDIO_SUFFIXES:
            pack_id = self.resources.origin(f"{stem}{suffix}")
            if pack_id:
                self.resources.report(pack_id, f"{stem}{suffix}", error)
                return

    def use_resources(self, resources: ResourceStack | None) -> None:
        """Switch to the sounds and music of other resource packs.

        Music and beds that play stop; the scene asks for them again.
        """
        self.resources = resources
        self.replaced.clear()
        self._pieces.clear()
        self.beds = dict.fromkeys(BEDS, 0.0)
        self._levels = dict.fromkeys(BEDS, 0.0)
        if not self._ready:
            self.track = None
            return
        for channel in (*self._channels, *self._bed_channels.values()):
            channel.stop()
        self.track = None
        self._load_sounds()

    def pause(self) -> None:
        """Hold every sound where it is, and start no new ones.

        For while the app is in the background.
        """
        self.paused = True
        if self._ready:
            mixer.pause()

    def resume(self) -> None:
        """Go on with the sounds held by `pause`."""
        self.paused = False
        if self._ready:
            mixer.unpause()

    def _reserve(self) -> None:
        """Keep channels for the music and the beds.

        Effects never cut them off: two channels crossfade the music, and
        each bed has its own.
        """
        mixer.set_reserved(2 + len(BEDS))
        self._channels = [mixer.Channel(0), mixer.Channel(1)]
        self._bed_channels = {
            name: mixer.Channel(2 + index) for index, name in enumerate(BEDS)
        }

    def play(
        self,
        name: str,
        settings: Settings,
        *,
        gain: float = 1.0,
        pan: float = 0.0,
        variant: int | None = None,
    ) -> None:
        """Play a sound at the volume the settings give it.

        `gain` scales it (distance makes it smaller); `pan` places it
        between the speakers, -1 left to 1 right. `variant` asks for one
        version (counted round), instead of a random one.
        """
        sound = SOUNDS.get(name)
        bus = sound.bus if sound is not None else Bus.EFFECTS
        volume = bus_volume(settings, bus) * gain
        if volume <= 0 or self.paused:
            return
        self.played.append(name)
        self.cues.append(Cue(name, gain, pan, variant))
        variants = self.sounds.get(name)
        if not variants:
            return
        now = self._now()
        last = self._last_played.get(name)
        if last is not None and 0 <= now - last < RETRIGGER_SECONDS:
            return
        self._last_played[name] = now
        volume *= 1.0 + float(self._rng.uniform(-VOLUME_JITTER, VOLUME_JITTER))
        chosen = variants[
            self._pick(name, len(variants))
            if variant is None
            else variant % len(variants)
        ]
        channel = chosen.play()
        if channel is not None:  # every channel may be busy
            channel.set_volume(*stereo_volumes(volume, pan))

    def _pick(self, name: str, count: int) -> int:
        """Choose which version of a sound to play.

        Never the one played last, so a run of steps or a crowd striking at
        once does not repeat a take.

        Returns:
            int: Index from 0 to `count`.

        """
        last = self._last_variant.get(name)
        if last is None or count < MIN_CHOICE:
            chosen = int(self._rng.integers(count))
        else:
            chosen = int(self._rng.integers(count - 1))
            chosen += chosen >= last
        self._last_variant[name] = chosen
        return chosen

    def cue(self, cue: Cue, settings: Settings) -> None:
        """Play a sound as the cue says."""
        self.play(
            cue.name,
            settings,
            gain=cue.gain,
            pan=cue.pan,
            variant=cue.variant,
        )

    def ambience(
        self, levels: Mapping[str, float], settings: Settings
    ) -> None:
        """Let the beds play at the given levels, 0 to 1.

        A bed left out is silent. A silent bed is stopped, one that gets
        louder starts.
        """
        volume = ambience_volume(settings)
        for name in BEDS:
            asked = max(0.0, min(1.0, levels.get(name, 0.0)))
            self._levels[name] = asked
            level = asked * volume
            self.beds[name] = level
            channel = self._bed_channels.get(name)
            if not self._ready or channel is None or self.paused:
                continue
            if level < BED_SILENCE:
                if channel.get_busy():
                    channel.fadeout(BED_FADE_MS)
                continue
            if not channel.get_busy():
                channel.play(self.sounds[name][0], loops=-1)
            channel.set_volume(level)

    def follow(self, settings: Settings) -> None:
        """Bring the music and the beds that play to new volume settings.

        The scene that asks for them only does so while it runs, and the
        settings page that moves the sliders is a scene of its own.
        """
        self.ambience(self._levels, settings)
        self._set_music_volume(music_volume(settings))

    def music(self, name: str | None, settings: Settings) -> None:
        """Play a track on a loop, fading from the one before; `None` stops.

        Does nothing when the track already plays, apart from following
        the volume settings, and holds a change of track back until the one
        playing has had its time (the scene asks again).
        """
        volume = music_volume(settings)
        if name == self.track:
            self._set_music_volume(volume)
            return
        now = self._now()
        if (
            name is not None
            and self.track is not None
            and 0 <= now - self._music_since < MIN_TRACK_SECONDS
        ):
            return
        self.track = name
        self._music_since = now
        if not self._ready:
            return
        old = self._channels[self._turn]
        old.fadeout(FADE_MS)
        if name is None:
            return
        piece = self._pieces.get(name)
        if piece is None:
            data = find_audio(self.resources, MUSIC_FOLDER, name)
            piece = self._decode(
                data, f"track {name}", f"{MUSIC_FOLDER}/{name}"
            )
            if piece is not None:
                self.replaced.add(f"music/{name}")
            else:
                piece = self._composed_track(name)
            self._pieces[name] = piece
        self._turn = 1 - self._turn
        channel = self._channels[self._turn]
        self._music_level = volume
        channel.set_volume(volume)
        channel.play(piece, loops=-1, fade_ms=FADE_MS)

    def _set_music_volume(self, volume: float) -> None:
        # Setting the volume of a channel in the middle of its fade in cuts
        # the fade short, so only a change of settings is passed on.
        if volume == self._music_level:
            return
        self._music_level = volume
        if self._ready and self.track is not None:
            self._channels[self._turn].set_volume(volume)
