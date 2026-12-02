# Copyright (c) 2026 Schunche
"""Transitions between animations."""

from __future__ import annotations

import pydantic
import pytest

from sch5n.client.animation import Animator, fidget_clip
from sch5n.client.assets import Animation
from sch5n.client.render.atlas import Region
from sch5n.game.config import (
    AnimationClip,
    AnimationsConfig,
    Fidget,
    Transition,
)
from sch5n.game.content import load_animations
from sch5n.utility import path

TICKS = 4
RESUMED = 2
"""Ticks per frame of the test clips."""


def clip(frames: int, *, loop: bool) -> Animation:
    """Create a clip whose frames are distinguishable by width.

    Returns:
        Animation: Frames 1, 2, ... pixels wide.

    """
    regions = tuple(Region(0, 0, 1, 1, i + 1, 1) for i in range(frames))
    return Animation(
        AnimationClip(path="x", frame_ticks=TICKS, loop=loop), regions
    )


CLIPS = {
    "idle": clip(2, loop=True),
    "run": clip(3, loop=True),
    "fall": clip(1, loop=True),
    "land": clip(2, loop=False),
    "jump": clip(1, loop=False),
}
LAND = Transition.model_validate({
    "from": ["fall"],
    "to": ["idle", "run"],
    "play": "land",
})


def animator(action: str) -> Animator:
    """Create an animator with a landing transition.

    Returns:
        Animator: Showing `action`.

    """
    return Animator(CLIPS, [LAND], action)


def test_transition_plays_once_then_target() -> None:
    """Landing plays the landing clip, then idles."""
    anim = animator("fall")
    anim.update("idle")
    assert anim.in_transition
    assert anim.clip == "land"
    assert anim.frame is CLIPS["land"].frames[0]
    for _ in range(CLIPS["land"].duration - 1):
        anim.update("idle")
    assert anim.clip == "land"
    anim.update("idle")
    assert anim.clip == "idle"
    assert anim.age == 0
    assert anim.frame is CLIPS["idle"].frames[0]


def test_no_transition_switches_directly() -> None:
    """Changes without a defined transition start the new clip at once."""
    anim = animator("idle")
    for _ in range(10):
        anim.update("idle")
    anim.update("jump")
    assert anim.clip == "jump"
    assert anim.age == 0
    assert not anim.in_transition


def test_transition_can_be_interrupted() -> None:
    """Jumping during the landing crouch does not wait for it."""
    anim = animator("fall")
    anim.update("run")
    anim.update("run")
    assert anim.clip == "land"
    anim.update("jump")
    assert anim.clip == "jump"
    assert anim.action == "jump"


def test_same_action_keeps_playing() -> None:
    """Staying in an action advances its frames."""
    anim = animator("run")
    frames = []
    for _ in range(3 * TICKS):
        frames.append(anim.frame.width)
        anim.update("run")
    assert frames == [1] * TICKS + [2] * TICKS + [3] * TICKS


def test_bundled_transitions_are_valid() -> None:
    """The game's animations define player transitions that load."""
    config = load_animations(path.DATA_DIR)
    transitions = config.transitions["player"]
    assert {t.play for t in transitions} <= set(config.mobs["player"])


@pytest.mark.parametrize(
    ("play", "message"), [("nope", "unknown clips"), ("idle", "loops")]
)
def test_invalid_transitions_are_rejected(play: str, message: str) -> None:
    """Transitions must use existing, non looping clips."""
    data = load_animations(path.DATA_DIR).model_dump(by_alias=True)
    data["transitions"] = {
        "player": [{"from": ["run"], "to": ["idle"], "play": play}]
    }
    with pytest.raises(pydantic.ValidationError, match=message):
        AnimationsConfig.model_validate(data)


def test_a_paused_clip_holds_its_frame() -> None:
    """Pausing keeps the age; resuming carries on from it."""
    walker = animator("run")
    walker.update("run")
    walker.update("run", paused=True)
    walker.update("run", paused=True)
    assert walker.age == 1
    walker.update("run")
    assert walker.age == RESUMED


