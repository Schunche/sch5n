# Copyright (c) 2026 Schunche
"""Wind, clouds and wind streaks."""

from __future__ import annotations

import math

import numpy as np
import pytest

from sch5n.client.render.atlas import Region
from sch5n.client.world_view import CLOUD_SCALE, cloud_image, place_cloud
from sch5n.game.ambient import (
    HELD_JITTER,
    MAX_NATURAL_PARTICLES,
    Ambience,
    Cloud,
    Wind,
    WindStreak,
)
from sch5n.game.config import WindConfig
from sch5n.game.content import load_animations
from sch5n.math.rect import Rect
from sch5n.utility import path
from sch5n.world.tilemap import TileMap
lazy from sch5n.game.content import Content

TILE = 32
TICKS = 3000
SCREEN = (1280.0, 720.0)
VIEW = Rect(0, 0, *SCREEN)
STRONG = 1.4
DROPLETS = 4


def strong_wind(ambience: Ambience, strength: float = STRONG) -> None:
    """Make the wind blow steadily at `strength`."""
    wind = ambience.wind
    wind.prevailing = wind.strength = wind.target = strength
    wind.config = WindConfig(gust_strength=0.0)


def run(ambience: Ambience, tilemap: TileMap, ticks: int) -> None:
    """Advance the ambience with the whole screen in view."""
    for _ in range(ticks):
        ambience.tick(tilemap, VIEW, TILE)


def test_wind_gusts_are_smooth_bounded_and_seeded() -> None:
    """The wind changes in small steps, within limits, the same per seed."""
    config = WindConfig()

    def history(seed: int) -> list[float]:
        wind = Wind(config, np.random.default_rng(seed))
        values = []
        for _ in range(TICKS):
            wind.tick()
            values.append(wind.strength)
        return values

    values = history(3)
    assert values == history(3)
    assert values != history(4)
    steps = np.abs(np.diff(values))
    assert steps.max() <= config.change_rate + 1e-9
    assert max(abs(v) for v in values) <= config.max
    assert max(values) - min(values) > config.change_rate * 100


def test_streaks_need_wind(content: Content) -> None:
    """Calm air has no streaks; in a strong wind they blow along with it."""
    tilemap = TileMap(content.blocks)
    calm = Ambience(content.game, np.random.default_rng(1))
    strong_wind(calm, 0.0)
    run(calm, tilemap, 200)
    assert not calm.streaks

    windy = Ambience(content.game, np.random.default_rng(1))
    strong_wind(windy, -STRONG)
    run(windy, tilemap, 200)
    assert windy.streaks
    assert all(streak.vx < 0 for streak in windy.streaks)
    assert all(0 <= s.opacity <= 1 for s in windy.streaks)


def test_streaks_never_start_inside_blocks(content: Content) -> None:
    """Wind does not blow through solid ground."""
    tilemap = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    for x in range(40):
        for y in range(23):
            tilemap.set(x, y, stone)
    ambience = Ambience(content.game, np.random.default_rng(2))
    strong_wind(ambience)
    run(ambience, tilemap, 300)
    assert not ambience.streaks


def count_streaks(
    content: Content,
    tilemap: TileMap,
    strength: float,
    *,
    surface: float = math.inf,
    ticks: int = 300,
) -> tuple[int, float]:
    """Blow a steady wind over a map and see how many streaks show.

    Returns:
        tuple[int, float]: Streaks spawned and their mean strength.

    """
    ambience = Ambience(content.game, np.random.default_rng(3))
    strong_wind(ambience, strength)
    spawned: list[float] = []
    for _ in range(ticks):
        before = len(ambience.streaks)
        ambience.tick(tilemap, VIEW, TILE, surface=surface)
        spawned += [s.strength for s in ambience.streaks[before:]]
    return len(spawned), float(np.mean(spawned)) if spawned else 0.0


def test_a_light_breeze_shows_nothing(content: Content) -> None:
    """Only a real wind makes streaks: the common breezes stay clear."""
    config = content.game.wind_streaks
    tilemap = TileMap(content.blocks)
    for breeze in (0.0, 0.3, config.min_wind - 0.01):
        assert count_streaks(content, tilemap, breeze)[0] == 0


