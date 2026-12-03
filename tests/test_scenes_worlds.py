# Copyright (c) 2026 Schunche
# ruff: file-ignore[private-member-access]
"""Singleplayer world list: labels, favorites, deleting, keys, drawing."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options
from sch5n.client.scenes.loading import LoadingScene
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.newworld import NewWorldScene
from sch5n.client.scenes.worlds import (
    WorldsScene,
    label_suffixes,
    last_played,
    world_details,
)
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    WindowError,
)
from sch5n.game.config import GameMode
from sch5n.world.save import SUFFIX, WorldInfo

if TYPE_CHECKING:
    from collections.abc import Iterator

MINUTE = 60
HOUR = 3600
DAY = 86400
REMAINING = 2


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


def add_world(directory: Path, name: str, **extra: object) -> Path:
    """Write a minimal world file.

    Returns:
        Path: The file.

    """
    directory.mkdir(parents=True, exist_ok=True)
    file = directory / f"{name}{SUFFIX}"
    file.write_text(json.dumps({"name": name, **extra}), encoding="utf-8")
    return file


@pytest.fixture
def screen(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> WorldsScene:
    """Show the screen over a folder of three worlds.

    Returns:
        WorldsScene: The screen.

    """
    monkeypatch.setattr(app, "worlds_dir", tmp_path)
    app.update_settings(player_name="Guest")
    now = time.time()
    for age, (name, extra) in enumerate([
        ("Alpha", {}),
        ("Beta", {"mode": "creative", "cheats": True}),
        ("Gamma", {"difficulty": "hard"}),
    ]):
        file = add_world(tmp_path, name, **extra)
        os.utime(file, (now - age * DAY, now - age * DAY))
    scene = WorldsScene(app, back=MainMenu(app))
    app.switch(scene)
    return scene


def click(pos: tuple[float, float]) -> MouseButtonEvent:
    """Create a left click.

    Returns:
        MouseButtonEvent: The event.

    """
    return MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.PRESS, 0, pos)


def press(key: int) -> KeyEvent:
    """Create a key press.

    Returns:
        KeyEvent: The event.

    """
    return KeyEvent(key, keys.PRESS, 0)


def button(scene: WorldsScene, button_id: str) -> tuple[float, float]:
    """Find the middle of a button of the screen.

    Returns:
        tuple[float, float]: Where to click.

    """
    every = scene.buttons + scene.world_buttons + scene.side_buttons
    return next(b for b in every if b.id == button_id).rect.center


def test_last_played_is_rough() -> None:
    """Units are days, hours and minutes, singular for one."""
    assert last_played(0, 10) == "just now"
    assert last_played(100, 0) == "just now"
    assert last_played(0, MINUTE) == "1 minute ago"
    assert last_played(0, 5 * MINUTE) == "5 minutes ago"
    assert last_played(0, HOUR) == "1 hour ago"
    assert last_played(0, 3 * DAY) == "3 days ago"


def test_labels_tell_mode_difficulty_and_cheats(screen: WorldsScene) -> None:
    """Survival and no cheats are left out; the time is dropped if tight."""
    labels = {
        w.name: b.label
        for w, b in zip(screen.worlds, screen.world_buttons, strict=True)
    }
    assert "Normal" in labels["Alpha"]
    assert "Creative" in labels["Beta"]
    assert "Cheats" in labels["Beta"]
    assert "Hard" in labels["Gamma"]
    assert "Survival" not in labels["Alpha"]
    info = WorldInfo("W" * 300, screen.worlds[0].path, time.time())
    tight = screen.world_label(info, time.time(), 200)
    assert "ago" not in tight
    assert "just now" not in tight
    assert info.mode is GameMode.SURVIVAL


def test_a_narrow_row_keeps_the_name_before_the_details(
    screen: WorldsScene,
) -> None:
    """The time, then the difficulty, then the rest go before the name does."""
    info = WorldInfo("Seaside", screen.worlds[0].path, time.time())
    wide = screen.world_label(info, time.time(), 400)
    assert wide.startswith("Seaside")
    assert "just now" in wide
    for row in range(120, 400, 10):
        label = screen.world_label(info, time.time(), row)
        # Never a bare "..." for a short name while it still fits.
        assert not label.startswith("..."), (row, label)
    narrow = screen.world_label(info, time.time(), 150)
    assert narrow.startswith("Seaside")
    assert "(" not in narrow


def test_the_usual_difficulty_goes_before_a_name_is_cut(
    screen: WorldsScene,
) -> None:
    """A name that fits without "Normal" is shown whole, cheats kept."""
    now = time.time()
    info = WorldInfo("Seaside world", screen.worlds[0].path, now, cheats=True)
    ui = screen.app.ui
    font = ui.font(ui.button.font_size)
    text = f"{info.name}  (Cheats)"
    row = screen.app.text.measure(text, font)[0] + 2 * ui.button_padding()
    assert screen.world_label(info, now, row + 1) == text


def test_a_long_name_is_cut_before_the_mode_and_cheats(
    screen: WorldsScene,
) -> None:
    """The name goes to an ellipsis first; the mode and cheats stay."""
    info = WorldInfo(
        "W" * 40,
        screen.worlds[0].path,
        time.time(),
        mode=GameMode.CREATIVE,
        cheats=True,
    )
    label = screen.world_label(info, time.time(), 330)
    assert label.startswith("WW")
    assert "..." in label or "\u2026" in label
    assert label.endswith("(Creative, Cheats)")


def test_a_tight_row_still_shows_the_mode_and_damage(
    screen: WorldsScene,
) -> None:
    """The time and the usual difficulty go first; mode and Damaged last."""
    now = time.time()
    path = screen.worlds[0].path
    creative = WorldInfo(
        "Playground", path, now, mode=GameMode.CREATIVE, cheats=True
    )
    damaged = WorldInfo("Broken", path, now, damaged=True)
    plain = WorldInfo("Plain", path, now)
    assert not label_suffixes(plain, now)[2]
    assert label_suffixes(creative, now)[2] == "  (Creative, Cheats)"
    assert label_suffixes(damaged, now)[4] == "  (Damaged)"
    for row in range(200, 400, 10):
        label = screen.world_label(damaged, now, row)
        assert "(Damaged" in label, (row, label)
        label = screen.world_label(creative, now, row)
        assert "(Creative" in label, (row, label)


def test_details_have_everything_the_row_drops() -> None:
    """The line under the list names mode, difficulty, cheats and time."""
    now = time.time()
    world = WorldInfo(
        "W",
        Path("w.world.json"),
        now - 3 * DAY,
        mode=GameMode.CREATIVE,
        cheats=True,
    )
    assert world_details(world, now) == "Creative, Normal, Cheats, 3 days ago"
    broken = WorldInfo("B", Path("b.world.json"), now, damaged=True)
    assert world_details(broken, now) == "Damaged, just now"


def test_the_line_under_the_list_describes_the_world_pointed_at(
    screen: WorldsScene,
) -> None:
    """Moving the focus onto a world shows its details until a message."""
    assert not screen._hint()
    screen.on_event(press(keys.KEY_DOWN))
    active = screen.focus.focused(screen._stops())
    assert active == "world:0"
    assert "Normal" in screen._hint()
    screen.on_event(press(keys.KEY_RIGHT))
    assert screen.focus.focused(screen._stops()) == "fav:0"
    assert "Normal" in screen._hint()
    screen.message = "Deleted X"
    screen.render()


def test_the_line_under_the_list_stays_while_the_pointer_is_on_its_buttons(
    screen: WorldsScene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Moving from a world onto its Fav or Delete keeps its details."""
    window = type(screen.app.window)
    for button_id in ("fav:1", "del:1"):
        at = button(screen, button_id)
        monkeypatch.setattr(
            window, "mouse_pos", property(lambda _, here=at: here)
        )
        assert screen._pointed_world() == 1
        assert "Cheats" in screen._hint()  # Beta


