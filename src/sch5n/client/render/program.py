# Copyright (c) 2026 Schunche
"""Shader program helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

import moderngl

if TYPE_CHECKING:
    from pathlib import Path

DESKTOP_FOLDER = "desktop"
"""Shaders for desktop OpenGL 3.3 core, `#version 330 core`."""

ES_FOLDER = "es"
"""The same shaders for OpenGL ES 3.0 (Android), `#version 300 es`.

They differ only in the version line and the precision lines ES needs;
`tests/test_shader_program.py` keeps the two copies in step.
"""


def is_gles(ctx: moderngl.Context) -> bool:
    """Tell whether a context is OpenGL ES rather than desktop OpenGL.

    Returns:
        bool: True on OpenGL ES, like on Android.

    """
    return "OpenGL ES" in str(ctx.info["GL_VERSION"])


def shader_folder(shader_dir: Path, *, es: bool) -> Path:
    """Find the shaders for desktop OpenGL or for OpenGL ES.

    Returns:
        Path: The folder in `shader_dir` with that kind's shaders.

    """
    return shader_dir / (ES_FOLDER if es else DESKTOP_FOLDER)


def load_program(
    ctx: moderngl.Context, shader_dir: Path, vertex: str, fragment: str
) -> moderngl.Program:
    """Compile a program from two shader files, for desktop GL or ES.

    Args:
        ctx: The context; whether it is ES picks the folder.
        shader_dir: Holds the `desktop` and `es` folders.
        vertex: File name of the vertex shader.
        fragment: File name of the fragment shader.

    Returns:
        moderngl.Program: The compiled program.

    """
    folder = shader_folder(shader_dir, es=is_gles(ctx))
    return ctx.program(
        vertex_shader=(folder / vertex).read_text(encoding="utf-8"),
        fragment_shader=(folder / fragment).read_text(encoding="utf-8"),
    )


def uniform(program: moderngl.Program, name: str) -> moderngl.Uniform:
    """Look up a uniform of a shader program.

    Returns:
        moderngl.Uniform: The uniform, to set its `value`.

    Raises:
        TypeError: `name` is not a uniform, like an attribute.

    """
    member = program[name]
    if not isinstance(member, moderngl.Uniform):
        msg = f"{name!r} is not a uniform"
        raise TypeError(msg)
    return member
