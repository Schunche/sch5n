# Copyright (c) 2026 Schunche
"""The smart cursor: what Ctrl aims at, uses and keeps digging."""

from __future__ import annotations

import math
import random
from dataclasses import replace
from operator import itemgetter
from typing import TYPE_CHECKING
from unittest.mock import patch

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.aim import (
    HEADINGS,
    Aim,
    SmartAim,
    Tunnel,
    heading,
    interactive_pick,
    is_interactive,
    pick,
    smart_target,
    tunnel_pick,
)
from sch5n.client.app import App, Options
from sch5n.client.render.batch import rgba
from sch5n.client.scenes.play import (
    OUT_OF_REACH_ALPHA,
    OUT_OF_REACH_COLOR,
    PlayScene,
)
from sch5n.client.scenes.settings import (
    PAGE_OPTIONS,
    Option,
    Page,
    change_option,
    option_value,
)
from sch5n.client.window import MouseButtonEvent, WindowError
from sch5n.game.config import Settings, load_model
from sch5n.game.content import AIR
from sch5n.game.inventory import ItemStack
from sch5n.game.session import Game, GameSetup, TickInput
from tests.test_session import flat_world

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.game.content import Content

SIZE = 32
FEET = 9
"""The lower row of the player's body; the ground starts below it."""
HEAD = 8
"""The upper row of the player's body."""
SETTLE_TICKS = 3
STONE_FROM, STONE_TO = -12, 13
"""Columns of a solid mass around the player, for tunnelling."""
STONE_TOP, STONE_BOTTOM = 0, 24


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


def start(content: Content) -> Game:
    """Start a game on flat ground, the player standing in column 0.

    Returns:
        Game: The game; the body fills rows `HEAD` and `FEET`.

    """
    game = Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))
    for _ in range(SETTLE_TICKS):
        game.tick(TickInput())
    return game


def middle(tile: tuple[int, int]) -> tuple[float, float]:
    """Find where the middle of a tile is, in world pixels.

    Returns:
        tuple[float, float]: The position.

    """
    return ((tile[0] + 0.5) * SIZE, (tile[1] + 0.5) * SIZE)


def put(
    game: Game, content: Content, name: str, *tiles: tuple[int, int]
) -> None:
    """Set blocks in the world."""
    block = content.blocks.id_of(name)
    for tile in tiles:
        game.tilemap.set(*tile, block)


def aim_at(
    game: Game,
    content: Content,
    mouse: tuple[int, int],
    item: str | None,
    *,
    placing: bool = True,
) -> tuple[int, int] | None:
    """Pick a tile with an item in hand and the mouse on a tile.

    Returns:
        tuple[int, int] | None: What the smart cursor aims at.

    """
    held = None if item is None else content.items[item]
    return pick(
        Aim(game.tilemap, game.player, middle(mouse), SIZE, held, placing)
    )


# --- Right click: the nearest interactive block ---------------------------

INTERACTIVE = [
    "chest",
    "large_chest",
    "furnace",
    "crafting_bench",
    "smithy",
    "loom",
    "alembic",
    "cooking_pot",
    "mason_table",
    "bed",
    "wooden_door",
    "trapdoor",
    "fence_gate",
    "sign",
    "campfire",
]


@pytest.mark.parametrize("name", INTERACTIVE)
def test_the_nearest_interactive_block_is_picked(
    content: Content, name: str
) -> None:
    """Every storage, station, bed, door, sign and campfire counts."""
    game = start(content)
    put(game, content, name, (2, FEET))
    assert is_interactive(content.blocks.by_name(name).spec)
    aim = Aim(game.tilemap, game.player, middle((3, HEAD)), SIZE)
    assert interactive_pick(aim) == (2, FEET)


def test_the_closest_of_two_wins(content: Content) -> None:
    """Near the cursor beats near the player."""
    game = start(content)
    put(game, content, "chest", (2, FEET))
    put(game, content, "furnace", (4, FEET))
    near_furnace = Aim(game.tilemap, game.player, middle((4, HEAD)), SIZE)
    assert interactive_pick(near_furnace) == (4, FEET)
    near_chest = Aim(game.tilemap, game.player, middle((2, HEAD)), SIZE)
    assert interactive_pick(near_chest) == (2, FEET)


def test_plain_blocks_are_not_interactive(content: Content) -> None:
    """Dirt and stone are left alone."""
    game = start(content)
    put(game, content, "dirt", (2, FEET))
    aim = Aim(game.tilemap, game.player, middle((2, FEET)), SIZE)
    assert interactive_pick(aim) is None