BLINK = Fidget(name="blink", path="x", frame_ticks=TICKS, sequence=(0, 1))
YAWN = Fidget(name="yawn", path="x", frame_ticks=TICKS, after=1000)
FIDGET_CLIPS = {
    **CLIPS,
    fidget_clip(BLINK): clip(2, loop=False),
    fidget_clip(YAWN): clip(2, loop=False),
}
CALM_TICKS = 400
"""More than the longest wait between two fidgets."""


def fidgeter(seed: int = 0) -> Animator:
    """Create an idle animator with a blink and a late yawn.

    Returns:
        Animator: Showing `idle`.

    """
    return Animator(FIDGET_CLIPS, [LAND], "idle", [BLINK, YAWN], seed)


def played(anim: Animator, ticks: int, **flags: bool) -> list[str]:
    """Run an animator, keeping the clips that played in turn.

    Returns:
        list[str]: Each clip once, as it came up.

    """
    seen: list[str] = []
    for _ in range(ticks):
        anim.update("idle", **flags)
        if not seen or seen[-1] != anim.clip:
            seen.append(anim.clip)
    return seen


def test_idling_plays_a_fidget_and_goes_back() -> None:
    """A fidget interrupts the idle once, then the idle resumes."""
    anim = fidgeter()
    seen = played(anim, CALM_TICKS)
    assert fidget_clip(BLINK) in seen
    assert seen[0] == "idle"
    assert seen.count("idle") > 1


def test_a_fidget_waits_for_its_calm() -> None:
    """A fidget that needs a long idle does not play early."""
    for seed in range(20):
        seen = played(fidgeter(seed), 1000 - 1)
        assert fidget_clip(YAWN) not in seen
    late = {
        clip for seed in range(20) for clip in played(fidgeter(seed), 20_000)
    }
    assert fidget_clip(YAWN) in late


def test_fidgets_differ_between_individuals_but_repeat_for_one() -> None:
    """The same seed fidgets the same way, another seed on its own beat."""
    assert played(fidgeter(1), 3000) == played(fidgeter(1), 3000)
    assert played(fidgeter(1), 3000) != played(fidgeter(2), 3000)


def test_a_busy_mob_shows_no_fidget() -> None:
    """Swinging a tool cancels the fidget and keeps the next one away."""
    anim = fidgeter()
    assert played(anim, CALM_TICKS, busy=True) == ["idle"]
    anim = fidgeter()
    for _ in range(CALM_TICKS):
        anim.update("idle")
        if anim.fidgeting:
            break
    assert anim.fidgeting
    anim.update("idle", busy=True)
    assert not anim.fidgeting
    assert anim.clip == "idle"


def test_moving_off_ends_a_fidget() -> None:
    """A fidget gives way to another action at once."""
    anim = fidgeter()
    while not anim.fidgeting:
        anim.update("idle")
    anim.update("run")
    assert anim.clip == "run"
    assert not anim.fidgeting


def test_a_sequenced_clip_lasts_its_sequence() -> None:
    """A clip that shows frames in an order lasts as many steps as it has."""
    sequenced = Animation(
        AnimationClip(path="x", frame_ticks=TICKS, sequence=(0, 0, 0, 1)),
        clip(2, loop=False).frames,
    )
    assert sequenced.duration == 4 * TICKS


def test_a_clip_runs_faster_or_slower_with_its_rate() -> None:
    """Half the rate takes twice the ticks to reach a frame."""
    fast, slow, even = animator("run"), animator("run"), animator("run")
    for _ in range(TICKS * 2):
        fast.update("run", rate=2.0)
        slow.update("run", rate=0.5)
        even.update("run")
    assert fast.age == TICKS * 4
    assert slow.age == TICKS
    assert even.age == TICKS * 2
