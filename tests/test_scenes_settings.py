# Copyright (c) 2026 Schunche
# ruff: file-ignore[private-member-access, any-type]
"""Settings screen: key capture, typed values, packs, sliders, game buttons."""

from __future__ import annotations

import time
from dataclasses import replace
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import glfw
import moderngl
import pytest

from sch5n.client import keys
from sch5n.client.app import App, Options, handle_function_key
from sch5n.client.hud_layout import factor
from sch5n.client.keybinds import Action, Binding, Context
from sch5n.client.scenes import settings as settings_module
from sch5n.client.scenes.menu import MainMenu
from sch5n.client.scenes.settings import (
    BindRow,
    HeaderRow,
    Option,
    OptionRow,
    PackRow,
    Page,
    SettingsScene,
)
from sch5n.client.ui_sound import note_pick, take_picked
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    ScrollEvent,
    WindowError,
)
from sch5n.game.config import Settings, ShakeLevel
from sch5n.i18n import tr

if TYPE_CHECKING:
    from collections.abc import Iterator

PORT = 4242
HALF = 0.5


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[App]:
    """Open a hidden window with a good pack and a broken one.

    Yields:
        App: The application.

    """
    user = tmp_path_factory.mktemp("user")
    packs = user / "packs"
    (packs / "good").mkdir(parents=True)
    (packs / "good" / "pack.json").write_text('{"name": "Good"}')
    (packs / "bad.zip").write_bytes(b"not a zip")
    try:
        application = App(
            Options(
                hidden=True,
                seed=0,
                settings_file=user / "settings.json",
                worlds_dir=user / "worlds",
                resource_packs_dir=packs,
            )
        )
    except (WindowError, moderngl.Error, glfw.GLFWError) as e:
        pytest.skip(f"No OpenGL 3.3 window available: {e}")
    yield application
    application.release()


def click(
    pos: tuple[float, float], button: int = keys.MOUSE_BUTTON_LEFT
) -> MouseButtonEvent:
    """Create a click.

    Returns:
        MouseButtonEvent: The event.

    """
    return MouseButtonEvent(button, keys.PRESS, 0, pos)


def press(key: int, mods: int = 0) -> KeyEvent:
    """Create a key press.

    Returns:
        KeyEvent: The event.

    """
    return KeyEvent(key, keys.PRESS, mods)


def open_page(app: App, page: Page) -> SettingsScene:
    """Show a settings page.

    Returns:
        SettingsScene: The screen.

    """
    scene = SettingsScene(app, back=MainMenu(app), page=page)
    app.switch(scene)
    scene.show_page(page)
    return scene


def option_index(scene: SettingsScene, option: Option) -> int:
    """Find the row of an option.

    Returns:
        int: Row index.

    """
    return scene.rows.index(OptionRow(option))


def start_capture(scene: SettingsScene, slot: int = 0) -> BindRow:
    """Click a binding cell of the first action.

    Returns:
        BindRow: The row being captured.

    """
    index = next(
        i for i, row in enumerate(scene.rows) if isinstance(row, BindRow)
    )
    row = scene.rows[index]
    assert isinstance(row, BindRow)
    rect = scene.table.cell_rect(index, slot, scene.scroll)
    scene.on_event(click(rect.center))
    assert scene.capturing is row
    return row


def test_every_page_draws(app: App) -> None:
    """Each page lays out and renders, with its message."""
    for page in Page:
        scene = open_page(app, page)
        scene.message = "A note"
        scene.render()
        app.batch.flush()
        scene.tick()
        scene.on_exit()


def test_f11_is_not_bound_and_says_so(app: App) -> None:
    """F11 always switches the display mode; capturing it says it cannot."""
    scene = open_page(app, Page.CONTROLS)
    start_capture(scene)
    assert scene.takes_function_keys
    assert not handle_function_key(app, press(keys.KEY_F11), scene)
    scene.on_event(press(keys.KEY_F11))
    assert scene.capturing is None
    assert "F11 cannot be rebound" in scene.message
    assert not scene.takes_function_keys
    mode = app.settings.display_mode
    assert handle_function_key(app, press(keys.KEY_F11), scene)
    assert app.settings.display_mode != mode
    app.update_settings(display_mode=mode)


def test_capture_assigns_and_clears_a_key(app: App) -> None:
    """Click, press a key: bound. Right click clears the slot."""
    scene = open_page(app, Page.CONTROLS)
    row = start_capture(scene)
    assert scene.message.startswith("Press a key")
    scene.on_event(press(keys.KEY_F9))
    assert scene.capturing is None
    assert "F9" in scene.message
    assert app.keybinds[row.context].slots(row.action)[0] == Binding.key(
        keys.KEY_F9
    )
    index = scene.rows.index(row)
    rect = scene.table.cell_rect(index, 0, scene.scroll)
    scene.on_event(click(rect.center, keys.MOUSE_BUTTON_RIGHT))
    assert scene.message == f"Cleared {row.action.label}"
    scene.render()
    app.batch.flush()


def test_capture_cancel_delete_and_modifiers(app: App) -> None:
    """Escape cancels, Delete clears, a lone modifier binds on release."""
    scene = open_page(app, Page.CONTROLS)
    start_capture(scene)
    scene.on_event(press(keys.KEY_ESCAPE))
    assert scene.message == "Canceled"
    assert scene.capturing is None
    row = start_capture(scene)
    scene.on_event(press(keys.KEY_DELETE))
    assert scene.message == f"Cleared {row.action.label}"
    start_capture(scene)
    scene.on_event(press(keys.KEY_LEFT_SHIFT))
    scene.on_event(KeyEvent(keys.KEY_LEFT_SHIFT, keys.RELEASE, 0))
    assert scene.capturing is None
    assert "Shift" in scene.message
    start_capture(scene)
    scene.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_MIDDLE, keys.PRESS, 0, (0, 0))
    )
    assert scene.capturing is None
    start_capture(scene)
    scene.on_event(MouseMoveEvent((1, 1)))
    assert scene.capturing is not None
    scene.on_event(press(keys.KEY_F8))
    scene.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is scene.back


