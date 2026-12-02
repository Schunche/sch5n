# Copyright (c) 2026 Schunche
"""Distant scenery behind the world: hills, mountains and trees per biome.

Five bands of pixel art repeat sideways and move with the camera at
different speeds. One draw call paints all of them, blending the pictures
of the biomes in view, hazing the far ones towards the sky and tinting them
for the time of day.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import moderngl
import numpy as np

from sch5n.client.render.biome_sky import FOREST, GROUND_BIOMES
from sch5n.client.render.program import load_program, uniform

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from sch5n.client.camera import Camera
    from sch5n.client.textures import TextureSource
    from sch5n.game.config import Color, SceneryConfig, SceneryLayer

BIOMES: tuple[str, ...] = tuple(sorted({*GROUND_BIOMES.values(), FOREST}))
"""Biomes with scenery, in the order of the layers of the textures."""
MAX_BIOMES = 8
"""Most biomes the shader blends; see `scenery.frag`."""
LAYERS = ("distant", "far", "mid", "hill", "near")
"""Names of the bands, furthest first, as in the texture names."""
FIRST_UNIT = 1
"""Texture unit of the first band; unit 0 is the sprite batch's."""
MIN_VISIBLE = 0.004
"""Visibility under which nothing is drawn."""


@dataclass(frozen=True, slots=True)
class SceneryView:
    """What the scenery needs to know about the moment it is drawn at."""

    camera: Camera
    screen: tuple[int, int]
    """Screen size in screen pixels."""
    anchor: float
    """World y of the ground the bands stand on, far away."""
    ground: float
    """World y of the ground by the camera, below which nothing shows."""
    weights: Mapping[str, float]
    """Share of each biome in view."""
    haze: Color
    """Color of the sky at the horizon."""
    light: float
    """1 in daylight, 0 at night."""
    visible: float
    """1 on the surface, down to 0 where the scenery does not show."""
    underground: tuple[float, float]
    """World pixels below the ground where the sky starts to darken and is
    dark, from the sky."""
    pit: float = 0.0
    """0 on the surface, up to 1 deep in a dug out valley: the bodies of the
    bands melt away below their ridges, so the sky stays open."""


def surface_fade(depth: float, fade: tuple[float, float]) -> float:
    """Tell how much of the scenery shows at a depth below the ground.

    Args:
        depth: World pixels the camera is below the ground; negative above.
        fade: Depths where the scenery starts to fade and is gone.

    Returns:
        float: 1 on the surface, smoothly down to 0 deep underground.

    """
    start, end = fade
    t = min(max((depth - start) / max(end - start, 1e-6), 0.0), 1.0)
    return 1.0 - t * t * (3.0 - 2.0 * t)


def pit_depth(depth: float, pit: tuple[float, float]) -> float:
    """Tell how deep in a pit the camera is, for the bodies of the bands.

    Args:
        depth: World pixels the camera is below the ground; negative above.
        pit: Depths where the bodies start to melt away and have.

    Returns:
        float: 0 on the surface, smoothly up to 1 in a deep pit.

    """
    return 1.0 - surface_fade(depth, pit)


def band_foot(layer: SceneryLayer, view: SceneryView) -> tuple[int, int]:
    """Place a band on the screen.

    Args:
        layer: The band.
        view: The camera and the world's ground.

    Returns:
        tuple[int, int]: Screen y of the foot of the band and how far it is
        scrolled sideways, in screen pixels.

    """
    camera = view.camera
    foot = (
        view.screen[1] / 2
        + (view.anchor - camera.center_y) * layer.parallax
        - layer.lift
    )
    return (round(foot), round(camera.center_x * layer.parallax))


def _stack(
    textures: TextureSource, layer: str, size: tuple[int, int]
) -> np.ndarray:
    """Load the pictures of one band for every biome.

    Returns:
        np.ndarray: RGBA pixels with shape `(biomes, height, width, 4)`;
        clear where a biome has no picture.

    """
    width, height = size
    pixels = np.zeros((len(BIOMES), height, width, 4), dtype=np.uint8)
    for index, biome in enumerate(BIOMES):
        key = f"background/{biome}_{layer}"
        if textures.exists(key):
            pixels[index] = textures.load(key, None, size)
    return pixels