def test_streaks_grow_with_the_wind(content: Content) -> None:
    """A stronger wind makes more streaks and plainer ones."""
    config = content.game.wind_streaks
    tilemap = TileMap(content.blocks)
    middle = (config.min_wind + config.full_wind) / 2
    few, faint = count_streaks(content, tilemap, middle)
    many, plain = count_streaks(content, tilemap, config.full_wind)
    gale, same = count_streaks(content, tilemap, content.game.wind.max)
    assert 0 < few < many
    assert faint < plain <= 1.0
    assert gale <= many * 1.5
    assert same == pytest.approx(plain)


def ground(content: Content) -> TileMap:
    """Make a map with open sky above stone ground that starts at row 12.

    Returns:
        TileMap: The map.

    """
    tilemap = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    for x in range(-2, 42):
        for y in range(12, 30):
            tilemap.set(x, y, stone)
    return tilemap


def test_streaks_only_show_in_open_air_under_the_sky(
    content: Content,
) -> None:
    """Under a roof, in a walled room, in a cave and in water: none."""
    config = content.game.wind_streaks
    blocks = content.blocks
    storm = config.full_wind
    open_air = ground(content)
    assert count_streaks(content, open_air, storm)[0] > 0

    roofed = ground(content)
    for x in range(-2, 42):
        roofed.set(x, 0, blocks.id_of("stone"))
    assert count_streaks(content, roofed, storm)[0] == 0

    walled = ground(content)
    wall = blocks.wall_id_of("plank_backwall")
    for x in range(-2, 42):
        for y in range(12):
            walled.set_wall(x, y, wall)
    assert count_streaks(content, walled, storm)[0] == 0

    flooded = ground(content)
    for x in range(-2, 42):
        for y in range(12):
            flooded.set(x, y, blocks.id_of("water"))
    assert count_streaks(content, flooded, storm)[0] == 0


def test_streaks_fade_with_depth_below_the_surface(content: Content) -> None:
    """Streaks are plain at the surface, fainter and fewer further down."""
    tilemap = TileMap(content.blocks)
    fade = content.game.wind_streaks.fade_depth * TILE
    full = content.game.wind_streaks.full_wind
    surface = -2 * fade
    count, _ = count_streaks(content, tilemap, full, surface=surface)
    assert count == 0  # the whole view lies more than the fade below it
    top, plain = count_streaks(content, tilemap, full, surface=VIEW.y)
    low, faint = count_streaks(
        content, tilemap, full, surface=VIEW.y - fade / 2
    )
    assert 0 < low < top
    assert faint < plain


def test_streaks_blown_under_a_roof_fade_away(content: Content) -> None:
    """A streak that drifts into a cave fades out instead of crossing it."""
    tilemap = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    for x in range(20, 60):
        tilemap.set(x, 2, stone)
    ambience = Ambience(content.game, np.random.default_rng(4))
    strong_wind(ambience, content.game.wind_streaks.full_wind)
    ambience.streaks.append(
        WindStreak(
            x=19 * TILE,
            y=5 * TILE,
            vx=3.0,
            length=60,
            lifetime=1000,
            phase=0.0,
        )
    )
    streak = ambience.streaks[0]
    for _ in range(30):
        ambience.tick(tilemap, None, TILE)
    assert streak.x > 20 * TILE
    assert streak.shelter < 1.0
    for _ in range(40):
        ambience.tick(tilemap, None, TILE)
    assert streak not in ambience.streaks


def test_leaves_only_come_loose_from_the_underside(content: Content) -> None:
    """Leaves inside a crown shed nothing: only the ones with air below."""
    tilemap = TileMap(content.blocks)
    leaf = content.blocks.id_of("oak_leaf")
    top, bottom = 3, 5
    for x in range(10):
        for y in range(top, bottom):
            tilemap.set(x, y, leaf)
    ambience = Ambience(content.game, np.random.default_rng(5))
    born: list[float] = []
    for _ in range(600):
        ambience.tick(tilemap, VIEW, TILE)
        born += [p.y for p in ambience.particles if p.age == 1]
    assert born
    assert all(y >= (bottom - 1) * TILE for y in born)


