# Copyright (c) 2026 Schunche
"""Tests for the light map."""

from __future__ import annotations

import time

import numpy as np
import pytest

from sch5n.client.render.lightmap import (
    FALLOFF,
    MAX_SOURCES,
    light_field,
    light_reach,
    night_pixels,
    sky_light,
    torch_field,
)

NEARLY_OPAQUE = 240


def test_no_sources_means_dark() -> None:
    """Without a light the field is zero everywhere."""
    assert not light_field(np.zeros((6, 8), dtype=np.uint8)).any()


def test_light_fades_with_distance() -> None:
    """A source is brightest in its own tile and fades to nothing."""
    radii = np.zeros((21, 21), dtype=np.uint8)
    radii[10, 10] = 7
    field = light_field(radii)
    assert field[10, 10] == pytest.approx(1.0)
    assert field[10, 10] > field[10, 12] > field[10, 16] > 0.0
    assert field[10, 18] == pytest.approx(0.0)
    assert field[10, 12] == pytest.approx(field[12, 10])


def test_lights_add_up_but_stay_capped() -> None:
    """Overlapping lights are brighter than either, and never past 1."""
    radii = np.zeros((5, 9), dtype=np.uint8)
    radii[2, 2] = radii[2, 6] = 4
    both = light_field(radii)
    radii[2, 6] = 0
    alone = light_field(radii)
    assert both[2, 4] > alone[2, 4]
    assert both.max() <= 1.0


def test_sources_near_the_edge_are_clipped() -> None:
    """A light on the border of the region does not fail."""
    radii = np.zeros((4, 4), dtype=np.uint8)
    radii[0, 0] = 9
    assert light_field(radii)[0, 0] == pytest.approx(1.0)


def test_many_sources_are_capped() -> None:
    """A crowd of lights still gives a field."""
    radii = np.full((60, 60), 2, dtype=np.uint8)
    assert len(np.nonzero(radii)[0]) > MAX_SOURCES
    assert light_field(radii).max() > 0.0


def test_light_lifts_the_dark() -> None:
    """Lit pixels are clearer than dark ones, and warmer."""
    light = np.array([[0.0, 1.0]], dtype=np.float32)
    pixels = night_pixels(light, 0.55)
    assert pixels.shape == (1, 2, 4)
    assert pixels[0, 1, 3] < pixels[0, 0, 3] / 4
    assert pixels[0, 1, 0] > pixels[0, 0, 0]
    assert pixels[0, 0, 3] == int(0.55 * 255)


def test_sunlight_stops_at_the_ground() -> None:
    """Open air is lit; buried tiles are black; a cave mouth fades inwards."""
    solid = np.zeros((12, 20), dtype=bool)
    solid[4:, :] = True  # ground from row 4 down
    solid[4:12, 8] = False  # a shaft going down
    solid[10, 8:19] = False  # a tunnel leading off sideways at the bottom
    sky = sky_light(solid)
    assert sky[0, 3] == pytest.approx(1.0)  # open sky
    assert sky[3, 3] == pytest.approx(1.0)  # air above the ground
    assert sky[4, 3] > 0.0  # the surface block catches light from above
    assert not sky[8, 3]  # buried
    assert not sky[5, 12]
    assert sky[6, 8] == pytest.approx(1.0)  # the shaft sees the sky
    assert 0.0 < sky[10, 10] < sky[10, 9] < 1.0  # seeping along the tunnel
    assert not sky[10, 17]  # too far in


def test_open_air_under_a_floating_island_stays_lit() -> None:
    """The sky seen from the side lights the air under an island.

    Only a short shade is left right under it, and a walled room stays dark.
    """
    solid = np.zeros((80, 140), dtype=bool)
    solid[10:16, 30:110] = True  # an island 80 tiles wide
    sky = sky_light(solid)
    under = sky[16:, 30:110]
    assert sky[16, 70] < 1.0  # a shade right under the middle
    assert (sky[40:, :] > 0.5).all()  # and none further down  # ruff: ignore[magic-value-comparison]
    assert (under > 0).mean() > 0.9  # ruff: ignore[magic-value-comparison]
    walled = np.zeros_like(solid)
    walled[16:30, 60:80] = True  # a room with walls behind it
    roomed = sky_light(solid, walled)
    assert roomed[22, 70] < sky[22, 70]


LIT = 0.9
"""Light counted as lit."""


