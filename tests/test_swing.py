# Copyright (c) 2026 Schunche
"""Swinging tools and blocks."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pydantic
import pytest

from sch5n.client.assets import frame_files
from sch5n.client.render.image import load_rgba
from sch5n.client.world_view import (
    HeldItemPose,
    SwingFrame,
    SwingMoment,
    held_item_pose,
    keyframe_pose,
    scissor_pose,
    swing_direction,
    swing_frame,
    swing_kind,
    tool_kind,
)
from sch5n.game.config import Rig, SwingKey, ToolUseConfig, load_model
from sch5n.game.content import AIR, Content, ItemDef, load_animations
from sch5n.game.inventory import ItemStack
from sch5n.game.player import CONSUME_STYLE, Swing
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.utility import path
from sch5n.world.tilemap import TileMap

TILE = 32

FORESHORTENED = 0.5
"""Item size while the axe points at the viewer, at most."""
DOWN = 90
"""Item direction straight down."""


@pytest.fixture
def game(content: Content) -> Game:
    """Start a game on flat ground with the starting tools.

    Returns:
        Game: The game, player at tile column 0.

    """
    tilemap = TileMap(content.blocks)
    dirt = content.blocks.id_of("dirt")
    for x in range(-30, 30):
        for y in range(10, 14):
            tilemap.set(x, y, dirt)
    return Game(content, tilemap, GameSetup(seed=1, spawn=(0, 0)))


def swings(game: Game, ticks: int, inputs: TickInput) -> list[int]:
    """Run the game with the same input and record every new swing.

    Returns:
        list[int]: Ticks at which a swing started.

    """
    started = []
    current = None
    for tick in range(ticks):
        game.tick(inputs)
        swing = game.player.swing
        if swing is not None and swing is not current:
            started.append(tick)
        current = swing
    return started


def held_item(game: Game) -> ItemDef:
    """Get the item in the player's hand.

    Returns:
        ItemDef: The item.

    """
    held = game.inventory.held
    assert held is not None
    return held.item


def test_holding_use_swings_back_to_back(game: Game) -> None:
    """A held button keeps swinging, one swing per use time."""
    use_time = held_item(game).spec.use_time
    rounds = 4
    started = swings(
        game, use_time * rounds, TickInput(use=True, target=(1, 10))
    )
    assert len(started) >= rounds - 1
    gaps = {b - a for a, b in itertools.pairwise(started)}
    assert gaps == {use_time}


def test_swing_lasts_the_use_time(game: Game) -> None:
    """A single swing takes the item's use time, then ends."""
    pickaxe = held_item(game)
    game.player.start_swing(pickaxe, toward_x=1000)
    for _ in range(pickaxe.spec.use_time):
        game.tick(TickInput())
    assert game.player.swing is not None
    assert game.player.swing.progress == pytest.approx(1.0)
    game.tick(TickInput())
    assert game.player.swing is None


def test_back_to_back_swings_never_blink(game: Game) -> None:
    """Holding the button, the item stays visible between swings."""
    use_time = held_item(game).spec.use_time
    inputs = TickInput(move_x=1, use=True, target=(3, 10))
    swings(game, use_time, inputs)  # Wait for the first swing.
    for _ in range(use_time * 3):
        game.tick(inputs)
        assert game.player.swing is not None


def test_swinging_at_air_and_wrong_blocks_still_swings(
    game: Game, content: Content
) -> None:
    """Swings animate even when nothing is hit."""
    assert swings(game, 60, TickInput(use=True, target=(2, 6)))  # Empty air.
    game.inventory.select(1)  # The axe cannot break dirt.
    assert swings(game, 60, TickInput(use=True, target=(1, 10)))
    assert game.tilemap.get(1, 10) == content.blocks.id_of("dirt")


def test_player_faces_what_it_swings_at(game: Game) -> None:
    """The player turns to the target and keeps facing it while moving."""
    swings(game, 40, TickInput(use=True, target=(-3, 10)))
    assert game.player.facing_left
    game.tick(TickInput(move_x=1, use=True, target=(-3, 10)))
    assert game.player.facing_left  # Walking away mid swing.
    for _ in range(60):
        game.tick(TickInput(move_x=1))
    assert not game.player.facing_left  # Free to turn after the swing.


