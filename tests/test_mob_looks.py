# Copyright (c) 2026 Schunche
"""Every creature has its own timing, and some their own colouring."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pygame
import pytest

from sch5n.client.mob_look import (
    PHASE_SPAN,
    REMEMBERED,
    MobLooks,
    pick,
    scramble,
)
from sch5n.client.world_view import ARRIVE_TICKS, VANISH_TICKS, Crowd
from sch5n.game.config import AnimationClip, Variant
from sch5n.game.content import load_animations
from sch5n.game.mobs import KINDS, Mob
from sch5n.math.rect import Rect
from sch5n.utility import path

TEXTURES = Path(__file__).resolve().parent.parent / "assets/textures/mob"
ANIMATED_ANIMALS = (
    "cow",
    "sheep",
    "goat",
    "wolf",
    "chicken",
    "fish",
    "rabbit",
    "scorpion",
)
"""Creatures that were once a single picture."""
HALF = 0.5
NEWCOMER = 2
"""Id of the creature that turns up in a test."""
MOST_DIFFER = 30
"""Of 40 phases, how many at least must differ."""


def colours(file: Path) -> set[tuple[int, ...]]:
    """List the colours of the visible pixels of a picture.

    Returns:
        set[tuple[int, ...]]: RGB triples.

    """
    image = pygame.image.load(file)
    data = np.frombuffer(pygame.image.tobytes(image, "RGBA"), np.uint8)
    flat = data.reshape(-1, 4)
    return {tuple(int(c) for c in p[:3]) for p in flat if p[3]}


def test_a_sequence_picks_frames_out_of_order() -> None:
    """A clip with a sequence shows frames in that order, repeats included."""
    clip = AnimationClip(
        path="x", frame_ticks=2, loop=True, sequence=(0, 0, 2, 1)
    )
    shown = [clip.frame_index(age, 3) for age in range(0, 16, 2)]
    assert shown == [0, 0, 2, 1, 0, 0, 2, 1]
    assert clip.frame_index(0, 2) == 0
    assert clip.frame_index(4, 2) == 1  # clamped to the frames there are


@pytest.mark.parametrize("name", ANIMATED_ANIMALS)
def test_animals_animate_in_their_own_colours(name: str) -> None:
    """Idle and walk frames are the picture's size and use its colours."""
    animations = load_animations(path.DATA_DIR)
    base = TEXTURES / f"{name}.png"
    palette = colours(base)
    size = pygame.image.load(base).get_size()
    for action in ("idle", "walk"):
        folder = TEXTURES / name / action
        frames = sorted(folder.glob("*.png"))
        assert len(frames) > 1, (name, action)
        for frame in frames:
            assert pygame.image.load(frame).get_size() == size, frame
            assert colours(frame) <= palette, frame
        clip = animations.mobs[name][action]
        assert max(clip.sequence, default=0) < len(frames)


def test_phases_and_variants_are_stable_and_spread() -> None:
    """The same id always looks the same; ids differ in phase and variant."""
    animations = load_animations(path.DATA_DIR)
    looks = MobLooks(animations.variants, 32)
    mobs = {i: Mob(KINDS["cow"], (0.0, 0.0)) for i in range(40)}
    phases = {i: looks.of(i, mob).phase for i, mob in mobs.items()}
    assert all(0 <= p < PHASE_SPAN for p in phases.values())
    assert len(set(phases.values())) > MOST_DIFFER
    assert phases == {i: looks.of(i, mob).phase for i, mob in mobs.items()}
    assert scramble(1) != scramble(2)


def test_variants_follow_the_ground() -> None:
    """A variant tied to some ground is only picked on it."""
    plain = Variant(name="bird", grounds=("grass",))
    snowy = Variant(name="bird_snow", grounds=("snow",))
    anywhere = Variant(name="bird_red", weight=2)
    variants = (plain, snowy)
    assert {pick(variants, "grass", bits) for bits in range(50)} == {"bird"}
    assert {pick(variants, "snow", bits) for bits in range(50)} == {
        "bird_snow"
    }
    assert {pick(variants, "sand", bits) for bits in range(50)} == {"bird"}
    assert {pick(variants, None, bits) for bits in range(50)} == {"bird"}
    both = {pick((plain, anywhere), "grass", bits) for bits in range(50)}
    assert both == {"bird", "bird_red"}


def test_every_variant_is_drawn() -> None:
    """Each variant's clips exist on disk and match the kind's frame count."""
    animations = load_animations(path.DATA_DIR)
    for kind, variants in animations.variants.items():
        assert kind in KINDS
        for variant in variants:
            for action, clip in animations.mobs[variant.name].items():
                frames = sorted((TEXTURES.parent / clip.path).glob("*.png"))
                base = animations.mobs[kind][action]
                have = sorted((TEXTURES.parent / base.path).glob("*.png"))
                assert len(frames) == len(have), (variant.name, action)


def test_variants_suit_where_they_live() -> None:
    """Looks are picked by ground: snow birds on snow, none in the desert."""
    animations = load_animations(path.DATA_DIR)
    birds = animations.variants["bird"]
    on = {
        ground: {pick(birds, ground, bits) for bits in range(200)}
        for ground in ("snow", "sand", "jungle_grass", "grass")
    }
    assert on["snow"] == {"bird_snow"}
    assert on["sand"] == {"bird_sparrow"}
    assert "bird_parakeet" in on["jungle_grass"]
    assert "bird_snow" not in on["grass"]
    assert len(on["grass"]) > 1