def test_f5_and_f11_are_refused_while_capturing(app: App) -> None:
    """The app does not take F11 or F5 away from a slot waiting for a key."""
    scene = open_page(app, Page.CONTROLS)
    for key, name in ((keys.KEY_F11, "F11"), (keys.KEY_F5, "F5")):
        row = start_capture(scene)
        before = app.keybinds[row.context].slots(row.action)
        assert scene.takes_function_keys
        assert not handle_function_key(app, press(key), scene)
        scene.on_event(press(key))
        assert scene.message == f"{name} cannot be rebound"
        assert app.keybinds[row.context].slots(row.action) == before
    assert not scene.takes_function_keys


def test_clicking_a_page_button_while_capturing_cancels_the_capture(
    app: App,
) -> None:
    """Mouse Left is not bound by a click meant to leave the slot."""
    scene = open_page(app, Page.CONTROLS)
    before = app.keybinds[Context.GAME].to_config()
    start_capture(scene)
    audio = next(b for b in scene.sidebar if b.id == "page:Audio")
    scene.on_event(click(audio.rect.center))
    assert scene.capturing is None
    assert scene.page is Page.AUDIO
    assert app.keybinds[Context.GAME].to_config() == before


def test_the_tail_of_a_scroll_does_not_bind_the_wheel(app: App) -> None:
    """A trackpad still sends small scrolls just after the slot was clicked."""
    scene = open_page(app, Page.CONTROLS)
    start_capture(scene)
    scene.on_event(ScrollEvent(0, 0.1))
    assert scene.capturing is not None
    scene._capture_began -= settings_module.CAPTURE_SCROLL_GRACE
    scene.on_event(ScrollEvent(0, 0.1))
    assert scene.capturing is None
    app.keybinds[Context.GAME].reset()
    app.update_settings()


def test_clicking_another_slot_while_capturing_moves_there(app: App) -> None:
    """Mouse Left is not bound to the first slot, and stolen from Use item."""
    scene = open_page(app, Page.CONTROLS)
    rows = [r for r in scene.rows if isinstance(r, BindRow)]
    before = app.keybinds[Context.GAME].to_config()
    start_capture(scene)
    first = scene.capturing
    other = scene.rows.index(rows[1])
    scene.on_event(click(scene.table.cell_rect(other, 1, scene.scroll).center))
    assert scene.capturing == rows[1]
    assert scene.capture_slot == 1
    assert scene.capturing != first
    assert app.keybinds[Context.GAME].to_config() == before
    scene.on_event(press(keys.KEY_ESCAPE))
    assert scene.capturing is None


def test_capture_reports_a_moved_binding(app: App) -> None:
    """Taking a key from another action says where it came from."""
    scene = open_page(app, Page.CONTROLS)
    rows = [r for r in scene.rows if isinstance(r, BindRow)]
    first = rows[0]
    index = scene.rows.index(first)
    rect = scene.table.cell_rect(index, 0, scene.scroll)
    scene.on_event(click(rect.center))
    scene.on_event(press(keys.KEY_F7))
    scene.capturing = rows[1]
    scene.capture_slot = 0
    scene._assign(Binding.key(keys.KEY_F7))
    assert "was moved from" in scene.message
    scene._assign(None)


def test_taking_the_only_key_of_an_action_says_it_has_none(app: App) -> None:
    """Jump is left without a key: the message does not hide that."""
    scene = open_page(app, Page.CONTROLS)
    rows = {r.action: r for r in scene.rows if isinstance(r, BindRow)}
    scene.capturing, scene.capture_slot = rows[Action.USE_ITEM], 1
    scene._assign(Binding.key(keys.KEY_SPACE))
    try:
        assert scene.message.endswith(f"({Action.JUMP.label} has no key now)")
    finally:
        scene.app.keybinds[Context.GAME].reset()
        app.update_settings()