def test_leaves_vanish_where_they_land(content: Content) -> None:
    """A leaf that reaches the ground is gone instead of drifting through."""
    tilemap = TileMap(content.blocks)
    leaf = content.blocks.id_of("oak_leaf")
    stone = content.blocks.id_of("stone")
    for x in range(-20, 50):
        tilemap.set(x, 3, leaf)
        tilemap.set(x, 6, stone)
    ambience = Ambience(content.game, np.random.default_rng(6))
    strong_wind(ambience, 0.0)
    deepest = 0.0
    for _ in range(900):
        ambience.tick(tilemap, VIEW, TILE)
        deepest = max([deepest, *(p.y for p in ambience.particles)])
    assert deepest > 4 * TILE  # they do fall...
    assert deepest < 6 * TILE + 1  # ...and stop at the ground


def test_leaves_turn_with_the_wind(content: Content) -> None:
    """Falling leaves are pushed by the current wind, not only at spawn."""
    tilemap = TileMap(content.blocks)
    leaf = content.blocks.id_of("oak_leaf")
    for x in range(10):
        tilemap.set(x, 5, leaf)
    ambience = Ambience(content.game, np.random.default_rng(5))
    strong_wind(ambience)
    run(ambience, tilemap, 400)
    assert ambience.particles
    strong_wind(ambience, -STRONG)
    ambience.particles = ambience.particles[:20]
    for _ in range(300):
        ambience.tick(tilemap, None, TILE)
    assert all(p.vx < 0 for p in ambience.particles)


def test_clouds_drift_with_the_wind(content: Content) -> None:
    """Clouds move downwind; far clouds are drawn first."""
    ambience = Ambience(content.game, np.random.default_rng(6))
    strong_wind(ambience)
    before = [cloud.x for cloud in ambience.clouds]
    for _ in range(100):
        ambience.tick(TileMap(content.blocks), None, TILE)
    moved = [c.x - b for c, b in zip(ambience.clouds, before, strict=True)]
    assert all(m > 0 for m in moved)
    low, high = content.game.clouds.altitude
    assert all(low <= c.altitude <= high for c in ambience.clouds)
    depths = [c.depth for c in ambience.clouds]
    assert depths == sorted(depths)


def make_cloud(depth: float, altitude: float = 100.0) -> Cloud:
    """Create a cloud at a depth.

    Returns:
        Cloud: The cloud.

    """
    return Cloud(
        x=500,
        altitude=altitude,
        depth=depth,
        parallax=depth,
        speed=0,
        size=0.5,
    )


IMAGE = Region(0, 0, 1, 1, 40, 12)


def test_clouds_stay_above_the_horizon() -> None:
    """Clouds sit above the horizon and vanish when looking underground."""
    horizon = 200.0
    looking_at_horizon = (640.0, horizon)
    for depth in (0.2, 0.5, 0.9):
        placed = place_cloud(
            make_cloud(depth), IMAGE, looking_at_horizon, horizon, SCREEN
        )
        assert placed is not None
        (_, y, _, h), _ = placed
        assert y + h < SCREEN[1] / 2  # Above the horizon line.

    deep_underground = (640.0, horizon + 5000)
    assert (
        place_cloud(make_cloud(0.9), IMAGE, deep_underground, horizon, SCREEN)
        is None
    )


def test_far_clouds_are_smaller_fainter_and_lower() -> None:
    """Distance shows in the picture, opacity and height, not pixel size."""
    center = (640.0, 0.0)
    big = Region(0, 0, 1, 1, 110, 30)
    far = place_cloud(make_cloud(0.2), IMAGE, center, 0.0, SCREEN)
    near = place_cloud(make_cloud(0.9), big, center, 0.0, SCREEN)
    assert far is not None
    assert near is not None
    (_, far_y, far_w, far_h), far_opacity = far
    (_, near_y, near_w, _), near_opacity = near
    assert far_w == IMAGE.width * CLOUD_SCALE
    assert near_w == big.width * CLOUD_SCALE
    assert far_w < near_w
    assert far_opacity < near_opacity
    assert far_y + far_h > near_y