def test_air_below_a_cliff_edge_is_lit() -> None:
    """Open air just under the surface is as lit as the sky.

    That is a valley beside a plateau; only buried ground stays dark.
    """
    solid = np.zeros((40, 60), dtype=bool)
    solid[20:, :30] = True
    solid[30:, 30:] = True
    sky = sky_light(solid)
    assert (sky[20:30, 31:] > LIT).all()
    # Buried ground stays black.
    assert sky[25, 20] == 0


def test_dark_ground_is_black_by_day() -> None:
    """Without sunlight a tile is nearly opaque even at noon."""
    light = np.zeros((1, 40), dtype=np.float32)
    sky = np.zeros((1, 40), dtype=np.float32)
    sky[0, :20] = 1.0
    pixels = night_pixels(light, 0.0, sky)
    assert pixels[0, 0, 3] == 0
    assert pixels[0, 39, 3] > NEARLY_OPAQUE
    lit = night_pixels(np.ones((1, 40), dtype=np.float32), 0.0, sky)
    assert lit[0, 39, 3] < pixels[0, 39, 3]  # a torch still shows it


def test_a_dark_cave_still_shows_its_tiles_faintly() -> None:
    """Out of torch light a white tile keeps a few percent, in a cool tint."""
    from sch5n.client.render.lightmap import CAVE_SHADE  # ruff: ignore[import-outside-top-level]

    light = np.zeros((1, 4), dtype=np.float32)
    pixels = night_pixels(light, 0.0, np.zeros((1, 4), dtype=np.float32))
    alpha = pixels[0, 0, 3] / 255.0
    assert alpha == pytest.approx(CAVE_SHADE, abs=0.01)
    seen = 255 * (1.0 - alpha) + pixels[0, 0, :3].astype(float) * alpha
    assert seen[0] > 8  # ruff: ignore[magic-value-comparison]
    # Cool: more blue than red.
    assert seen[2] > seen[0]


def test_the_edge_of_the_sun_fades_over_several_tiles() -> None:
    """Between full sun and full dark the shade steps through many values."""
    light = np.zeros((1, 40), dtype=np.float32)
    sky = np.zeros((1, 40), dtype=np.float32)
    sky[0, :20] = 1.0
    alpha = night_pixels(light, 0.0, sky)[0, :, 3].astype(int)
    assert (np.diff(alpha) >= 0).all()
    assert len(set(alpha[12:28])) > 4  # ruff: ignore[magic-value-comparison]


def test_torch_light_stops_at_walls() -> None:
    """A light fills its room and touches the wall, not what is behind it."""
    from sch5n.client.render.lightmap import light_reach  # ruff: ignore[import-outside-top-level]

    solid = np.zeros((7, 13), dtype=bool)
    solid[:, 6] = True  # a wall down the middle
    radii = np.zeros(solid.shape, dtype=np.uint8)
    radii[3, 3] = 8
    reach = light_reach(radii, solid)
    assert reach[3, 5]  # open air in the room
    assert reach[3, 6]  # the wall's face
    assert not reach[3, 7]  # behind the wall
    assert not reach[3, 10]


def test_flames_waver_but_only_by_a_tile_and_not_in_step() -> None:
    """Flickering lights shrink by one on some beats; others stay put."""
    from sch5n.client.render.lightmap import flicker  # ruff: ignore[import-outside-top-level]

    radii = np.full((12, 12), 7, dtype=np.uint8)
    flames = np.ones_like(radii, dtype=bool)
    none = np.zeros_like(flames)
    assert (flicker(radii, none, (0, 0), 0) == radii).all()
    sizes = set()
    for clock in range(0, 200, 5):
        out = flicker(radii, flames, (0, 0), clock)
        assert out.dtype == radii.dtype
        assert ((out == 7) | (out == 6)).all()  # ruff: ignore[magic-value-comparison]
        sizes.add(int((out == 6).sum()))  # ruff: ignore[magic-value-comparison]
    assert len(sizes) > 1
    assert (flicker(radii, flames, (0, 0), 0) == radii).sum() > 0