def test_a_settings_file_that_cannot_be_saved_is_reported_here(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The warning shows on the settings screen, not only at the next menu."""
    scene = open_page(app, Page.AUDIO)
    app.notices.clear()
    app._settings_unsaved = False
    monkeypatch.setattr(
        "sch5n.client.app.save_settings", lambda *_args, **_kw: False
    )
    app.update_settings(master_volume=60)
    scene.tick()
    assert "lost when the game closes" in scene.message
    assert not app.notices
    app.update_settings(master_volume=50)
    app._settings_unsaved = False
    app.notices.clear()


def test_port_is_typed_and_validated(app: App) -> None:
    """Digits only, Enter saves; bad values keep the field open."""
    scene = open_page(app, Page.MULTIPLAYER)
    index = option_index(scene, Option.PORT)
    scene.on_event(click(scene.value_rect(index).center))
    assert scene.editing is Option.PORT
    assert scene.text_field is None or scene.text_field.w >= 0
    scene.render()
    app.batch.flush()
    scene.field.text = ""
    for char in "a4b2c":
        scene.on_event(CharEvent(char))
    assert scene.field.text == "42"
    scene.on_event(press(keys.KEY_BACKSPACE))
    scene.on_event(press(keys.KEY_BACKSPACE))
    scene.on_event(KeyEvent(keys.KEY_ENTER, keys.RELEASE, 0))
    scene.on_event(press(keys.KEY_ENTER))
    assert scene.editing is Option.PORT
    assert scene.message.startswith("The port must be")
    for char in str(PORT):
        scene.on_event(CharEvent(char))
    scene.on_event(press(keys.KEY_ENTER))
    assert scene.editing is None
    assert app.settings.multiplayer_port == PORT


def test_editing_escape_paste_and_click_away(app: App) -> None:
    """Escape drops the edit; a click elsewhere drops invalid text."""
    scene = open_page(app, Page.MULTIPLAYER)
    index = option_index(scene, Option.PORT)
    value = scene.value_rect(index).center
    scene.on_event(click(value))
    scene.on_event(press(keys.KEY_ESCAPE))
    assert scene.editing is None
    assert scene.message == "Canceled"
    scene.on_event(click(value))
    # Clicking inside the edited row keeps editing.
    scene.on_event(click(scene.table.span_rect(index, scene.scroll).center))
    assert scene.editing is Option.PORT
    # Invalid (empty) text is dropped by a click elsewhere.
    scene.field.text = "0"
    scene.on_event(click((1, 1)))
    assert scene.editing is None
    # Valid text is saved by a click elsewhere.
    scene.on_event(click(value))
    scene.field.text = str(PORT)
    scene.on_event(click((1, 1)))
    assert scene.editing is None
    assert app.settings.multiplayer_port == PORT


def test_player_name_option_is_typed(app: App) -> None:
    """The name can be changed here, but not emptied."""
    scene = open_page(app, Page.MULTIPLAYER)
    index = option_index(scene, Option.PLAYER_NAME)
    scene.on_event(click(scene.value_rect(index).center))
    scene.field.text = "   "
    scene.on_event(press(keys.KEY_ENTER))
    assert scene.message == "The name cannot be empty"
    scene.field.text = "  New   Name "
    scene.on_event(press(keys.KEY_ENTER))
    assert app.settings.player_name == "New Name"
    # A right click on a text option does not start editing.
    scene.on_event(
        click(scene.value_rect(index).center, keys.MOUSE_BUTTON_RIGHT)
    )
    assert scene.editing is None


def test_option_clicks_step_values(app: App) -> None:
    """Left steps forward, right back; clicks outside the value do nothing."""
    scene = open_page(app, Page.MULTIPLAYER)
    index = option_index(scene, Option.MAX_PLAYERS)
    before = app.settings.max_players
    scene.on_event(click(scene.value_rect(index).center))
    stepped = app.settings.max_players
    assert stepped != before
    scene.on_event(
        click(scene.value_rect(index).center, keys.MOUSE_BUTTON_RIGHT)
    )
    assert app.settings.max_players != stepped
    span = scene.table.span_rect(index, scene.scroll)
    scene.on_event(click((span.right - 1, span.y + 1)))


def test_screen_shake_and_smooth_motion_are_rows_that_change(app: App) -> None:
    """Shake cycles Off to High on the Interface page; motion toggles."""
    shake = ShakeLevel.NORMAL
    interface = open_page(app, Page.INTERFACE)
    index = option_index(interface, Option.SCREEN_SHAKE)
    app.update_settings(screen_shake=shake)
    interface.on_event(click(interface.value_rect(index).center))
    assert app.settings.screen_shake is ShakeLevel.HIGH
    interface.on_event(click(interface.value_rect(index).center))
    assert app.settings.screen_shake is ShakeLevel.OFF
    assert settings_module.option_value(app, Option.SCREEN_SHAKE) == tr("Off")
    video = open_page(app, Page.VIDEO)
    index = option_index(video, Option.SMOOTH_MOTION)
    on = app.settings.smooth_motion
    video.on_event(click(video.value_rect(index).center))
    assert app.settings.smooth_motion is not on
    app.update_settings(smooth_motion=True, screen_shake=shake)


def test_sliders_grab_drag_and_release(app: App) -> None:
    """Pressing the track sets the volume; dragging follows the mouse."""
    scene = open_page(app, Page.AUDIO)
    index = next(
        i
        for i, row in enumerate(scene.rows)
        if isinstance(row, OptionRow) and row.option in settings_module.VOLUMES
    )
    row = scene.rows[index]
    assert isinstance(row, OptionRow)
    option = row.option
    track = scene.slider_rect(index)
    scene.on_event(click((track.x + track.w * 0.25, track.center[1])))
    assert scene.dragging is option
    quarter = scene.message
    scene.on_event(MouseMoveEvent((track.x + track.w * 0.75, 0)))
    assert scene.message != quarter
    scene.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, track.center)
    )
    assert scene.dragging is None
    scene.on_event(MouseMoveEvent((0, 0)))
    scene.render()
    app.batch.flush()
    scene.on_event(
        click(
            (track.x + 1, track.center[1]),
            keys.MOUSE_BUTTON_RIGHT,
        )
    )
    assert scene.dragging is None


def test_a_slider_is_saved_when_let_go_not_at_every_step(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dragging does not wait for the disk once per step."""
    scene = open_page(app, Page.AUDIO)
    index = next(
        i
        for i, row in enumerate(scene.rows)
        if isinstance(row, OptionRow) and row.option in settings_module.VOLUMES
    )
    track = scene.slider_rect(index)
    writes: list[int] = []
    real = app._save_settings
    monkeypatch.setattr(
        app, "_save_settings", lambda: (writes.append(1), real())
    )
    scene.on_event(click((track.x + track.w * 0.1, track.center[1])))
    for share in (0.3, 0.5, 0.7):
        scene.on_event(MouseMoveEvent((track.x + track.w * share, 0)))
    assert not writes
    scene.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, track.center)
    )
    assert len(writes) == 1
    saved = len(writes)
    # Leaving the page with the button held saves too.
    scene.on_event(click((track.x + track.w * 0.2, track.center[1])))
    scene.on_exit()
    assert len(writes) == saved + 1


def test_scrolling_is_clamped(app: App) -> None:
    """The wheel moves the list within its limits."""
    scene = open_page(app, Page.CONTROLS)
    scene.on_event(ScrollEvent(0, -50))
    assert scene.scroll >= 0
    scene.on_event(ScrollEvent(0, 500))
    assert scene.scroll == 0
    scene.on_event(ScrollEvent(0, 0))


def test_reset_and_page_buttons(app: App) -> None:
    """Sidebar changes page; Reset Page restores defaults; Back leaves."""
    scene = open_page(app, Page.VIDEO)
    side = next(b for b in scene.sidebar if b.id == "page:Audio")
    scene.on_event(click(side.rect.center))
    assert scene.page is Page.AUDIO
    reset = next(b for b in scene.buttons if b.id == "reset")
    scene.on_event(click(reset.rect.center))
    assert scene.message == "Audio reset to defaults"
    back = next(b for b in scene.buttons if b.id == "back")
    scene.on_event(click(back.rect.center))
    assert app.pending_scene is scene.back
    scene.show_page(Page.CONTROLS)
    settings_module.reset_page(app, Page.CONTROLS, scene.controls)
    scene.show_page(Page.RESOURCES)
    settings_module.reset_page(app, Page.RESOURCES, scene.controls)
    assert app.settings.resource_packs == []


def test_controls_page_has_group_headings(app: App) -> None:
    """Headings split the controls; they cannot be clicked or focused."""
    scene = open_page(app, Page.CONTROLS)
    headers = [r for r in scene.rows if isinstance(r, HeaderRow)]
    assert [h.title for h in headers][:3] == [
        "Movement",
        "Actions",
        "Items and hotbar",
    ]
    assert isinstance(scene.rows[0], HeaderRow)
    binds = [r for r in scene.rows if isinstance(r, BindRow)]
    assert len(binds) == len(list(app.keybinds[scene.controls]))
    stops = {b.id for b in scene._stops()}
    for index, row in enumerate(scene.rows):
        assert (f"row:{index}" in stops) is (not isinstance(row, HeaderRow))
    before = list(app.keybinds[scene.controls])
    scene.on_event(click(scene.table.span_rect(0, scene.scroll).center))
    scene._press_row(0)
    assert scene.capturing is None
    assert list(app.keybinds[scene.controls]) == before
    scene.render()
    app.batch.flush()


