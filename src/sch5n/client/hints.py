# Copyright (c) 2026 Schunche
"""Short tips for new players, each shown once while it is useful."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from string import Formatter
from typing import TYPE_CHECKING

from sch5n.i18n import tr

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable

SHOW_SECONDS = 8
"""How long a tip counts as showing: no other tip starts meanwhile."""
QUIET_SECONDS = 45
"""Quiet after a tip, so a new player is not handed one after another.
Tips about danger (`URGENT`) do not wait."""
BASICS_SECONDS = 20
"""The controls tip is only useful in this first stretch of play."""
CROWDED_STACKS = 16
"""Stacks in the inventory from which the tip about sorting may come."""
AIM_SECONDS = 160
"""The smart cursor tip stays useful this long after the controls tip; long
enough to come after the quiet that follows the first tips."""
SPRINT_FROM_SECONDS = 240
"""The sprint tip waits until the first tips are well behind: running faster
is a convenience, not something a new player is stuck without."""
SPRINT_UNTIL_SECONDS = 900
"""After this long a player who never sprinted has found it not wanted."""
MAP_FROM_SECONDS = 480
"""The map tips wait until the player has seen what the world looks like and
has had a chance to wander off; the corner map comes later still."""
MINIMAP_FROM_SECONDS = 720


MOUSE_BUTTONS = frozenset({"Left", "Right", "Middle"})
"""Mouse buttons that read as a click; side buttons keep their numbers."""


@dataclass(frozen=True, slots=True)
class Controls:
    """What the keys and buttons the tips talk about are called now.

    An empty name or `None` is an action with no key: a tip that needs it
    is not shown, rather than naming a key that does nothing.
    """

    left: str = "A"
    right: str = "D"
    jump: str = "Space"
    use: str = "Left click"
    place: str = "Right click"
    inventory: str = "Tab"
    smart_cursor: str | None = "Ctrl"
    """`None` without one, like on touch screens: no tip about it."""
    sort: str | None = "Middle click"
    """`None` without one, like on touch screens: no tip about it."""
    sprint: str | None = "Shift"
    """`None` without a key for it: touch screens sprint with the stick."""
    split: str | None = None
    """What takes half a stack, where it is not the usual right click: the
    touch screens' long press. `None` for no tip about it."""
    world_map: str | None = "M"
    """`None` without a key for it: no tip about it."""
    minimap: str | None = "N"
    """`None` without one, like on touch screens: no tip about it."""


def readable(label: str) -> str:
    """Write a binding's label the way a person would say it.

    Returns:
        str: `Left click` for `Mouse Left` (`Ctrl+Left click` with a
        modifier); other labels, like `Mouse 4` and `Space`, stay as they
        are.

    """
    modifiers, plus, name = label.rpartition("+")
    # A binding's label is already in the language in use ("Egér Bal"),
    # so the translated device name counts too.
    for button in MOUSE_BUTTONS:
        if name in {
            f"Mouse {button}",
            tr(f"Mouse {button}"),
            f"{tr("Mouse")} {tr(button)}",
        }:
            click = tr("{button} click", button=tr(button))
            return f"{modifiers}{plus}{click}"
    return label


@dataclass(frozen=True, slots=True)
class Situation:
    """What the tips depend on."""

    seconds_played: float
    night: bool
    deaths: int
    armed: bool
    """Whether the player carries a sword."""
    empty: bool = False
    """Whether the inventory is empty, like at the start of a new world."""
    hungry: bool = False
    """Whether hunger is so low that sprinting no longer works."""
    peckish: bool = False
    """Whether hunger has dropped so far that health stops coming back."""
    walled: bool = False
    """Whether the player is pressed against a wall in the air with no way
    to grip it."""
    controls: Controls = Controls()
    """Names of the keys, for tips that mention them."""
    survival: bool = True
    """Whether the player can be hurt and goes hungry. Tips about night
    creatures and hunger do not apply when nothing can."""
    browsing: bool = False
    """Whether the inventory has been opened and the recipe book has not."""
    homed: bool = False
    """Whether the player has a bed to come back to after dying."""
    dark: bool = False
    """Whether the player is deep underground with nothing to light the way."""
    crowded: bool = False
    """Whether the inventory is open with many stacks in the backpack."""
    sprinted: bool = False
    """Whether the player has sprinted already in this game."""
    aimed: bool = False
    """Whether the player has used the smart cursor already in this game."""
    bag_open: bool = False
    """Whether the inventory is open."""
    rod: bool = False
    """Whether a fishing rod is in hand, and the place button is a key to
    hold (not on a touch screen)."""
    creative: bool = False
    """Whether the game is creative, where blocks come from the palette."""
    map_unused: bool = False
    """Whether the world map has not been opened yet in this game."""
    minimap_unused: bool = False
    """Whether the corner map has not been shown yet in this game."""


@dataclass(frozen=True, slots=True)
class _Tip:
    key: str
    text: str