def test_the_line_under_the_list_names_a_world_the_row_cut(
    screen: WorldsScene,
) -> None:
    """The line has the whole name, not a cut one, for a name the row cut."""
    long = "Zoltan's Creative CASTLE of the North"
    add_world(screen.app.worlds_dir, long, mode="creative", cheats=True)
    screen._refresh()
    index = next(i for i, w in enumerate(screen.worlds) if w.name == long)
    screen._scroll(index)
    row = screen.world_buttons[index - screen.first]
    assert not row.label.startswith(long)
    screen.focus.follow(row.id, screen._stops())
    assert screen._hint().startswith(f"{long}: Creative")


def test_deleting_asks_for_the_world_by_name(screen: WorldsScene) -> None:
    """The first click on Delete asks, naming the world; Escape drops it."""
    name = screen.worlds[0].name
    screen.on_event(click(button(screen, "del:0")))
    assert screen.message == f"Delete {name} for good?"
    screen.on_event(press(keys.KEY_ESCAPE))
    assert not screen.message


def test_home_end_and_pages_move_through_a_long_list(
    screen: WorldsScene,
) -> None:
    """With the focus on a world, the keys jump and the list follows."""
    for number in range(30):
        add_world(screen.app.worlds_dir, f"Filler {number:02d}")
    screen._refresh()
    total = len(screen.worlds)
    screen.on_event(press(keys.KEY_DOWN))
    assert screen.focus.focused(screen._stops()) == "world:0"
    screen.on_event(press(keys.KEY_END))
    assert screen.focus.focused(screen._stops()) == f"world:{total - 1}"
    assert screen.first == total - screen.capacity
    screen.on_event(press(keys.KEY_HOME))
    assert screen.focus.focused(screen._stops()) == "world:0"
    assert screen.first == 0
    screen.on_event(press(keys.KEY_PAGE_DOWN))
    assert screen.focus.focused(screen._stops()) == f"world:{screen.capacity}"
    screen.on_event(press(keys.KEY_PAGE_UP))
    assert screen.focus.focused(screen._stops()) == "world:0"