def test_placing_blocks_swings(game: Game, content: Content) -> None:
    """Placing a block swings the block."""
    game.inventory.slots[2] = ItemStack(content.items["dirt_block"], 5)
    game.inventory.select(2)
    started = swings(game, 40, TickInput(place=True, target=(3, 9)))
    assert started
    assert game.tilemap.get(3, 9) != AIR


def test_eating_and_drinking_show_a_swing(
    game: Game, content: Content
) -> None:
    """A bite or a sip raises the item to the mouth, the food is gone."""
    game.player.vitals.hunger = 0
    for name in ("apple", "regeneration_potion"):
        item = content.items[name]
        game.player.swing = None
        game.player.use_cooldown = 99
        game.inventory.slots[3] = ItemStack(item, 2)
        game.inventory.select(3)
        game.tick(TickInput(use=True, target=(0, 5)))
        swing = game.player.swing
        assert swing is not None, name
        assert (swing.item, swing.style) == (item, CONSUME_STYLE)
        assert swing.duration == item.spec.use_time
        assert game.inventory.slots[3] == ItemStack(item, 1)


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("iron_hammer", "hammer"),
        ("iron_hoe", "hoe"),
        ("shears", "shears"),
        ("fishing_rod", "cast"),
        ("bow", "shoot"),
        ("sling", "shoot"),
        ("snowball", "throw"),
        ("dirt_block", "place"),
        ("dirt_backwall", "place"),
        ("torch", "place"),
        ("bucket", "place"),
        ("water_bucket", "place"),
        ("stick", ""),
    ],
)
def test_every_kind_of_swing_has_its_own_keyframes(
    content: Content, name: str, kind: str
) -> None:
    """Each thing an item can do has a name, and a swing of its own."""
    swing = Swing(content.items[name], 20)
    assert swing_kind(swing) == kind
    if kind:
        styles = load_animations(path.DATA_DIR).tool_use["player"].styles
        assert kind in styles


def test_consuming_swings_are_eat_and_drink(content: Content) -> None:
    """Potions are drunk and everything else eaten."""
    styles = load_animations(path.DATA_DIR).tool_use["player"].styles
    for name, kind in (("apple", "eat"), ("regeneration_potion", "drink")):
        swing = Swing(content.items[name], 20, style=CONSUME_STYLE)
        assert swing_kind(swing) == kind
        assert kind in styles


# Drawing


@pytest.fixture(scope="module")
def rig() -> Rig:
    """Load the player's rig.

    Returns:
        Rig: Shoulder and hand positions.

    """
    tool_use = load_animations(path.DATA_DIR).tool_use["player"]
    return load_model(Rig, path.TEXTURES_DIR / tool_use.rig)


def test_rig_matches_the_frames(rig: Rig) -> None:
    """Every clip has an armless copy and a shoulder for every frame."""
    animations = load_animations(path.DATA_DIR)
    tool_use = animations.tool_use["player"]
    for action, clip in animations.mobs["player"].items():
        frames = frame_files(path.TEXTURES_DIR / clip.path)
        armless = frame_files(path.TEXTURES_DIR / tool_use.armless / action)
        bare = frame_files(path.TEXTURES_DIR / tool_use.bare / action)
        assert len(armless) == len(frames) == len(rig.shoulders[action])
        assert len(bare) == len(frames)
        for normal, one_arm, no_arms in zip(
            frames, armless, bare, strict=True
        ):
            sizes = [load_rgba(f) for f in (normal, one_arm, no_arms)]
            assert sizes[0].shape == sizes[1].shape == sizes[2].shape
            opaque = [(image[..., 3] > 0).sum() for image in sizes]
            assert opaque[1] < opaque[0]
            assert opaque[2] < opaque[0]
    arms = frame_files(path.TEXTURES_DIR / tool_use.arm)
    assert len(arms) == len(rig.arm.angles) == len(rig.arm.hands)