@pytest.mark.parametrize(("size", "index"), [(0.0, 0), (1.0, 2), (0.5, 1)])
def test_cloud_image_follows_size(size: float, index: int) -> None:
    """Small clouds use the small images."""
    images = [Region(0, 0, 1, 1, w, w) for w in (8, 20, 110)]
    cloud = Cloud(x=0, altitude=0, depth=0.5, parallax=0.5, speed=0, size=size)
    assert cloud_image(images, cloud) is images[index]


def test_parallax_separates_layers(content: Content) -> None:
    """Distant clouds follow the camera less than near ones."""
    ambience = Ambience(content.game, np.random.default_rng(8))
    far, near = content.game.clouds.follow
    ordered = sorted(ambience.clouds, key=lambda c: c.depth)
    for cloud in ordered:
        assert far <= cloud.parallax <= near
    # Nearer clouds follow the camera more.
    assert [c.parallax for c in ordered] == sorted(c.parallax for c in ordered)

    camera_moves = 100.0
    shifts = []
    for parallax in (0.1, 0.8):
        cloud = Cloud(
            x=500, altitude=100, depth=0.5, parallax=parallax, speed=0, size=0
        )
        before = place_cloud(cloud, IMAGE, (640.0, 0.0), 0.0, SCREEN)
        after = place_cloud(
            cloud, IMAGE, (640.0 + camera_moves, 0.0), 0.0, SCREEN
        )
        assert before is not None
        assert after is not None
        shifts.append(before[0][0] - after[0][0])
    assert shifts == [pytest.approx(10, abs=1), pytest.approx(80, abs=1)]


def test_lava_throws_up_embers(content: Content) -> None:
    """Lava gives off embers that rise."""
    tilemap = TileMap(content.blocks)
    lava = content.blocks.id_of("lava")
    for x in range(30):
        for y in range(10):
            tilemap.set(x, y, lava)
    ambience = Ambience(content.game, np.random.default_rng(2))
    run(ambience, tilemap, 300)
    embers = [p for p in ambience.particles if p.kind == "ember"]
    assert embers
    assert all(p.vy <= 0 for p in embers)


def test_a_forest_in_view_leaves_room_for_splashes(content: Content) -> None:
    """Shed leaves stop short of the cap that splashes and dust share."""
    tilemap = TileMap(content.blocks)
    leaf = content.blocks.id_of("oak_leaf")
    for x in range(-40, 80):
        for y in range(-30, 40, 2):
            tilemap.set(x, y, leaf)
    ambience = Ambience(content.game, np.random.default_rng(8))
    run(ambience, tilemap, 900)
    assert len(ambience.particles) <= MAX_NATURAL_PARTICLES
    ambience.burst("splash", (100.0, 100.0), DROPLETS, spread=1.0, lift=(1, 2))
    splashes = [p for p in ambience.particles if p.kind == "splash"]
    assert len(splashes) == DROPLETS


TORCH_TICKS = 1200
"""Ticks a lone flame is watched for, 20 seconds."""
FLAME_ROW = 5


def flames(content: Content, name: str, count: int = 1) -> TileMap:
    """Put `count` blocks of `name` on a row, far enough apart not to touch.

    Returns:
        TileMap: The map.

    """
    tilemap = TileMap(content.blocks)
    block = content.blocks.id_of(name)
    for i in range(count):
        tilemap.set(i * 3, FLAME_ROW, block)
    return tilemap


def count_emitted(
    content: Content, name: str, ticks: int, seed: int
) -> dict[str, int]:
    """Watch a flame and count the particles it emits, by kind.

    Returns:
        dict[str, int]: Particles started, by kind.

    """
    ambience = Ambience(content.game, np.random.default_rng(seed))
    tilemap = flames(content, name)
    seen: dict[str, int] = {}
    for _ in range(ticks):
        before = {id(p) for p in ambience.particles}
        ambience.tick(tilemap, VIEW, TILE)
        for particle in ambience.particles:
            if id(particle) not in before:
                seen[particle.kind] = seen.get(particle.kind, 0) + 1
    return seen


