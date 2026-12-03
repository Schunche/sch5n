# Copyright (c) 2026 Schunche
"""What a new player meets in the first hour, played through the real client.

Skipped without a display.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.hints import DARK, PECKISH, RECIPES, RESPAWN, tip_text
from sch5n.client.scenes.play import PlayScene
from sch5n.client.window import WindowError
from sch5n.game.config import GameMode
from sch5n.game.inventory import ItemStack
from sch5n.game.vitals import WELL_FED
from tests.ui_rig import Rig, open_app

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.client.app import App

WARMUP = 20
SECONDS = 60


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window.

    Yields:
        App: The application.

    """
    try:
        application = open_app(tmp_path_factory.mktemp("first"))
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


@pytest.fixture
def rig(app: App) -> Iterator[Rig]:
    """Start a survival game and let it settle.

    Yields:
        Rig: The rig driving the game scene.

    """
    play = PlayScene.singleplayer(app)
    app.scene = play
    play.on_enter()
    rigging = Rig(app)
    rigging.frames(WARMUP)
    yield rigging
    app.scene = play
    play.leave(save=False)


def test_the_recipe_book_is_pointed_out_once_the_bag_was_opened(
    app: App, rig: Rig
) -> None:
    """The crafting arrow has no label, so the game tells what it opens."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    rig.tap_key(keys.KEY_TAB)
    rig.frames(2)
    assert play.inventory_open
    shown: list[str] = []
    for _ in range(SECONDS * app.tick_rate):
        play.tick()
        shown = [e.message.text for e in play.chat.entries]
        if tip_text(RECIPES) in shown:
            break
    assert tip_text(RECIPES) in shown
    assert RECIPES.key in play.hints.shown


def test_the_crafting_arrow_has_a_tooltip(rig: Rig) -> None:
    """The arrow that opens the recipe book says so under the mouse."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    assert play.arrow_tooltip((0.0, 0.0)) is None
    rig.tap_key(keys.KEY_TAB)
    rig.frames(2)
    assert play.inventory_open
    area = play._arrow_rect()  # ruff: ignore[private-member-access]
    tip = play.arrow_tooltip(area.center)
    assert tip is not None
    assert tip[0][0].text == "Recipe book"
    assert tip[1] == area
    # Moving over it draws the tooltip without trouble.
    rig.move(area.center)
    rig.frames(2)
    # In creative mode the arrow does nothing, so it says nothing.
    play.world.mode = GameMode.CREATIVE
    assert play.arrow_tooltip(area.center) is None


def test_an_empty_armor_slot_is_named_under_the_mouse(rig: Rig) -> None:
    """An empty armor slot says what it is for under the mouse."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    centre = play.armor_layout.slot_rect(0).center
    assert play.empty_armor_tooltip(centre) is None
    rig.tap_key(keys.KEY_TAB)
    rig.frames(2)
    tip = play.empty_armor_tooltip(centre)
    assert tip is not None
    assert tip[0][0].text == "Head slot"
    assert tip[1] == play.armor_layout.slot_rect(0)
    assert play.empty_armor_tooltip((0.0, 0.0)) is None
    rig.move(centre)
    rig.frames(2)


def test_the_trash_slots_are_named_under_the_mouse(rig: Rig) -> None:
    """In creative, a trash slot says what it does, with or without a stack."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    play.world.mode = GameMode.CREATIVE
    rig.tap_key(keys.KEY_TAB)
    rig.frames(2)
    main = play.trash.main
    assert main is not None
    centre = main.slot_rect(0).center
    tip = play.trash_tooltip(centre)
    assert tip is not None
    assert tip[0][0].text == "Trash"
    assert "Put a stack" in tip[0][1].text
    assert tip[1] == main.slot_rect(0)
    play.world.inventory.cursor = ItemStack(play.app.content.items["stick"], 1)
    tip = play.trash_tooltip(centre)
    assert tip is not None
    assert "Click to destroy" in tip[0][1].text
    assert play.trash_tooltip((0.0, 0.0)) is None
    rig.move(centre)
    rig.frames(2)