class SceneryRenderer:
    """Paints the distant scenery of the biome the camera is in."""

    def __init__(self, ctx: moderngl.Context, shader_dir: Path) -> None:
        """Compile the scenery shader."""
        self.ctx = ctx
        self.program = load_program(
            ctx, shader_dir, "fullscreen.vert", "scenery.frag"
        )
        # The vertices come from gl_VertexID, no buffers are needed.
        self.vao = ctx.vertex_array(self.program, [])
        self._textures: list[moderngl.TextureArray] = []
        self._loaded: tuple[int, int] | None = None
        self.draw_calls = 0
        """Draw calls of the last frame that drew: one, or none."""

    def load(
        self, textures: TextureSource, config: SceneryConfig, key: int
    ) -> None:
        """Upload the pictures, unless `key` says they are already up.

        Args:
            textures: Where the pictures come from.
            config: Sizes of the bands.
            key: Changes when the textures do, like the assets' generation.

        """
        marker = (key, hash(config))
        if marker == self._loaded:
            return
        self.release_textures()
        for name in LAYERS:
            size = getattr(config, name).size
            pixels = _stack(textures, name, size)
            texture = self.ctx.texture_array(
                (size[0], size[1], len(BIOMES)),
                4,
                np.ascontiguousarray(pixels).tobytes(),
            )
            texture.filter = (moderngl.NEAREST, moderngl.NEAREST)
            self._textures.append(texture)
        self._loaded = marker

    def draw(self, config: SceneryConfig, view: SceneryView) -> None:
        """Draw the bands for a camera. Does nothing when hidden."""
        self.draw_calls = 0
        shares = {
            name: weight
            for name, weight in view.weights.items()
            if name in BIOMES and weight > 0.0
        }
        total = sum(shares.values())
        # In a pit the sky is shaded even where no band shows, until the
        # whole screen is so deep that the sky itself is dark.
        top_depth = (
            view.camera.center_y
            - view.ground
            - view.screen[1] / 2 / view.camera.zoom
        )
        shaded = (
            view.pit > 0.0
            and config.valley > 0.0
            and top_depth < view.underground[1]
        )
        shown = total > 0.0 and view.visible >= MIN_VISIBLE
        if not (shown or shaded) or not self._textures:
            return
        program = self.program
        layers = [getattr(config, name) for name in LAYERS]
        feet = [band_foot(layer, view) for layer in layers]
        width, height = self.ctx.viewport[2:]
        uniform(program, "u_resolution").value = (float(width), float(height))
        uniform(program, "u_scale").value = height / max(view.screen[1], 1)
        uniform(program, "u_art").value = float(config.scale)
        uniform(program, "u_pit").value = view.pit
        uniform(program, "u_valley").value = config.valley
        uniform(program, "u_foot").value = config.foot_fade
        uniform(program, "u_base").value = [float(f[0]) for f in feet]
        # Each band repeats every picture width, so only the part of the
        # scroll inside one repeat counts: a float32 uniform cannot hold the
        # whole of it far from the origin (the bands jumped by pixels).
        uniform(program, "u_shift").value = [
            float(f[1] % (texture.width * config.scale))
            for f, texture in zip(feet, self._textures, strict=True)
        ]
        uniform(program, "u_haze").value = [layer.haze for layer in layers]
        uniform(program, "u_haze_color").value = tuple(
            c / 255 for c in view.haze
        )
        light = min(max(view.light, 0.0), 1.0)
        uniform(program, "u_tint").value = tuple(
            night / 255 + (1.0 - night / 255) * light for night in config.night
        )
        # Pack the biomes in view first so the shader only visits those.
        slots = [i for i, name in enumerate(BIOMES) if name in shares]
        pad = MAX_BIOMES - len(slots)
        uniform(program, "u_count").value = len(slots)
        uniform(program, "u_slot").value = slots + [0] * pad
        uniform(program, "u_weight").value = [
            shares[BIOMES[i]] / total for i in slots
        ] + [0.0] * pad
        uniform(program, "u_visible").value = view.visible if shown else 0.0
        uniform(program, "u_view_top").value = view.camera.top_left(
            view.screen
        )[1]
        uniform(program, "u_world_per_px").value = 1 / view.camera.zoom
        uniform(program, "u_ground").value = view.ground
        uniform(program, "u_underground").value = view.underground
        for unit, (name, texture) in enumerate(
            zip((f"u_{name}" for name in LAYERS), self._textures, strict=True),
            FIRST_UNIT,
        ):
            texture.use(unit)
            uniform(program, name).value = unit
        self.vao.render(vertices=3)
        self.draw_calls = 1

    def release_textures(self) -> None:
        """Free the pictures."""
        for texture in self._textures:
            texture.release()
        self._textures.clear()
        self._loaded = None

    def release(self) -> None:
        """Free GPU resources."""
        self.release_textures()
        self.vao.release()
        self.program.release()
