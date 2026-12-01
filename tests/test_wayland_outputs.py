# Copyright (c) 2026 Schunche
"""Following the monitors a Wayland surface is on, without Wayland.

A `wl_proxy` is faked in memory, as libwayland lays it out, with a
listener like glfw's; libwayland's getters are faked to read it.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import TYPE_CHECKING

from sch5n.client import wayland_outputs
from sch5n.client.wayland_outputs import (
    Handler,
    WlInterface,
    WlMessage,
    WlObject,
)

if TYPE_CHECKING:
    from _ctypes import CFuncPtr
    from collections.abc import Callable

LEFT, RIGHT = 0x1000, 0x2000
"""Addresses of two made-up `wl_output`s."""

_Scale = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int)


def _address(function: CFuncPtr) -> int:
    """Give the address of a ctypes callback.

    Returns:
        int: Where C calls it.

    """
    return ctypes.cast(function, ctypes.c_void_p).value or 0


@dataclass
class FakeSurface:
    """A `wl_surface` proxy and the listener glfw gave it."""

    heard: list[tuple[str, int]] = field(default_factory=list)
    """What glfw's handlers were called with."""

    def __post_init__(self) -> None:
        """Lay the proxy out in memory."""
        self.events = (WlMessage * 4)(
            WlMessage(b"enter", b"o", None),
            WlMessage(b"leave", b"o", None),
            WlMessage(b"preferred_buffer_scale", b"6i", None),
            WlMessage(b"preferred_buffer_transform", b"6u", None),
        )
        self.interface = WlInterface(
            b"wl_surface",
            6,
            0,
            None,
            4,
            ctypes.cast(self.events, ctypes.POINTER(WlMessage)),
        )
        self.enter = Handler(lambda _d, _s, o: self.heard.append(("in", o)))
        self.leave = Handler(lambda _d, _s, o: self.heard.append(("out", o)))
        self.scale = _Scale(lambda *_: None)
        self.listener = (ctypes.c_void_p * 4)(
            _address(self.enter),
            _address(self.leave),
            _address(self.scale),
            _address(self.scale),
        )
        self.glfw_listener = ctypes.addressof(self.listener)
        self.proxy = WlObject(
            ctypes.pointer(self.interface), self.glfw_listener, 3
        )
        self.address = ctypes.addressof(self.proxy)

    def library(
        self, version: int, listener: int | None = None
    ) -> SimpleNamespace:
        """Fake libwayland's getters of the proxy.

        Returns:
            SimpleNamespace: Stands in for the library.

        """
        return SimpleNamespace(
            wl_proxy_get_listener=lambda _p: (
                self.proxy.implementation if listener is None else listener
            ),
            wl_proxy_get_class=lambda _p: self.interface.name,
            wl_proxy_get_version=lambda _p: version,
        )

    def handler(self, event: int) -> Callable[..., None]:
        """Find the handler libwayland would call for an event.

        Returns:
            Callable[..., None]: The handler now in the proxy's listener.

        """
        listener = (ctypes.c_void_p * 4).from_address(
            self.proxy.implementation or 0
        )
        return Handler(listener[event])

    def send(self, event: int, output: int) -> None:
        """Deliver an enter (0) or leave (1) as libwayland would."""
        self.handler(event)(None, self.address, output)


def test_the_outputs_entered_are_followed_and_glfw_still_hears() -> None:
    """Enter and leave reach glfw's handlers, and are noted on the way."""
    surface = FakeSurface()
    watcher = wayland_outputs.watch(surface.address, surface.library(3))
    assert watcher is not None
    assert surface.proxy.implementation != surface.glfw_listener
    surface.send(0, LEFT)
    surface.send(0, RIGHT)
    assert watcher.outputs == [LEFT, RIGHT]
    surface.send(1, LEFT)
    assert watcher.outputs == [RIGHT]
    assert surface.heard == [("in", LEFT), ("in", RIGHT), ("out", LEFT)]


def test_events_the_surface_cannot_get_have_no_handler() -> None:
    """Newer events are glfw's own where they can come, empty otherwise."""
    old = FakeSurface()
    assert wayland_outputs.watch(old.address, old.library(3)) is not None
    replaced = (ctypes.c_void_p * 4).from_address(old.proxy.implementation)
    assert replaced[2] is None
    assert replaced[3] is None

    new = FakeSurface()
    assert wayland_outputs.watch(new.address, new.library(6)) is not None
    replaced = (ctypes.c_void_p * 4).from_address(new.proxy.implementation)
    assert replaced[2] == _address(new.scale)
    assert replaced[3] == _address(new.scale)


def test_an_unexpected_layout_is_left_alone() -> None:
    """Where libwayland's getters disagree, nothing is changed."""
    surface = FakeSurface()
    elsewhere = surface.library(3, listener=surface.glfw_listener + 8)
    assert wayland_outputs.watch(surface.address, elsewhere) is None
    assert surface.proxy.implementation == surface.glfw_listener

    surface.interface.name = b"wl_pointer"
    assert wayland_outputs.watch(surface.address, surface.library(3)) is None
    assert surface.proxy.implementation == surface.glfw_listener

    assert wayland_outputs.watch(None, surface.library(3)) is None
