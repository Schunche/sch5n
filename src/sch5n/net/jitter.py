# Copyright (c) 2026 Schunche
"""Even out snapshots that arrive unevenly over a real network.

The server sends one snapshot per tick, but the network bunches them: none
arrive one tick, two the next. Applied as they come, the world would stop
and jump. The buffer holds back a few, just as many as the network needs,
and hands out one per tick. In memory (single player) nothing is ever late,
so nothing is held back.
"""

from __future__ import annotations

import time
from collections import deque
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sch5n.net.protocol import Snapshot

MAX_HELD = 6
"""Most snapshots held back: 100 ms at 60 ticks."""
CALM_TICKS = 300
"""Ticks without a late snapshot after which one fewer is held back."""
PING_SMOOTHING = 0.1
"""Weight of a new round trip in the shown ping."""
MAX_TRACKED_INPUTS = 600
"""Inputs remembered for timing round trips."""


class SnapshotBuffer:
    """Snapshots received but not applied yet. Call `take` every tick."""

    def __init__(self) -> None:
        """Start empty, holding nothing back."""
        self.queue: deque[Snapshot] = deque()
        self.target = 0
        """Snapshots kept in hand after each tick, against late ones."""
        self.late = 0
        """Ticks on which no snapshot was there to apply."""
        self._calm = 0
        self._started = False

    def push(self, snapshot: Snapshot) -> None:
        """Take a snapshot that arrived."""
        self.queue.append(snapshot)

    def take(self) -> list[Snapshot]:
        """Pick the snapshots to apply this tick, oldest first.

        Usually one. None when the network fell behind, and then more are
        held back from now on. Several when too many piled up: every
        snapshot carries changes, so none can be skipped.

        Returns:
            list[Snapshot]: The snapshots.

        """
        queue = self.queue
        if not queue:
            if self._started:
                self.late += 1
                self.target = min(MAX_HELD, self.target + 1)
                self._calm = 0
            return []
        self._started = True
        taken = [queue.popleft()]
        while len(queue) > self.target:
            taken.append(queue.popleft())
        self._calm += 1
        if self._calm >= CALM_TICKS and self.target > 0:
            self.target -= 1
            self._calm = 0
        return taken


class PingMeter:
    """Times how long the server takes to answer inputs."""

    def __init__(self) -> None:
        """Start without a measurement."""
        self._sent: dict[int, float] = {}
        self.ping: float | None = None
        """Smoothed round trip in milliseconds, `None` before the first."""

    def sent(self, seq: int) -> None:
        """Note when input `seq` went out."""
        self._sent[seq] = time.monotonic()
        if len(self._sent) > MAX_TRACKED_INPUTS:
            del self._sent[min(self._sent)]

    def acked(self, seq: int | None) -> None:
        """Note that the server has applied inputs up to `seq`."""
        if seq is None:
            return
        start = self._sent.pop(seq, None)
        for old in [s for s in self._sent if s < seq]:
            del self._sent[old]
        if start is None:
            return
        sample = (time.monotonic() - start) * 1000
        self.ping = (
            sample
            if self.ping is None
            else self.ping + (sample - self.ping) * PING_SMOOTHING
        )
