# Copyright (c) 2026 Schunche
"""The swimming pose, its art, and the particles around players."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from sch5n.game.ambient import MAX_BURST_PARTICLES, Ambience
from sch5n.game.config import GameMode
from sch5n.game.content import load_animations
from sch5n.game.inventory import Inventory
from sch5n.game.player import Action, Player
from sch5n.game.player_particles import LAND_SPEED, PlayerParticles
from sch5n.math.rect import Rect
from sch5n.utility import path
from sch5n.world.tilemap import TileMap
lazy from sch5n.game.content import Content

TILE = 32
TEXTURES = Path(__file__).resolve().parent.parent / "assets/textures"
SWIM_FRAMES = 4
FLOOR = 10
"""Row of the stone floor of the test world."""
WATER_TOP = 4
"""First row of water in the pond."""
SEED = 5
MIN_SPLASH = 4
"""Droplets of the smallest splash into the water."""


def world(content: Content) -> TileMap:
    """Make a stone floor with a pond cut into it.

    Returns:
        TileMap: Air above row 10; between columns 20 and 30 water fills
        rows 4 to 9 and the floor is the pond's bed.

    """
    tiles = TileMap(content.blocks)
    stone = content.blocks.id_of("stone")
    water = content.blocks.id_of("water")
    for x in range(-20, 50):
        tiles.set(x, FLOOR, stone)
    for x in range(20, 30):
        for y in range(WATER_TOP, FLOOR):
            tiles.set(x, y, water)
    return tiles


def player_at(content: Content, x: float, y: float) -> Player:
    """Create a player whose feet are at `(x, y)`.

    Returns:
        Player: The player.

    """
    config = content.game
    return Player(
        config,
        Inventory(config.inventory.size),
        (x, y - config.player.size[1]),
        GameMode.SURVIVAL,
    )


def kinds(ambience: Ambience) -> list[str]:
    """Names of the particles alive.

    Returns:
        list[str]: One name per particle.

    """
    return [particle.kind for particle in ambience.particles]


def test_a_swimmer_takes_the_swim_pose(content: Content) -> None:
    """In water the action is swim; out of it, back to the usual ones."""
    tiles = world(content)
    player = player_at(content, 25 * TILE, 8 * TILE)
    for _ in range(40):
        player.tick(tiles, 1)
    assert player.in_water
    assert player.action is Action.SWIM
    walker = player_at(content, 5 * TILE, FLOOR * TILE)
    for _ in range(40):
        walker.tick(tiles, 1)
    assert walker.action is Action.RUN
    for _ in range(40):
        walker.tick(tiles, 0)
    assert walker.action is Action.IDLE


def test_climbing_out_ends_the_swim_pose(content: Content) -> None:
    """A swimmer that hops out of the water is in the air, not swimming."""
    tiles = world(content)
    player = player_at(content, 25 * TILE, 6 * TILE)
    for _ in range(10):
        player.tick(tiles, 0)
    assert player.action is Action.SWIM
    for x in range(20, 30):
        for y in range(WATER_TOP, FLOOR):
            tiles.set(x, y, 0)
    player.tick(tiles, 0)
    assert player.action is not Action.SWIM


def test_the_swim_art_matches_the_rig() -> None:
    """The player has swim frames in all three variants and shoulders."""
    config = load_animations(path.DATA_DIR)
    clip = config.mobs["player"]["swim"]
    assert clip.loop
    rig = json.loads((TEXTURES / "mob/player/rig.json").read_text("utf-8"))
    assert len(rig["shoulders"]["swim"]) == SWIM_FRAMES
    for folder in ("", "armless/", "bare/"):
        frames = sorted(
            (TEXTURES / "mob/player" / folder / "swim").glob("*.png")
        )
        assert len(frames) == SWIM_FRAMES, folder
    assert {action.value for action in Action} <= set(config.mobs["player"])


def test_the_frog_has_a_hop_pose() -> None:
    """The frog rests, rises and falls as three pictures."""
    config = load_animations(path.DATA_DIR)
    assert set(config.mobs["frog"]) == {"idle", "jump", "fall"}
    for action in config.mobs["frog"]:
        assert (TEXTURES / f"mob/frog/{action}/0.png").exists()


def test_a_hard_landing_kicks_up_dust(content: Content) -> None:
    """Falling from high makes dust where the player lands; a hop does not."""
    tiles = world(content)
    ambience = Ambience(content.game, np.random.default_rng(SEED))
    particles = PlayerParticles(ambience, TILE)
    player = player_at(content, 5 * TILE, 0)
    fastest = 0.0
    for _ in range(80):
        player.tick(tiles, 0)
        fastest = max(fastest, player.body.vy)
        particles.tick({1: player}, tiles)
    assert fastest >= LAND_SPEED
    assert kinds(ambience).count("dust") >= 1
    ambience.particles.clear()
    player.jump()
    for _ in range(80):
        player.tick(tiles, 0)
        particles.tick({1: player}, tiles)
    assert "dust" not in kinds(ambience)


def test_sprinting_kicks_up_dust(content: Content) -> None:
    """A runner at full speed leaves puffs; a walker leaves none."""
    tiles = world(content)
    ambience = Ambience(content.game, np.random.default_rng(SEED))
    particles = PlayerParticles(ambience, TILE)
    walker = player_at(content, 0, FLOOR * TILE)
    for _ in range(100):
        walker.tick(tiles, 1)
        particles.tick({1: walker}, tiles)
    assert "dust" not in kinds(ambience)
    runner = player_at(content, 0, FLOOR * TILE)
    for _ in range(100):
        runner.tick(tiles, 1, sprint=True)
        particles.tick({2: runner}, tiles)
    assert "dust" in kinds(ambience)


def test_entering_and_leaving_water_splashes(content: Content) -> None:
    """Droplets fly up at the surface; a fast dive throws more."""
    tiles = world(content)
    ambience = Ambience(content.game, np.random.default_rng(SEED))
    particles = PlayerParticles(ambience, TILE)
    player = player_at(content, 25 * TILE, 0)
    entered = None
    for tick in range(80):
        player.tick(tiles, 0)
        particles.tick({1: player}, tiles)
        if entered is None and player.action is Action.SWIM:
            entered = tick
            break
    assert entered is not None
    drops = [p for p in ambience.particles if p.kind == "splash"]
    assert len(drops) >= MIN_SPLASH
    surface = WATER_TOP * TILE
    assert all(abs(p.y - surface) < TILE for p in drops)
    assert all(p.vy < 0 for p in drops)
    ambience.particles.clear()
    # Rise to the surface, then leap out as a hop onto a bank does.
    for _ in range(SETTLE_TICKS):
        player.tick(tiles, 0, jump_held=True)
        particles.tick({1: player}, tiles)
    ambience.particles.clear()
    player.body.vy = -player.tuning.swim_exit
    for _ in range(30):
        player.tick(tiles, 0)
        particles.tick({1: player}, tiles)
        if player.action is not Action.SWIM:
            break
    assert player.action is not Action.SWIM
    assert "splash" in kinds(ambience)


def test_remote_players_splash_too(content: Content) -> None:
    """Splashes follow from a player's state alone, without its physics."""
    tiles = world(content)
    ambience = Ambience(content.game, np.random.default_rng(SEED))
    particles = PlayerParticles(ambience, TILE)
    guest = player_at(content, 25 * TILE, 3 * TILE)
    particles.tick({7: guest}, tiles)
    assert not ambience.particles
    guest.body.y += 40
    guest.body.vy = 5.0
    guest.action = Action.SWIM
    particles.tick({7: guest}, tiles)
    assert kinds(ambience).count("splash") >= 1