@pytest.mark.parametrize(
    ("name", "spark", "smoke"),
    [
        ("torch", "spark", "torch_smoke"),
        ("campfire", "campfire_ember", "campfire_smoke"),
        ("furnace_lit", "spark", "furnace_smoke"),
    ],
)
def test_flames_give_off_sparks_and_smoke(
    content: Content, name: str, spark: str, smoke: str
) -> None:
    """A burning block emits both its sparks and its smoke, at their rate."""
    spec = content.blocks.by_name(name).spec
    assert (spec.particle, spec.smoke) == (spark, smoke)
    assert content.blocks.particle[content.blocks.id_of(name)]
    seen = count_emitted(content, name, TORCH_TICKS, seed=4)
    for kind in (spark, smoke):
        expected = content.game.particles[kind].spawn_chance * TORCH_TICKS
        assert expected / 2 < seen.get(kind, 0) < expected * 2, kind


def test_torch_smoke_is_fainter_than_its_sparks_and_rises(
    content: Content,
) -> None:
    """Smoke over a torch is a little sparse, lives longer and rises."""
    particles = content.game.particles
    assert (
        particles["torch_smoke"].spawn_chance < particles["spark"].spawn_chance
    )
    assert particles["torch_smoke"].lifetime > particles["spark"].lifetime
    ambience = Ambience(content.game, np.random.default_rng(5))
    strong_wind(ambience, 0.0)
    tilemap = flames(content, "torch")
    run(ambience, tilemap, 400)
    smoke = [p for p in ambience.particles if p.kind == "torch_smoke"]
    assert smoke
    assert all(p.vy <= 0 for p in smoke)
    assert all(p.y < (FLAME_ROW + 0.3) * TILE for p in smoke if p.age > 0)


def test_flames_in_hands_emit_near_the_tip_and_obey_the_cap(
    content: Content,
) -> None:
    """A carried flame sparks around its tip, more than a placed one."""
    ambience = Ambience(content.game, np.random.default_rng(6))
    kinds = ("spark", "torch_smoke")
    for _ in range(TORCH_TICKS):
        ambience.flame(kinds, (100.0, 200.0))
    assert {p.kind for p in ambience.particles} == set(kinds)
    assert all(abs(p.x - 100.0) <= HELD_JITTER for p in ambience.particles)
    assert all(abs(p.y - 200.0) <= HELD_JITTER for p in ambience.particles)
    assert len(ambience.particles) <= MAX_NATURAL_PARTICLES
    # Unknown kinds make nothing.
    other = Ambience(content.game, np.random.default_rng(6))
    other.flame(("no_such_kind",) * 50, (0.0, 0.0))
    assert not other.particles
    # A full sky of particles leaves room for none.
    full = Ambience(content.game, np.random.default_rng(6))
    for _ in range(MAX_NATURAL_PARTICLES):
        full.emit("dust", (0.0, 0.0))
    for _ in range(TORCH_TICKS):
        full.flame(kinds, (0.0, 0.0))
    assert len(full.particles) == MAX_NATURAL_PARTICLES


def test_many_torches_in_view_leave_room_for_splashes(
    content: Content,
) -> None:
    """A wall of torches and campfires stops short of the natural cap."""
    tilemap = TileMap(content.blocks)
    for x in range(-40, 40, 2):
        for y in range(-20, 20, 2):
            name = ("torch", "campfire", "furnace_lit")[(x + y) // 2 % 3]
            tilemap.set(x, y, content.blocks.id_of(name))
    ambience = Ambience(content.game, np.random.default_rng(9))
    run(ambience, tilemap, 600)
    assert len(ambience.particles) <= MAX_NATURAL_PARTICLES


def test_smoke_textures_exist_and_are_registered(content: Content) -> None:
    """Each smoke kind has a configuration, a clip and the four puffs."""
    animations = load_animations(path.DATA_DIR)
    frames = sorted((path.TEXTURES_DIR / "particle/torch_smoke").glob("*.png"))
    assert [f.name for f in frames] == [f"{i:02d}.png" for i in range(4)]
    for name in ("torch", "campfire", "furnace_lit"):
        kind = content.blocks.by_name(name).spec.smoke
        assert kind is not None
        assert kind in content.game.particles
        assert animations.particles[kind].path == "particle/torch_smoke"
