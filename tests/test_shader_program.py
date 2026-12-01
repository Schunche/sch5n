# Copyright (c) 2026 Schunche
"""Desktop OpenGL and OpenGL ES copies of the shaders."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest

from sch5n.client.render.program import (
    DESKTOP_FOLDER,
    ES_FOLDER,
    is_gles,
    shader_folder,
)
from sch5n.utility.path import SHADER_DIR

if TYPE_CHECKING:
    import moderngl

DESKTOP = SHADER_DIR / DESKTOP_FOLDER
ES = SHADER_DIR / ES_FOLDER
NAMES = sorted(path.name for path in DESKTOP.iterdir())

ES_ONLY: dict[str, list[str]] = {}
"""Body lines only the ES copy of a file has, for a real ES difference.

Empty while the bodies are the same; add to it rather than letting the
copies drift.
"""


def _context(version: str) -> moderngl.Context:
    info = {"GL_VERSION": version}
    return cast("moderngl.Context", SimpleNamespace(info=info))


def _body(text: str) -> list[str]:
    """Skip the `#version` line and the precision and blank lines after it.

    Returns:
        list[str]: The rest of the lines.

    """
    lines = text.splitlines()[1:]
    start = 0
    while start < len(lines) and (
        not lines[start].strip() or lines[start].startswith("precision ")
    ):
        start += 1
    return lines[start:]


def test_nothing_loose_in_the_shader_folder() -> None:
    """Every shader is in `desktop` or `es`."""
    assert sorted(path.name for path in SHADER_DIR.iterdir()) == sorted([
        DESKTOP_FOLDER,
        ES_FOLDER,
    ])


def test_both_folders_have_the_same_files() -> None:
    """A shader missing on one side would only fail on that platform."""
    assert NAMES
    assert sorted(path.name for path in ES.iterdir()) == NAMES


@pytest.mark.parametrize("name", NAMES)
def test_desktop_shader_is_glsl_330_core(name: str) -> None:
    """Desktop shaders are GLSL 3.30 core, without precision lines."""
    text = (DESKTOP / name).read_text(encoding="utf-8")
    assert text.splitlines()[0] == "#version 330 core"
    assert "precision " not in text


@pytest.mark.parametrize("name", NAMES)
def test_es_shader_is_glsl_es_300_with_precision(name: str) -> None:
    """ES shaders are GLSL ES 3.00 and say how precise floats are."""
    text = (ES / name).read_text(encoding="utf-8")
    lines = text.splitlines()
    assert lines[0] == "#version 300 es"
    assert "precision highp float;" in lines
    # ES has no default precision for these: they must be declared.
    if "sampler2DArray" in text:
        assert "precision highp sampler2DArray;" in lines


@pytest.mark.parametrize("name", NAMES)
def test_es_and_desktop_bodies_match(name: str) -> None:
    """Past the version and precision lines the two copies are the same."""
    desktop = _body((DESKTOP / name).read_text(encoding="utf-8"))
    es = _body((ES / name).read_text(encoding="utf-8"))
    extra = ES_ONLY.get(name, [])
    assert [line for line in es if line not in extra] == desktop


def test_es_is_detected_from_the_version_string() -> None:
    """ES drivers report "OpenGL ES" in GL_VERSION, desktop ones do not."""
    assert is_gles(_context("OpenGL ES 3.0 V@0502.0 (GIT@...)"))
    assert is_gles(_context("OpenGL ES 3.2 Mesa 25.2.8"))
    assert not is_gles(_context("4.6 (Core Profile) Mesa 25.2.8"))
    assert not is_gles(_context("3.3.0 NVIDIA 550.54"))


def test_folder_follows_the_kind_of_opengl() -> None:
    """ES contexts read the `es` copies, desktop ones the `desktop` ones."""
    assert shader_folder(SHADER_DIR, es=True) == ES
    assert shader_folder(SHADER_DIR, es=False) == DESKTOP