def test_favorite_toggles_and_blocks_deleting(screen: WorldsScene) -> None:
    """A favorite goes on top, and cannot be deleted until unpinned."""
    last = screen.worlds[-1].name
    screen.on_event(click(button(screen, "fav:2")))
    assert screen.worlds[0].name == last
    assert screen.worlds[0].favorite
    screen.on_event(click(button(screen, "del:0")))
    assert screen.message == f"Unfavorite {last} before deleting it"
    assert screen.confirming is None
    screen.on_event(click(button(screen, "fav:0")))
    assert not screen.worlds[0].favorite or screen.worlds[0].name != last


def test_delete_needs_a_second_click(screen: WorldsScene) -> None:
    """The first click asks, another elsewhere or Escape forgets."""
    name = screen.worlds[0].name
    screen.on_event(click(button(screen, "del:0")))
    assert screen.confirming == 0
    assert next(b for b in screen.side_buttons if b.id == "del:0").label == (
        "Sure?"
    )
    screen.on_event(press(keys.KEY_ESCAPE))
    assert screen.confirming is None
    assert screen.app.pending_scene is screen
    screen.on_event(click(button(screen, "del:0")))
    screen.on_event(click((-9, -9)))
    assert screen.confirming is None
    screen.on_event(click(button(screen, "del:0")))
    screen.on_event(click(button(screen, "del:0")))
    assert screen.message == f"Deleted {name}"
    assert name not in [w.name for w in screen.worlds]
    assert len(screen.worlds) == REMAINING