def test_swing_goes_from_overhead_to_forward_down() -> None:
    """The swing starts fast behind the head and ends forward and down."""
    tool_use = load_animations(path.DATA_DIR).tool_use["player"]
    start, end = tool_use.swing
    assert swing_direction(tool_use, 0) == start
    assert swing_direction(tool_use, 1) == end
    halfway = swing_direction(tool_use, 0.5)
    assert halfway > (start + end) / 2  # Eased: most of the way already.


def moment(progress: float, *, facing_left: bool) -> SwingMoment:
    """Create a moment of a swing on the idle frame.

    Returns:
        SwingMoment: The moment.

    """
    return SwingMoment(
        progress=progress,
        shoulder=(25.0, 25.0),
        frame_width=40,
        item_size=(32, 32),
        facing_left=facing_left,
    )


def test_arm_follows_the_item(rig: Rig) -> None:
    """The arm goes from raised to lowered during a swing."""
    tool_use = load_animations(path.DATA_DIR).tool_use["player"]
    arms = [
        held_item_pose(rig, tool_use, moment(p / 10, facing_left=False)).arm
        for p in range(11)
    ]
    assert arms == sorted(arms)
    names = [rig.arm.names[arm] for arm in arms]
    assert names[0] == "overhead"
    assert names[-1] == "down_forward"
    assert set(names) <= set(tool_use.overhead_arms)


@pytest.mark.parametrize("progress", [0.0, 0.3, 0.7, 1.0])
def test_facing_left_mirrors_the_swing(rig: Rig, progress: float) -> None:
    """Facing left is the exact mirror image of facing right."""
    tool_use = load_animations(path.DATA_DIR).tool_use["player"]
    right = held_item_pose(rig, tool_use, moment(progress, facing_left=False))
    left = held_item_pose(rig, tool_use, moment(progress, facing_left=True))
    width = 40
    rx, ry, rw, rh = right.item_rect
    lx, ly, _, _ = left.item_rect
    assert left.arm == right.arm
    assert lx == pytest.approx(width - (rx + rw))
    assert ly == pytest.approx(ry)
    assert left.item_transform.rotation == pytest.approx(
        -right.item_transform.rotation
    )
    assert left.item_transform.flip_x
    assert not right.item_transform.flip_x
    # The grip sits on the hand.
    gx, gy = right.item_transform.pivot
    hand = rig.arm.hands[right.arm]
    assert (rx + gx * rw, ry + gy * rh) == pytest.approx(hand)


def item_pointing(rig: Rig, progress: float) -> float:
    """Direction the drawn item points, facing right.

    Returns:
        float: Degrees clockwise from straight forward.

    """
    tool_use = load_animations(path.DATA_DIR).tool_use["player"]
    pose = held_item_pose(rig, tool_use, moment(progress, facing_left=False))
    # Item images point at -45 degrees before rotating.
    return math.degrees(pose.item_transform.rotation) - 45


def test_tool_is_held_across_the_fist(rig: Rig) -> None:
    """The tool starts cocked behind the head and strikes forward, down."""
    tool_use = load_animations(path.DATA_DIR).tool_use["player"]
    start = item_pointing(rig, 0.0)
    end = item_pointing(rig, 1.0)
    backwards, straight_down = -180, 90
    assert start <= backwards + 20  # Pointing back, behind the head.
    assert 0 < end < straight_down  # Forward and down.
    # Held across the fist: never in line with the arm while winding up.
    arm = swing_direction(tool_use, 0.0)
    assert abs(start - arm) == pytest.approx(abs(tool_use.wrist[0]))


def frames(kind: str) -> list[SwingFrame]:
    """Sample a tool kind's keyframed swing.

    Returns:
        list[SwingFrame]: The swing at 21 points from start to end.

    """
    keys = load_animations(path.DATA_DIR).tool_use["player"].styles[kind]
    return [swing_frame(keys, p / 20) for p in range(21)]


def test_tools_swing_their_own_way(content: Content) -> None:
    """Pickaxes swing overhead; axes and shovels have their own swings."""
    styles = load_animations(path.DATA_DIR).tool_use["player"].styles
    assert tool_kind(content.items["copper_pickaxe"]) not in styles
    assert tool_kind(content.items["copper_axe"]) == "axe"
    assert tool_kind(content.items["iron_shovel"]) == "shovel"
    assert tool_kind(content.items["dirt_block"]) is None