def test_a_light_behind_a_floor_does_not_leak_through_it() -> None:
    """Another light's reach must not let a walled off torch glow through."""
    solid = np.zeros((9, 21), dtype=bool)
    solid[3] = True  # a floor, with a torch above it and a room below
    torch = np.zeros(solid.shape, dtype=np.uint8)
    torch[2, 10] = 7
    lamp = np.zeros(solid.shape, dtype=np.uint8)
    lamp[5, 8] = 3
    both = torch_field(torch + lamp, solid)
    alone = torch_field(lamp, solid)
    # The lamp lights the room, so the room is reached; the torch's glow
    # was added to it before.
    assert alone[5, 10] > 0.0
    assert both[5, 10] == pytest.approx(alone[5, 10])
    # Above the floor the torch still shines.
    assert both[2, 12] == pytest.approx(torch_field(torch, solid)[2, 12])
    assert both[2, 12] > 0.0


def _alone(radii: np.ndarray, solid: np.ndarray) -> np.ndarray:
    """Light every source one at a time, the plain way torch_field must match.

    Returns:
        np.ndarray: The field.

    """
    field = np.zeros(radii.shape, dtype=np.float32)
    for row, column in zip(
        *(a.tolist() for a in np.nonzero(radii)), strict=True
    ):
        lone = np.zeros_like(radii)
        lone[row, column] = radii[row, column]
        reach = light_reach(lone, solid)
        radius = int(radii[row, column])
        full = np.pad(reach, radius + 1)
        window = full[
            row : row + 2 * radius + 3, column : column + 2 * radius + 3
        ]
        axis = np.arange(-radius - 1, radius + 2)
        dist = np.hypot(axis[:, None], axis[None, :])
        glow = np.clip(1.0 - dist / (radius + 0.5), 0.0, 1.0) ** FALLOFF
        glow = np.where(window, glow, 0.0).astype(np.float32)
        top, left = row - radius - 1, column - radius - 1
        for y, x in np.argwhere(glow > 0).tolist():
            if (
                0 <= top + y < field.shape[0]
                and 0 <= left + x < field.shape[1]
            ):
                spot = field[top + y, left + x]
                field[top + y, left + x] = 1.0 - (1.0 - spot) * (
                    1.0 - glow[y, x]
                )
    return field


def _lava_lake() -> tuple[np.ndarray, np.ndarray]:
    """Make a view with a wide lava lake in it: about 400 equal lights.

    Returns:
        tuple[np.ndarray, np.ndarray]: Light radii and solid tiles, with
        the margin a view has around it.

    """
    radii = np.zeros((104, 134), dtype=np.uint8)
    solid = np.zeros(radii.shape, dtype=bool)
    solid[74:] = True
    solid[73, ::7] = True  # a few bumps in the lake floor
    radii[70:74, 20:120] = 10
    radii[solid] = 0
    return radii, solid


def test_torch_field_matches_lighting_each_source_alone() -> None:
    """The cached, batched field is the one-by-one field, on a random cave."""
    rng = np.random.default_rng(3)
    solid = rng.random((40, 60)) < 0.3  # ruff: ignore[magic-value-comparison]
    radii = np.zeros(solid.shape, dtype=np.uint8)
    for _ in range(25):
        row, column = rng.integers(0, 40), rng.integers(0, 60)
        radii[row, column] = rng.integers(2, 12)
        solid[row, column] = False
    expected = _alone(radii, solid)
    # Twice: the second time the looks are in the cache.
    for _ in range(2):
        assert torch_field(radii, solid) == pytest.approx(expected, abs=1e-6)


def test_torch_field_leaves_out_lights_that_cannot_reach_the_view() -> None:
    """With a border to ignore, the tiles inside it are the same as ever."""
    radii, solid = _lava_lake()
    radii[2:4, 2:50] = 6  # far off, in the border
    border = 12
    full = torch_field(radii, solid)
    cropped = torch_field(radii, solid, border)
    inside = (slice(border, -border), slice(border, -border))
    assert cropped[inside] == pytest.approx(full[inside], abs=1e-6)
    # The lights that are left out are really missing from the border.
    assert cropped[2, 10] < full[2, 10]


def test_a_lava_lake_in_view_lights_cheaply() -> None:
    """About 400 equal lights, the same lake every frame, take a few ms."""
    radii, solid = _lava_lake()
    assert np.count_nonzero(radii) >= 300  # ruff: ignore[magic-value-comparison]
    border = 32
    torch_field(radii, solid, border)
    best = float("inf")
    for _ in range(5):
        start = time.perf_counter()
        torch_field(radii, solid, border)
        best = min(best, time.perf_counter() - start)
    # Was over ten milliseconds before the lights were cached and culled.
    assert best < 0.006  # ruff: ignore[magic-value-comparison]