def test_delete_failure_is_reported(
    screen: WorldsScene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A world that cannot be removed says why."""

    def refuse(_path: Path) -> None:
        msg = "locked"
        raise PermissionError(msg)

    monkeypatch.setattr("sch5n.client.scenes.worlds.delete_world", refuse)
    screen.delete(0)
    screen.delete(0)
    assert screen.message.startswith("Could not delete")
    assert "locked" in screen.message


def test_messages_cut_a_long_world_name(screen: WorldsScene) -> None:
    """The message line is one line: a long name is cut, the news is kept."""
    long = "L" * 40
    add_world(screen.app.worlds_dir, long)
    screen._refresh()
    index = next(i for i, w in enumerate(screen.worlds) if w.name == long)
    screen._scroll(index)
    screen.on_event(click(button(screen, f"del:{index}")))
    screen.on_event(click(button(screen, f"del:{index}")))
    assert screen.message.startswith("Deleted LLL")
    assert screen.message.endswith("...")
    assert len(screen.message) < len("Deleted ") + len(long)


def test_a_name_in_use_is_refused_until_it_is_edited(
    app: App, screen: WorldsScene
) -> None:
    """The refusal goes once the name is typed into."""
    menu = MainMenu(app)
    form = NewWorldScene(app, screen, menu)
    form.world_name.text = "Alpha"
    form.create()
    assert "already exists" in form.message
    form.on_event(CharEvent("x"))
    assert not form.message
    assert form.world_name.text == "Alphax"


def test_a_name_with_the_same_file_says_which_world_it_clashes_with(
    app: App, screen: WorldsScene
) -> None:
    """Names that differ only in dropped characters share a file."""
    form = NewWorldScene(app, screen, MainMenu(app))
    form.world_name.text = "Alpha!"
    form.create()
    assert "similar" in form.message
    assert "'Alpha'" in form.message


def test_the_seed_label_says_random_only_while_it_is_empty(
    app: App, screen: WorldsScene
) -> None:
    """A typed seed is not random: its label drops the note."""
    form = NewWorldScene(app, screen, MainMenu(app))
    form.render()
    assert form.seed_field.label == "Seed (random)"
    form.seed_field.text = "42"
    form.render()
    assert form.seed_field.label == "Seed"


def test_the_seed_label_says_the_start_map_ignores_the_seed(
    app: App, screen: WorldsScene
) -> None:
    """A seed does nothing for the start map: the label says so."""
    form = NewWorldScene(app, screen, MainMenu(app))
    form._act("terrain")
    assert not form.generated
    form.seed_field.text = "42"
    form.render()
    assert "start map" in form.seed_field.label
    form._act("terrain")
    form.render()
    assert form.seed_field.label == "Seed"


def test_every_choice_of_the_new_world_form_explains_itself(
    app: App, screen: WorldsScene
) -> None:
    """Each choice has a hint that follows its value, in both languages."""
    form = NewWorldScene(app, screen, MainMenu(app))
    for choice in ("terrain", "mode", "difficulty", "cheats"):
        before = form._hint(choice)
        assert before
        form._act(choice)
        assert form._hint(choice) != before
    assert not form._hint("create")
    assert not form._hint(None)
    form.render()


def test_name_is_required(screen: WorldsScene) -> None:
    """Without a name, neither New world nor a world opens."""
    screen.player_name.text = "  "
    screen.on_event(click(button(screen, "new")))
    assert screen.message == "Type your name first"
    assert screen.app.pending_scene is screen
    screen.play(screen.worlds[0])
    assert screen.app.pending_scene is screen
    screen.on_event(press(keys.KEY_ENTER))
    assert screen.app.pending_scene is screen
    screen.on_event(CharEvent("G"))
    assert not screen.message


def test_name_is_saved_and_new_world_opens(
    app: App, screen: WorldsScene
) -> None:
    """The typed name is cleaned, saved, and New world is shown."""
    screen.player_name.text = "  Some   One "
    screen.on_event(click(button(screen, "new")))
    assert app.settings.player_name == "Some One"
    assert isinstance(app.pending_scene, NewWorldScene)


def test_play_starts_loading(app: App, screen: WorldsScene) -> None:
    """Clicking a world loads it behind a loading screen."""
    screen.on_event(click(button(screen, "world:0")))
    assert isinstance(app.pending_scene, LoadingScene)


def test_keys_and_typing(app: App, screen: WorldsScene) -> None:
    """Typing edits the name; Escape without a question leaves."""
    screen.player_name.text = ""
    screen.on_event(CharEvent("Z"))
    assert screen.player_name.text == "Z"
    screen.on_event(press(keys.KEY_BACKSPACE))
    assert not screen.player_name.text
    screen.on_event(KeyEvent(keys.KEY_ESCAPE, keys.RELEASE, 0))
    assert app.pending_scene is screen
    assert screen.text_field is screen.player_name.rect
    screen.on_event(click(screen.player_name.rect.center))
    assert screen.focused is screen.player_name
    screen.on_event(click((-9, -9)))
    screen.on_event(MouseButtonEvent(keys.MOUSE_BUTTON_RIGHT, 1, 0, (0, 0)))
    screen.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is screen.back


def test_back_button_and_tick(app: App, screen: WorldsScene) -> None:
    """Back leaves; ticking counts."""
    screen.tick()
    assert screen.ticks == 1
    screen.on_event(click(button(screen, "back")))
    assert app.pending_scene is screen.back


def test_drawing_with_hearts_messages_and_no_worlds(
    app: App, screen: WorldsScene, tmp_path: Path
) -> None:
    """Favorites get hearts; an empty list says so."""
    screen.toggle_favorite(screen.worlds[0])
    screen.message = "Hello"
    screen.render()
    app.batch.flush()
    for world in screen.worlds:
        world.path.unlink()
    (tmp_path / "favorites.json").unlink()
    screen.notify("Gone")
    screen._refresh(keep_message=True)
    assert not screen.world_buttons
    assert screen.message == "Gone"
    screen.render()
    app.batch.flush()


@pytest.mark.parametrize("size", [(800, 600), (640, 480), (1280, 720)])
def test_the_message_has_its_own_room_under_the_last_world(
    app: App, screen: WorldsScene, size: tuple[int, int]
) -> None:
    """A pixel font that cannot shrink with the panel still has room."""
    before = app.window.size
    app.window.set_size(size)
    app._update_viewport()
    try:
        screen.layout()
        last = max(b.rect.bottom for b in screen.world_buttons)
        top = screen.panel.bottom - screen._message_room()
        assert last <= top + 1
    finally:
        app.window.set_size(before)
        app._update_viewport()


@pytest.mark.parametrize("size", [(800, 600), (1280, 720)])
def test_the_new_world_hint_has_room_under_the_choices(
    app: App, screen: WorldsScene, size: tuple[int, int]
) -> None:
    """The hint's lines start under the last choice, not over it."""
    before = app.window.size
    app.window.set_size(size)
    app._update_viewport()
    try:
        form = NewWorldScene(app, screen, screen.back)
        form.update_layout()
        choices = [b for b in form.buttons if b.id not in {"create", "back"}]
        lines = form._message_lines * app.ui.font(14)
        top = form.panel.bottom - form.bottom_padding - lines
        assert top >= max(b.rect.bottom for b in choices)
    finally:
        app.window.set_size(before)
        app._update_viewport()


def test_favorite_that_cannot_be_saved_says_so(
    screen: WorldsScene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read-only worlds folder is a message, not a crash."""

    def refuse(_path: Path, **_options: bool) -> bool:
        msg = "read-only"
        raise PermissionError(msg)

    monkeypatch.setattr("sch5n.client.scenes.worlds.set_favorite", refuse)
    before = [w.name for w in screen.worlds]
    screen.toggle_favorite(screen.worlds[0])
    assert screen.message.startswith("Could not change the favorites")
    assert [w.name for w in screen.worlds] == before


def test_delete_by_keyboard_keeps_the_focus_on_a_world(
    screen: WorldsScene,
) -> None:
    """After a deletion the keyboard is on a world, not lost or on Delete."""
    screen.focus.follow("del:2", screen._stops())
    screen.on_event(press(keys.KEY_ENTER))
    screen.on_event(press(keys.KEY_ENTER))
    assert screen.focus.focused(screen._stops()) == "world:1"
    screen.focus.follow("del:0", screen._stops())
    screen.on_event(press(keys.KEY_ENTER))
    screen.on_event(press(keys.KEY_ENTER))
    assert screen.focus.focused(screen._stops()) == "world:0"
    screen.focus.follow("del:0", screen._stops())
    screen.on_event(press(keys.KEY_ENTER))
    screen.on_event(press(keys.KEY_ENTER))
    assert screen.worlds == []
    assert screen.focus.focused(screen._stops()) == "new"