def test_axe_chops_by_turning() -> None:
    """The axe winds up behind the turned away body, then whips through.

    Seen from the side, it points at the viewer midway, so it looks small.
    """
    chop = frames("axe")
    assert chop[0].behind
    assert chop[0].arm == "back"
    assert not chop[-1].behind
    assert chop[-1].arm == "forward"
    assert min(f.scale for f in chop) < FORESHORTENED
    sides = [f.behind for f in chop]
    # Behind first, then in front: one switch, as the body turns once.
    assert sides == sorted(sides, reverse=True)


def test_shovel_is_stepped_on() -> None:
    """The shovel goes straight down, gets stepped on, then levered."""
    dig = frames("shovel")
    bodies = [f.body for f in dig]
    assert bodies[0] == "dig_hold"
    step, press = bodies.index("dig_step"), bodies.index("dig_press")
    assert 0 < step < press
    assert all(f.item == pytest.approx(DOWN) for f in dig[step : press + 1])
    assert dig[-1].body == "dig_hold"


def test_keyframes_blend_the_item() -> None:
    """Between keyframes the item turns smoothly; the arm switches."""
    keys = (
        SwingKey(at=0, arm="back", item=180),
        SwingKey(at=1, arm="forward", item=0, scale=0.5),
    )
    quarter = swing_frame(keys, 0.25)
    assert quarter.item == pytest.approx(135)
    assert quarter.scale == pytest.approx(0.875)
    assert quarter.arm == "back"
    assert swing_frame(keys, 0.75).arm == "forward"
    with pytest.raises(pydantic.ValidationError):
        ToolUseConfig(
            armless="a",
            bare="d",
            arm="b",
            rig="c",
            styles={"axe": keys[:1]},
        )


def drawn_at(pose: HeldItemPose, u: float, v: float) -> tuple[float, float]:
    """Where a point of the item image ends up, as the renderer draws it.

    Returns:
        tuple[float, float]: Position relative to the body sprite's corner.

    """
    x, y, w, h = pose.item_rect
    t = pose.item_transform
    if t.flip_x:
        u = 1 - u
    px, py = t.pivot
    dx, dy = (u - px) * w, (v - py) * h
    c, s = math.cos(t.rotation), math.sin(t.rotation)
    return (x + px * w + dx * c - dy * s, y + py * h + dx * s + dy * c)


HANDLE_TIP = (0.85, 0.15)
"""Top right of an item image: the end of the handle, at the head."""
BLADE = (0.85, 0.5)
"""A point below the handle's diagonal, on its clockwise side."""
AXE_BLADE = (0.5, 0.15)
"""A point above the handle's diagonal, where the axe images have their
blade."""


def blade_side(
    pose: HeldItemPose, blade: tuple[float, float] = BLADE
) -> float:
    """Which side of the drawn handle a point of the item image is on.

    Returns:
        float: Positive when clockwise of the handle, seen from the grip.

    """
    gx, gy = drawn_at(pose, 0.15, 0.85)
    tx, ty = drawn_at(pose, *HANDLE_TIP)
    bx, by = drawn_at(pose, *blade)
    return (tx - gx) * (by - gy) - (ty - gy) * (bx - gx)


@pytest.mark.parametrize("facing_left", [False, True])
def test_mirrored_item_flips_its_blade_only(
    rig: Rig, *, facing_left: bool
) -> None:
    """A mirrored item has its blade across the handle, nothing else moves."""
    tool_use = load_animations(path.DATA_DIR).tool_use["player"]
    frame = SwingFrame(
        arm="forward", item=20, scale=1, behind=False, body=None
    )
    at = moment(0.5, facing_left=facing_left)
    plain = keyframe_pose(rig, tool_use, at, frame)
    mirrored = keyframe_pose(rig, tool_use, at, frame, mirrored=True)
    for point in [(0.15, 0.85), HANDLE_TIP]:
        assert drawn_at(mirrored, *point) == pytest.approx(
            drawn_at(plain, *point)
        )
    assert blade_side(mirrored) * blade_side(plain) < 0