def test_reset_page_asks_only_where_it_loses_typed_values(app: App) -> None:
    """Name, port and packs in use are asked about; cycled values are not."""
    defaults = Settings()
    app.update_settings(
        player_name=defaults.player_name,
        multiplayer_port=defaults.multiplayer_port,
        resource_packs=[],
    )
    for page in (Page.VIDEO, Page.AUDIO, Page.INTERFACE, Page.RESOURCES):
        assert not settings_module.reset_asks(app, page)
    assert settings_module.reset_asks(app, Page.CONTROLS)
    assert not settings_module.reset_asks(app, Page.MULTIPLAYER)

    scene = open_page(app, Page.MULTIPLAYER)
    app.update_settings(player_name="Mira")
    assert settings_module.reset_asks(app, Page.MULTIPLAYER)
    reset = next(b for b in scene.buttons if b.id == "reset")
    scene.on_event(click(reset.rect.center))
    assert scene.resetting
    assert app.settings.player_name == "Mira"
    scene.on_event(press(keys.KEY_ESCAPE))
    assert not scene.resetting
    assert app.settings.player_name == "Mira"
    scene.on_event(click(reset.rect.center))
    scene.on_event(click(reset.rect.center))
    assert not scene.resetting
    assert app.settings.player_name == defaults.player_name


