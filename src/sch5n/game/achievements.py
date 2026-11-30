# Copyright (c) 2026 Schunche
"""Achievements: what `achievements.json` may ask for, and how it loads.

Every achievement has one trigger: a kind of event, and for most kinds the
names it must happen to. The session raises the events (see
`Game.achieve`); an achievement unlocks the first time one matches.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

from sch5n.game.config import load_model
from sch5n.game.mobs import KINDS

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable
    from pathlib import Path

    from sch5n.game.content import BlockRegistry, ItemRegistry


class TriggerKind(StrEnum):
    """The events an achievement can wait for."""

    OBTAIN = "obtain"
    """Having the item in the inventory, however it got there: picked up,
    crafted, smelted, caught or taken from a chest."""
    CRAFT = "craft"
    """Making the item in the crafting grid."""
    BREAK = "break"
    """Breaking the block, or picking it up by hand."""
    PLACE = "place"
    """Putting the block down."""
    KILL = "kill"
    """Killing the creature."""
    KILL_BOSS = "kill_boss"
    """Killing any boss."""
    EAT = "eat"
    """Eating the item, or any food when no target is named."""
    SLEEP = "sleep"
    """Lying down in a bed."""
    DEPTH = "depth"
    """Being `amount` tiles below the surface."""
    FALL = "fall"
    """Landing from a fall of `amount` tiles or more, and living."""
    DIE = "die"
    TAME = "tame"
    """Taming a wolf."""


NAMED = frozenset({
    TriggerKind.OBTAIN,
    TriggerKind.CRAFT,
    TriggerKind.BREAK,
    TriggerKind.PLACE,
    TriggerKind.KILL,
})
"""Kinds that must say which item, block or creature counts."""

MEASURED = frozenset({TriggerKind.DEPTH, TriggerKind.FALL})
"""Kinds that must say how far."""


def _listed(value: object) -> object:
    """Let a single name stand for a list of one.

    Returns:
        object: A tuple of the name, or `value` as it was.

    """
    return (value,) if isinstance(value, str) else value


class Secrecy(StrEnum):
    """How much the achievements screen tells before one is unlocked."""

    OPEN = "none"
    """Title and description are shown."""
    VEILED = "secret"
    """The title is shown, the way to get it is not."""
    HIDDEN = "hidden"
    """Nothing is shown: it is not even listed."""


class Trigger(BaseModel):
    """What has to happen for an achievement."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: TriggerKind
    target: Annotated[tuple[str, ...], BeforeValidator(_listed)] = ()
    """Any of these items, blocks or creatures counts. Empty: anything."""
    amount: int = Field(default=0, ge=0)
    """Tiles below the surface for `depth`, tiles fallen for `fall`."""

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if self.kind in NAMED and not self.target:
            msg = f"A {self.kind} trigger needs a target"
            raise ValueError(msg)
        if self.kind in MEASURED and self.amount < 1:
            msg = f"A {self.kind} trigger needs an amount"
            raise ValueError(msg)
        return self

    def matches(self, subject: str, amount: float = 0.0) -> bool:
        """Whether an event about `subject`, `amount` far, satisfies it.

        Returns:
            bool: True when nothing is asked for, or `subject` is asked for;
            for `depth` and `fall`, when `amount` is far enough.

        """
        if self.kind in MEASURED:
            return amount >= self.amount
        return not self.target or subject in self.target


class AchievementDef(BaseModel):
    """An achievement as written in `achievements.json`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    title: str
    description: str
    icon: str
    """Item whose picture stands for it."""
    secrecy: Secrecy = Secrecy.OPEN
    """What the achievements list shows of it until it is unlocked."""
    trigger: Trigger


class AchievementsFile(BaseModel):
    """`achievements.json`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    achievements: tuple[AchievementDef, ...]


def visible(
    achievements: Iterable[AchievementDef], unlocked: Collection[str]
) -> tuple[AchievementDef, ...]:
    """Pick the achievements a player may be shown.

    All but the hidden ones they have not unlocked.

    Returns:
        tuple[AchievementDef, ...]: The visible ones, in the order given.

    """
    return tuple(
        a
        for a in achievements
        if a.secrecy is not Secrecy.HIDDEN or a.id in unlocked
    )


def any_hidden(
    achievements: Iterable[AchievementDef], unlocked: Collection[str]
) -> bool:
    """Whether some hidden achievement is still locked.

    Returns:
        bool: True if there is one the player has not unlocked.

    """
    return any(
        a.secrecy is Secrecy.HIDDEN and a.id not in unlocked
        for a in achievements
    )


_ITEM_KINDS = frozenset({
    TriggerKind.OBTAIN,
    TriggerKind.CRAFT,
    TriggerKind.EAT,
})


def _is_block(blocks: BlockRegistry, name: str) -> bool:
    try:
        blocks.by_name(name)
    except KeyError:
        return False
    return True


def load_achievements(
    path: Path, blocks: BlockRegistry, items: ItemRegistry
) -> tuple[AchievementDef, ...]:
    """Load and cross-validate the achievements.

    Returns:
        tuple[AchievementDef, ...]: The achievements, in file order.

    Raises:
        ValueError: An id is used twice, or an icon or a trigger names
            something that does not exist.

    """
    found = load_model(AchievementsFile, path).achievements
    seen: set[str] = set()
    for achievement in found:
        if achievement.id in seen:
            msg = f"Duplicate achievement {achievement.id!r}"
            raise ValueError(msg)
        seen.add(achievement.id)
        if achievement.icon not in items:
            msg = f"{achievement.id}: unknown icon {achievement.icon!r}"
            raise ValueError(msg)
        trigger = achievement.trigger
        for name in trigger.target:
            if trigger.kind in _ITEM_KINDS:
                known = name in items
            elif trigger.kind is TriggerKind.KILL:
                known = name in KINDS
            else:
                known = _is_block(blocks, name)
            if not known:
                msg = f"{achievement.id}: unknown target {name!r}"
                raise ValueError(msg)
    return found
