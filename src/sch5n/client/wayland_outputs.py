# Copyright (c) 2026 Schunche
"""Which monitors a Wayland window is on, which glfw keeps to itself.

Wayland never tells a program where its windows are, only which outputs
(monitors) each surface entered and left. glfw hears that, for its
content scale, but has no call that passes it on; `watch` listens in, so
that fullscreen can go to the monitor the window is on, not the primary.

A Wayland object takes one listener, glfw's here, and libwayland has no
call to change it. The listener is the second field of the object, whose
`wl_object` (interface, listener, id) has led `wl_proxy` since
libwayland's first release. `watch` checks that layout against
libwayland's own getters before it puts a listener there that passes
every event on to glfw's, and changes nothing where they disagree.
"""

from __future__ import annotations

import ctypes
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

LIBRARY = "libwayland-client.so.0"
"""The library glfw loads, by the same name, so this gets the same one."""

_ENTER, _LEAVE = 0, 1
"""Numbers of `wl_surface`'s enter and leave events."""

Handler = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
)
"""An enter or leave handler: user data, surface, output."""


class WlMessage(ctypes.Structure):
    """libwayland's `wl_message`: one request or event of an interface."""

    _fields_ = (
        ("name", ctypes.c_char_p),
        ("signature", ctypes.c_char_p),
        ("types", ctypes.c_void_p),
    )


class WlInterface(ctypes.Structure):
    """libwayland's `wl_interface`."""

    _fields_ = (
        ("name", ctypes.c_char_p),
        ("version", ctypes.c_int),
        ("method_count", ctypes.c_int),
        ("methods", ctypes.POINTER(WlMessage)),
        ("event_count", ctypes.c_int),
        ("events", ctypes.POINTER(WlMessage)),
    )


class WlObject(ctypes.Structure):
    """libwayland's `wl_object`, the start of every `wl_proxy`."""

    _fields_ = (
        ("interface", ctypes.POINTER(WlInterface)),
        ("implementation", ctypes.c_void_p),
        ("id", ctypes.c_uint32),
    )


def _since(message: WlMessage) -> int:
    """Read the protocol version an event came with.

    Returns:
        int: The digits its signature starts with; 1 without any.

    """
    signature: bytes = message.signature or b""
    digits = signature[: len(signature) - len(signature.lstrip(b"0123456789"))]
    return int(digits) if digits else 1


def _function(
    library: object,  # A `ctypes.CDLL`, or a stand-in in tests.
    name: str,
    restype: object,
) -> Callable[..., Any]:
    """Get a libwayland function that takes one proxy.

    Returns:
        Callable[..., Any]: The function, typed for ctypes.

    """
    function = getattr(library, name)
    function.argtypes = [ctypes.c_void_p]
    function.restype = restype
    return function


class SurfaceOutputs:
    """The outputs a Wayland surface is on, as `wl_output` addresses."""

    def __init__(self, original: ctypes.Array[ctypes.c_void_p]) -> None:
        """Pass the events on to the handlers of glfw's listener."""
        self.outputs: list[int] = []
        """The outputs, the one entered first first."""
        self._original_enter = Handler(original[_ENTER])
        self._original_leave = Handler(original[_LEAVE])
        self._enter = Handler(self._on_enter)
        self._leave = Handler(self._on_leave)
        self.listener: ctypes.Array[ctypes.c_void_p] | None = None
        """The listener put in glfw's place, kept for libwayland."""

    def _on_enter(
        self, data: int | None, surface: int | None, output: int | None
    ) -> None:
        self._original_enter(data, surface, output)
        if output and output not in self.outputs:
            self.outputs.append(output)

    def _on_leave(
        self, data: int | None, surface: int | None, output: int | None
    ) -> None:
        self._original_leave(data, surface, output)
        if output in self.outputs:
            self.outputs.remove(output)

    def handlers(self) -> tuple[int, int]:
        """Give the addresses of the enter and leave handlers.

        Returns:
            tuple[int, int]: Enter's, then leave's.

        """
        enter = ctypes.cast(self._enter, ctypes.c_void_p).value
        leave = ctypes.cast(self._leave, ctypes.c_void_p).value
        return enter or 0, leave or 0


_KEPT: list[SurfaceOutputs] = []
"""Every watcher: libwayland may call them as long as glfw runs."""


def _open_library() -> ctypes.CDLL | None:
    """Open libwayland-client.

    Returns:
        ctypes.CDLL | None: It, `None` if it is not there.

    """
    try:
        return ctypes.CDLL(LIBRARY)
    except OSError:
        return None


def watch(
    surface: int | None, library: object = None
) -> SurfaceOutputs | None:
    """Follow which outputs a glfw window's surface enters and leaves.

    Do this before the window is first drawn, which is when it enters
    its first output. `library` stands in for libwayland in tests.

    Returns:
        SurfaceOutputs | None: The outputs, kept up to date as glfw reads
        events; `None` if the surface's listener cannot be found safely.

    """
    library = library or _open_library()
    if not surface or library is None:
        return None
    get_listener = _function(library, "wl_proxy_get_listener", ctypes.c_void_p)
    get_class = _function(library, "wl_proxy_get_class", ctypes.c_char_p)
    get_version = _function(library, "wl_proxy_get_version", ctypes.c_uint32)
    proxy = WlObject.from_address(surface)
    listener = get_listener(surface)
    if (
        get_class(surface) != b"wl_surface"
        or not proxy.interface
        or proxy.interface.contents.name != b"wl_surface"
        or not listener
        or proxy.implementation != listener
    ):
        return None
    interface = proxy.interface.contents
    count = interface.event_count
    if count <= _LEAVE:
        return None
    original = (ctypes.c_void_p * count).from_address(listener)
    if not original[_ENTER] or not original[_LEAVE]:
        return None
    watcher = SurfaceOutputs(original)
    # Events newer than the surface cannot come; glfw's listener need not
    # have handlers for them, so they are left empty.
    version = get_version(surface)
    replacement = (ctypes.c_void_p * count)(
        *(
            original[i] if _since(interface.events[i]) <= version else None
            for i in range(count)
        )
    )
    replacement[_ENTER], replacement[_LEAVE] = watcher.handlers()
    watcher.listener = replacement
    _KEPT.append(watcher)
    proxy.implementation = ctypes.addressof(replacement)
    if get_listener(surface) != ctypes.addressof(replacement):
        proxy.implementation = listener
        return None
    return watcher