def test_interactive_blocks_out_of_reach_or_sight_are_not_picked(
    content: Content,
) -> None:
    """The server would refuse them, so the cursor does not offer them."""
    game = start(content)
    put(game, content, "chest", (9, FEET))
    far = Aim(game.tilemap, game.player, middle((9, HEAD)), SIZE)
    assert interactive_pick(far) is None
    game = start(content)
    put(game, content, "chest", (3, FEET))
    put(game, content, "stone", (2, HEAD), (2, FEET))
    hidden = Aim(game.tilemap, game.player, middle((3, HEAD)), SIZE)
    assert interactive_pick(hidden) is None


def screen_of(play: PlayScene, tile: tuple[int, int]) -> tuple[float, float]:
    """Find where a tile of the world is on the screen.

    Returns:
        tuple[float, float]: Its middle in window coordinates.

    """
    left, top = play.camera.top_left(play.app.screen)
    x, y = middle(tile)
    return ((x - left) * play.camera.zoom, (y - top) * play.camera.zoom)


def right_click(
    play: PlayScene, pos: tuple[float, float], *, ctrl: bool
) -> None:
    """Press the right button, with or without Ctrl, and let the server act."""
    mods = keys.MOD_CONTROL if ctrl else 0
    with patch.object(play.app.window, "held_mods", return_value=mods):
        play.on_event(
            MouseButtonEvent(keys.MOUSE_BUTTON_RIGHT, keys.PRESS, mods, pos)
        )
    for _ in range(SETTLE_TICKS + 1):
        play.tick()


def test_ctrl_right_click_opens_a_station_and_a_chest(app: App) -> None:
    """A click beside the block uses it, but only with Ctrl."""
    play = PlayScene.singleplayer(app)
    for _ in range(SETTLE_TICKS):
        play.tick()
    server, player = play.server, play.player
    assert server is not None
    assert player is not None
    column = int(player.body.center[0] // SIZE)
    row = int((player.body.y + player.body.h) // SIZE) - 1
    blocks = server.game.tilemap.blocks
    server.game.tilemap.set(column + 2, row, blocks.id_of("crafting_bench"))
    for _ in range(SETTLE_TICKS):
        play.tick()
    beside = screen_of(play, (column + 2, row - 2))
    right_click(play, beside, ctrl=False)
    assert not play.inventory_open
    right_click(play, beside, ctrl=True)
    assert play.inventory_open
    play.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_RIGHT, keys.RELEASE, 0, beside)
    )
    play.inventory_open = False
    server.game.tilemap.set(column + 2, row, AIR)
    server.game.tilemap.set(column + 1, row, blocks.id_of("chest"))
    for _ in range(SETTLE_TICKS):
        play.tick()
    right_click(play, screen_of(play, (column + 1, row - 2)), ctrl=True)
    assert play.inventory_open
    assert play.world.chest is not None
    play.leave()