def test_an_empty_packs_page_draws_its_empty_state(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no packs the table says so; no hint about clicking a pack."""
    monkeypatch.setattr(settings_module, "page_rows", lambda *_a, **_k: [])
    scene = open_page(app, Page.RESOURCES)
    assert not scene.rows
    assert not scene.message
    scene.render()
    ids = [b.id for b in scene.buttons]
    assert "reset" not in ids
    assert {"folder", "reload", "back"} <= set(ids)


def test_packs_toggle_move_and_broken(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Packs turn on and off, broken ones explain themselves."""
    monkeypatch.setattr(settings_module, "open_folder", lambda _p: False)
    scene = open_page(app, Page.RESOURCES)
    assert "reset" in [b.id for b in scene.buttons]
    packs = [r for r in scene.rows if isinstance(r, PackRow)]
    assert {p.pack.id for p in packs} == {"good", "bad.zip"}
    scene.render()
    app.batch.flush()
    bad = next(
        i
        for i, r in enumerate(scene.rows)
        if isinstance(r, PackRow) and r.pack.id == "bad.zip"
    )
    scene.on_event(click(scene.table.cell_rect(bad, 0, scene.scroll).center))
    assert scene.message.startswith("bad")
    good = next(
        i
        for i, r in enumerate(scene.rows)
        if isinstance(r, PackRow) and r.pack.id == "good"
    )
    scene.on_event(click(scene.table.cell_rect(good, 0, scene.scroll).center))
    assert app.settings.resource_packs == ["good"]
    good = next(
        i
        for i, r in enumerate(scene.rows)
        if isinstance(r, PackRow) and r.pack.id == "good"
    )
    scene.on_event(click(scene.table.cell_rect(good, 1, scene.scroll).center))
    scene.on_event(
        click(
            scene.table.cell_rect(good, 1, scene.scroll).center,
            keys.MOUSE_BUTTON_RIGHT,
        )
    )
    scene.render()
    app.batch.flush()
    scene.on_event(click(scene.table.cell_rect(good, 0, scene.scroll).center))
    assert app.settings.resource_packs == []
    # A click beside the cells does nothing.
    scene._click_pack(packs[0], click((-5, -5)))
    scene.on_event(press(keys.KEY_F5))
    assert scene.page is Page.RESOURCES
    folder = next(b for b in scene.buttons if b.id == "folder")
    scene.on_event(click(folder.rect.center))
    assert scene.message.startswith("Packs go in")
    reload = next(b for b in scene.buttons if b.id == "reload")
    scene.on_event(click(reload.rect.center))
    scene.on_exit()


def test_a_pack_keeps_the_keyboard_when_it_changes_place(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Turning a pack on or moving it leaves the focus on that pack."""
    monkeypatch.setattr(settings_module, "open_folder", lambda _p: False)
    scene = open_page(app, Page.RESOURCES)

    def good_row() -> int:
        return next(
            i
            for i, r in enumerate(scene.rows)
            if isinstance(r, PackRow) and r.pack.id == "good"
        )

    scene.focus.follow(f"row:{good_row()}", scene._stops())
    scene.on_event(press(keys.KEY_ENTER))
    assert app.settings.resource_packs == ["good"]
    assert scene.focus.focused(scene._stops()) == f"row:{good_row()}"
    scene.on_event(press(keys.KEY_RIGHT))
    assert scene.focus.focused(scene._stops()) == f"row:{good_row()}"
    scene.on_event(press(keys.KEY_ENTER))
    assert app.settings.resource_packs == []
    assert scene.focus.focused(scene._stops()) == f"row:{good_row()}"
    scene.on_exit()


def fake_game(**extra: Any) -> SimpleNamespace:
    """Make a stand in for the game behind the settings.

    Returns:
        SimpleNamespace: The game.

    """
    game = SimpleNamespace(
        controls=None,
        calls=[],
        can_open_to_lan=True,
        lan_address=None,
        lan_note="",
        notice="Could not open",
        friends_open=False,
        server=None,
        save_path=None,
        server_name="Hills",
    )
    game.leave = lambda save=True: game.calls.append(("leave", save))
    game.problem = None
    game.save_before_leaving = lambda: game.problem
    game.open_to_lan = lambda: None
    game.save_copy = lambda: "Copy"
    game.invite_friends = lambda: "Invited"
    game.close_to_friends = lambda: game.calls.append("close")
    game.open_to_friends = lambda: bool(game.calls.append("open") or True)
    game.__dict__.update(extra)
    return game


def test_friends_button_says_when_steam_went_away(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Opening to friends does not claim success after Steam stopped."""
    monkeypatch.setattr(settings_module, "PlayScene", SimpleNamespace)
    game = fake_game()
    scene = open_page(app, Page.VIDEO)
    scene.back = game  # pyright: ignore[reportAttributeAccessIssue]
    scene._click_world_button("friends")
    assert "Steam friends can join" in scene.message
    game.open_to_friends = lambda: False
    scene._click_world_button("friends")
    assert "restart the game" in scene.message
    scene.on_exit()


def test_game_buttons(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """The pause menu buttons act on the game behind."""
    monkeypatch.setattr(settings_module, "PlayScene", SimpleNamespace)
    game = fake_game()
    scene = open_page(app, Page.VIDEO)
    scene.back = game  # pyright: ignore[reportAttributeAccessIssue]
    assert scene.hosted_game is game
    scene._click_button((-1, -1))
    scene._click_world_button("lan")
    assert scene.message == "Could not open"
    game.open_to_lan = lambda: "1.2.3.4:5"
    scene._open_to_lan()
    assert scene.message == "Others on your network can join at 1.2.3.4:5"
    scene._click_world_button("copy")
    assert "Saved a copy as Copy," in scene.message
    scene._click_world_button("invite")
    assert scene.message == "Invited"
    scene._click_world_button("friends")
    assert game.calls[-1] == "open"
    game.friends_open = True
    scene._click_world_button("friends")
    assert game.calls[-1] == "close"
    assert "no longer join" in scene.message
    scene._click_world_button("nonsense")
    game.server = None
    scene._change_difficulty(game)  # pyright: ignore[reportArgumentType]
    changed: list[Any] = []
    difficulty = SimpleNamespace(
        next=SimpleNamespace(value="hard"), label="Normal"
    )
    game.server = SimpleNamespace(
        game=SimpleNamespace(difficulty=difficulty),
        set_difficulty=lambda value, _notify: changed.append(value),
    )
    scene._click_world_button("difficulty")
    assert changed == ["hard"]
    assert scene.message == "The difficulty is now Normal"
    game.problem = "Could not save Home: Permission denied. Try again."
    scene._click_world_button("menu")
    # The world is not left behind unsaved: the player is told why.
    assert scene.message == game.problem
    assert "leave" not in [call[0] for call in game.calls if call != "close"]
    game.problem = None
    scene._click_world_button("menu")
    # Already written, so the game need not save again.
    assert game.calls[-1] == ("leave", False)
    assert isinstance(app.pending_scene, MainMenu)
    scene._click_world_button("discard")
    assert scene.discarding
    assert game.calls[-1] == ("leave", False)
    left = len(game.calls)
    scene._click_world_button("discard")
    assert game.calls[-1] == ("leave", False)
    assert len(game.calls) == left + 1
    game.can_open_to_lan = False
    assert scene.hosted_game is None
    scene._open_to_lan()
    time.sleep(0)


def test_save_and_quit_says_what_was_saved(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The main menu names the saved world; nothing saved, nothing said."""
    monkeypatch.setattr(settings_module, "PlayScene", SimpleNamespace)
    hosted = SimpleNamespace(game=None)
    scene = open_page(app, Page.VIDEO)

    def quit_with(game: SimpleNamespace) -> MainMenu:
        scene.back = game  # pyright: ignore[reportAttributeAccessIssue]
        scene._click_world_button("menu")
        menu = app.pending_scene
        assert isinstance(menu, MainMenu)
        return menu

    saved = quit_with(fake_game(server=hosted, save_path="a.json"))
    assert saved.notice == "Saved Hills"
    assert not quit_with(fake_game(server=hosted)).notice  # saves nowhere
    assert not quit_with(fake_game()).notice  # a guest saves nothing
    # A world that cannot be saved is not left: the problem shows here.
    failing = fake_game(server=hosted, save_path="a")
    failing.problem = "Could not save"
    scene.back = failing  # pyright: ignore[reportAttributeAccessIssue]
    scene._click_world_button("menu")
    assert scene.message == "Could not save"
    app.update_settings(language="hu")
    try:
        hungarian = quit_with(fake_game(server=hosted, save_path="a.json"))
        assert hungarian.notice == "Hills mentve"
    finally:
        app.update_settings(language="en")


@pytest.mark.parametrize("language", ["en", "hu"])
@pytest.mark.parametrize("size", [(1280, 720), (800, 600)])
def test_option_labels_and_slider_values_stay_whole(
    app: App, size: tuple[int, int], language: str
) -> None:
    """Long labels widen the table instead of being cut; values stay inside."""
    app.update_settings(language=language)
    app.screen = size
    app.batch.ui_pixel = app.gui_pixel()
    app.ui.scale = factor(app.batch.ui_pixel)
    try:
        for page in (Page.VIDEO, Page.AUDIO, Page.INTERFACE, Page.MULTIPLAYER):
            scene = SettingsScene(app, MainMenu(app), page=page)
            scene.layout()
            for row in scene.rows:
                if isinstance(row, OptionRow):
                    label = tr(row.option)
                    assert scene._label(label, scene.table) == label
                    index = scene.rows.index(row)
                    if row.option in settings_module.VOLUMES:
                        track = scene.slider_rect(index)
                        assert track.right <= scene.panel.right
    finally:
        app.update_settings(language="en")


def test_headings_stay_only_where_the_table_shows_a_few_rows(
    app: App,
) -> None:
    """A window with room for one row shows the bindings, not a heading."""
    before = app.screen
    try:
        for size, headed in (((1280, 720), True), ((640, 360), False)):
            app.screen = size
            app.batch.ui_pixel = app.gui_pixel()
            app.ui.scale = factor(app.batch.ui_pixel)
            scene = open_page(app, Page.CONTROLS)
            scene.layout()
            has = any(isinstance(r, HeaderRow) for r in scene.rows)
            assert has is headed, size
            assert any(isinstance(r, BindRow) for r in scene.rows)
            first = scene.rows[0]
            assert isinstance(first, HeaderRow) is headed
            assert scene.table.is_visible(0, 0)
    finally:
        app.screen = before
        app.batch.ui_pixel = app.gui_pixel()
        app.ui.scale = factor(app.batch.ui_pixel)


SMALL_WINDOWS = [(640, 480), (360, 640), (480, 720)]
"""A small desktop window, and two like a phone held upright."""


@pytest.mark.parametrize("language", ["en", "hu"])
@pytest.mark.parametrize("size", SMALL_WINDOWS, ids=lambda s: f"{s[0]}x{s[1]}")
def test_no_label_is_cut_in_a_small_window(
    app: App, size: tuple[int, int], language: str
) -> None:
    """Labels are whole: beside the buttons, or above them if too long."""
    from sch5n.i18n import set_language  # ruff: ignore[import-outside-top-level]

    before = app.window.size
    app.window.set_size(size)
    app._update_viewport()
    set_language(language)
    try:
        for page in Page:
            scene = open_page(app, page)
            scene.update_layout()
            assert scene._row_labels() == [] or not scene._labels_cut(), page
            panel = scene.panel
            for button in scene.sidebar:
                assert panel.contains_point(*button.rect.center), page
                assert button.shown_label(app.text, app.ui) == button.label
            assert scene.table.area.right <= panel.right + 1e-6, page
            assert scene.table.area.bottom <= panel.bottom + 1e-6, page
    finally:
        set_language("en")
        app.window.set_size(before)
        app._update_viewport()


@pytest.mark.parametrize("size", [(400, 300), (480, 320)], ids=str)
def test_the_table_has_room_for_a_row_in_the_smallest_windows(
    app: App, size: tuple[int, int]
) -> None:
    """The page buttons and the message leave the table a whole row."""
    before = app.window.size
    app.window.set_size(size)
    app._update_viewport()
    try:
        for page in (Page.VIDEO, Page.AUDIO, Page.INTERFACE, Page.CONTROLS):
            scene = open_page(app, page)
            scene.update_layout()
            assert scene.table.is_visible(0, 0), page
    finally:
        app.window.set_size(before)
        app._update_viewport()


def test_no_page_name_is_cut_under_the_pause_menu_buttons(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The three-column page grid at 400x300 gives each name its room."""
    monkeypatch.setattr(
        SettingsScene,
        "_game_entries",
        lambda _: [
            ("achievements", "Achievements"),
            ("lan", "Open to LAN"),
            ("difficulty", "Difficulty: Normal"),
            ("menu", "Save & Quit"),
            ("discard", "Quit Without Saving"),
        ],
    )
    before = app.window.size
    app.window.set_size((400, 300))
    app._update_viewport()
    try:
        scene = open_page(app, Page.VIDEO)
        scene.update_layout()
        assert scene.tight
        assert len(scene.sidebar) == len(Page)
        for button in scene.sidebar:
            assert button.shown_label(app.text, app.ui) == button.label
    finally:
        app.window.set_size(before)
        app._update_viewport()


@pytest.mark.parametrize("size", [(400, 300), (640, 360)], ids=str)
def test_the_table_keeps_a_row_under_the_pause_menu_buttons(
    app: App, size: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The game's buttons in the footer do not leave the table empty."""
    monkeypatch.setattr(
        SettingsScene,
        "_game_entries",
        lambda _: [
            ("achievements", "Achievements"),
            ("lan", "Open to LAN"),
            ("difficulty", "Difficulty: Normal"),
            ("menu", "Save & Quit"),
            ("discard", "Quit Without Saving"),
        ],
    )
    before = app.window.size
    app.window.set_size(size)
    app._update_viewport()
    try:
        for page in (Page.VIDEO, Page.INTERFACE, Page.CONTROLS):
            scene = open_page(app, page)
            scene.update_layout()
            assert scene.table.is_visible(0, 0), page
    finally:
        app.window.set_size(before)
        app._update_viewport()


@pytest.mark.parametrize("language", ["en", "hu"])
def test_the_message_is_never_written_over_the_page_buttons(
    app: App, language: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page buttons and the message never overlap, even at 400x300.

    The page buttons go in a grid, or the message is left out.
    """
    from sch5n.i18n import set_language  # ruff: ignore[import-outside-top-level]

    drawn: list[tuple[float, float]] = []
    monkeypatch.setattr(
        SettingsScene, "_text", lambda _, __, pos, ___: drawn.append(pos)
    )
    monkeypatch.setattr(
        SettingsScene,
        "_game_entries",
        lambda _: [
            ("achievements", "Achievements"),
            ("lan", "Open to LAN"),
            ("difficulty", "Difficulty: Normal"),
            ("menu", "Save & Quit"),
            ("discard", "Quit Without Saving"),
        ],
    )
    before = app.window.size
    app.window.set_size((400, 300))
    app._update_viewport()
    set_language(language)
    try:
        for page in Page:
            scene = open_page(app, page)
            scene.update_layout()
            drawn.clear()
            scene._draw_message()
            below = max((b.rect.bottom for b in scene.sidebar), default=0.0)
            assert all(y >= below for _, y in drawn), page
    finally:
        set_language("en")
        app.window.set_size(before)
        app._update_viewport()


@pytest.mark.parametrize("language", ["en", "hu"])
def test_new_world_toggles_are_whole_in_the_smallest_window(
    app: App, language: str
) -> None:
    """Two toggles to a row keep their labels, whatever the values are."""
    from sch5n.client.scenes.newworld import NewWorldScene  # ruff: ignore[import-outside-top-level]
    from sch5n.client.scenes.worlds import WorldsScene  # ruff: ignore[import-outside-top-level]
    from sch5n.i18n import set_language  # ruff: ignore[import-outside-top-level]

    before = app.window.size
    app.window.set_size((400, 300))
    app._update_viewport()
    set_language(language)
    try:
        menu = MainMenu(app)
        scene = NewWorldScene(app, WorldsScene(app, back=menu), menu)
        scene.layout()
        for button in scene.buttons:
            if button.id not in {"terrain", "mode", "difficulty", "cheats"}:
                continue
            assert button.shown_label(app.text, app.ui) == button.label
            assert button.rect.right <= scene.panel.right
    finally:
        set_language("en")
        app.window.set_size(before)
        app._update_viewport()


@pytest.mark.parametrize("language", ["en", "hu"])
@pytest.mark.parametrize("size", SMALL_WINDOWS, ids=lambda s: f"{s[0]}x{s[1]}")
def test_touch_button_labels_are_whole_in_a_small_window(
    app: App, size: tuple[int, int], language: str
) -> None:
    """Every touch button shows its whole label, in either language."""
    from sch5n.client.scenes.play import PlayScene  # ruff: ignore[import-outside-top-level]
    from sch5n.client.touch import button_text  # ruff: ignore[import-outside-top-level]
    from sch5n.i18n import set_language  # ruff: ignore[import-outside-top-level]

    before = app.window.size
    app.window.set_size(size)
    app._update_viewport()
    set_language(language)
    play = PlayScene.singleplayer(app)
    try:
        play.update_layout()
        touch = play.touch
        shown = round(touch.style.font_size * touch.layout.unit)
        for button in touch.layout.buttons:
            label = button_text(button.label)
            # The pixel font may shrink to 70% of its size before it is cut.
            floor = max(1, round(shown * 0.7))
            assert app.text.measure(label, floor)[0] <= button.rect.w, label
    finally:
        set_language("en")
        app.window.set_size(before)
        app._update_viewport()
        play.leave()


def test_a_phone_leaves_out_what_it_has_no_use_for(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No display mode, window size, mouse cursor or Steam on Android."""
    monkeypatch.setattr(settings_module.sys, "platform", "android")
    video = open_page(app, Page.VIDEO)
    assert [r.option for r in video.rows if isinstance(r, OptionRow)] == [
        Option.VSYNC,
        Option.FPS_LIMIT,
        Option.SMOOTH_MOTION,
    ]
    assert Option.CURSOR not in [
        r.option
        for r in open_page(app, Page.INTERFACE).rows
        if isinstance(r, OptionRow)
    ]
    assert Option.STEAM not in [
        r.option
        for r in open_page(app, Page.MULTIPLAYER).rows
        if isinstance(r, OptionRow)
    ]
    monkeypatch.undo()
    assert Option.WINDOW_SIZE in [
        r.option
        for r in open_page(app, Page.VIDEO).rows
        if isinstance(r, OptionRow)
    ]


def test_resetting_the_interface_keeps_the_language(app: App) -> None:
    """A reader of Hungarian is not thrown into English by Reset Page."""
    app.update_settings(language="hu", theme="forest")
    try:
        settings_module.reset_page(app, Page.INTERFACE, Context.GAME)
        assert app.settings.language == "hu"
        assert app.settings.theme != "forest"
    finally:
        app.update_settings(language="en")


def test_the_steam_switch_says_when_it_works(app: App) -> None:
    """Steam is read at the start, so the line under the switch says so."""
    scene = open_page(app, Page.MULTIPLAYER)
    scene.on_event(
        click(scene.value_rect(option_index(scene, Option.STEAM)).center)
    )
    assert scene.message.endswith("(takes effect on the next start)")
    scene.on_event(
        click(scene.value_rect(option_index(scene, Option.STEAM)).center)
    )


def test_letting_go_of_an_effects_slider_makes_a_click_to_hear_it(
    app: App,
) -> None:
    """The master and effects volumes are heard when the slider is set."""
    scene = open_page(app, Page.AUDIO)
    app.update_settings(master_volume=50, effects_volume=50)
    app.audio.played.clear()
    index = option_index(scene, Option.EFFECTS_VOLUME)
    track = scene.slider_rect(index)
    scene.on_event(click((track.x + track.w * 0.75, track.center[1])))
    assert "ui_click" not in app.audio.played
    scene.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, track.center)
    )
    assert "ui_click" in app.audio.played
    app.audio.played.clear()
    index = option_index(scene, Option.MUSIC_VOLUME)
    track = scene.slider_rect(index)
    scene.on_event(click((track.x + track.w * 0.25, track.center[1])))
    scene.on_event(
        MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, keys.RELEASE, 0, track.center)
    )
    assert "ui_click" not in app.audio.played


def test_enter_on_a_slider_row_does_not_click(app: App) -> None:
    """A slider takes Left and Right; Enter on it does nothing, silently."""
    scene = open_page(app, Page.AUDIO)
    take_picked()
    note_pick("row:0")
    scene._press_row(0)
    assert not take_picked()


def test_the_pause_menu_reads_as_one(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Opened from a game it is "Game Menu" with a Resume button."""
    titles: list[str] = []
    monkeypatch.setattr(
        app.text,
        "draw_shadowed",
        lambda _batch, text, *_: titles.append(text),
    )
    monkeypatch.setattr(
        settings_module, "draw_menu_background", lambda *_: None
    )
    menu = open_page(app, Page.VIDEO)
    menu.render()
    assert titles[-1] == "Settings"
    assert ("back", "Back") in menu._footer_entries()
    game = SettingsScene(app, back=MainMenu(app), in_game=True)
    app.switch(game)
    game.render()
    assert titles[-1] == "Game Menu"
    assert ("back", "Resume") in game._footer_entries()
    game.on_event(press(keys.KEY_ESCAPE))
    assert app.pending_scene is game.back


def test_a_focused_row_is_explained_under_the_table(app: App) -> None:
    """Keyboard focus or the mouse on a row shows what it does."""
    scene = open_page(app, Page.VIDEO)
    assert scene._shown_message() == tr(settings_module.PAGE_NOTES[Page.VIDEO])
    index = option_index(scene, Option.VSYNC)
    scene.focus.index = [b.id for b in scene._stops()].index(f"row:{index}")
    assert scene._shown_message() == settings_module.OPTION_HINTS[Option.VSYNC]
    # A row that needs no explanation leaves the page's note.
    scene = open_page(app, Page.INTERFACE)
    index = option_index(scene, Option.LANGUAGE)
    scene.focus.index = [b.id for b in scene._stops()].index(f"row:{index}")
    assert scene._shown_message() == tr(
        settings_module.PAGE_NOTES[Page.INTERFACE]
    )
    # A message about what just happened stays.
    scene.message = "Could not save"
    assert scene._shown_message() == "Could not save"
    # Typing or binding keeps the line for its own instructions.
    scene.message = ""
    scene.editing = Option.PORT
    assert not scene._hint()


def test_the_hint_follows_the_mouse_and_the_footer(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hovering a row or a pause menu button explains it."""
    mouse = [(0.0, 0.0)]
    monkeypatch.setattr(
        type(app.window), "mouse_pos", property(lambda _: mouse[0])
    )
    scene = SettingsScene(app, back=MainMenu(app), in_game=True)
    app.switch(scene)
    scene.show_page(Page.VIDEO)
    scene.focus.index = None
    index = option_index(scene, Option.FPS_LIMIT)
    mouse[0] = scene.table.span_rect(index, scene.scroll).center
    assert scene._hint() == settings_module.OPTION_HINTS[Option.FPS_LIMIT]
    back = next(b for b in scene.buttons if b.id == "back")
    mouse[0] = back.rect.center
    assert scene._hint() == settings_module.BACK_HINT


def test_friends_button_reverts_when_the_lobby_failed() -> None:
    """A lobby Steam could not make is not "open": offer to open again."""
    from sch5n.client.scenes.play import PlayScene  # ruff: ignore[import-outside-top-level]

    steam = SimpleNamespace(lobby_failed=False)
    game = SimpleNamespace(
        server=SimpleNamespace(friends_open=True),
        app=SimpleNamespace(steam=steam),
    )
    assert PlayScene.friends_open.fget(game)  # pyright: ignore[reportOptionalCall]
    steam.lobby_failed = True
    assert not PlayScene.friends_open.fget(game)  # pyright: ignore[reportOptionalCall]


def test_a_hint_wins_over_a_stale_message_but_not_an_error(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What a click said stays under its own control, not under others."""
    mouse = [(0.0, 0.0)]
    monkeypatch.setattr(
        type(app.window), "mouse_pos", property(lambda _: mouse[0])
    )
    scene = SettingsScene(app, back=MainMenu(app), in_game=True)
    app.switch(scene)
    scene.show_page(Page.VIDEO)
    scene.focus.index = None
    back = next(b for b in scene.buttons if b.id == "back")
    index = option_index(scene, Option.FPS_LIMIT)
    row = scene.table.span_rect(index, scene.scroll).center
    mouse[0] = back.rect.center
    scene.message = "Others on your network can join at 1.2.3.4:5"
    # The control that was clicked leaves its message alone ...
    assert scene._shown_message() == scene.message
    # ... another one shows its hint, and the message comes back after.
    mouse[0] = row
    assert (
        scene._shown_message()
        == settings_module.OPTION_HINTS[Option.FPS_LIMIT]
    )
    mouse[0] = (-1.0, -1.0)
    assert scene._shown_message() == scene.message
    # An error is never replaced.
    scene.complain("Could not save")
    mouse[0] = row
    assert scene._shown_message() == "Could not save"


def test_no_hint_in_a_window_with_a_single_message_line(app: App) -> None:
    """The tight layout keeps the page's note instead."""
    scene = open_page(app, Page.VIDEO)
    scene.focus.index = [b.id for b in scene._stops()].index(
        f"row:{option_index(scene, Option.VSYNC)}"
    )
    scene.tight = True
    assert not scene._hint()


def test_a_hosting_option_says_it_waits_for_the_next_game(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In a game already open to the network, the change is not instant."""
    monkeypatch.setattr(settings_module, "PlayScene", SimpleNamespace)
    game = fake_game(server=SimpleNamespace(port=None))
    scene = open_page(app, Page.MULTIPLAYER)
    scene.in_game = True
    scene.back = game  # pyright: ignore[reportAttributeAccessIssue]
    index = option_index(scene, Option.MAX_PLAYERS)
    plain = tr(settings_module.OPTION_HINTS[Option.MAX_PLAYERS])
    assert scene._row_hint(index) == plain
    game.server.port = 25565
    assert scene._row_hint(index) == f"{plain} " + tr(
        settings_module.HOSTING_NOW_HINT
    )
    other = option_index(scene, Option.PLAYER_NAME)
    assert scene._row_hint(other) == tr(
        settings_module.OPTION_HINTS[Option.PLAYER_NAME]
    )
    scene.on_exit()


def test_every_hint_is_translated() -> None:
    """The hints have a Hungarian text, with the same placeholders."""
    from sch5n.i18n import load_catalog  # ruff: ignore[import-outside-top-level]

    catalog = load_catalog("hu")
    texts = [
        *settings_module.OPTION_HINTS.values(),
        *settings_module.BUTTON_HINTS.values(),
        settings_module.BACK_HINT,
        settings_module.GOES_ON_HINT,
        settings_module.HOSTING_NOW_HINT,
        "Game Menu",
        "Resume",
    ]
    assert all(text in catalog for text in texts)


def test_the_audio_page_says_when_there_is_no_sound_device(app: App) -> None:
    """Sliders that move nothing come with the reason."""
    scene = open_page(app, Page.AUDIO)
    assert scene._shown_message() == tr(settings_module.PAGE_NOTES[Page.AUDIO])
    app.audio.failed = True
    scene = open_page(app, Page.AUDIO)
    assert scene._shown_message() == tr(settings_module.NO_SOUND_NOTE)


def _finger(action: int, pos: tuple[float, float]) -> MouseButtonEvent:
    return MouseButtonEvent(keys.MOUSE_BUTTON_LEFT, action, 0, pos, touch=True)


def test_a_finger_dragging_the_settings_does_not_press_what_it_lands_on(
    app: App,
) -> None:
    """The press waits for the lift, and a scroll drops it; a tap acts."""
    scene = SettingsScene(app, back=MainMenu(app), page=Page.INTERFACE)
    app.switch(scene)
    index = next(
        i
        for i, row in enumerate(scene.rows)
        if isinstance(row, OptionRow) and row.option is Option.HINTS
    )
    assert scene.table.is_visible(index, scene.scroll)
    spot = scene.value_rect(index).center
    before = app.settings.show_hints
    scene.on_event(_finger(keys.PRESS, spot))
    assert app.settings.show_hints is before
    scene.on_event(ScrollEvent(0.0, -1.0))
    scene.on_event(_finger(keys.RELEASE, spot))
    assert app.settings.show_hints is before
    scene.on_event(_finger(keys.PRESS, spot))
    scene.on_event(_finger(keys.RELEASE, spot))
    assert app.settings.show_hints is not before
    app.update_settings(show_hints=before)


def test_binding_buttons_widen_for_a_long_key_name(app: App) -> None:
    """A cell too narrow for "Wheel Down" grows into the label column."""
    scene = open_page(app, Page.CONTROLS)
    table = scene.table
    narrow = replace(table, cell_width=20.0, label_width=table.area.w - 2 * 26)
    wide = scene._with_room_for_bindings(narrow)
    assert wide.cell_width > narrow.cell_width
    assert wide.label_width >= scene._label_need([
        row.action.label for row in scene.rows if isinstance(row, BindRow)
    ])
    assert wide.label_width + wide.columns * (wide.cell_width + wide.gap) == (
        pytest.approx(wide.area.w)
    )
