# Copyright (c) 2026 Schunche
"""The OpenGL ES (Android) shaders and drawing, against desktop OpenGL.

Needs a window of each kind (under xvfb, Mesa gives both) and skips
without. ES is tried through SDL and EGL, which is also how Android does
it; where Mesa's EGL and GLES libraries are missing (`libegl1`,
`libgles2` on Debian) those tests skip.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess  # ruff: ignore[suspicious-subprocess-import]
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import glfw
import moderngl
import numpy as np
import pytest

from sch5n.client.app import App, Options
from sch5n.client.assets import ClientAssets
from sch5n.client.window import WindowError
from sch5n.utility.path import SHADER_DIR
from tests.gles_probe import NO_WINDOW

if TYPE_CHECKING:
    from collections.abc import Iterator

ROOT = Path(__file__).resolve().parent.parent
SCENES = (
    "day",
    "night",
    "night-zoom",
    "valley-mid",
    "valley-deep",
    "valley-rim",
    "cave",
    "menu",
)
CENTER = 80
"""Pixels around the middle of the screen, where the player and the cursor
are: they move between runs even with one kind of OpenGL."""
CHANGED = 8
"""Colour difference from which a pixel counts as different."""
MOST_DIFFERENT = 0.005
"""Share of the screen that may differ: the noise around the player and
the odd shade of a rounding. Wrong colours or a missing layer change a
good part of it."""
TIMEOUT = 300
SMALL_LIMIT = 2048
"""What OpenGL ES 3.0 promises as the largest texture."""


def _stage(name: str) -> str:
    return "frag" if name.endswith(".frag") else "vert"


SHADERS = sorted(
    (folder.name, path.name)
    for folder in SHADER_DIR.iterdir()
    for path in folder.iterdir()
)


@pytest.mark.skipif(
    shutil.which("glslangValidator") is None,
    reason="glslangValidator is not installed",
)
@pytest.mark.parametrize(("folder", "name"), SHADERS)
def test_the_reference_compiler_accepts_every_shader(
    folder: str, name: str
) -> None:
    """The Khronos validator is stricter than a driver like Mesa's.

    Phone drivers are stricter than Mesa too, so what the validator says
    about the ES copies matters on Android.
    """
    validator = shutil.which("glslangValidator")
    assert validator
    result = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
        [
            validator,
            "-S",
            _stage(name),
            str(SHADER_DIR / folder / name),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=TIMEOUT,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _probe(kind: str, folder: Path) -> dict[str, Any]:
    """Draw the scenes of `tests/gles_probe.py` in one kind of OpenGL.

    Returns:
        dict[str, Any]: What the probe reported.

    """
    env = {
        **os.environ,
        "SCH5N_GL": kind,
        "SCH5N_WINDOW": "sdl" if kind == "es" else "glfw",
    }
    result = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
        [sys.executable, "-m", "tests.gles_probe", kind, str(folder)],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
        env=env,
        timeout=TIMEOUT,
    )
    if result.returncode == NO_WINDOW:
        pytest.skip(f"no {kind} OpenGL window: {result.stderr.strip()}")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


@pytest.fixture(scope="module")
def drawn(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Draw the scenes with desktop OpenGL and with ES.

    Returns:
        dict[str, Any]: The probes' reports by kind, and the folder under
        `folder` with their pictures.

    """
    folder = tmp_path_factory.mktemp("scenes")
    return {
        "desktop": _probe("desktop", folder),
        "es": _probe("es", folder),
        "folder": folder,
    }


def test_es_really_is_an_es_context(drawn: dict[str, Any]) -> None:
    """Without this the other tests could compare desktop with itself."""
    assert "OpenGL ES" in drawn["es"]["version"]
    assert "OpenGL ES" not in drawn["desktop"]["version"]


def test_es_draws_without_opengl_errors(drawn: dict[str, Any]) -> None:
    """Every frame of every scene is free of errors in both."""
    assert drawn["es"]["errors"] == []
    assert drawn["desktop"]["errors"] == []


@pytest.mark.parametrize("scene", SCENES)
def test_es_draws_what_desktop_draws(
    drawn: dict[str, Any], scene: str
) -> None:
    """The ES copies of the shaders give the same pictures."""
    folder: Path = drawn["folder"]
    desktop = np.load(folder / f"desktop-{scene}.npy").astype(int)
    es = np.load(folder / f"es-{scene}.npy").astype(int)
    assert desktop.shape == es.shape
    changed = np.abs(desktop - es).max(axis=2)
    height, width = changed.shape
    changed[
        height // 2 - CENTER : height // 2 + CENTER,
        width // 2 - CENTER : width // 2 + CENTER,
    ] = 0
    assert (changed > CHANGED).mean() < MOST_DIFFERENT


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with its own settings file.

    Yields:
        App: The application.

    """
    user = tmp_path_factory.mktemp("user")
    try:
        application = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


class SmallCard:
    """A context that says its textures may be at most `limit` wide."""

    def __init__(self, ctx: moderngl.Context, limit: int) -> None:
        """Wrap `ctx`."""
        self._ctx = ctx
        self.info = {**ctx.info, "GL_MAX_TEXTURE_SIZE": limit}

    def __getattr__(self, name: str) -> object:
        """Give everything else to the real context.

        Returns:
            object: What the context has under that name.

        """
        return getattr(self._ctx, name)


def test_the_atlas_is_packed_to_the_texture_limit(app: App) -> None:
    """On a card with 2048 textures the atlas is 2048 wide, not 4096 tall."""
    wrapped = SmallCard(app.ctx, SMALL_LIMIT)
    assets = ClientAssets(
        wrapped,  # type: ignore[arg-type]
        app.assets.textures,
        app.content,
        app.animations,
    )
    try:
        assert max(assets.atlas.size) <= SMALL_LIMIT
        # The pictures are the same: every block has a region.
        assert assets.tiles.keys() == app.assets.tiles.keys()
    finally:
        assets.release()
    assert max(app.assets.atlas.size) <= app.ctx.info["GL_MAX_TEXTURE_SIZE"]
