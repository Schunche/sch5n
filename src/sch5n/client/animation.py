# Copyright (c) 2026 Schunche
"""Playing a mob's animations, with transition clips between them."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from sch5n.client.assets import Animation
    from sch5n.client.render.atlas import Region
    from sch5n.game.config import Fidget, Transition

FIDGET_PREFIX = "fidget:"
"""Clips of fidgets go by their name behind this, so they never clash with
the clips of actions."""
FIDGET_WAIT = (90, 300)
"""Fewest and most ticks of calm between one fidget and the next."""


def fidget_clip(fidget: Fidget) -> str:
    """Name a fidget's clip goes by in the clips an animator is given.

    Returns:
        str: The name.

    """
    return FIDGET_PREFIX + fidget.name


class Animator:
    """Follows a mob's action and decides which frame to show.

    When the action changes and a transition is defined between the old
    and the new action, the transition clip plays once first; then the
    new action's clip starts. Another change of action interrupts a
    transition at once.

    A mob that keeps to one action (standing still) now and then plays one
    of its `fidgets` the same way: a blink, a glance about, and after a long
    while a stretch.
    """

    def __init__(
        self,
        clips: Mapping[str, Animation],
        transitions: Iterable[Transition],
        action: str,
        fidgets: Iterable[Fidget] = (),
        seed: int = 0,
    ) -> None:
        """Start showing `action`; `seed` makes the fidgets its own."""
        self.clips = clips
        self._fidgets = tuple(fidgets)
        self._rng = np.random.default_rng(seed)
        self._calm = 0
        """Ticks since the action began, while nothing interrupted it."""
        self._wait = self._next_wait()
        """Ticks of calm left before the next fidget."""
        self._bridges: dict[tuple[str, str], str] = {
            (source, target): transition.play
            for transition in transitions
            for source in transition.from_
            for target in transition.to
        }
        self.action = action
        """The mob's action, what plays once any transition is over."""
        self.clip = action
        """The clip playing now: `action`, or a transition into it."""
        self.age = 0
        """Ticks since `clip` started."""
        self._spare = 0.0
        """Part of a tick that a slowed or hurried clip has not yet used."""

    @property
    def in_transition(self) -> bool:
        """Whether a transition or fidget clip is playing."""
        return self.clip != self.action

    @property
    def fidgeting(self) -> bool:
        """Whether a fidget clip is playing."""
        return self.clip.startswith(FIDGET_PREFIX)

    def _next_wait(self) -> int:
        """Draw how long to keep calm before the next fidget.

        Returns:
            int: Ticks.

        """
        return int(self._rng.integers(FIDGET_WAIT[0], FIDGET_WAIT[1] + 1))

    def update(
        self,
        action: str,
        *,
        paused: bool = False,
        busy: bool = False,
        rate: float = 1.0,
    ) -> None:
        """Advance one tick, following the mob's current action.

        A `paused` clip keeps its frame (a change of action still plays).
        A `busy` mob (swinging a tool, say) shows no fidget. The clip runs
        `rate` times as fast as its frame time says, so legs can follow the
        speed of the feet.
        """
        if action != self.action:
            bridge = self._bridges.get((self.action, action))
            self.action = action
            self.clip = bridge if bridge is not None else action
            self.age = 0
            self._spare = 0.0
            self._calm = 0
            return

        if paused:
            return
        self._spare += rate
        whole = int(self._spare)
        self._spare -= whole
        self.age += whole
        if busy:
            self._calm = 0
            if self.fidgeting:
                self.clip = self.action
                self.age = 0
            return
        if self.in_transition:
            if self.age >= self.clips[self.clip].duration:
                self.clip = self.action
                self.age = 0
                self._wait = self._next_wait()
            return
        self._calm += 1
        self._wait -= 1
        if self._wait <= 0:
            self._start_fidget()

    def _start_fidget(self) -> None:
        """Play one of the fidgets that suit the action and the calm so far."""
        fits = [
            fidget
            for fidget in self._fidgets
            if fidget.action == self.action and fidget.after <= self._calm
        ]
        self._wait = self._next_wait()
        if not fits:
            return
        weights = np.array([fidget.weight for fidget in fits], dtype=float)
        chosen = fits[
            int(self._rng.choice(len(fits), p=weights / weights.sum()))
        ]
        self.clip = fidget_clip(chosen)
        self.age = 0

    @property
    def frame(self) -> Region:
        """The frame to draw now."""
        return self.clips[self.clip].frame(self.age)