def _told(app: App, play: PlayScene, text: str) -> bool:
    """Run the game for a while; tell whether a tip with `text` showed.

    Returns:
        bool: Whether it did.

    """
    for _ in range(SECONDS * app.tick_rate):
        play.tick()
        if text in [e.message.text for e in play.chat.entries]:
            return True
    return False


def _go_down(app: App, play: PlayScene, rows: int) -> None:
    """Put the player on a stone ledge `rows` tiles below where it stands."""
    assert play.server is not None
    game = play.server.game
    player = game.players[play.world.local_id]
    size = play.tile_size
    player.body.y += rows * size
    player.reset_fall()
    column = int(player.body.center[0] // size)
    floor = int((player.body.y + player.body.h) // size)
    stone = app.content.blocks.id_of("stone")
    for x in range(column - 2, column + 3):
        game.tilemap.set(x, floor, stone)


def test_a_player_deep_down_without_light_is_told_about_torches(
    app: App, rig: Rig
) -> None:
    """The dark below ground is explained, until a torch is carried."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    # Down in the rock, where the light of the day does not reach.
    _go_down(app, play, 30)
    rig.frames(2)
    assert not _told(app, play, "no such tip")
    assert tip_text(DARK) in [e.message.text for e in play.chat.entries]
    assert DARK.key in play.hints.shown


def test_a_torch_in_the_bag_keeps_the_tip_about_the_dark_away(
    app: App, rig: Rig
) -> None:
    """Whoever carries a torch knows how to light the way already."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    assert play.server is not None
    player = play.server.game.players[play.world.local_id]
    player.inventory.add(ItemStack(app.content.items["torch"]))
    _go_down(app, play, 30)
    rig.frames(2)
    assert not _told(app, play, tip_text(DARK))


def test_the_death_screen_names_the_rally_point_without_a_bed(
    rig: Rig,
) -> None:
    """Dying where a rally banner stands says so, not "the start"."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    assert play.world.inventory.home is None
    lines = " ".join(text for text, _ in play._death_lines())  # ruff: ignore[private-member-access]
    assert "start" in lines
    play.world.rally = (1, 1)
    lines = " ".join(text for text, _ in play._death_lines())  # ruff: ignore[private-member-access]
    assert "rally point" in lines
    assert "start" not in lines


def test_hunger_that_stops_healing_brings_a_tip_about_food(
    app: App, rig: Rig
) -> None:
    """Without the tip a player would meet hunger with nothing to go on."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    assert play.server is not None
    assert not _told(app, play, tip_text(PECKISH))
    player = play.server.game.players[play.world.local_id]
    player.vitals.hunger = WELL_FED - 1
    assert _told(app, play, tip_text(PECKISH))
    assert PECKISH.key in play.hints.shown


def test_dying_with_a_bed_says_so_and_gives_no_tip_about_beds(
    app: App, rig: Rig
) -> None:
    """The death screen names the bed, not the start, once one is set."""
    play = rig.scene
    assert isinstance(play, PlayScene)
    assert play.server is not None
    game = play.server.game
    player = game.players[play.world.local_id]
    size = play.tile_size
    column = int(player.body.center[0] // size)
    row = int((player.body.y + player.body.h) // size) - 1
    spot = (column + 2, row)
    game.tilemap.set(*spot, app.content.blocks.id_of("bed"))
    game.sleep_in(player, spot)
    rig.frames(5)
    assert play.world.inventory.home == spot
    player.vitals.health = 0
    for _ in range(app.tick_rate):
        play.tick()
        if play.death_ticks:
            break
    assert play.death_ticks
    lines = " ".join(text for text, _ in play._death_lines())  # ruff: ignore[private-member-access]
    assert "bed" in lines
    assert "start" not in lines
    for _ in range(10 * app.tick_rate):
        play.tick()
    told = [e.message.text for e in play.chat.entries]
    assert tip_text(RESPAWN) not in told