def test_nobody_splashes_when_put_elsewhere(content: Content) -> None:
    """A teleport or respawn into water is not a splash."""
    tiles = world(content)
    ambience = Ambience(content.game, np.random.default_rng(SEED))
    particles = PlayerParticles(ambience, TILE)
    guest = player_at(content, 5 * TILE, FLOOR * TILE)
    particles.tick({7: guest}, tiles)
    guest.body.x = 25 * TILE
    guest.body.y = 6 * TILE
    guest.action = Action.SWIM
    particles.tick({7: guest}, tiles)
    assert not ambience.particles


def test_swimming_under_water_lets_out_bubbles(content: Content) -> None:
    """Bubbles rise from a submerged swimmer and pop at the surface."""
    tiles = world(content)
    ambience = Ambience(content.game, np.random.default_rng(SEED))
    particles = PlayerParticles(ambience, TILE)
    player = player_at(content, 25 * TILE, 9 * TILE)
    seen = False
    for _ in range(600):
        player.tick(tiles, 0)
        particles.tick({1: player}, tiles)
        ambience.tick(tiles, None, TILE)
        seen = seen or "bubble" in kinds(ambience)
    assert seen
    ambience.particles.clear()
    ambience.emit("bubble", (25.5 * TILE, 2 * TILE), (0.0, -1.0))
    ambience.tick(tiles, None, TILE)
    assert not ambience.particles


