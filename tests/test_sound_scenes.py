# Copyright (c) 2026 Schunche
"""Sounds in the playing scene: crafting, the unbreakable, weather, caves."""

from __future__ import annotations

from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.keybinds import Action
from sch5n.client.scenes.loading import SHOW_AFTER, LoadingScene
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.newworld import NewWorldScene
from sch5n.client.scenes.play import HOTBAR_GAP, PlayScene
from sch5n.client.scenes.settings import (
    Option,
    OptionRow,
    Page,
    SettingsScene,
)
from sch5n.client.scenes.worlds import WorldsScene
from sch5n.client.soundscape import (
    CAVE_FULL,
    THUD_GAP,
    craft_sound,
)
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    WindowError,
)
from sch5n.game.ambient import COVER_REACH
from sch5n.game.inventory import ItemStack
from tests.test_render import click, show_row
from tests.test_smart_cursor import screen_of

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sch5n.game.content import RecipeSpec

WARMUP_TICKS = 30
SETTLE = 400
"""Ticks that let an ambience bed settle at its level."""
SEEN = 0.05
"""Level under which a bed counts as silent."""
HEARD = 0.1
"""Level over which a bed counts as audible."""
HALF = 0.5
WALK_TICKS = 120
MOST_THUDS = 3
TWO_TICKS = 2
QUARTER = 25
STATIONS = {
    "smithy": "clang",
    "loom": "clack",
    "alembic": "brew",
    "cooking_pot": "simmer",
    "mason_table": "chisel",
    "bench": "craft",
}
"""Every station and what crafting there sounds like."""
STATION_BLOCKS = {"bench": "crafting_bench"}
"""Stations whose block is not named like them."""
CAVE_ROWS = 4
"""Height of the hollow dug for the cave test."""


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


def warmed(app: App) -> PlayScene:
    """Start a game and let it settle.

    Returns:
        PlayScene: The scene.

    """
    play = PlayScene.singleplayer(app)
    for _ in range(WARMUP_TICKS):
        play.tick()
    return play


def stock(app: App, play: PlayScene, recipe: RecipeSpec) -> None:
    """Fill the crafting grid of the player for a recipe."""
    assert play.server is not None
    inventory = play.server.game.players[play.world.local_id].inventory
    side = inventory.crafting_side
    inventory.crafting[:] = [None] * len(inventory.crafting)
    if recipe.pattern:
        for y, row in enumerate(recipe.pattern):
            for x, symbol in enumerate(row):
                if symbol != " ":
                    name = recipe.choices(symbol)[0]
                    inventory.crafting[y * side + x] = ItemStack(
                        app.content.items[name]
                    )
    else:
        for index, name in enumerate(recipe.ingredients):
            inventory.crafting[index] = ItemStack(app.content.items[name])


