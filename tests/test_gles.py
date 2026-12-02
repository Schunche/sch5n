# Copyright (c) 2026 Schunche
"""The OpenGL ES loader, with stand-in libraries."""

from __future__ import annotations

import ctypes
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from sch5n.client.render import gles

if TYPE_CHECKING:
    from collections.abc import Callable

# The module's private helpers, looked up by name.
CLEAR_DEPTH_F = vars(gles)["_clear_depth_f"]
COLOR_MASK_INDEXED = vars(gles)["_color_mask_indexed"]
COLOR_MASK = vars(gles)["_color_mask"]
RESTART_INDEX = vars(gles)["_restart_index"]
PROC_ADDRESS = vars(gles)["_proc_address"]
CLEAR_DEPTH = vars(gles)["_clear_depth"]
CLAMP_COLOR = vars(gles)["_clamp_color"]
address_of = vars(gles)["_address"]
open_library = vars(gles)["_open"]


class FakeLibrary:
    """Stands in for a library whose functions are ctypes callbacks."""

    def __init__(self, **functions: Any) -> None:  # ruff: ignore[any-type]
        """Keep the functions."""
        self.__dict__.update(functions)


def build_loader(
    monkeypatch: pytest.MonkeyPatch, *, with_masks: bool
) -> tuple[gles.GlesLoader, list[tuple[Any, ...]]]:
    """Make a loader over fake libraries.

    Returns:
        tuple: The loader and the calls its fake functions received.

    """
    calls: list[tuple[Any, ...]] = []

    def record(name: str) -> Callable[..., None]:
        return lambda *args: calls.append((name, *args))

    keep = [
        CLEAR_DEPTH_F(record("depthf")),
        COLOR_MASK(record("mask")),
        COLOR_MASK_INDEXED(record("maski")),
    ]
    es = FakeLibrary(glClearDepthf=keep[0], glColorMask=keep[1])
    es.glFlush = RESTART_INDEX(record("flush"))  # pyright: ignore[reportAttributeAccessIssue]
    keep.append(es.glFlush)  # pyright: ignore[reportAttributeAccessIssue]

    def proc(name: bytes) -> int | None:
        if with_masks and name == b"glColorMaskiEXT":
            return ctypes.cast(keep[2], ctypes.c_void_p).value
        if name == b"glFoo":
            return ctypes.cast(keep[1], ctypes.c_void_p).value
        return None

    proc_address = PROC_ADDRESS(proc)
    keep.append(proc_address)
    egl = FakeLibrary(eglGetProcAddress=proc_address)

    def fake_open(names: tuple[str, ...], _short: str) -> FakeLibrary:
        return es if names is gles.GLES_LIBRARIES else egl

    monkeypatch.setattr(gles, "_open", fake_open)
    loader = gles.GlesLoader()
    loader._keep = keep  # type: ignore[attr-defined]  # ruff: ignore[private-member-access]
    return loader, calls


def call(address: int, proto: Any, *args: Any) -> None:  # ruff: ignore[any-type]
    """Call a function by address."""
    proto(address)(*args)


def test_stand_ins_forward_to_es(monkeypatch: pytest.MonkeyPatch) -> None:
    """Desktop only functions become ES ones or no-ops."""
    loader, calls = build_loader(monkeypatch, with_masks=True)
    call(loader.load_opengl_function("glClearDepth"), CLEAR_DEPTH, 0.5)
    assert calls == [("depthf", 0.5)]
    call(loader.load_opengl_function("glClampColor"), CLAMP_COLOR, 1, 2)
    call(
        loader.load_opengl_function("glPrimitiveRestartIndex"),
        RESTART_INDEX,
        7,
    )
    call(
        loader.load_opengl_function("glColorMaski"),
        COLOR_MASK_INDEXED,
        1,
        1,
        0,
        1,
        0,
    )
    assert calls[-1] == ("maski", 1, 1, 0, 1, 0)
    loader.release()


def test_without_the_extension_only_attachment_zero_has_a_mask(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The plain mask is used for index 0 and the rest are ignored."""
    loader, calls = build_loader(monkeypatch, with_masks=False)
    address = loader.load_opengl_function("glColorMaski")
    call(address, COLOR_MASK_INDEXED, 0, 1, 1, 1, 0)
    call(address, COLOR_MASK_INDEXED, 1, 1, 1, 1, 0)
    assert calls == [("mask", 1, 1, 1, 0)]


def test_lookup_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """Core symbols, then extension names through EGL, else zero."""
    loader, _calls = build_loader(monkeypatch, with_masks=True)
    assert loader.load_opengl_function("glFlush")
    # An extension name EGL does not know gives zero.
    assert loader.load_opengl_function("glFooKHR") == 0
    # Core names are only looked for locally.
    assert loader.load_opengl_function("glFoo") == 0
    assert loader.load_opengl_function("glMissing") == 0
    assert loader.load_opengl_function("glColorMaskiEXT")


def test_address_of_nothing_is_zero() -> None:
    """A missing function has address zero."""
    assert address_of(None) == 0


def test_open_tries_each_name_then_the_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first library that opens wins, else an error lists the names."""
    opened: list[str] = []

    def cdll(name: str) -> str:
        opened.append(name)
        if name == "third":
            return "lib"
        raise OSError(name)

    monkeypatch.setattr(gles.ctypes, "CDLL", cdll)
    monkeypatch.setattr(gles, "find_library", lambda _short: "third")
    assert open_library(("a", "b"), "x") == "lib"
    assert opened == ["a", "b", "third"]
    monkeypatch.setattr(gles, "find_library", lambda _short: None)
    with pytest.raises(OSError, match=r"cannot find any of a, b"):
        open_library(("a", "b"), "x")


def patch_context(
    monkeypatch: pytest.MonkeyPatch, version: str, code: int
) -> None:
    """Make moderngl report a context."""
    ctx = SimpleNamespace(
        info={"GL_VERSION": version},
        version_code=code,
        error="GL_NO_ERROR",
    )
    monkeypatch.setattr(gles, "GlesLoader", MagicMock)
    monkeypatch.setattr(gles.moderngl, "init_context", MagicMock())
    monkeypatch.setattr(gles.moderngl, "get_context", lambda: ctx)


def test_context_creation(monkeypatch: pytest.MonkeyPatch) -> None:
    """An ES 3.0 context is returned; desktop GL or ES 2 is refused."""
    patch_context(monkeypatch, "OpenGL ES 3.2 Mesa", 320)
    assert gles.create_gles_context().version_code == 320  # ruff: ignore[magic-value-comparison]
    patch_context(monkeypatch, "OpenGL ES 2.0", 200)
    with pytest.raises(RuntimeError, match=r"need OpenGL ES 3\.0"):
        gles.create_gles_context()
    patch_context(monkeypatch, "4.5 Core", 450)
    with pytest.raises(RuntimeError, match=r"4\.5 Core"):
        gles.create_gles_context()