BASICS = _Tip(
    "basics",
    "{left} and {right} move, {jump} jumps. {use} mines, {place} places.",
)
NIGHT = _Tip(
    "night",
    "Night: creatures come out. Craft a sword, or wall yourself in.",
)
HUNGRY = _Tip(
    "hungry",
    "You are hungry and cannot sprint. Eat bread, meat, fish or fruit:"
    " {use} eats what you hold.",
)
START = _Tip(
    "start",
    "Punch leaves for sticks, or chop a log. {inventory} opens your"
    " inventory, where planks make a bench, which makes workstations.",
)
PECKISH = _Tip(
    "peckish",
    "Your stomach rumbles, and health no longer comes back by itself. Fruit,"
    " mushrooms, bread or meat fill it. {use} eats what you hold.",
)
DARK = _Tip(
    "dark",
    "It is dark down here. A stick and charcoal make torches.",
)
RECIPES = _Tip(
    "recipes",
    "Click the arrow beside the crafting grid to open the recipe book.",
)
CLAWS = _Tip(
    "claws",
    "Walls give no grip. Climbing claws let you slide down and jump off.",
)
AIM = _Tip(
    "aim",
    "Hold {smart_cursor} for the smart cursor: it picks what your item works"
    " on.",
)
FISH = _Tip(
    "fish",
    "Aim the rod at water and hold {place}: a fish bites after a few seconds.",
)
SORT = _Tip(
    "sort",
    "{sort} over the backpack or a chest sorts it.",
)
SPLIT = _Tip(
    "split",
    "{split} on a stack lifts half of it. With a stack in hand, it puts one"
    " down.",
)
SPRINT = _Tip(
    "sprint",
    "Hold {sprint} while you walk to sprint.",
)
PALETTE = _Tip(
    "palette",
    "{inventory} opens the Items list: click an item for a full stack."
    " In mid-air, {jump} jumps again.",
)
WORLD_MAP = _Tip(
    "world_map",
    "{world_map} opens the map of where you have been.",
)
MINIMAP = _Tip(
    "minimap",
    "{minimap} shows or hides a small map in the corner.",
)
RESPAWN = _Tip(
    "respawn",
    "You came back at spawn. Sleep in a bed to set a new home.",
)


URGENT = frozenset({RESPAWN, NIGHT, HUNGRY})
"""Tips about something that hurts now; they skip the quiet."""


def _speakable(tip: _Tip, controls: Controls) -> bool:
    """Tell whether every key a tip names has one.

    Returns:
        bool: False if the tip names an action the player left without a key.

    """
    names = asdict(controls)
    return all(
        names.get(field, "x")
        for _, field, _, _ in Formatter().parse(tip.text)
        if field
    )


def pick(
    situation: Situation,
    shown: Collection[str] = (),
    *,
    urgent_only: bool = False,
) -> _Tip | None:
    """Choose the tip that fits now, most urgent first.

    Tips in `shown` are skipped, so one already told does not hold back the
    next that fits.

    Returns:
        _Tip | None: A tip, or `None` if nothing is worth saying.

    """
    early = situation.seconds_played < BASICS_SECONDS
    aiming = situation.seconds_played < BASICS_SECONDS + AIM_SECONDS
    ordered = (
        (bool(situation.deaths) and not situation.homed, RESPAWN),
        (
            situation.survival and situation.night and not situation.armed,
            NIGHT,
        ),
        (situation.survival and situation.hungry, HUNGRY),
        (situation.survival and situation.peckish, PECKISH),
        (situation.survival and situation.dark, DARK),
        (situation.walled, CLAWS),
        (
            situation.survival
            and situation.empty
            and situation.seconds_played >= BASICS_SECONDS / 2,
            START,
        ),
        (situation.survival and situation.browsing, RECIPES),
        (situation.crowded and situation.controls.sort is not None, SORT),
        (situation.bag_open and situation.controls.split is not None, SPLIT),
        (situation.rod, FISH),
        (situation.creative and situation.empty, PALETTE),
        (early, BASICS),
        (
            aiming
            and situation.controls.smart_cursor is not None
            and not situation.aimed,
            AIM,
        ),
        (
            SPRINT_FROM_SECONDS
            <= situation.seconds_played
            < SPRINT_UNTIL_SECONDS
            and situation.controls.sprint is not None
            and not situation.sprinted,
            SPRINT,
        ),
        (
            situation.seconds_played >= MAP_FROM_SECONDS
            and situation.map_unused,
            WORLD_MAP,
        ),
        (
            situation.seconds_played >= MINIMAP_FROM_SECONDS
            and situation.minimap_unused,
            MINIMAP,
        ),
    )
    return next(
        (
            tip
            for when, tip in ordered
            if when
            and tip.key not in shown
            and (tip in URGENT or not urgent_only)
            and _speakable(tip, situation.controls)
        ),
        None,
    )


def tip_text(tip: _Tip, controls: Controls = Controls()) -> str:
    """Write a tip with the names of the keys filled in.

    Returns:
        str: The tip as shown.

    """
    names = {key: tr(name) for key, name in asdict(controls).items() if name}
    return tr(tip.text).format_map(names)


class Hints:
    """Shows one tip at a time, each only once, with quiet in between.

    Tips that were shown before, in any game, are passed in and stay quiet.
    After a tip only `URGENT` ones may follow for `QUIET_SECONDS`.
    """

    def __init__(self, tick_rate: int, seen: Iterable[str] = ()) -> None:
        """Start with nothing shown, besides what `seen` names."""
        self.tick_rate = tick_rate
        self.shown: set[str] = set(seen)
        self.text = ""
        self.left = 0
        """Ticks the current tip stays."""
        self.quiet = 0
        """Ticks left in which only urgent tips may come."""

    def tick(self, situation: Situation) -> str | None:
        """Advance one tick, starting a new tip when the last is done.

        Returns:
            str | None: The key of a tip that starts now, if one does.

        """
        if self.left:
            self.left -= 1
            if not self.left:
                self.text = ""
                self.quiet = QUIET_SECONDS * self.tick_rate
            return None
        if self.quiet:
            self.quiet -= 1
        tip = pick(situation, self.shown, urgent_only=bool(self.quiet))
        if tip is None:
            return None
        self.shown.add(tip.key)
        self.text = tip_text(tip, situation.controls)
        self.left = SHOW_SECONDS * self.tick_rate
        return tip.key