def test_sequences_only_name_frames_that_exist() -> None:
    """No clip's sequence points past the frames it has on disk."""
    animations = load_animations(path.DATA_DIR)
    for mob, clips in animations.mobs.items():
        for action, clip in clips.items():
            frames = len(list((TEXTURES.parent / clip.path).glob("*.png")))
            assert max(clip.sequence, default=0) < frames, (mob, action)


def test_fidget_sequences_only_name_frames_that_exist() -> None:
    """A fidget has frames on disk, and its sequence stays inside them."""
    animations = load_animations(path.DATA_DIR)
    for mob, fidgets in animations.fidgets.items():
        assert fidgets, mob
        for fidget in fidgets:
            assert fidget.action in animations.mobs[mob], (mob, fidget.name)
            frames = len(list((TEXTURES.parent / fidget.path).glob("*.png")))
            assert frames, (mob, fidget.name)
            assert max(fidget.sequence, default=0) < frames, fidget.name


def test_creatures_that_leave_alive_fade_and_the_dead_do_not() -> None:
    """A creature that goes without a death fades; it is not a pop."""
    crowd = Crowd()
    stays, goes, dies = (Mob(KINDS["zombie"], (0, 0)) for _ in range(3))
    crowd.tick({1: stays, 2: goes, 3: dies}, set())
    assert not crowd.fading
    crowd.tick({1: stays}, {3})
    assert [gone.mob_id for gone in crowd.fading] == [2]
    assert crowd.fading[0].opacity == pytest.approx(1.0)
    for _ in range(VANISH_TICKS // 2):
        crowd.tick({1: stays}, set())
    assert 0.0 < crowd.fading[0].opacity < 1.0
    # Back in range, it is a creature again, not a ghost.
    crowd.tick({1: stays, 2: goes}, set())
    assert not crowd.fading
    assert crowd.opacity(2) == pytest.approx(1.0)
    crowd.tick({1: stays}, set())
    for _ in range(VANISH_TICKS):
        crowd.tick({1: stays}, set())
    assert not crowd.fading


def test_creatures_that_appear_in_view_fade_in_but_not_from_the_edge() -> None:
    """A fish born in view fades in; the first look at the world does not."""
    view = Rect(0, 0, 200, 100)
    first, newcomer, far = (Mob(KINDS["fish"], (50, 50)) for _ in range(3))
    far.body.x = 900
    crowd = Crowd()
    crowd.tick({1: first}, set(), view)
    assert crowd.opacity(1) == pytest.approx(1.0)
    crowd.tick({1: first, NEWCOMER: newcomer, 3: far}, set(), view)
    assert crowd.opacity(3) == pytest.approx(1.0)
    shown = [crowd.opacity(NEWCOMER)]
    for _ in range(ARRIVE_TICKS):
        crowd.tick({1: first, NEWCOMER: newcomer, 3: far}, set(), view)
        shown.append(crowd.opacity(NEWCOMER))
    assert shown == sorted(shown)
    assert shown[0] < HALF
    assert shown[-1] == pytest.approx(1.0)
    assert NEWCOMER not in crowd.arriving


def test_the_look_memory_forgets_the_oldest_first() -> None:
    """A full memory never changes what a creature in view looks like."""
    animations = load_animations(path.DATA_DIR)
    looks = MobLooks(animations.variants, 32)
    bird = Mob(KINDS["bird"], (0, 0))
    first = looks.of(0, bird)
    for mob_id in range(1, REMEMBERED + 5):
        looks.of(mob_id, bird)
    assert looks.of(REMEMBERED + 4, bird) is looks.of(REMEMBERED + 4, bird)
    assert looks.of(0, bird).kind == first.kind


MANNER_CLIPS = ("idle", "idle_1", "idle_2", "idle_3")
"""The ways to stand about."""
MANNERS = ("zombie", "skeleton", "spider", "slime", "magma_slime")
"""Creatures with several ways to stand about, and a flinch and a reach."""
ART_PIXEL = {
    "zombie": 2,
    "skeleton": 2,
    "spider": 2,
    "slime": 1,
    "magma_slime": 1,
}
"""Side of a whole art pixel in the frames of each creature."""


@pytest.mark.parametrize("name", MANNERS)
def test_every_manner_flinch_and_reach_is_drawn(name: str) -> None:
    """Clips exist with frames of the idle size, in whole art pixels."""
    animations = load_animations(path.DATA_DIR)
    clips = animations.mobs[name]
    assert {"idle_1", "idle_2", "idle_3", "hurt", "reach"} <= clips.keys()
    size = pygame.image.load(
        TEXTURES.parent / clips["idle"].path / "0.png"
    ).get_size()
    side = ART_PIXEL[name]
    for action in ("idle_1", "idle_2", "idle_3", "hurt", "reach"):
        frames = sorted((TEXTURES.parent / clips[action].path).glob("*.png"))
        assert frames, (name, action)
        for frame in frames:
            image = pygame.image.load(frame)
            assert image.get_size() == size, frame
            data = np.frombuffer(pygame.image.tobytes(image, "RGBA"), np.uint8)
            grid = data.reshape(size[1], size[0], 4)
            blocks = grid[::side, ::side]
            assert (
                np.repeat(np.repeat(blocks, side, 0), side, 1) == grid
            ).all()
    # The manners really differ in what they show.
    assert len({
        tuple(clips[a].sequence) for a in clips if a.startswith("idle")
    }) == len(MANNER_CLIPS)


def test_birds_butterflies_and_bats_have_several_ways_to_fly() -> None:
    """Fliers have flight patterns besides the plain flap."""
    animations = load_animations(path.DATA_DIR)
    for name in ("bat", "bird", "bird_snow", "butterfly_blue", "firefly"):
        assert {"fly_1", "fly_2", "fly_3"} <= animations.mobs[name].keys(), (
            name
        )
