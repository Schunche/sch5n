# Copyright (c) 2026 Schunche
"""A moderngl context on OpenGL ES 3.0+, as on Android.

`moderngl.create_context()` cannot be used there: it asks for OpenGL 3.3
and its loader only knows desktop platforms. moderngl also calls a few
desktop-only functions without checking that they exist, so the loader
here stands in for them.
"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Final

import moderngl

from sch5n.client.render.program import is_gles
from sch5n.utility.libraries import find_library

if TYPE_CHECKING:
    from _ctypes import CFuncPtr

GLES_LIBRARIES: Final = ("libGLESv3.so", "libGLESv2.so", "libGLESv2.so.2")
"""Where the core OpenGL ES functions are, Android names first."""

EGL_LIBRARIES: Final = ("libEGL.so", "libEGL.so.1")

ANGLE_VARIABLE: Final = "SCH5N_ANGLE"
"""The folder of the ANGLE DLLs (see `client.software_gl`)."""

EXTENSION_SUFFIXES: Final = ("OES", "EXT", "KHR", "NV", "ANGLE", "QCOM")
"""Only these are asked of `eglGetProcAddress`.

Before EGL 1.5 it is not meant to return core functions, and on Android
it can hand out forwarders even for names the driver lacks.
"""

MIN_ES_VERSION: Final = 300
"""OpenGL ES 3.0, moderngl's version code for it."""

_clear_depth = ctypes.CFUNCTYPE(None, ctypes.c_double)
_clamp_color = ctypes.CFUNCTYPE(None, ctypes.c_uint, ctypes.c_uint)
_restart_index = ctypes.CFUNCTYPE(None, ctypes.c_uint)
_color_mask_indexed = ctypes.CFUNCTYPE(
    None,
    ctypes.c_uint,
    ctypes.c_ubyte,
    ctypes.c_ubyte,
    ctypes.c_ubyte,
    ctypes.c_ubyte,
)
_color_mask = ctypes.CFUNCTYPE(
    None, ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_ubyte
)
_clear_depth_f = ctypes.CFUNCTYPE(None, ctypes.c_float)
_proc_address = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_char_p)


def _names(names: tuple[str, ...], dll: str) -> tuple[str, ...]:
    """List the names to try; on Windows the ANGLE DLL, by full path first.

    Returns:
        tuple[str, ...]: `names`, or the Windows names for `dll`.

    """
    if sys.platform != "win32":
        return names
    folder = os.environ.get(ANGLE_VARIABLE)
    return (str(Path(folder) / dll), dll) if folder else (dll,)


def _open(names: tuple[str, ...], short: str) -> ctypes.CDLL:
    found = find_library(short)
    for name in (
        *_names(names, f"lib{short}.dll"),
        *([found] if found else []),
    ):
        try:
            return ctypes.CDLL(name)
        except OSError:
            continue
    msg = f"cannot find any of {", ".join(names)}"
    raise OSError(msg)


def _address(function: CFuncPtr | None) -> int:
    if function is None:
        return 0
    return ctypes.cast(function, ctypes.c_void_p).value or 0


class GlesLoader:
    """Finds OpenGL ES functions for moderngl's `init_context`."""

    def __init__(self) -> None:
        """Open the ES and EGL libraries."""
        self._gles = _open(GLES_LIBRARIES, "GLESv2")
        egl = _open(EGL_LIBRARIES, "EGL")
        self._proc = _proc_address(_address(egl.eglGetProcAddress))
        clear_depth_f = _clear_depth_f(self._symbol("glClearDepthf"))
        color_mask = _color_mask(self._symbol("glColorMask"))
        color_mask_indexed = next(
            (
                _color_mask_indexed(address)
                for name in ("glColorMaskiOES", "glColorMaskiEXT")
                if (address := self._extension(name))
            ),
            None,
        )

        def clear_depth(depth: float) -> None:
            clear_depth_f(depth)

        def clamp_color(_target: int, _clamp: int) -> None:
            """ES never clamps read colors, there is nothing to set."""

        def restart_index(_index: int) -> None:
            """ES restarts at the fixed index moderngl uses anyway."""

        def mask_indexed(
            index: int, red: int, green: int, blue: int, alpha: int
        ) -> None:
            # Without the extension only the first attachment has a mask
            # of its own, which is all the game draws to.
            if color_mask_indexed is not None:
                color_mask_indexed(index, red, green, blue, alpha)
            elif index == 0:
                color_mask(red, green, blue, alpha)

        # Kept here so the callbacks live as long as the loader.
        self._stand_ins: dict[str, CFuncPtr] = {
            "glClearDepth": _clear_depth(clear_depth),
            "glClampColor": _clamp_color(clamp_color),
            "glPrimitiveRestartIndex": _restart_index(restart_index),
            "glColorMaski": _color_mask_indexed(mask_indexed),
        }

    def _symbol(self, name: str) -> int:
        return _address(getattr(self._gles, name, None))

    def _extension(self, name: str) -> int:
        return int(self._proc(name.encode("ascii")) or 0)

    def load_opengl_function(self, name: str) -> int:
        """Find a function, 0 when ES does not have it.

        Returns:
            int: Its address.

        """
        if name in self._stand_ins:
            return _address(self._stand_ins[name])
        if address := self._symbol(name):
            return address
        if name.endswith(EXTENSION_SUFFIXES):
            return self._extension(name)
        return 0

    def release(self) -> None:
        """Nothing to free; moderngl calls this when done."""


def create_gles_context() -> moderngl.Context:
    """Wrap the current OpenGL ES 3.0+ context in a moderngl context.

    The window must have made its ES context current first.

    Returns:
        moderngl.Context: The context.

    Raises:
        RuntimeError: The current context is not OpenGL ES 3.0 or later.

    """
    moderngl.init_context(loader=GlesLoader())
    ctx = moderngl.get_context()
    version = str(ctx.info["GL_VERSION"])
    if not is_gles(ctx) or ctx.version_code < MIN_ES_VERSION:
        msg = f"need OpenGL ES 3.0 or later, got {version}"
        raise RuntimeError(msg)
    # moderngl asks the new context for desktop only values, which leaves
    # an error behind; read here so the first check of a frame is its own.
    _ = ctx.error
    return ctx
