# Copyright (c) 2026 Schunche
"""The sky behind the world, drawn by a shader."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client.render.daynight import SUN_CELL, SUN_SIZE, sky_span, sun_disc
from sch5n.client.render.program import load_program, uniform

if TYPE_CHECKING:
    from pathlib import Path

    import moderngl

    from sch5n.client.camera import Camera
    from sch5n.game.config import Color, SkyConfig


def _rgb(color: Color) -> tuple[float, float, float]:
    r, g, b = color[:3]
    return (r / 255, g / 255, b / 255)


def horizon_on_screen(
    camera: Camera, horizon: float, screen_height: float, parallax: float
) -> float:
    """Screen y of the sky's horizon, which moves less than the world.

    Returns:
        float: Pixels from the top of the screen.

    """
    return screen_height / 2 + (horizon - camera.center_y) * parallax


class SkyRenderer:
    """Fills the screen with the sky."""

    def __init__(self, ctx: moderngl.Context, shader_dir: Path) -> None:
        """Compile the sky shader."""
        self.ctx = ctx
        self.program = load_program(
            ctx, shader_dir, "fullscreen.vert", "sky.frag"
        )
        # The vertices come from gl_VertexID, no buffers are needed.
        self.vao = ctx.vertex_array(self.program, [])

    def draw(
        self,
        config: SkyConfig,
        camera: Camera,
        screen: tuple[int, int],
        horizon: float,
        surface: float | None = None,
    ) -> None:
        """Draw the sky for a camera looking at a world.

        Args:
            config: Sky colors and sizes.
            camera: The world camera.
            screen: Screen size in screen pixels.
            horizon: World y where the sky begins.
            surface: World y of the ground, where the sky starts to darken
                below; the horizon if not given.

        """
        width, height = self.ctx.viewport[2:]
        horizon_y = horizon_on_screen(
            camera, horizon, screen[1], config.parallax
        )
        program = self.program
        uniform(program, "u_resolution").value = (float(width), float(height))
        uniform(program, "u_scale").value = height / max(screen[1], 1)
        uniform(program, "u_horizon_y").value = horizon_y
        uniform(program, "u_height").value = float(config.height)
        uniform(program, "u_view_top").value = camera.top_left(screen)[1]
        uniform(program, "u_world_per_px").value = 1 / camera.zoom
        uniform(program, "u_surface").value = (
            horizon if surface is None else surface
        )
        uniform(program, "u_underground").value = config.underground
        uniform(program, "u_horizon").value = _rgb(config.horizon)
        uniform(program, "u_middle").value = _rgb(config.middle)
        uniform(program, "u_zenith").value = _rgb(config.zenith)
        # The sun climbs the part of the sky that is on screen, as the moon
        # does, so the glow stays with the disc drawn over it.
        across, up = config.sun_position
        uniform(program, "u_sun").value = (
            across,
            up * sky_span(horizon_y, screen[1]) / max(config.height, 1.0),
        )
        disc = sun_disc(across, up, screen, horizon_y)
        uniform(program, "u_disc_cell").value = float(SUN_CELL)
        uniform(program, "u_disc_size").value = float(SUN_SIZE)
        uniform(program, "u_disc").value = (
            (0.0, 0.0, 0.0)
            if disc is None
            else (disc.left, disc.top, disc.alpha)
        )
        uniform(program, "u_disc_core").value = _rgb(
            (0, 0, 0) if disc is None else disc.core
        )
        uniform(program, "u_disc_rim").value = _rgb(
            (0, 0, 0) if disc is None else disc.rim
        )
        uniform(program, "u_sun_size").value = config.sun_size
        uniform(program, "u_sun_color").value = _rgb(config.sun)
        uniform(program, "u_deep").value = _rgb(config.deep)
        self.vao.render(vertices=3)

    def release(self) -> None:
        """Free GPU resources."""
        self.vao.release()
        self.program.release()
