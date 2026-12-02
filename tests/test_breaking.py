# Copyright (c) 2026 Schunche
"""How mining looks: cracks, jolts, chips and debris."""

from __future__ import annotations

import itertools
import math

import numpy as np

from sch5n.client.breaking import (
    JOLT,
    STAGES,
    Breaking,
    art_alpha,
    art_dark,
    chip_rows,
    crack_pattern,
    crack_pixels,
    crack_stage,
)
from sch5n.client.render.connect import ART
from sch5n.client.render.veins import VeinTable
from sch5n.game.ambient import DEBRIS_LIFE, MAX_CHIPS, Ambience
from tests.conftest import floor
lazy from sch5n.game.content import Content
lazy from sch5n.world.tilemap import TileMap

TILE = 32
PIXEL = TILE // ART
MIN_STAGES, MAX_STAGES = 5, 8
SPOT = (3, 2)
SOLID_ALPHA = 0.9
"""A crack pixel at least this opaque is a solid line."""
DARK_COLOR = 0.1
"""Every colour channel of a solid crack pixel is below this."""
FAINT_ALPHA = 0.4
"""A crack pixel at least this opaque still shows."""
"""The tile that is mined."""


def damaged(tilemap: TileMap, worn: float) -> None:
    """Put stone at `SPOT` with `worn` of its durability gone."""
    stone = tilemap.blocks.id_of("stone")
    tilemap.set(*SPOT, stone)
    durability = tilemap.blocks.by_name("stone").durability
    tilemap.damage[SPOT] = durability * (1 - worn)


def settle(breaking: Breaking, tilemap: TileMap, ticks: int = 20) -> None:
    """Let the cracks grow to their stage, a player hitting from the left."""
    for _ in range(ticks):
        breaking.tick(tilemap, [(0.0, (SPOT[1] + 0.5) * TILE)])


def test_the_crack_stage_follows_mining_progress() -> None:
    """No crack on a whole block, then one more stage at a time."""
    assert MIN_STAGES <= STAGES <= MAX_STAGES
    assert crack_stage(1.0) == 0
    stages = [crack_stage(1 - worn / 100) for worn in range(1, 100)]
    assert stages == sorted(stages)
    assert stages[0] == 1
    assert stages[-1] == STAGES
    assert set(stages) == set(range(1, STAGES + 1))


def test_cracks_grow_from_where_the_block_was_hit(tilemap: TileMap) -> None:
    """Each stage adds to the last, starting on the side of the player."""
    breaking = Breaking(TILE)
    opaque = np.ones((ART, ART), dtype=np.bool_)
    shown: list[np.ndarray] = []
    for worn in (0.1, 0.3, 0.5, 0.7, 0.95):
        damaged(tilemap, worn)
        settle(breaking, tilemap)
        crack = breaking.cracks[SPOT]
        assert math.isclose(
            crack.reach, crack_stage(1 - worn) / STAGES, abs_tol=1e-6
        )
        pattern = crack_pattern(crack.origin, crack.seed)
        shown.append(crack_pixels(pattern, crack.reach, opaque)[0])
    for before, after in itertools.pairwise(shown):
        assert not (before & ~after).any()
        assert after.sum() > before.sum()
    # Hit from the left: the crack starts left of the middle.
    assert breaking.cracks[SPOT].origin[0] < ART // 2
    # Gone with the damage.
    tilemap.damage.clear()
    settle(breaking, tilemap, 1)
    assert not breaking.cracks


def test_a_crack_runs_on_over_a_few_ticks(tilemap: TileMap) -> None:
    """A blow does not swap in a new picture at once."""
    breaking = Breaking(TILE)
    damaged(tilemap, 0.9)
    settle(breaking, tilemap, 1)
    reach = breaking.cracks[SPOT].reach
    assert 0 < reach < crack_stage(0.1) / STAGES
    settle(breaking, tilemap, 1)
    assert breaking.cracks[SPOT].reach > reach