def test_splash_droplets_fall_back(content: Content) -> None:
    """Droplets are pulled down, and are gone after a short while."""
    ambience = Ambience(content.game, np.random.default_rng(SEED))
    tiles = world(content)
    ambience.emit("splash", (0.0, 0.0), (0.0, -3.0))
    ambience.tick(tiles, None, TILE)
    (drop,) = ambience.particles
    first = drop.vy
    ambience.tick(tiles, None, TILE)
    assert drop.vy > first
    for _ in range(content.game.particles["splash"].lifetime):
        ambience.tick(tiles, None, TILE)
    assert not ambience.particles


def test_bursts_are_capped(content: Content) -> None:
    """Splashes and dust never pile up without end."""
    ambience = Ambience(content.game, np.random.default_rng(SEED))
    for _ in range(MAX_BURST_PARTICLES * 2):
        ambience.emit("dust", (0.0, 0.0))
    assert len(ambience.particles) == MAX_BURST_PARTICLES
    ambience.emit("not a particle", (0.0, 0.0))
    assert len(ambience.particles) == MAX_BURST_PARTICLES


@pytest.mark.parametrize(
    ("block", "kind"), [("torch", "spark"), ("campfire", "campfire_ember")]
)
def test_torches_and_campfires_throw_sparks(
    content: Content, block: str, kind: str
) -> None:
    """Fires in view now and then let a spark rise from where they burn."""
    tiles = TileMap(content.blocks)
    tiles.set(5, 5, content.blocks.id_of(block))
    ambience = Ambience(content.game, np.random.default_rng(SEED))
    view = Rect(0, 0, 640, 320)
    spots: list[tuple[float, float]] = []
    for _ in range(600):
        ambience.tick(tiles, view, TILE)
        spots += [
            (p.x, p.y)
            for p in ambience.particles
            if p.kind == kind and not p.age
        ]
    assert spots
    assert all(5 * TILE <= x <= 6 * TILE for x, _ in spots)
    assert all(5 * TILE <= y <= 6 * TILE for _, y in spots)


SETTLE_TICKS = 100
"""Ticks a swimmer holding jump needs to reach the surface."""
TREAD_TICKS = 60
TREAD_SWAY = 4
"""Pixels a swimmer treading water may rise and sink."""


def test_holding_jump_treads_water_at_the_surface(content: Content) -> None:
    """The swimmer stays up, not bobbing out of the water and back in."""
    tiles = world(content)
    player = player_at(content, 25 * TILE, 9 * TILE)
    for _ in range(SETTLE_TICKS):
        player.tick(tiles, 0, jump_held=True)
    heights = []
    for _ in range(TREAD_TICKS):
        player.tick(tiles, 0, jump_held=True)
        heights.append(player.body.y)
        assert player.in_water
        assert player.action is Action.SWIM
    assert max(heights) - min(heights) <= TREAD_SWAY
    assert player.body.y < WATER_TOP * TILE  # the head is out of the water