def test_each_station_has_its_own_crafting_sound(app: App) -> None:
    """Crafting makes the sound of the station it is done at.

    A smithy, loom, alembic, pot, mason's table and bench each differ.
    """
    play = warmed(app)
    server = play.server
    assert server is not None
    player = server.game.players[play.world.local_id]
    size = app.content.game.tile_size
    column = int(player.body.center[0] // size)
    row = int((player.body.y + player.body.h) // size) - 1
    spots = [-3, -2, -1, 1, 2, 3]
    for spot, station in zip(spots, STATIONS, strict=True):
        name = STATION_BLOCKS.get(station, station)
        server.game.tilemap.set(
            column + spot, row, app.content.blocks.id_of(name)
        )
    play.inventory_open = True
    for _ in range(4):
        play.tick()
    play.render()
    assert set(STATIONS) <= set(play.world.inventory.stations)
    for station, expected in STATIONS.items():
        assert craft_sound(station) == expected
        recipe = next(r for r in app.content.recipes if r.station == station)
        stock(app, play, recipe)
        for _ in range(3):
            play.tick()
        play.render()
        app.audio.played.clear()
        at = play.crafting_layout.result_rect.center
        for action in (keys.PRESS, keys.RELEASE):
            play.on_event(
                MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, action, 0, at)
            )
        assert expected in app.audio.played, station
        for _ in range(3):  # the server makes it, and the cursor is emptied
            play.tick()
        server.game.players[play.world.local_id].inventory.cursor = None
    play.leave(save=False)


def test_hitting_the_unbreakable_floor_thuds_dully(app: App) -> None:
    """A blow on deep basalt knocks, but not twice at once; stone does not."""
    play = warmed(app)
    server = play.server
    assert server is not None
    player = server.game.players[play.world.local_id]
    size = app.content.game.tile_size
    column = int(player.body.center[0] // size)
    row = int(player.body.center[1] // size)
    basalt = (column + 1, row)
    stone = (column - 1, row)
    server.game.tilemap.set(*basalt, app.content.blocks.id_of("deep_basalt"))
    server.game.tilemap.set(*stone, app.content.blocks.id_of("stone"))
    for _ in range(3):
        play.tick()
    app.audio.played.clear()
    ears = play.soundscape
    assert ears.blow_on_the_unbreakable(play.world, basalt, app.settings)
    assert list(app.audio.played) == ["thud"]
    assert not ears.blow_on_the_unbreakable(play.world, basalt, app.settings)
    for _ in range(THUD_GAP):
        play.tick()
    assert not ears.blow_on_the_unbreakable(play.world, stone, app.settings)
    far = (column + 40, row)
    assert not ears.blow_on_the_unbreakable(play.world, far, app.settings)
    assert ears.blow_on_the_unbreakable(play.world, basalt, app.settings)
    play.leave(save=False)


def test_holding_the_mouse_on_basalt_thuds_while_digging(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The scene turns the player's own aim into the knock."""
    play = warmed(app)
    server = play.server
    assert server is not None
    player = server.game.players[play.world.local_id]
    size = app.content.game.tile_size
    tile = (
        int(player.body.center[0] // size) + 1,
        int(player.body.center[1] // size),
    )
    server.game.tilemap.set(*tile, app.content.blocks.id_of("deep_basalt"))
    for _ in range(3):
        play.tick()
    pos = screen_of(play, tile)
    monkeypatch.setattr(type(app.window), "mouse_pos", property(lambda _: pos))
    monkeypatch.setattr(
        app.window,
        "is_mouse_down",
        lambda button: button == keys.MOUSE_BUTTON_LEFT,
    )
    app.audio.played.clear()
    for _ in range(THUD_GAP * 2):
        play.tick()
    assert app.audio.played.count("thud") >= 1
    assert app.audio.played.count("thud") <= MOST_THUDS  # not every tick
    play.leave(save=False)


def test_a_finished_loading_screen_chimes(app: App) -> None:
    """The chime is for a screen that was seen, not a flash of one."""
    menu = MainMenu(app)
    new_world = NewWorldScene(app, WorldsScene(app, back=menu), menu)
    new_world.world_name.text = ""
    for char in "Chime":
        new_world.on_event(CharEvent(char))
    new_world.on_event(KeyEvent(keys.KEY_ENTER, keys.PRESS, 0))
    screen = app.pending_scene
    assert isinstance(screen, LoadingScene)
    assert screen.job.task.wait(60)
    screen.started -= SHOW_AFTER * 10  # it has been on screen a while
    assert screen.shown
    app.audio.played.clear()
    screen.tick()
    assert "ready" in app.audio.played
    play = app.pending_scene
    assert isinstance(play, PlayScene)
    play.leave(save=False)


def test_a_quick_load_is_quiet(app: App) -> None:
    """A screen that finished before it was drawn makes no sound."""
    menu = MainMenu(app)
    new_world = NewWorldScene(app, WorldsScene(app, back=menu), menu)
    new_world.world_name.text = ""
    for char in "Quiet":
        new_world.on_event(CharEvent(char))
    new_world.on_event(KeyEvent(keys.KEY_ENTER, keys.PRESS, 0))
    screen = app.pending_scene
    assert isinstance(screen, LoadingScene)
    assert screen.job.task.wait(60)
    screen.started += 100.0  # drawn from the future: never yet
    assert not screen.shown
    app.audio.played.clear()
    screen.tick()
    assert "ready" not in app.audio.played
    play = app.pending_scene
    assert isinstance(play, PlayScene)
    play.leave(save=False)


def open_sky(play: PlayScene, *, roof: bool) -> None:
    """Clear the way to the sky over the player, and maybe roof it over."""
    server = play.server
    assert server is not None
    player = server.game.players[play.world.local_id]
    size = play.app.content.game.tile_size
    column = int(player.body.center[0] // size)
    row = int(player.body.y // size)
    for y in range(row - COVER_REACH, row):
        server.game.tilemap.set(column, y, 0)
    if roof:
        stone = play.app.content.blocks.id_of("stone")
        server.game.tilemap.set(column, row - 3, stone)


def blow_wind(play: PlayScene, strength: float) -> None:
    """Make the server's wind blow at a strength and keep it there."""
    assert play.server is not None
    wind = play.server.game.ambience.wind
    wind.prevailing = wind.strength = wind.target = strength


def test_rain_and_wind_follow_the_roof_over_the_player(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rain hisses in the open and drums on a roof, where wind is hushed."""
    play = warmed(app)
    server = play.server
    assert server is not None
    monkeypatch.setattr(play.renderer, "snowing_here", lambda *_: False)
    server.game.sky.set("rain", server.game.clock, app.tick_rate)
    open_sky(play, roof=False)
    blow_wind(play, 1.2)
    for _ in range(SETTLE):
        blow_wind(play, 1.2)
        play.tick()
    beds = dict(app.audio.beds)
    assert beds["rain_open"] > HEARD
    assert beds["rain_roof"] < SEEN
    assert beds["wind"] > HEARD
    assert beds["rumble"] < SEEN
    open_sky(play, roof=True)
    for _ in range(SETTLE):
        blow_wind(play, 1.2)
        play.tick()
    roofed = dict(app.audio.beds)
    assert roofed["rain_roof"] > HEARD
    assert roofed["rain_open"] < SEEN
    assert roofed["wind"] < beds["wind"] * HALF
    play.leave(save=False)
    assert not any(app.audio.beds.values())


def test_a_calm_dry_day_has_no_weather_beds(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without rain or wind the open air is quiet but for the odd bird."""
    play = warmed(app)
    server = play.server
    assert server is not None
    monkeypatch.setattr(play.renderer, "snowing_here", lambda *_: False)
    server.game.sky.set("clear", server.game.clock, app.tick_rate)
    open_sky(play, roof=False)
    for _ in range(SETTLE):
        blow_wind(play, 0.0)
        play.tick()
    assert all(level < SEEN for level in app.audio.beds.values())
    play.leave(save=False)


def test_deep_underground_there_is_only_a_rumble(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Below ground the wind and rain fade out and a rumble comes in."""
    play = warmed(app)
    server = play.server
    assert server is not None
    monkeypatch.setattr(play.renderer, "snowing_here", lambda *_: False)
    server.game.sky.set("rain", server.game.clock, app.tick_rate)
    blow_wind(play, 1.2)
    player = server.game.players[play.world.local_id]
    size = app.content.game.tile_size
    column = int(player.body.center[0] // size)
    floor = int(play.world.surface // size) + int(CAVE_FULL) + 6
    stone = app.content.blocks.id_of("stone")
    for x in range(column - 3, column + 4):
        for y in range(floor - CAVE_ROWS, floor):
            server.game.tilemap.set(x, y, 0)
        server.game.tilemap.set(x, floor, stone)
    player.body.x = column * size
    player.body.y = floor * size - player.body.h
    player.body.vx = player.body.vy = 0.0
    player.reset_fall()  # being put there is no fall
    for _ in range(SETTLE):
        blow_wind(play, 1.2)
        play.tick()
    beds = dict(app.audio.beds)
    assert beds["rumble"] > HEARD
    assert beds["wind"] < SEEN
    assert beds["rain_open"] < SEEN
    assert beds["rain_roof"] < SEEN
    play.leave(save=False)


def test_the_audio_page_has_an_ambience_slider(app: App) -> None:
    """Master, music, effects and ambience each have a slider."""
    settings = SettingsScene(app, back=MainMenu(app), page=Page.AUDIO)
    index = show_row(settings, OptionRow(Option.AMBIENCE_VOLUME))
    track = settings.slider_rect(index)
    settings.on_event(click((track.x + track.w * 0.25, track.center[1])))
    assert app.settings.ambience_volume == QUARTER
    assert app.settings.master_volume != QUARTER
    assert app.settings.music_volume != QUARTER
    assert app.settings.effects_volume != QUARTER
    reset = next(b for b in settings.buttons if b.id == "reset")
    settings.on_event(click(reset.rect.center))
    assert app.settings.ambience_volume == type(app.settings)().ambience_volume


def test_walking_makes_steps_and_standing_does_not(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The own player's footsteps come with walking, and only then."""
    play = warmed(app)
    app.audio.played.clear()
    for _ in range(WARMUP_TICKS):
        play.tick()
    assert not [n for n in app.audio.played if n.startswith("step_")]
    monkeypatch.setattr(
        app.window, "is_key_down", lambda key: key == keys.KEY_D
    )
    for _ in range(WALK_TICKS):
        play.tick()
    assert [n for n in app.audio.played if n.startswith("step_")]
    play.leave(save=False)


def test_a_hurt_and_a_death_both_cry_out(app: App) -> None:
    """Dying is heard as the hurt sound, not left in silence."""
    play = warmed(app)
    player = play.player
    assert player is not None
    app.audio.played.clear()
    player.vitals.health -= 1
    play._watch_deaths()  # ruff: ignore[private-member-access]
    assert list(app.audio.played) == ["hurt"]
    app.audio.played.clear()
    player.deaths += 1
    play._watch_deaths()  # ruff: ignore[private-member-access]
    assert list(app.audio.played) == ["hurt"]
    app.audio.played.clear()
    play._watch_deaths()  # ruff: ignore[private-member-access]
    assert not app.audio.played
    play.leave(save=False)


def settled(play: PlayScene, ticks: int = 2) -> None:
    """Let the game answer what was asked of it, and forget the sounds."""
    for _ in range(ticks):
        play.tick()
    play.app.audio.played.clear()


def test_the_inventory_clicks_open_and_shut(app: App) -> None:
    """Opening and closing the inventory gives the menus' soft click."""
    play = warmed(app)
    settled(play)
    play._on_action(Action.INVENTORY)  # ruff: ignore[private-member-access]
    assert list(app.audio.played) == ["ui_click"]
    play._on_action(Action.INVENTORY)  # ruff: ignore[private-member-access]
    assert list(app.audio.played) == ["ui_click", "ui_click"]
    play.leave(save=False)


def test_the_recipe_book_title_clicks_as_it_cycles_the_filter(
    app: App,
) -> None:
    """The filter on the book's title answers a click like the arrow does."""
    play = warmed(app)
    settled(play)
    play._on_action(Action.INVENTORY)  # ruff: ignore[private-member-access]
    play.book.open = True
    play.render()
    rect = play.book.rect
    heading = play.book.heading
    app.audio.played.clear()
    assert play._click_button_or_book(  # ruff: ignore[private-member-access]
        (rect.x + 4, rect.y + 4)
    )
    assert list(app.audio.played) == ["ui_click"]
    assert play.book.heading != heading
    play.leave(save=False)


def test_the_inventory_is_silent_at_zero_effects_volume(app: App) -> None:
    """The effects slider silences the inventory click."""
    play = warmed(app)
    settled(play)
    before = app.settings
    app.settings = before.model_copy(update={"effects_volume": 0})
    try:
        play._on_action(Action.INVENTORY)  # ruff: ignore[private-member-access]
        play._on_action(Action.INVENTORY)  # ruff: ignore[private-member-access]
        play._on_action(Action.HOTBAR_NEXT)  # ruff: ignore[private-member-access]
        settled(play)
    finally:
        app.settings = before
    assert not app.audio.played
    play.leave(save=False)


def test_the_world_map_takes_over_from_the_inventory_quietly(
    app: App,
) -> None:
    """Only the map's own sound plays when it shuts the inventory."""
    play = warmed(app)
    settled(play)
    play._on_action(Action.INVENTORY)  # ruff: ignore[private-member-access]
    app.audio.played.clear()
    play._on_action(Action.WORLD_MAP)  # ruff: ignore[private-member-access]
    assert list(app.audio.played) == ["map_open"]
    play.world_map.hide()
    play.leave(save=False)


def test_the_hotbar_ticks_when_the_player_changes_the_slot(app: App) -> None:
    """A number key or the wheel ticks; choosing the same slot does not."""
    play = warmed(app)
    selected = play.world.inventory.selected
    settled(play)
    play._on_action(Action.HOTBAR_1)  # ruff: ignore[private-member-access]
    play._on_action(Action.HOTBAR_2)  # ruff: ignore[private-member-access]
    settled(play, HOTBAR_GAP)
    play._on_action(Action.HOTBAR_3)  # ruff: ignore[private-member-access]
    for _ in range(HOTBAR_GAP + 2):
        play.tick()
    assert list(app.audio.played) == ["ui_hover"]
    app.audio.played.clear()
    play._on_action(Action.HOTBAR_3)  # ruff: ignore[private-member-access]
    for _ in range(HOTBAR_GAP + 2):
        play.tick()
    assert not app.audio.played
    assert play.world.inventory.selected != selected
    play.leave(save=False)


def test_a_wheel_spun_fast_does_not_chatter(app: App) -> None:
    """Many wheel steps within a few ticks make one tick sound."""
    play = warmed(app)
    settled(play)
    for _ in range(4):
        play._on_action(Action.HOTBAR_NEXT)  # ruff: ignore[private-member-access]
        play.tick()
    assert list(app.audio.played).count("ui_hover") == TWO_TICKS
    play.leave(save=False)


def test_a_slot_changed_by_the_world_is_silent(app: App) -> None:
    """Only the player's own choice ticks, not a selection set elsewhere."""
    play = warmed(app)
    settled(play, HOTBAR_GAP * 10)
    play.world.inventory.select(play.world.inventory.selected + 1)
    play._tick_hotbar()  # ruff: ignore[private-member-access]
    assert not app.audio.played
    play.leave(save=False)