def test_axe_blade_leads_the_chop(rig: Rig) -> None:
    """The chop turns counterclockwise, so the blade is on that side."""
    tool_use = load_animations(path.DATA_DIR).tool_use["player"]
    chop = frames("axe")
    assert chop[0].item > chop[-1].item  # Counterclockwise, facing right.
    for frame in chop:
        pose = keyframe_pose(
            rig,
            tool_use,
            moment(0.5, facing_left=False),
            frame,
            mirrored="axe" in tool_use.mirrored,
        )
        assert blade_side(pose, AXE_BLADE) < 0


def test_only_keyframed_swings_are_mirrored() -> None:
    """Overhead swings cannot be mirrored."""
    with pytest.raises(pydantic.ValidationError):
        ToolUseConfig(
            armless="a",
            bare="d",
            arm="b",
            rig="c",
            mirrored=("pickaxe",),
        )


LOPPER_SHUT = 15
"""Degrees between the lopper's halves, at most, when shut."""
LOPPER_OPEN = 40
"""Degrees between the lopper's halves, at least, when wide open."""


def lopper_opening(rig: Rig, progress: float, *, facing_left: bool) -> float:
    """Degrees between the drawn halves of the copper lopper.

    Returns:
        float: Angle between the two blades.

    """
    tool_use = load_animations(path.DATA_DIR).tool_use["player"]
    keys = tool_use.styles["lopper"]
    tool = tool_use.scissors["copper_lopper"]
    image = load_rgba(path.TEXTURES_DIR / f"{tool.front}.png")
    pose = scissor_pose(
        rig,
        moment(progress, facing_left=facing_left),
        swing_frame(keys, progress),
        tool,
        (image.shape[1], image.shape[0]),
    )
    turn = pose.front[1].rotation - pose.back[1].rotation
    return abs(math.degrees(math.atan2(math.sin(turn), math.cos(turn))))


def test_lopper_opens_like_scissors_in_two_hands(rig: Rig) -> None:
    """One lopper, a handle in each hand: it opens wide, then snaps shut."""
    tool_use = load_animations(path.DATA_DIR).tool_use["player"]
    keys = tool_use.styles["lopper"]
    assert all(key.off_arm is not None for key in keys)
    for item in ("copper_lopper", "iron_lopper"):
        tool = tool_use.scissors[item]
        front = load_rgba(path.TEXTURES_DIR / f"{tool.front}.png")
        back = load_rgba(path.TEXTURES_DIR / f"{tool.back}.png")
        assert front.shape == back.shape
        assert front[..., 3].any()
    openings = [
        lopper_opening(rig, p / 20, facing_left=False) for p in range(21)
    ]
    assert openings[0] < LOPPER_SHUT
    assert openings[-1] < LOPPER_SHUT
    wide = [i for i, o in enumerate(openings) if o > LOPPER_OPEN]
    assert wide
    # Opens over a few frames, but snaps shut from wide open at once.
    assert openings[wide[-1] + 1] < LOPPER_SHUT


@pytest.mark.parametrize("progress", [0.0, 0.5, 1.0])
def test_lopper_halves_share_their_hinge(rig: Rig, progress: float) -> None:
    """Both halves turn on one hinge, mirrored when facing left."""
    tool_use = load_animations(path.DATA_DIR).tool_use["player"]
    tool = tool_use.scissors["copper_lopper"]
    keys = tool_use.styles["lopper"]
    size = (40.0, 14.0)
    poses = [
        scissor_pose(
            rig,
            moment(progress, facing_left=left),
            swing_frame(keys, progress),
            tool,
            size,
        )
        for left in (False, True)
    ]
    for pose in poses:
        for (x, y, w, h), transform in (pose.front, pose.back):
            px, py = transform.pivot
            assert (x + px * w, y + py * h) == pytest.approx(pose.hinge)
    right, left = poses
    assert left.hinge[0] == pytest.approx(40 - right.hinge[0])
    assert left.front[1].rotation == pytest.approx(-right.front[1].rotation)
    assert left.front[1].flip_x
    assert lopper_opening(rig, progress, facing_left=True) == pytest.approx(
        lopper_opening(rig, progress, facing_left=False)
    )