def test_the_smart_outlines_draw(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With Ctrl held the usable block is found and the scene draws."""
    play = PlayScene.singleplayer(app)
    for _ in range(SETTLE_TICKS):
        play.tick()
    server, player = play.server, play.player
    assert server is not None
    assert player is not None
    column = int(player.body.center[0] // SIZE)
    row = int((player.body.y + player.body.h) // SIZE) - 1
    server.game.tilemap.set(
        column + 2, row, server.game.tilemap.blocks.id_of("furnace")
    )
    for _ in range(SETTLE_TICKS):
        play.tick()
    pos = screen_of(play, (column + 2, row - 1))
    monkeypatch.setattr(type(app.window), "mouse_pos", property(lambda _: pos))
    monkeypatch.setattr(
        type(app.window), "held_mods", lambda _self: keys.MOD_CONTROL
    )
    play.tick()
    assert play.interact_tile == (column + 2, row)
    assert play.smart_tile is not None
    play.render()
    app.batch.flush()
    play.leave()


def outlines_drawn(play: PlayScene) -> int:
    """Draw the scene and count the tile outlines in it.

    Returns:
        int: How many tiles were outlined.

    """
    with patch.object(play, "_outline") as outline:
        play.render()
    play.app.batch.flush()
    return outline.call_count


def test_the_block_preview_hides_behind_panels_and_with_the_setting(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The tile under the mouse is outlined, unless hidden.

    The inventory hides it, and so does turning the block preview off.
    """
    play = PlayScene.singleplayer(app)
    for _ in range(SETTLE_TICKS):
        play.tick()
    player = play.player
    assert player is not None
    column = int(player.body.center[0] // SIZE)
    row = int((player.body.y + player.body.h) // SIZE) - 1
    pos = screen_of(play, (column + 1, row))
    monkeypatch.setattr(type(app.window), "mouse_pos", property(lambda _: pos))
    monkeypatch.setattr(type(app.window), "held_mods", lambda _self: 0)
    play.tick()
    assert play.block_preview_shown
    assert outlines_drawn(play) == 1
    play.inventory_open = True
    assert not play.block_preview_shown
    assert outlines_drawn(play) == 0
    play.inventory_open = False
    app.update_settings(block_preview=False)
    try:
        assert not play.block_preview_shown
        assert outlines_drawn(play) == 0
    finally:
        app.update_settings(block_preview=True)
    assert outlines_drawn(play) == 1
    play.leave()


def test_a_tile_out_of_reach_is_outlined_in_grey_not_white(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A far tile under the mouse is still marked, in another colour."""
    play = PlayScene.singleplayer(app)
    for _ in range(SETTLE_TICKS):
        play.tick()
    player = play.player
    assert player is not None
    column = int(player.body.center[0] // SIZE)
    row = int((player.body.y + player.body.h) // SIZE) - 1
    monkeypatch.setattr(type(app.window), "held_mods", lambda _self: 0)
    colors = {}
    for name, tile in (
        ("near", (column + 1, row)),
        ("far", (column + 20, row)),
    ):
        pos = screen_of(play, tile)
        monkeypatch.setattr(
            type(app.window), "mouse_pos", property(lambda _, pos=pos: pos)
        )
        play.tick()
        with patch.object(play, "_outline") as outline:
            play.render()
        play.app.batch.flush()
        assert outline.call_count == 1
        colors[name] = outline.call_args.args[1]
    assert colors["near"] != colors["far"]
    assert colors["far"] == rgba(OUT_OF_REACH_COLOR, OUT_OF_REACH_ALPHA)
    play.leave()


def test_the_block_preview_setting_toggles_and_saves(app: App) -> None:
    """The Interface page switches the block preview; the file keeps it."""
    assert Settings().block_preview
    assert Option.BLOCK_PREVIEW in PAGE_OPTIONS[Page.INTERFACE]
    assert option_value(app, Option.BLOCK_PREVIEW) == "On"
    change_option(app, Option.BLOCK_PREVIEW, 1)
    try:
        assert option_value(app, Option.BLOCK_PREVIEW) == "Off"
        assert not load_model(Settings, app.settings_file).block_preview
    finally:
        change_option(app, Option.BLOCK_PREVIEW, -1)
    assert app.settings.block_preview
    assert load_model(Settings, app.settings_file).block_preview


# --- Tool aware targets ----------------------------------------------------


def test_an_axe_goes_for_the_lowest_reachable_log(content: Content) -> None:
    """Of a whole tree it picks the bottom log, not the one at the cursor."""
    game = start(content)
    put(game, content, "oak_log", *[(3, y) for y in range(3, FEET + 1)])
    assert aim_at(game, content, (3, 5), "wooden_axe") == (3, FEET)
    # A tree on stilts: only its lower logs are in reach.
    game = start(content)
    put(game, content, "oak_log", *[(3, y) for y in range(2, 8)])
    assert aim_at(game, content, (3, 3), "wooden_axe") == (3, 7)


def test_an_axe_prefers_the_tree_nearest_the_cursor(content: Content) -> None:
    """With two trees the cursor chooses."""
    game = start(content)
    put(game, content, "oak_log", *[(3, y) for y in range(6, FEET + 1)])
    put(game, content, "birch_log", *[(-3, y) for y in range(6, FEET + 1)])
    assert aim_at(game, content, (2, HEAD), "wooden_axe") == (3, FEET)
    assert aim_at(game, content, (-2, HEAD), "wooden_axe") == (-3, FEET)


def test_an_axe_finds_a_log_in_leaves(content: Content) -> None:
    """A trunk log still in its leaves is a log as well."""
    game = start(content)
    put(game, content, "oak_log_leaf", (3, FEET))
    assert aim_at(game, content, (3, HEAD), "wooden_axe") == (3, FEET)


TRUNK_X = 3
"""Column of the tree in the log tests."""


def tree(game: Game, content: Content, top: int, bottom: int = FEET) -> None:
    """Grow a trunk in `TRUNK_X`, leafy at the top, down to `bottom`."""
    put(game, content, "oak_log", *[(TRUNK_X, y) for y in range(top, bottom)])
    put(game, content, "oak_log_leaf", (TRUNK_X, top - 1))
    put(game, content, "oak_log", (TRUNK_X, bottom))


@pytest.mark.parametrize(
    ("item", "placing"),
    [
        (None, True),
        (None, False),
        ("wooden_pickaxe", True),
        ("iron_shovel", True),
        ("wooden_axe", True),
        ("dirt_block", False),
    ],
)
@pytest.mark.parametrize("row", [HEAD - 4, HEAD - 2, HEAD, FEET])
def test_the_mouse_on_a_log_picks_the_lowest_log(
    content: Content, item: str | None, row: int, *, placing: bool
) -> None:
    """Breaking it fells the tree, so the whole tree comes from the bottom.

    Whatever breaks: an empty hand, any tool, or a block in hand with the
    use button. The leafy log at the top counts as well.
    """
    game = start(content)
    tree(game, content, HEAD - 3)
    put(game, content, "stone", (2, FEET), (4, FEET))
    assert aim_at(game, content, (TRUNK_X, row), item, placing=placing) == (
        TRUNK_X,
        FEET,
    )


def test_the_lowest_log_in_reach_is_taken(content: Content) -> None:
    """A trunk deep in the ground: its bottom is out of reach and sight."""
    game = start(content)
    tree(game, content, HEAD - 3, FEET + 4)
    reachable = [
        (TRUNK_X, y)
        for y in range(HEAD - 4, FEET + 5)
        if game.player.can_reach((TRUNK_X, y), game.tilemap)
    ]
    lowest = max(reachable, key=itemgetter(1))
    assert lowest[1] < FEET + 4
    picked = aim_at(game, content, (TRUNK_X, HEAD - 2), "wooden_pickaxe")
    assert picked == lowest


def test_a_trunk_out_of_reach_leaves_the_usual_pick(content: Content) -> None:
    """With no log of it in reach, the cursor aims as it would without it."""
    game = start(content)
    put(game, content, "stone", (2, FEET))
    far = 9
    before = aim_at(game, content, (far, HEAD), "wooden_pickaxe")
    put(game, content, "oak_log", *[(far, y) for y in range(4, FEET + 1)])
    assert aim_at(game, content, (far, HEAD), "wooden_pickaxe") == before


def test_placing_and_trimming_are_not_turned_to_the_lowest_log(
    content: Content,
) -> None:
    """A block goes next to the mouse; a lopper takes the leaves it is on."""
    game = start(content)
    tree(game, content, HEAD - 2)
    leafy = (TRUNK_X, HEAD - 3)
    assert aim_at(game, content, leafy, "copper_lopper") == leafy
    placed = aim_at(game, content, (TRUNK_X, HEAD), "dirt_block")
    assert placed != (TRUNK_X, FEET)


def test_a_pickaxe_prefers_ore_to_stone(content: Content) -> None:
    """Ore first, otherwise the stone nearest the cursor."""
    game = start(content)
    put(game, content, "stone", (2, FEET), (3, FEET))
    assert aim_at(game, content, (3, HEAD), "wooden_pickaxe") == (3, FEET)
    put(game, content, "copper", (4, FEET))
    assert aim_at(game, content, (2, FEET), "wooden_pickaxe") == (4, FEET)


def test_a_pickaxe_skips_ore_it_cannot_break(content: Content) -> None:
    """Iron needs a stronger pickaxe than a wooden one."""
    game = start(content)
    put(game, content, "iron", (2, FEET))
    put(game, content, "stone", (3, FEET))
    assert aim_at(game, content, (2, FEET), "wooden_pickaxe") == (3, FEET)
    assert aim_at(game, content, (2, FEET), "iron_pickaxe") == (2, FEET)


@pytest.mark.parametrize("name", ["dirt", "sand", "gravel", "snow"])
def test_a_shovel_goes_for_loose_ground(content: Content, name: str) -> None:
    """Dirt, sand, gravel and snow; stone is for the pickaxe."""
    game = start(content)
    put(game, content, "stone", (2, FEET))
    put(game, content, name, (3, HEAD))
    assert aim_at(game, content, (2, HEAD), "wooden_shovel") == (3, HEAD)


def test_a_hoe_goes_for_ground_it_can_till(content: Content) -> None:
    """Dirt or grass with nothing solid on top."""
    game = start(content)
    put(game, content, "stone", (2, FEET))
    assert aim_at(game, content, (2, HEAD), "wooden_hoe") == (1, FEET + 1)


@pytest.mark.parametrize("item", ["copper_lopper", "shears"])
@pytest.mark.parametrize("name", ["oak_leaf", "birch_log_leaf"])
def test_lopper_and_shears_go_for_leaves(
    content: Content, item: str, name: str
) -> None:
    """Leaves, and logs still in leaves."""
    game = start(content)
    put(game, content, "stone", (2, FEET))
    put(game, content, name, (3, HEAD - 1))
    assert aim_at(game, content, (2, HEAD), item) == (3, HEAD - 1)


@pytest.mark.parametrize("item", ["bucket", "glass_bottle"])
@pytest.mark.parametrize("liquid", ["water", "lava"])
def test_a_bucket_goes_for_the_nearest_liquid(
    content: Content, item: str, liquid: str
) -> None:
    """An empty one takes what it can scoop; a bottle only takes water."""
    game = start(content)
    put(game, content, liquid, (3, FEET))
    expected = (3, FEET) if liquid == "water" or item == "bucket" else None
    picked = aim_at(game, content, (2, HEAD), item)
    if expected is None:
        assert picked != (3, FEET)
    else:
        assert picked == expected


def test_a_full_bucket_is_for_placing(content: Content) -> None:
    """Water is poured at the cursor, not scooped from the next pond."""
    game = start(content)
    put(game, content, "water", (3, FEET))
    assert aim_at(game, content, (2, HEAD), "water_bucket") == (2, HEAD)


@pytest.mark.parametrize("item", ["oak_sapling", "wheat_seeds"])
def test_seeds_and_saplings_look_for_ground_to_grow_on(
    content: Content, item: str
) -> None:
    """The nearest free spot on dirt, with the player's own tile left out."""
    game = start(content)
    assert aim_at(game, content, (2, HEAD - 2), item) == (2, FEET)
    assert aim_at(game, content, (0, FEET), item) != (0, FEET)


def test_blocks_look_for_a_place_next_to_the_cursor(content: Content) -> None:
    """Something must hold the block, and the player may not stand there."""
    game = start(content)
    put(game, content, "stone", (3, HEAD))
    assert aim_at(game, content, (3, HEAD - 2), "dirt_block") == (3, HEAD - 1)
    assert aim_at(game, content, (3, HEAD + 1), "dirt_block") == (3, HEAD + 1)
    assert aim_at(game, content, (0, FEET), "dirt_block") != (0, FEET)


def test_the_use_button_does_not_aim_at_a_place(content: Content) -> None:
    """Left click with a block in hand digs by hand: the plain ray."""
    game = start(content)
    put(game, content, "dirt", (3, FEET))
    broken = aim_at(game, content, (4, FEET), "dirt_block", placing=False)
    assert broken == smart_target(
        game.tilemap, game.player, middle((4, FEET)), SIZE
    )


def wall_and_torch(game: Game, content: Content, *, lit: bool) -> None:
    """Build a wall beside the player, with a torch on it or none."""
    put(game, content, "stone", *[(4, y) for y in range(3, FEET + 1)])
    if lit:
        put(game, content, "torch", (3, HEAD - 2))


def test_a_torch_looks_for_a_dark_spot_on_a_wall(content: Content) -> None:
    """In the dark the nearest wall spot; near light, the darkest one."""
    game = start(content)
    wall_and_torch(game, content, lit=False)
    assert aim_at(game, content, (3, HEAD - 1), "torch") == (3, HEAD - 1)
    game = start(content)
    wall_and_torch(game, content, lit=True)
    assert aim_at(game, content, (3, HEAD - 1), "torch") == (3, HEAD)


@pytest.mark.parametrize("item", [None, "wooden_sword", "bread"])
def test_other_items_use_the_plain_ray(
    content: Content, item: str | None
) -> None:
    """With nothing to look for, the first solid block towards the mouse."""
    game = start(content)
    put(game, content, "stone", (3, FEET))
    mouse = middle((5, FEET))
    held = None if item is None else content.items[item]
    plain = smart_target(game.tilemap, game.player, mouse, SIZE)
    assert plain == (3, FEET)
    assert smart_target(game.tilemap, game.player, mouse, SIZE, held) == plain


def test_a_tool_with_nothing_to_break_falls_back_to_the_ray(
    content: Content,
) -> None:
    """A lopper in a quarry still aims at the stone in front."""
    game = start(content)
    put(game, content, "stone", (3, FEET))
    assert aim_at(game, content, (5, FEET), "copper_lopper") == (3, FEET)


def test_targets_are_always_reachable(content: Content) -> None:
    """The server's rule: whatever is picked, the player may touch."""
    game = start(content)
    put(game, content, "oak_log", *[(3, y) for y in range(FEET + 1)])
    put(game, content, "stone", (20, FEET))
    put(game, content, "chest", (2, FEET))
    for item in ("wooden_axe", "wooden_pickaxe", "dirt_block", "shears", None):
        for x in range(-8, 9):
            tile = aim_at(game, content, (x, HEAD), item)
            if tile is not None:
                assert game.player.can_reach(tile, game.tilemap)


def test_every_tool_kind_in_the_data_has_a_sensible_goal(
    content: Content,
) -> None:
    """Each tool aims at some block it breaks, from the block data alone."""
    breakers = {
        "axe": "oak_log",
        "pickaxe": "stone",
        "shovel": "sand",
        "lopper": "oak_leaf",
    }
    for item in content.items:
        for kind, block in breakers.items():
            if kind not in item.spec.tool_power or item.is_weapon:
                continue
            game = start(content)
            put(game, content, block, (3, HEAD))
            tile = aim_at(game, content, (2, HEAD), item.name)
            assert tile == (3, HEAD), (item.name, block)


# --- Tunnelling -------------------------------------------------------------


def solid_mass(game: Game, content: Content) -> None:
    """Fill the world with stone, leaving the player's rows open."""
    stone = content.blocks.id_of("stone")
    for x in range(STONE_FROM, STONE_TO):
        for y in range(STONE_TOP, STONE_BOTTOM):
            game.tilemap.set(x, y, stone)
    for y in (HEAD, FEET):
        game.tilemap.set(0, y, AIR)


def toward(way: tuple[int, int]) -> tuple[float, float]:
    """Make a mouse position far off in a direction, from the player.

    Returns:
        tuple[float, float]: World pixels.

    """
    cx = 0.5 * SIZE
    cy = (HEAD + FEET + 1) / 2 * SIZE
    return (cx + way[0] * 8 * SIZE, cy + way[1] * 8 * SIZE)


NEXT_STEP = {
    (1, 0): {(1, HEAD), (1, FEET)},
    (-1, 0): {(-1, HEAD), (-1, FEET)},
    (0, -1): {(0, HEAD - 1)},
    (0, 1): {(0, FEET + 1)},
    (1, -1): {(1, HEAD - 1), (1, HEAD), (1, FEET)},
    (-1, -1): {(-1, HEAD - 1), (-1, HEAD), (-1, FEET)},
    (1, 1): {(1, HEAD), (1, FEET), (1, FEET + 1)},
    (-1, 1): {(-1, HEAD), (-1, FEET), (-1, FEET + 1)},
}
"""What must be dug first to take one step along each heading."""


def test_there_are_eight_headings() -> None:
    """Left, right, up, down and the four diagonals."""
    assert len(HEADINGS) == len(set(HEADINGS)) == len(NEXT_STEP)
    assert set(HEADINGS) == set(NEXT_STEP)


@pytest.mark.parametrize("way", sorted(NEXT_STEP))
def test_the_mouse_snaps_to_one_of_eight_headings(
    content: Content, way: tuple[int, int]
) -> None:
    """Anywhere in an eighth of the circle gives the same heading."""
    game = start(content)
    for wobble in (-0.3, 0.0, 0.3):
        mx, my = toward(way)
        off = (
            mx + wobble * SIZE * abs(way[1]),
            my + wobble * SIZE * abs(way[0]),
        )
        assert heading(Aim(game.tilemap, game.player, off, SIZE)) == way
    on_player = Aim(game.tilemap, game.player, game.player.body.center, SIZE)
    assert heading(on_player) is None


@pytest.mark.parametrize("way", sorted(NEXT_STEP))
def test_the_tunnel_clears_room_for_the_whole_body(
    content: Content, way: tuple[int, int]
) -> None:
    """The first blocks dug are what a step needs."""
    game = start(content)
    solid_mass(game, content)
    aim = Aim(game.tilemap, game.player, toward(way), SIZE)
    dug: list[tuple[int, int]] = []
    for _ in range(len(NEXT_STEP[way])):
        tile = tunnel_pick(aim)
        assert tile is not None
        dug.append(tile)
        game.tilemap.set(*tile, AIR)
    assert set(dug) == NEXT_STEP[way]


def test_the_tunnel_stops_where_the_player_cannot_reach(
    content: Content,
) -> None:
    """Open ground that way, or a block too far, picks nothing."""
    game = start(content)
    aim = Aim(game.tilemap, game.player, toward((-1, -1)), SIZE)
    assert tunnel_pick(aim) is None
    game = start(content)
    put(game, content, "stone", (7, HEAD), (7, FEET))
    aim = Aim(game.tilemap, game.player, toward((1, 0)), SIZE)
    assert tunnel_pick(aim) is None


def test_digging_keeps_its_block_then_follows_the_mouse(
    content: Content,
) -> None:
    """The block under the pickaxe stays; the next one is along the heading."""
    game = start(content)
    solid_mass(game, content)
    smart = SmartAim()
    pickaxe = content.items["iron_pickaxe"]

    def aim(way: tuple[int, int]) -> Aim:
        return Aim(game.tilemap, game.player, toward(way), SIZE, pickaxe)

    first = smart.target(aim((1, 0)), digging=True)
    assert first is not None
    # Moving the mouse around does not change what is being dug.
    assert smart.target(aim((0, 1)), digging=True) == first
    assert smart.target(aim((-1, -1)), digging=True) == first
    game.tilemap.set(*first, AIR)
    nxt = smart.target(aim((-1, 0)), digging=True)
    assert nxt in NEXT_STEP[-1, 0]
    # Letting go starts afresh.
    assert smart.target(aim((1, 0)), digging=False) is not None
    assert smart.target(aim((1, 0)), digging=True) == smart.target(
        aim((1, 0)), digging=True
    )


def test_an_axe_does_not_tunnel(content: Content) -> None:
    """Only pickaxes and shovels carry on along a heading."""
    game = start(content)
    solid_mass(game, content)
    smart = SmartAim()
    axe = content.items["wooden_axe"]
    aim = Aim(game.tilemap, game.player, toward((1, 0)), SIZE, axe)
    assert smart.target(aim, digging=True) == smart.target(aim, digging=False)


def stone_left(game: Game) -> int:
    """Count the solid tiles of the stone mass.

    Returns:
        int: How many there are.

    """
    return sum(
        game.tilemap.get(x, y) != AIR
        for x in range(STONE_FROM, STONE_TO)
        for y in range(STONE_TOP, STONE_BOTTOM)
    )


def run_tunnel(
    content: Content,
    way: tuple[int, int],
    ticks: int,
    *,
    bob: bool = False,
) -> tuple[Game, int, float]:
    """Dig along a heading with the use button held, like Ctrl and left click.

    The mouse is held far off in the heading and the player holds the keys
    that way: left or right, and jump for the headings that go up, or all
    the way if `bob`.

    Returns:
        tuple[Game, int, float]: The game, how many blocks were dug out,
        and the highest the middle of the body got, in world pixels.

    """
    random.seed(0)
    game = start(content)
    solid_mass(game, content)
    held = content.items["iron_pickaxe"]
    game.inventory.slots[game.inventory.selected] = ItemStack(held)
    smart = SmartAim()
    before = stone_left(game)
    up = way[1] < 0 or bob
    highest = game.player.body.center[1]
    for _ in range(ticks):
        body = game.player.body
        mouse = (
            body.center[0] + way[0] * 8 * SIZE,
            body.center[1] + way[1] * 8 * SIZE,
        )
        aim = Aim(game.tilemap, game.player, mouse, SIZE, held)
        game.tick(
            TickInput(
                move_x=way[0],
                jump=up,
                jump_held=up,
                use=True,
                target=smart.target(aim, digging=True),
            )
        )
        highest = min(highest, game.player.body.center[1])
    return game, before - stone_left(game), highest


TUNNEL_TICKS = 700
MIN_DUG = 6
"""Blocks dug at least: straight up the shaft ends at the player's reach
from the top of a jump."""
MIN_WALKED = 4
"""Tiles the player must get along a tunnel, both ways along a diagonal."""
MIN_JUMPED = 1.5
"""Tiles a jump must lift the player up a shaft dug straight up."""
CLEAR_STEPS = 4
"""Steps of every tunnel that must be dug out for the whole body."""
START = ((0, HEAD), (0, FEET))
"""The tiles of the player's body before digging."""


@pytest.mark.parametrize("way", HEADINGS)
def test_the_player_tunnels_on_in_every_direction(
    content: Content, way: tuple[int, int]
) -> None:
    """Holding the button, the tunnel grows and the player follows it.

    Sideways the tunnel is as tall as the player, up and down as wide, and
    along a diagonal a staircase the player walks down or jumps up. Nothing
    off the tunnel is dug.
    """
    game, dug, highest = run_tunnel(content, way, TUNNEL_TICKS)
    assert dug >= MIN_DUG
    tunnel = Tunnel(way, START)
    for n in range(1, CLEAR_STEPS + 1):
        assert all(game.tilemap.get(*t) == AIR for t in tunnel.step(n)), n
    assert not dug_off(game, way)
    start_x, start_y = 0.5 * SIZE, (HEAD + FEET + 1) / 2 * SIZE
    cx, cy = game.player.body.center
    if way == (0, -1):
        assert (start_y - highest) / SIZE >= MIN_JUMPED
        return
    walked = [
        (now - then) / SIZE * step
        for now, then, step in ((cx, start_x, way[0]), (cy, start_y, way[1]))
        if step
    ]
    assert min(walked) >= MIN_WALKED


def dug_off(game: Game, way: tuple[int, int]) -> set[tuple[int, int]]:
    """Find the blocks of the stone mass dug out off a tunnel's line.

    Returns:
        set[tuple[int, int]]: Air in the mass outside the tunnel from the
        player's first place.

    """
    tunnel = Tunnel(way, START)
    path = set(START).union(*(tunnel.step(n) for n in range(1, STONE_BOTTOM)))
    return {
        (x, y)
        for x in range(STONE_FROM, STONE_TO)
        for y in range(STONE_TOP, STONE_BOTTOM)
        if game.tilemap.get(x, y) == AIR and (x, y) not in path
    }


@pytest.mark.parametrize("way", [(1, 0), (-1, 0)])
def test_the_tunnel_stays_straight_while_the_player_bobs(
    content: Content, way: tuple[int, int]
) -> None:
    """Jumping all the way does not move the tunnel's line up or down."""
    game, _dug, _highest = run_tunnel(content, way, TUNNEL_TICKS, bob=True)
    assert not dug_off(game, way)
    walked = (game.player.body.center[0] / SIZE - 0.5) * way[0]
    assert walked >= MIN_WALKED


def at_angle(game: Game, degrees: float) -> tuple[float, float]:
    """Make a mouse position far off at an angle from the player.

    Returns:
        tuple[float, float]: World pixels; 0 is right, 90 down.

    """
    cx, cy = game.player.body.center
    turn = math.radians(degrees)
    return (cx + 8 * SIZE * math.cos(turn), cy + 8 * SIZE * math.sin(turn))


def angle_of(way: tuple[int, int]) -> float:
    """Tell the angle of a heading.

    Returns:
        float: Degrees, 0 right and 90 down.

    """
    return math.degrees(math.atan2(way[1], way[0]))


def dig_at_angles(
    content: Content, angles: list[float]
) -> tuple[Game, list[tuple[int, int]]]:
    """Dig with the mouse at each angle in turn, a block each.

    Returns:
        tuple[Game, list[tuple[int, int]]]: The game and the blocks dug.

    """
    game = start(content)
    solid_mass(game, content)
    smart = SmartAim()
    pickaxe = content.items["iron_pickaxe"]
    dug: list[tuple[int, int]] = []
    for degrees in angles:
        aim = Aim(game.tilemap, game.player, at_angle(game, degrees), SIZE)
        tile = smart.target(replace(aim, held=pickaxe), digging=True)
        assert tile is not None
        dug.append(tile)
        game.tilemap.set(*tile, AIR)
    return game, dug


STRAIGHTS = [(1, 0), (0, 1), (-1, 0), (0, -1)]


@pytest.mark.parametrize("way", STRAIGHTS)
@pytest.mark.parametrize("off", [-20, -15, 15, 20])
def test_an_aim_a_little_off_straight_digs_straight(
    content: Content, way: tuple[int, int], off: float
) -> None:
    """15 to 20 degrees off left, right, up or down is still that way."""
    steps = len(NEXT_STEP[way])
    _game, dug = dig_at_angles(content, [angle_of(way) + off] * steps)
    assert set(dug) == NEXT_STEP[way]


WOBBLES = 4
"""Blocks dug with the mouse wobbling, as many as a shaft has in reach."""


@pytest.mark.parametrize("first", [-5, 5])
@pytest.mark.parametrize("edge", [25, 65, 115, 155, -25, -65, -115, -155])
def test_a_mouse_wobbling_on_an_edge_keeps_one_heading(
    content: Content, edge: float, first: float
) -> None:
    """The tunnel goes on the way the first aim gave.

    The mouse goes five degrees either side of the edge of two headings,
    in turn.
    """
    angles = [edge + first * (-1) ** n for n in range(WOBBLES)]
    game, _dug = dig_at_angles(content, angles)
    aim = Aim(game.tilemap, game.player, at_angle(game, edge + first), SIZE)
    way = heading(aim)
    assert way is not None
    assert not dug_off(game, way)


def test_the_heading_turns_once_clearly_past_the_edge(
    content: Content,
) -> None:
    """Ten degrees past the edge of the heading held, it turns."""
    game = start(content)

    def way_at(degrees: float, held: tuple[int, int] | None = None) -> object:
        aim = Aim(game.tilemap, game.player, at_angle(game, degrees), SIZE)
        return heading(aim, held)

    assert way_at(24) == (1, 0)
    assert way_at(26) == (1, 1)
    assert way_at(34, (1, 0)) == (1, 0)
    assert way_at(36, (1, 0)) == (1, 1)
    assert way_at(16, (1, 1)) == (1, 1)
    assert way_at(14, (1, 1)) == (1, 0)
    assert way_at(180, (1, 0)) == (-1, 0)


def test_a_diagonal_up_is_a_staircase_of_one_block_steps() -> None:
    """A diagonal up climbs one block a column.

    Each column is one taller than the body, so a jump takes the player up
    a step and under the roof.
    """
    tunnel = Tunnel((1, -1), START)
    assert tunnel.step(1) == {(1, HEAD - 1), (1, HEAD), (1, FEET)}
    assert tunnel.step(2) == {(2, HEAD - 2), (2, HEAD - 1), (2, FEET - 1)}
    assert Tunnel((0, -1), START).step(3) == {(0, HEAD - 3), (0, FEET - 3)}
    assert Tunnel((-1, 0), START).step(3) == {(-3, HEAD), (-3, FEET)}


def test_the_mouse_near_the_player_digs_the_block_under_it(
    content: Content,
) -> None:
    """Precise aiming stays with the mouse near the player.

    Near, the first block is the one the mouse is on; far off, the one the
    tunnel needs first.
    """
    game = start(content)
    solid_mass(game, content)
    pickaxe = content.items["iron_pickaxe"]
    near = Aim(game.tilemap, game.player, middle((1, FEET)), SIZE, pickaxe)
    assert SmartAim().target(near, digging=True) == pick(near) == (1, FEET)
    far = Aim(game.tilemap, game.player, toward((1, 0)), SIZE, pickaxe)
    assert SmartAim().target(far, digging=True) == tunnel_pick(far)
