# Copyright (c) 2026 Schunche
"""Random mouse and keyboard input on the real play scene.

The server runs inside the game, or apart over a loopback connection. See
`tests/ui_fuzz.py` for what is checked after every step. Skipped without a
display.
"""

from __future__ import annotations

import math
import os
from dataclasses import replace
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.game.config import GameMode
from sch5n.game.inventory import ItemStack
from sch5n.game.session import GameSetup
from sch5n.server.server import Server
from tests.test_server import connect_tcp
from tests.test_session import flat_world
from tests.ui_fuzz import SETTLE, Fuzzer, run, totals
from tests.ui_rig import Rig, open_app

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App

WARMUP = 20
STEPS = int(os.environ.get("SCH5N_FUZZ_STEPS", "150"))
"""Steps of each run; set the variable for a longer one by hand."""
FIRST_SEED = int(os.environ.get("SCH5N_FUZZ_SEED", "1"))
SEEDS = tuple(range(FIRST_SEED, FIRST_SEED + 3))
SCREENS = 4
"""How much the later runs favour the map, books, menus and chat."""


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window.

    Yields:
        App: The application.

    """
    try:
        application = open_app(tmp_path_factory.mktemp("user"))
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.fixture(scope="module")
def touch_app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with the touch controls on.

    Yields:
        App: The application, where the mouse stands in for a finger.

    """
    try:
        application = open_app(tmp_path_factory.mktemp("user"), touch=True)
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


def local_game(app: App, mode: GameMode) -> PlayScene:
    """Start a single player game of a mode.

    Returns:
        PlayScene: The scene, active, with its server inside.

    """
    app.options = replace(app.options, game_mode=mode)
    try:
        play = PlayScene.singleplayer(app)
    finally:
        app.options = replace(app.options, game_mode=GameMode.SURVIVAL)
    app.scene = play
    play.on_enter()
    return play


@pytest.mark.parametrize(
    ("seed", "mode", "weight"),
    [
        (SEEDS[0], GameMode.SURVIVAL, 1),
        (SEEDS[1], GameMode.SURVIVAL, SCREENS),
        (SEEDS[2], GameMode.CREATIVE, SCREENS),
    ],
)
def test_random_input_on_a_local_game_breaks_nothing(
    app: App, seed: int, mode: GameMode, weight: int
) -> None:
    """Inventory, chests, crafting, maps and menus survive a random player."""
    play = local_game(app, mode)
    rig = Rig(app)
    play.mouse.clock = lambda: rig.now
    rig.frames(WARMUP)
    server = play.server
    assert server is not None
    try:
        problems = run(
            rig, play, server, seed=seed, steps=STEPS, screens_weight=weight
        )
        assert not problems, "\n".join(problems)
    finally:
        rig.hold_modifiers(0)
        app.scene = play
        play.leave(save=False)


@pytest.mark.parametrize(
    ("seed", "mode"),
    [(SEEDS[0], GameMode.SURVIVAL), (SEEDS[1], GameMode.CREATIVE)],
)
def test_random_touch_input_breaks_nothing(
    touch_app: App, seed: int, mode: GameMode
) -> None:
    """The same with the touch controls on and the mouse a finger."""
    app = touch_app
    play = local_game(app, mode)
    rig = Rig(app)
    play.mouse.clock = lambda: rig.now
    rig.frames(WARMUP)
    server = play.server
    assert server is not None
    try:
        problems = run(
            rig, play, server, seed=seed, steps=STEPS, screens_weight=SCREENS
        )
        assert not problems, "\n".join(problems)
    finally:
        rig.hold_modifiers(0)
        app.scene = play
        play.leave(save=False)


def test_random_input_over_a_connection_breaks_nothing(app: App) -> None:
    """The same, with the server on the other end of a socket."""
    server = Server(
        app.content,
        flat_world(app.content),
        GameSetup(seed=1, spawn=(0, 0)),
        name="fuzz",
    )
    server.listen("127.0.0.1", 0, announce=False)
    session = connect_tcp(server, app.content, "fuzzer")
    play = PlayScene(app, session)
    app.scene = play
    play.on_enter()
    rig = Rig(app, server)
    play.mouse.clock = lambda: rig.now
    rig.frames(WARMUP)
    try:
        problems = run(
            rig,
            play,
            server,
            seed=SEEDS[0],
            steps=STEPS,
            screens_weight=SCREENS,
        )
        assert not problems, "\n".join(problems)
    finally:
        rig.hold_modifiers(0)
        app.scene = play
        play.leave(save=False)
        server.close()


def test_a_trash_can_in_the_ledger_is_the_block_the_input_broke(
    app: App,
) -> None:
    """Creative breaks a block at once, and its drop is the only new item.

    Creative hands out no trash can; the trash slot holds nothing.
    """
    play = local_game(app, GameMode.CREATIVE)
    rig = Rig(app)
    rig.frames(WARMUP)
    server = play.server
    assert server is not None
    fuzzer = Fuzzer(rig, play, server, 1)
    rig.frames(4)
    try:
        before = totals(server)[0]
        assert before["trash_can"] == 0
        can_block = app.content.blocks.id_of("trash_can")
        can = next(
            tile for tile, block in fuzzer.placed.items() if block == can_block
        )
        pos = fuzzer.screen_of(can)
        rig.move(pos)
        rig.button(0, down=True, pos=pos)
        rig.frames(5)
        rig.button(0, down=False, pos=pos)
        rig.frames(10)
        assert totals(server)[0]["trash_can"] == 1
        assert fuzzer.problems == []
        fuzzer._mend_stations()  # ruff: ignore[private-member-access]
        assert fuzzer.rebase
        assert server.game.tilemap.get(*can) == fuzzer.placed[can]
    finally:
        rig.hold_modifiers(0)
        app.scene = play
        play.leave(save=False)


def test_a_blow_landing_after_the_button_is_up_is_no_mystery(app: App) -> None:
    """A tool lands its blow some ticks after the swing: the ledger waits.

    The fuzzer found "items changed without a cause" when the dirt of a
    block broken by a swing arrived a few steps after the click that began
    it. Nothing was wrong with the click, which was on the world and not
    on a panel.
    """
    play = local_game(app, GameMode.CREATIVE)
    rig = Rig(app)
    rig.frames(WARMUP)
    server = play.server
    assert server is not None
    fuzzer = Fuzzer(rig, play, server, 1)
    rig.frames(4)
    try:
        player = fuzzer.player
        size = play.tile_size
        column = math.floor(player.body.center[0] / size)
        row = math.floor((player.body.y + player.body.h + 1) / size) - 1
        tile = (column - 1, row)
        dirt = app.content.blocks.id_of("dirt")
        server.game.tilemap.set(*tile, dirt)
        inventory = player.inventory
        inventory.slots[inventory.selected] = ItemStack(
            app.content.items["stone_pickaxe"]
        )
        rig.frames(SETTLE)
        fuzzer._check_items()  # ruff: ignore[private-member-access]
        pos = fuzzer.screen_of(tile)
        rig.move(pos)
        rig.button(0, down=True, pos=pos)
        rig.frame()
        # The step ends with the swing still on its way down.
        fuzzer._check_items()  # ruff: ignore[private-member-access]
        rig.button(0, down=False, pos=pos)
        assert player.swing is not None
        rig.frames(30)
        assert server.game.tilemap.get(*tile) != dirt
        fuzzer._check_items()  # ruff: ignore[private-member-access]
        assert fuzzer.problems == []
    finally:
        rig.hold_modifiers(0)
        app.scene = play
        play.leave(save=False)