def test_cracks_stay_inside_the_tile_and_on_the_block(
    tilemap: TileMap,
) -> None:
    """Every crack pixel is an art pixel of the tile the block covers."""
    breaking = Breaking(TILE)
    damaged(tilemap, 0.95)
    settle(breaking, tilemap)
    stone = tilemap.get(*SPOT)
    alpha = np.ones((stone + 1, 1, ART, ART), dtype=np.bool_)
    rows = breaking.crack_rows(tilemap, alpha)
    assert len(rows) > 0
    left, top = SPOT[0] * TILE, SPOT[1] * TILE
    assert (rows[:, 0] >= left).all()
    assert (rows[:, 1] >= top).all()
    assert (rows[:, 0] + rows[:, 2] <= left + TILE).all()
    assert (rows[:, 1] + rows[:, 3] <= top + TILE).all()
    assert (rows[:, 2:4] == PIXEL).all()
    assert ((rows[:, 0:2] % PIXEL) == 0).all()
    # A block with a see-through half: nothing is drawn on that half.
    alpha[stone, 0, :, : ART // 2] = False
    rows = breaking.crack_rows(tilemap, alpha)
    assert (rows[:, 0] >= left + TILE // 2).all()


def test_a_blow_jolts_the_tile_away_from_the_player(
    tilemap: TileMap,
) -> None:
    """The tile is pushed an art pixel away, then settles back."""
    breaking = Breaking(TILE)
    damaged(tilemap, 0.2)
    settle(breaking, tilemap, 1)
    assert breaking.jolt(SPOT) == (PIXEL * JOLT[0], 0)
    settle(breaking, tilemap, len(JOLT))
    assert breaking.jolt(SPOT) == (0, 0)
    damaged(tilemap, 0.4)
    settle(breaking, tilemap, 1)
    assert breaking.jolt(SPOT)[0] > 0
    # The rows drawn in the tile move with it; others stay.
    rows = np.zeros((2, 20), dtype=np.float32)
    rows[:, 2:4] = TILE
    rows[0, 0:2] = (SPOT[0] * TILE, SPOT[1] * TILE)
    moved = breaking.jolted_rows([rows])
    assert len(moved) == 1
    assert moved[0, 0] == SPOT[0] * TILE + PIXEL


def test_art_alpha_reads_the_opaque_art_pixels() -> None:
    """Each art pixel of a picture in the atlas is opaque or not."""
    pixels = np.zeros((64, 64, 4), dtype=np.uint8)
    pixels[0:32, 32:64, 3] = 255
    pixels[0:16, 32:64, 3] = 0
    uvs = np.array([[[0.5, 0.0, 1.0, 0.5], [0.0, 0.0, 0.0, 0.0]]])
    alpha = art_alpha(pixels, uvs)
    assert alpha.shape == (1, 2, ART, ART)
    assert not alpha[0, 0, : ART // 2].any()
    assert alpha[0, 0, ART // 2 :].all()
    assert not alpha[0, 1].any()


def test_debris_shows_the_blocks_own_picture(content: Content) -> None:
    """A chip shows whole art pixels from inside its block's texture."""
    ambience = Ambience(content.game, np.random.default_rng(1))
    stone = content.blocks.id_of("stone")
    ambience.crumble((0, 0), stone, 1, TILE, 30)
    ambience.crumble((0, 0), stone, 1, TILE, 10, hitter=(-100.0, 16.0))
    uvs = np.zeros((stone + 1, 2, 4), dtype=np.float32)
    uvs[stone, 1] = (0.25, 0.5, 0.375, 0.625)
    rows = chip_rows(ambience.chips, uvs, TILE)
    u0, v0, u1, v1 = uvs[stone, 1]
    step = (u1 - u0) / ART
    assert (rows[:, 4] >= u0 - 1e-6).all()
    assert (rows[:, 5] >= v0 - 1e-6).all()
    assert (rows[:, 6] <= u1 + 1e-6).all()
    assert (rows[:, 7] <= v1 + 1e-6).all()
    cells = np.rint((rows[:, 6] - rows[:, 4]) / step)
    assert set(cells.tolist()) <= {1.0, 2.0}
    assert np.allclose(rows[:, 2], cells * PIXEL)
    # Drawn on the art pixel grid of the world.
    assert ((rows[:, 0:2] % PIXEL) == 0).all()


def test_a_wall_chip_shows_the_walls_picture_dimmed(
    content: Content,
) -> None:
    """Crumbs of a wall take their picture from the wall textures."""
    ambience = Ambience(content.game, np.random.default_rng(3))
    wall = content.blocks.wall_id_of("stone_backwall")
    ambience.crumble((0, 0), wall, 0, TILE, 12, wall=True)
    uvs = np.zeros((2, 1, 4), dtype=np.float32)
    walls = np.zeros((wall + 1, 2, 4), dtype=np.float32)
    walls[wall, 0] = (0.5, 0.5, 0.625, 0.625)
    shade = 0.6
    rows = chip_rows(ambience.chips, uvs, TILE, walls, shade)
    assert (rows[:, 4] >= 0.5 - 1e-6).all()
    assert (rows[:, 6] <= 0.625 + 1e-6).all()
    assert np.allclose(rows[:, 8:11], shade)


def test_chips_fly_towards_the_player_who_hit(content: Content) -> None:
    """Chips of a blow come off the side facing the player."""
    ambience = Ambience(content.game, np.random.default_rng(2))
    ambience.crumble((0, 0), 1, 0, TILE, 20, hitter=(-200.0, 16.0))
    assert all(chip.vx < 1 for chip in ambience.chips)
    assert np.mean([chip.vx for chip in ambience.chips]) < 0
    assert all(chip.u == 0 for chip in ambience.chips)


def test_debris_is_capped(content: Content) -> None:
    """However much is broken, only so many chips live; the newest stay."""
    ambience = Ambience(content.game, np.random.default_rng(3))
    for x in range(100):
        ambience.crumble((x, 0), 1, 0, TILE, 22)
    assert len(ambience.chips) == MAX_CHIPS
    assert ambience.chips[-1].x >= 99 * TILE


def test_debris_lands_bounces_and_fades(
    content: Content, tilemap: TileMap
) -> None:
    """Debris falls onto the ground, bounces, rests on it and fades out."""
    floor(tilemap, 4)
    ambience = Ambience(content.game, np.random.default_rng(4))
    ambience.crumble((0, 2), 1, 0, TILE, 22)
    count = len(ambience.chips)
    bounced = False
    rested: set[int] = set()
    faded = False
    for _ in range(DEBRIS_LIFE[1]):
        before = {id(chip): chip.vy for chip in ambience.chips}
        ambience.tick(tilemap, None, TILE)
        for chip in ambience.chips:
            assert chip.y + chip.size / 2 <= 4 * TILE + 1e-6
            bounced = bounced or (before[id(chip)] > 0 > chip.vy)
            if chip.vy == 0 and chip.y + chip.size / 2 >= 4 * TILE - 1:
                rested.add(id(chip))
            faded = faded or 0 < chip.fade < 1
    assert bounced
    assert len(rested) >= count // 2
    assert faded
    assert not ambience.chips


def test_dark_blocks_get_a_pale_crack(tilemap: TileMap) -> None:
    """Obsidian's picture is dark, so its crack is light, not lost in it."""
    pixels = np.zeros((64, 64, 4), dtype=np.uint8)
    pixels[0:32, 0:32] = (20, 14, 36, 255)
    pixels[0:32, 32:64] = (150, 120, 90, 255)
    uvs = np.array([[[0.0, 0.0, 0.5, 0.5], [0.5, 0.0, 1.0, 0.5]]])
    dark = art_dark(pixels, uvs)
    assert dark.tolist() == [[True, False]]
    breaking = Breaking(TILE)
    damaged(tilemap, 0.05)
    settle(breaking, tilemap)
    stone = tilemap.get(*SPOT)
    alpha = np.ones((stone + 1, 1, ART, ART), dtype=np.bool_)
    breaking.dark = np.zeros((stone + 1, 1), dtype=np.bool_)
    plain = breaking.crack_rows(tilemap, alpha)
    breaking.dark[stone, 0] = True
    pale = breaking.crack_rows(tilemap, alpha)
    assert len(pale) == len(plain)
    strong = pale[:, 11] >= SOLID_ALPHA
    assert (pale[strong][:, 8:11] > 0.5).all()  # ruff: ignore[magic-value-comparison]
    assert (plain[plain[:, 11] >= SOLID_ALPHA][:, 8:11] < DARK_COLOR).all()


def test_cracks_are_clearly_visible(tilemap: TileMap) -> None:
    """Even the first stage is a dark, nearly opaque line with a shadow."""
    breaking = Breaking(TILE)
    damaged(tilemap, 0.05)
    settle(breaking, tilemap)
    stone = tilemap.get(*SPOT)
    alpha = np.ones((stone + 1, 1, ART, ART), dtype=np.bool_)
    rows = breaking.crack_rows(tilemap, alpha)
    alphas = rows[:, 11]
    assert alphas.max() >= SOLID_ALPHA
    assert (rows[alphas >= SOLID_ALPHA][:, 8:11] < DARK_COLOR).all()
    assert (alphas >= FAINT_ALPHA).sum() > len(rows) // 3


def test_ore_crumbs_are_the_rock_with_the_vein_over_it(
    content: Content,
) -> None:
    """A crumb of an ore in sandstone shows sandstone, then the vein."""
    iron = content.blocks.id_of("iron")
    sandstone = content.blocks.id_of("sandstone")
    count = len(content.blocks)
    table = VeinTable.build(
        content.blocks, np.zeros((count, 2, 4), np.float32)
    )
    uvs = np.zeros((count, 2, 4), dtype=np.float32)
    uvs[iron, 1] = (0.5, 0.5, 0.625, 0.625)
    uvs[sandstone, 1] = (0.25, 0.0, 0.375, 0.125)
    table.uvs[iron, 1] = (0.75, 0.25, 0.875, 0.375)
    ambience = Ambience(content.game, np.random.default_rng(2))
    ambience.crumble((0, 0), iron, 1, TILE, 20, host=sandstone)
    rows = chip_rows(ambience.chips, uvs, TILE, veins=table)
    assert len(rows) == 2 * len(ambience.chips)
    rock, vein = rows[: len(ambience.chips)], rows[len(ambience.chips) :]
    assert (rock[:, 4] >= 0.25 - 1e-6).all()
    assert (rock[:, 6] <= 0.375 + 1e-6).all()
    assert (vein[:, 4] >= 0.75 - 1e-6).all()
    assert (vein[:, 6] <= 0.875 + 1e-6).all()
    # The same piece of both pictures, in the same place on screen.
    assert np.allclose(rock[:, 0:4], vein[:, 0:4])
    assert np.allclose(
        (rock[:, 4] - 0.25) / 0.125, (vein[:, 4] - 0.75) / 0.125
    )
    assert np.allclose((rock[:, 5] - 0.0) / 0.125, (vein[:, 5] - 0.25) / 0.125)