SHOVELS = [
    f"{material}_shovel"
    for material in (
        "wooden",
        "stone",
        "copper",
        "tin",
        "iron",
        "lead",
        "silver",
        "tungsten",
        "gold",
        "platinum",
    )
]
STEP_CONTACT = 2
"""Columns, at least, where the boot's sole rests on the shovel's step."""
ABOVE_STEP = 4
"""Rows above the sole where only the shaft would be."""


def drawn_pixels(
    pose: HeldItemPose, image: np.ndarray, area: tuple[int, int]
) -> np.ndarray:
    """Pixels of the body sprite's grid the item covers, at zoom 1.

    Each pixel shows the item pixel under its centre, as the renderer
    samples it.

    Returns:
        np.ndarray: Booleans, `area` (width, height) of them from the corner.

    """
    x, y, w, h = pose.item_rect
    t = pose.item_transform
    gy, gx = np.mgrid[0 : area[1], 0 : area[0]] + 0.5
    gx -= x + t.pivot[0] * w
    gy -= y + t.pivot[1] * h
    c, s = math.cos(t.rotation), math.sin(t.rotation)
    u = t.pivot[0] + (gx * c + gy * s) / w
    v = t.pivot[1] + (gy * c - gx * s) / h
    if t.flip_x:
        u = 1 - u
    inside = (u >= 0) & (u < 1) & (v >= 0) & (v < 1)
    rows, cols = image.shape[:2]
    u = np.clip((u * cols).astype(int), 0, cols - 1)
    v = np.clip((v * rows).astype(int), 0, rows - 1)
    return inside & (image[v, u, 3] > 0)


def stepping_poses(
    rig: Rig, item_size: int, *, facing_left: bool
) -> list[tuple[np.ndarray, HeldItemPose]]:
    """Body silhouette and shovel placement of each frame stepping on it.

    Returns:
        list[tuple[np.ndarray, HeldItemPose]]: Opaque body pixels, as
        drawn, and the pose.

    """
    tool_use = load_animations(path.DATA_DIR).tool_use["player"]
    keys = tool_use.styles["shovel"]
    poses = []
    for key in keys:
        if key.body not in {"dig_step", "dig_press"}:
            continue
        frame = swing_frame(keys, key.at)
        image = path.TEXTURES_DIR / tool_use.armless / key.body / "0.png"
        body = load_rgba(image)[..., 3] > 0
        if facing_left:
            body = body[:, ::-1]
        at = SwingMoment(
            progress=key.at,
            shoulder=rig.shoulders[key.body][0],
            frame_width=body.shape[1],
            item_size=(item_size, item_size),
            facing_left=facing_left,
        )
        poses.append((body, keyframe_pose(rig, tool_use, at, frame)))
    return poses


@pytest.mark.parametrize("facing_left", [False, True])
@pytest.mark.parametrize("item", SHOVELS)
def test_foot_rests_on_the_shovels_step(
    rig: Rig, content: Content, item: str, *, facing_left: bool
) -> None:
    """Stepping on the shovel, the boot's sole sits on the blade's top edge.

    The sole touches the step beside the shaft, and the shovel crosses
    no other part of the body: not the toe, not the leg.
    """
    spec = content.items[item].spec
    image = load_rgba(path.TEXTURES_DIR / f"{spec.icon}.png")
    poses = stepping_poses(rig, spec.drop_size, facing_left=facing_left)
    assert poses
    for body, pose in poses:
        height, width = body.shape
        # Room below the sprite for the blade, dug into the ground.
        shovel = drawn_pixels(pose, image, (width, height + spec.drop_size))
        columns = np.arange(width)
        sole = height - 1 - np.argmax(body[::-1], axis=0)
        overlap = shovel[:height] & body
        rows, cols = np.nonzero(overlap)
        # Only the sole's bottom row may be hidden under the step's edge.
        assert (rows == sole[cols]).all(), list(zip(cols, rows, strict=True))
        resting = shovel[sole + 1, columns] | overlap[sole, columns]
        touching = columns[resting & body.any(axis=0)]
        on_step = touching[~shovel[sole[touching] - ABOVE_STEP, touching]]
        assert len(on_step) >= STEP_CONTACT, touching
