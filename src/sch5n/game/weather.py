# Copyright (c) 2026 Schunche
"""Weather, which follows from the clock alone.

Server and clients agree without being told. A day may bring a shower or a
thunderstorm, or a spell of fog or cloud. The host can override it with
`/weather`; the server then tells everyone the kind it chose.
"""

from __future__ import annotations

from dataclasses import dataclass

from sch5n.game.daylight import DAY_SECONDS

KINDS = ("clear", "cloudy", "rain", "storm", "fog", "snow")
"""What `/weather` may set. Snow is rain that falls as snow in cold places."""
STORM_CHANCE = 0.3
"""Share of rainy days whose rain is a thunderstorm."""
FOG_CHANCE, CLOUD_CHANCE = 0.2, 0.3
"""Share of dry days with a spell of fog or of cloud."""
FOG_SPAN = (0.04, 0.3, 0.12, 0.25)
CLOUD_SPAN = (0.1, 0.5, 0.25, 0.5)
"""Where in a day a spell may start (earliest, latest) and how long it lasts
(shortest, longest), as shares of the day."""
STRIKE_SLOT = 360
"""Ticks in which a storm may strike once."""
STRIKE_CHANCE = 0.6
FLASH_TICKS = 14
"""How long a flash of lightning lingers."""
FLICKER = 6
"""Ticks of one beat of a flash's flicker."""
OVERRIDE_DAYS = 0.5
"""How long a weather set with `/weather` lasts, in days."""

RAIN_CHANCE = 0.35
"""Share of days with a shower. The first day is dry."""
EARLIEST, LATEST_START = 0.08, 0.6
"""Where in a day a shower may start, as a share of the day."""
SHORTEST, LONGEST = 0.12, 0.32
"""How long a shower lasts, as a share of the day."""
FADE = 0.03
"""Share of a day a shower takes to build up and die down."""
_MASK = 0xFFFFFFFF


def _mix(value: int) -> float:
    """Scramble a whole number into a repeatable value in [0, 1).

    Returns:
        float: The value.

    """
    value = (value * 0x9E3779B1) & _MASK
    value ^= value >> 15
    value = (value * 0x85EBCA6B) & _MASK
    value ^= value >> 13
    value = (value * 0xC2B2AE35) & _MASK
    value ^= value >> 16
    return value / (_MASK + 1)


def noise(index: int) -> float:
    """Give a repeatable value in [0, 1) for a whole number.

    Returns:
        float: The value; the same number always gives the same one.

    """
    return _mix(index)


def rain_amount(clock: int, tick_rate: int) -> float:
    """Tell how hard it rains.

    Returns:
        float: 0 when dry, up to 1 in the middle of a shower.

    """
    day_ticks = DAY_SECONDS * tick_rate
    day, ticks = divmod(clock, day_ticks)
    if day <= 0 or _mix(day * 3) >= RAIN_CHANCE:
        return 0.0
    start = EARLIEST + (LATEST_START - EARLIEST) * _mix(day * 3 + 1)
    end = start + SHORTEST + (LONGEST - SHORTEST) * _mix(day * 3 + 2)
    now = ticks / day_ticks
    ramp_up = (now - start) / FADE
    ramp_down = (end - now) / FADE
    return min(max(min(ramp_up, ramp_down), 0.0), 1.0)


def _spell(day: int, now: float, salt: int, span: tuple[float, ...]) -> float:
    """Tell how far into a spell of a kind of weather a day is.

    Returns:
        float: 0 outside the spell, up to 1 in its middle.

    """
    earliest, latest, shortest, longest = span
    start = earliest + (latest - earliest) * _mix(day * 11 + salt)
    end = start + shortest + (longest - shortest) * _mix(day * 11 + salt + 1)
    ramp = min((now - start) / FADE, (end - now) / FADE)
    return min(max(ramp, 0.0), 1.0)


@dataclass(frozen=True, slots=True)
class Weather:
    """How the sky is at one moment. Every amount runs from 0 to 1."""

    rain: float = 0.0
    """Falling rain, or snow where it is cold."""
    storm: bool = False
    """Whether the rain is a thunderstorm."""
    fog: float = 0.0
    cloud: float = 0.0
    """Overcast sky."""


def weather_at(clock: int, tick_rate: int, override: str = "") -> Weather:
    """Work out the weather.

    Args:
        clock: Ticks of the day-night clock.
        tick_rate: Ticks per second.
        override: A kind from `KINDS` the host set, or empty.

    Returns:
        Weather: The sky; `override` wins over the natural weather.

    """
    if override in KINDS:
        return Weather(
            rain=1.0 if override in {"rain", "storm", "snow"} else 0.0,
            storm=override == "storm",
            fog=1.0 if override == "fog" else 0.0,
            cloud=0.0 if override == "clear" else 1.0,
        )
    day_ticks = DAY_SECONDS * tick_rate
    day, ticks = divmod(clock, day_ticks)
    rain = rain_amount(clock, tick_rate)
    if day <= 0:
        return Weather()
    now = ticks / day_ticks
    storm = rain > 0 and _mix(day * 5 + 101) < STORM_CHANCE
    fog = cloud = 0.0
    if _mix(day * 3) >= RAIN_CHANCE:
        if _mix(day * 7 + 5) < FOG_CHANCE:
            fog = _spell(day, now, 500, FOG_SPAN)
        if _mix(day * 7 + 6) < CLOUD_CHANCE:
            cloud = _spell(day, now, 600, CLOUD_SPAN)
    return Weather(rain, storm, fog, max(cloud, rain))


def lightning(clock: int, tick_rate: int, override: str = "") -> float:
    """Tell how bright a lightning flash is.

    Returns:
        float: 0 without a flash, 1 at the instant of a strike.

    """
    if not weather_at(clock, tick_rate, override).storm:
        return 0.0
    slot, offset = divmod(clock, STRIKE_SLOT)
    if _mix(slot * 17 + 3) >= STRIKE_CHANCE:
        return 0.0
    strike = int(_mix(slot * 17 + 4) * (STRIKE_SLOT - FLASH_TICKS))
    since = offset - strike
    if not 0 <= since < FLASH_TICKS:
        return 0.0
    # A double flash: the light dips, then comes back.
    fade = 1.0 - since / FLASH_TICKS
    return fade * (0.6 + 0.4 * (since % FLICKER < FLICKER // 2))


class Sky:
    """The weather the host set with `/weather`, and for how long."""

    def __init__(self) -> None:
        """Start with natural weather."""
        self.override = ""
        """A kind from `KINDS`, or empty for natural weather."""
        self.until = 0
        """Clock tick at which the override ends."""

    def set(self, kind: str, clock: int, tick_rate: int) -> None:
        """Make the weather `kind` for half a day; `""` goes back to nature."""
        self.override = kind
        self.until = clock + int(DAY_SECONDS * tick_rate * OVERRIDE_DAYS)

    def tick(self, clock: int) -> None:
        """Let an override end once its time is up."""
        if self.override and clock >= self.until:
            self.override = ""

    def now(self, clock: int, tick_rate: int) -> Weather:
        """Tell the weather, as the host set it or as nature has it.

        Returns:
            Weather: The sky.

        """
        return weather_at(clock, tick_rate, self.override)
