# Copyright (c) 2026 Schunche
"""Rebindable controls, video options and the settings file."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from sch5n.client import keys
from sch5n.client.keybinds import (
    DEFAULTS,
    GROUPS,
    SLOTS,
    Action,
    Binding,
    Context,
    ContextBinds,
    Device,
    Keybinds,
    Mod,
    grouped,
)
from sch5n.client.ui import TableLayout
from sch5n.client.video import FPS_LIMITS, WINDOW_SIZES, cycle, fps_label
from sch5n.client.window import (
    KeyEvent,
    MouseButtonEvent,
    ScrollEvent,
    fold_mods,
)
from sch5n.game.config import DisplayMode, Settings
from sch5n.game.content import load_settings, save_settings
from sch5n.game.inventory import HOTBAR_SIZE
from sch5n.utility import path

if TYPE_CHECKING:
    from pathlib import Path

SPACE = Binding.key(keys.KEY_SPACE)
K = Binding.key(keys.KEY_K)
S = Binding.key(keys.KEY_S)
CTRL_S = Binding.key(keys.KEY_S, Mod.CTRL)


class FakeWindow:
    """Just enough of `Window` to ask what is held."""

    def __init__(self, *keys: int, buttons: tuple[int, ...] = ()) -> None:
        """Hold the given keys and mouse buttons."""
        self.keys = set(keys)
        self.buttons = set(buttons)

    def is_key_down(self, key: int) -> bool:
        """Check a key.

        Returns:
            bool: True if held.

        """
        return key in self.keys

    def is_mouse_down(self, button: int) -> bool:
        """Check a mouse button.

        Returns:
            bool: True if held.

        """
        return button in self.buttons

    def held_mods(self) -> int:
        """Derive the modifier flags from the held keys.

        Returns:
            int: `keys.MOD_*` flags.

        """
        mods = 0
        if self.keys & {keys.KEY_LEFT_CONTROL, keys.KEY_RIGHT_CONTROL}:
            mods |= keys.MOD_CONTROL
        if self.keys & {keys.KEY_LEFT_SHIFT, keys.KEY_RIGHT_SHIFT}:
            mods |= keys.MOD_SHIFT
        return mods


def game() -> ContextBinds:
    """Create the default game bindings.

    Returns:
        ContextBinds: Fresh bindings.

    """
    return ContextBinds(Context.GAME)


def editor() -> ContextBinds:
    """Create the default map viewer bindings, which include editing.

    Returns:
        ContextBinds: Fresh bindings.

    """
    return ContextBinds(Context.VIEWER)


# Bindings


@pytest.mark.parametrize(
    ("text", "binding", "label"),
    [
        ("key:SPACE", SPACE, "Space"),
        ("key:a", Binding.key(keys.KEY_A), "A"),
        ("key:LEFT_SHIFT", Binding.key(keys.KEY_LEFT_SHIFT), "Left Shift"),
        ("key:LEFT", Binding.key(keys.KEY_LEFT), "Left Arrow"),
        ("key:KP_0", Binding.key(keys.KEY_KP_0), "Numpad 0"),
        ("key:KP_ADD", Binding.key(keys.KEY_KP_ADD), "Numpad +"),
        (
            "key:RIGHT_CONTROL",
            Binding.key(keys.KEY_RIGHT_CONTROL),
            "Right Ctrl",
        ),
        ("mouse:LEFT", Binding.mouse(keys.MOUSE_BUTTON_LEFT), "Mouse Left"),
        ("mouse:4", Binding.mouse(keys.MOUSE_BUTTON_4), "Mouse 4"),
        ("wheel:UP", Binding.wheel(1), "Wheel Up"),
        ("ctrl+key:S", CTRL_S, "Ctrl+S"),
        (
            "shift+ctrl+wheel:DOWN",
            Binding.wheel(-1, Mod.CTRL | Mod.SHIFT),
            "Ctrl+Shift+Wheel Down",
        ),
    ],
)
def test_parse_and_format(text: str, binding: Binding, label: str) -> None:
    """Bindings survive a round trip through the settings format."""
    assert Binding.parse(text) == binding
    assert Binding.parse(str(binding)) == binding
    assert binding.label == label


@pytest.mark.parametrize(
    "text", ["key:NOPE", "pad:A", "SPACE", "hyper+key:A", "wheel:LEFT"]
)
def test_parse_rejects_garbage(text: str) -> None:
    """Unknown devices, names and modifiers are errors."""
    with pytest.raises(ValueError, match="Unknown"):
        Binding.parse(text)


def test_from_event() -> None:
    """Input events turn into the bindings they pressed."""
    assert Binding.from_event(KeyEvent(keys.KEY_K, keys.PRESS, 0)) == K
    assert Binding.from_event(KeyEvent(keys.KEY_K, keys.RELEASE, 0)) is None
    ctrl_s = KeyEvent(keys.KEY_S, keys.PRESS, keys.MOD_CONTROL)
    assert Binding.from_event(ctrl_s) == CTRL_S
    # Pressing a modifier key binds the key itself.
    shift = KeyEvent(keys.KEY_LEFT_SHIFT, keys.PRESS, keys.MOD_SHIFT)
    assert Binding.from_event(shift) == Binding.key(keys.KEY_LEFT_SHIFT)
    event = MouseButtonEvent(keys.MOUSE_BUTTON_RIGHT, keys.PRESS, 0, (0, 0))
    binding = Binding.from_event(event)
    assert binding is not None
    assert binding.device is Device.MOUSE
    assert Binding.from_event(ScrollEvent(0, 2.0)) == Binding.wheel(1)
    assert Binding.from_event(ScrollEvent(0, -1, keys.MOD_CONTROL)) == (
        Binding.wheel(-1, Mod.CTRL)
    )
    assert Binding.from_event(ScrollEvent(1, 0)) is None


def test_inputs_without_a_name_bind_nothing() -> None:
    """A key with no code would be saved as `key:-1`, which cannot be read."""
    unknown = KeyEvent(keys.KEY_UNKNOWN, keys.PRESS, 0)
    assert Binding.from_event(unknown) is None
    side = MouseButtonEvent(99, keys.PRESS, 0, (0, 0))
    assert Binding.from_event(side) is None
    # Every named button and key of the table still binds and survives a save.
    for code in (keys.KEY_A, keys.KEY_F12, keys.KEY_KP_ADD):
        binding = Binding.from_event(KeyEvent(code, keys.PRESS, 0))
        assert binding is not None
        assert Binding.parse(str(binding)) == binding


# Contexts


def test_every_context_has_defaults() -> None:
    """Each program has a full set of default slots."""
    keybinds = Keybinds()
    for binds in keybinds:
        assert [action for action, _ in binds] == list(DEFAULTS[binds.context])
        assert all(len(slots) == SLOTS for _, slots in binds)


def test_every_action_is_in_exactly_one_group() -> None:
    """The controls page headings cover each action of a program once."""
    for context, groups in GROUPS.items():
        listed = [action for _, members in groups for action in members]
        assert sorted(listed) == sorted(DEFAULTS[context]), context
        assert len({name for name, _ in groups}) == len(groups)


def test_grouped_keeps_group_order_and_leaves_nothing_out() -> None:
    """Actions come out under their headings, strays under "Other"."""
    everything = list(DEFAULTS[Context.GAME])
    result = grouped(Context.GAME, everything)
    assert [name for name, _ in result][:2] == ["Movement", "Actions"]
    assert sorted(a for _, members in result for a in members) == sorted(
        everything
    )
    only = grouped(Context.GAME, [Action.JUMP, Action.CHAT])
    assert only == [("Movement", [Action.JUMP]), ("Interface", [Action.CHAT])]
    stray = grouped(Context.VIEWER, [Action.JUMP])
    assert stray == [("Other", [Action.JUMP])]


def test_game_defaults() -> None:
    """The default game controls."""
    binds = game()
    assert binds.action_for(SPACE) is Action.JUMP
    assert binds.action_for(Binding.mouse(keys.MOUSE_BUTTON_LEFT)) is (
        Action.USE_ITEM
    )
    assert binds.action_for(Binding.key(keys.KEY_0)) is Action.HOTBAR_10
    assert binds.pressed(ScrollEvent(0, -1)) is Action.HOTBAR_NEXT
    assert binds.pressed(KeyEvent(keys.KEY_TAB, keys.PRESS, 0)) is (
        Action.INVENTORY
    )
    assert Action.HOTBAR_10.hotbar_slot == HOTBAR_SIZE - 1
    assert Action.HOTBAR_NEXT.hotbar_slot is None


def test_contexts_bind_independently() -> None:
    """The same input can mean different things per program."""
    keybinds = Keybinds()
    # The same physical inputs mean different things per program.
    up = Binding.wheel(1)
    assert keybinds[Context.VIEWER].action_for(up) is Action.ZOOM_IN
    assert keybinds[Context.GAME].action_for(up) is Action.HOTBAR_PREVIOUS
    # Rebinding in one context leaves the others alone.
    keybinds[Context.VIEWER].bind(Action.SAVE, 0, K)
    assert keybinds[Context.GAME].action_for(K) is None


def test_viewer_and_editor_share_controls() -> None:
    """Viewing and editing use one set: the wheel zooms, Q and E pick."""
    binds = ContextBinds(Context.VIEWER)
    assert binds.action_for(Binding.wheel(1)) is Action.ZOOM_IN
    assert binds.action_for(Binding.wheel(-1, Mod.SHIFT)) is Action.ZOOM_OUT
    assert binds.action_for(Binding.key(keys.KEY_E)) is Action.NEXT_TILE
    assert binds.action_for(Binding.key(keys.KEY_Q)) is Action.PREVIOUS_TILE
    # No input means two things.
    inputs = [str(b) for _, slots in binds for b in slots if b is not None]
    assert len(inputs) == len(set(inputs))


def test_old_editor_controls_are_dropped() -> None:
    """Settings saved with separate editor controls still load."""
    settings = Settings.model_validate({
        "keybinds": {
            "editor": {"save": ["key:F5"]},
            "viewer": {"zoom_in": ["key:Z"]},
        }
    })
    assert set(settings.keybinds) == {"viewer"}


def test_most_specific_modifier_wins_on_press() -> None:
    """A press triggers the binding with the most matching modifiers."""
    binds = editor()
    assert binds.action_for(CTRL_S) is Action.SAVE
    assert binds.action_for(S) is Action.PAN_DOWN
    # Extra modifiers fall back to the binding that needs fewer of them.
    assert binds.action_for(Binding.key(keys.KEY_S, Mod.SHIFT)) is (
        Action.PAN_DOWN
    )
    assert binds.action_for(Binding.wheel(1, Mod.CTRL)) is Action.ZOOM_IN


def test_held_respects_modifiers_and_shadowing() -> None:
    """Held checks need the modifiers and lose to more specific bindings."""
    binds = editor()
    assert binds.is_held(Action.PAN_DOWN, FakeWindow(keys.KEY_S))
    # Ctrl+S is saving, the camera must not move.
    ctrl_s = FakeWindow(keys.KEY_S, keys.KEY_LEFT_CONTROL)
    assert not binds.is_held(Action.PAN_DOWN, ctrl_s)
    # Shift is not part of any S binding, so panning still works.
    assert binds.is_held(
        Action.PAN_DOWN, FakeWindow(keys.KEY_S, keys.KEY_LEFT_SHIFT)
    )
    assert binds.is_held(
        Action.PLACE_TILE, FakeWindow(buttons=(keys.MOUSE_BUTTON_LEFT,))
    )
    # A binding that needs a modifier is only held with it.
    binds.bind(Action.ERASE_TILE, 1, Binding.key(keys.KEY_E, Mod.SHIFT))
    assert not binds.is_held(Action.ERASE_TILE, FakeWindow(keys.KEY_E))
    assert binds.is_held(
        Action.ERASE_TILE, FakeWindow(keys.KEY_E, keys.KEY_RIGHT_SHIFT)
    )


def test_bind_moves_binding_from_other_action() -> None:
    """Binding an input that is in use moves it."""
    binds = game()
    lost = binds.bind(Action.INVENTORY, 1, SPACE)
    assert lost is Action.JUMP
    assert binds.action_for(SPACE) is Action.INVENTORY
    assert SPACE not in binds.slots(Action.JUMP)


def test_bind_within_same_action_moves_slot() -> None:
    """Binding an action's own input to another slot moves it there."""
    binds = game()
    assert binds.bind(Action.JUMP, 1, SPACE) is None
    assert binds.slots(Action.JUMP) == (None, SPACE)


def test_modifier_variants_are_distinct_bindings() -> None:
    """S and Ctrl+S are separate bindings."""
    binds = editor()
    assert binds.bind(Action.RESET_CAMERA, 1, S) is Action.PAN_DOWN
    assert binds.action_for(CTRL_S) is Action.SAVE


def test_clear_and_reset() -> None:
    """Slots can be cleared and the defaults restored."""
    keybinds = Keybinds()
    keybinds[Context.GAME].bind(Action.JUMP, 0, None)
    assert keybinds[Context.GAME].action_for(SPACE) is None
    keybinds.reset()
    assert keybinds[Context.GAME].action_for(SPACE) is Action.JUMP


def test_escape_is_reserved() -> None:
    """Escape cannot be bound, not even from the settings file."""
    binds = game()
    with pytest.raises(ValueError, match="cannot be rebound"):
        binds.bind(Action.JUMP, 0, Binding.key(keys.KEY_ESCAPE, Mod.CTRL))
    loaded = ContextBinds(Context.GAME, {"jump": ["key:ESCAPE"]})
    assert loaded.slots(Action.JUMP) == (None, None)


def test_f5_and_f11_are_reserved() -> None:
    """The app takes F5 and F11 before any scene, so no action may use them."""
    binds = game()
    for key in (keys.KEY_F5, keys.KEY_F11):
        with pytest.raises(ValueError, match="cannot be rebound"):
            binds.bind(Action.JUMP, 0, Binding.key(key))
    loaded = ContextBinds(Context.GAME, {"debug": ["key:F11", "key:F4"]})
    assert loaded.slots(Action.DEBUG) == (Binding.key(keys.KEY_F4), None)


def test_an_added_action_never_takes_a_key_the_file_gave_away() -> None:
    """A new version's default does not share a key with a custom binding."""
    # The file knows `jump` and gives it the minimap key; `minimap` is "new".
    loaded = ContextBinds(Context.GAME, {"jump": ["key:N"]})
    assert loaded.slots(Action.JUMP)[0] == Binding.key(keys.KEY_N)
    assert loaded.slots(Action.MINIMAP) == (None, None)
    assert loaded.action_for(Binding.key(keys.KEY_N)) is Action.JUMP
    # Actions the file does name keep what it says, if it is theirs alone.
    named = ContextBinds(
        Context.GAME, {"jump": ["key:N"], "minimap": ["key:B"]}
    )
    assert named.slots(Action.MINIMAP)[0] == Binding.key(keys.KEY_B)


def test_a_key_given_to_two_actions_is_repaired_for_the_later_one(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A hand edited file cannot make two actions share an input."""
    with caplog.at_level("WARNING"):
        loaded = ContextBinds(
            Context.GAME, {"jump": ["key:N"], "minimap": ["key:N", "key:B"]}
        )
    assert any("minimap" in record.message for record in caplog.records)
    assert loaded.slots(Action.JUMP)[0] == Binding.key(keys.KEY_N)
    # Back to its default, the key the file gave to jump: nothing is left.
    assert loaded.slots(Action.MINIMAP) == (None, None)
    owners: dict[Binding, Action] = {}
    for action, slots in loaded:
        for binding in slots:
            if binding is not None:
                assert owners.setdefault(binding, action) is action


def test_one_key_in_both_slots_of_an_action_is_repaired() -> None:
    """Both slots holding one input keeps nothing from the file."""
    loaded = ContextBinds(Context.GAME, {"debug": ["key:Z", "key:Z"]})
    assert Binding.key(keys.KEY_Z) not in loaded.slots(Action.DEBUG)
    assert loaded.slots(Action.DEBUG) == ContextBinds(Context.GAME).slots(
        Action.DEBUG
    )


def test_config_roundtrip_keeps_cleared_and_ignores_unknown() -> None:
    """Saved bindings load back; junk is skipped and gaps use defaults."""
    keybinds = Keybinds()
    keybinds[Context.GAME].bind(Action.JUMP, 0, K)
    keybinds[Context.GAME].bind(Action.DEBUG, 0, None)
    keybinds[Context.VIEWER].bind(Action.SAVE, 1, Binding.key(keys.KEY_F6))
    config = keybinds.to_config()
    assert config["game"]["jump"] == ["key:K"]
    assert config["game"]["debug"] == []
    assert config["viewer"]["save"] == ["ctrl+key:S", "key:F6"]

    config["game"] |= {"fly": ["key:F"], "inventory": ["key:BAD"]}
    loaded = Keybinds({**config, "toaster": {}})
    assert loaded.to_config()["viewer"] == config["viewer"]
    game_binds = loaded[Context.GAME]
    assert game_binds.action_for(K) is Action.JUMP
    assert game_binds.slots(Action.DEBUG) == (None, None)
    assert game_binds.slots(Action.INVENTORY) == (None, None)
    # Missing contexts and actions get their defaults.
    partial = Keybinds({"game": {"jump": ["key:K"]}})
    assert partial[Context.GAME].action_for(Binding.key(keys.KEY_TAB)) is (
        Action.INVENTORY
    )
    assert partial[Context.VIEWER].action_for(Binding.key(keys.KEY_R)) is (
        Action.RESET_CAMERA
    )


# Settings file


def test_settings_file(tmp_path: Path) -> None:
    """Settings are saved, loaded, and a broken file falls back."""
    user = tmp_path / "cfg" / "settings.json"
    bundled = load_settings(path.DATA_DIR, user)
    assert bundled.keybinds == {}
    assert bundled.display_mode is DisplayMode.WINDOWED

    changed = Settings.model_validate({
        **bundled.model_dump(),
        "window_width": 1600,
        "window_height": 900,
        "fps_limit": 144,
        "keybinds": {"viewer": {"save": ["key:F5"]}},
    })
    save_settings(changed, user)
    loaded = load_settings(path.DATA_DIR, user)
    assert loaded == changed
    assert loaded.keybinds == {"viewer": {"save": ("key:F5",)}}

    user.write_text("{not json", encoding="utf-8")
    assert load_settings(path.DATA_DIR, user) == bundled
    assert load_settings(tmp_path / "nowhere", None) == Settings()


def test_flat_keybinds_from_older_files_are_game_binds() -> None:
    """Bindings saved before contexts existed belong to the game."""
    settings = Settings.model_validate({"keybinds": {"jump": ["key:K"]}})
    assert settings.keybinds == {"game": {"jump": ("key:K",)}}


# Video options


def test_cycle_known_values() -> None:
    """Cycling steps through the list and wraps around."""
    assert cycle(WINDOW_SIZES, (1280, 720), 1) == (1600, 900)
    assert cycle(WINDOW_SIZES, (1024, 576), -1) == WINDOW_SIZES[-1]
    assert cycle(FPS_LIMITS, 240, 1) == 0
    assert cycle(FPS_LIMITS, 0, 1) == FPS_LIMITS[0]


def test_cycle_custom_values_step_to_neighbours() -> None:
    """Values outside the list step to their neighbours."""
    assert cycle(WINDOW_SIZES, (1300, 700), 1) == (1600, 900)
    assert cycle(WINDOW_SIZES, (1300, 700), -1) == (1280, 720)
    custom = 50
    above = min(v for v in FPS_LIMITS if v > custom)
    below = max(v for v in FPS_LIMITS if 0 < v < custom)
    assert cycle(FPS_LIMITS, custom, 1) == above
    assert cycle(FPS_LIMITS, custom, -1) == below


def test_fps_label() -> None:
    """Frame caps are shown as text."""
    assert fps_label(0) == "Unlimited"
    assert fps_label(144) == "144 FPS"


# Layout


def test_table_layout_scrolling() -> None:
    """Rows scroll, clamp, and only visible ones can be clicked."""
    rows, top, bottom, row_height = 17, 100, 260, 32
    table = TableLayout.centered(rows, (1280, 720), top, bottom, row_height)
    assert table.area.h == bottom - top
    assert table.max_scroll == rows * row_height - (bottom - top)
    assert table.clamp_scroll(-5) == 0
    assert table.clamp_scroll(10_000) == table.max_scroll

    visible = [r for r in range(rows) if table.is_visible(r, 0)]
    assert visible == [0, 1, 2, 3, 4]
    row = 2
    cell = table.cell_rect(row, 1, 0)
    assert table.cell_at(cell.center, 0) == (row, 1)
    assert table.row_at(cell.center, 0) == row
    assert table.cell_at(table.label_anchor(row, 0), 0) is None
    span = table.span_rect(row, 0)
    assert span.x == table.cell_rect(row, 0, 0).x
    assert span.right == cell.right

    scroll = 64
    assert table.cell_at(table.cell_rect(2, 0, scroll).center, scroll) == (
        2,
        0,
    )
    # Row 0 scrolled out of view cannot be clicked.
    assert not table.is_visible(0, scroll)
    assert table.cell_at(table.cell_rect(0, 0, scroll).center, scroll) is None


def test_table_layout_short_rows() -> None:
    """Heading rows are shorter; offsets, scrolling and hit tests follow."""
    row, short, third = 64.0, 32.0, 2
    table = TableLayout.centered(5, (1280, 720), 100, 300, row)
    table = replace(
        table,
        stacked=True,
        short_rows=frozenset({0, 3}),
        short_height=short,
    )
    offsets = [table.offset(r) for r in range(6)]
    assert offsets == [
        0,
        short,
        short + row,
        2 * row + short,
        3 * row,
        4 * row,
    ]
    assert table.content_height == offsets[-1]
    assert table.max_scroll == offsets[-1] - table.area.h
    assert table.label_anchor(0, 0)[1] == table.area.y + short / 2
    # A heading is hit where it is drawn, and so is the row below it.
    x, y = table.area.x + 5, table.area.y
    assert table.row_at((x, y + short - 1), 0) == 0
    assert table.row_at((x, y + short + 1), 0) == 1
    assert table.row_at((x, y + offsets[third] + 1), 0) == third
    # Rows are visible only whole.
    assert table.is_visible(3, 0)
    assert not table.is_visible(4, 0)


def test_cmd_acts_as_ctrl_on_macos_only() -> None:
    """Cmd is macOS's shortcut key, so it folds into Ctrl there."""
    cmd = keys.MOD_SUPER | keys.MOD_SHIFT
    assert fold_mods(cmd, macos=True) == keys.MOD_CONTROL | keys.MOD_SHIFT
    assert fold_mods(cmd, macos=False) == cmd
    assert fold_mods(keys.MOD_ALT, macos=True) == keys.MOD_ALT


def test_sprint_is_a_rebindable_action_on_left_shift() -> None:
    """Sprint was hard-wired to Left Shift and missing from the page."""
    binds = game()
    shift = FakeWindow(keys.KEY_LEFT_SHIFT)
    assert binds.slots(Action.SPRINT)[0] == Binding.key(keys.KEY_LEFT_SHIFT)
    assert binds.is_held(Action.SPRINT, shift)
    assert not binds.is_held(Action.SPRINT, FakeWindow())
    # Shift does not stop walking or jumping.
    assert binds.is_held(
        Action.MOVE_LEFT, FakeWindow(keys.KEY_A, keys.KEY_LEFT_SHIFT)
    )
    binds.bind(Action.SPRINT, 0, Binding.key(keys.KEY_LEFT_CONTROL))
    assert not binds.is_held(Action.SPRINT, shift)
    assert binds.is_held(Action.SPRINT, FakeWindow(keys.KEY_LEFT_CONTROL))
    assert Action.SPRINT in dict(grouped(Context.GAME, [Action.SPRINT])).get(
        "Movement", []
    )
    assert Action.SPRINT not in DEFAULTS[Context.VIEWER]


def test_a_settings_file_from_before_sprint_got_the_default() -> None:
    """The new action takes Left Shift unless another action has it."""
    old = ContextBinds(Context.GAME, {"jump": ["key:SPACE"]})
    assert old.slots(Action.SPRINT)[0] == Binding.key(keys.KEY_LEFT_SHIFT)
    taken = ContextBinds(Context.GAME, {"inventory": ["key:LEFT_SHIFT"]})
    assert taken.slots(Action.SPRINT) == (None, None)


def test_a_file_from_before_ctrl_wheel_zoom_gets_the_new_zoom_keys() -> None:
    """Saved with the old default (numpad, no wheel): it is updated."""
    ctrl_up = Binding.wheel(1, Mod.CTRL)
    ctrl_down = Binding.wheel(-1, Mod.CTRL)
    old = ContextBinds(
        Context.GAME,
        {
            "zoom_in": ["key:EQUAL", "key:KP_ADD"],
            "zoom_out": ["key:MINUS", "key:KP_SUBTRACT"],
            "jump": ["key:SPACE"],
        },
    )
    assert old.slots(Action.ZOOM_IN) == (Binding.key(keys.KEY_EQUAL), ctrl_up)
    assert old.slots(Action.ZOOM_OUT) == (
        Binding.key(keys.KEY_MINUS),
        ctrl_down,
    )
    assert old.slots(Action.JUMP) == (Binding.key(keys.KEY_SPACE), None)
    assert old.to_config()["zoom_in"] == ["key:EQUAL", "ctrl+wheel:UP"]


@pytest.mark.parametrize(
    "mine",
    [
        ["key:EQUAL"],
        ["key:KP_ADD", "key:EQUAL"],
        ["key:EQUAL", "key:Z"],
        ["key:EQUAL", "ctrl+wheel:UP"],
        [],
    ],
)
def test_a_players_own_zoom_keys_are_never_replaced(mine: list[str]) -> None:
    """Only the old default exactly is updated; any other list stays."""
    binds = ContextBinds(Context.GAME, {"zoom_in": mine})
    kept = ContextBinds(Context.GAME, {"zoom_in": mine}).to_config()
    assert binds.to_config()["zoom_in"] == kept["zoom_in"]
    assert binds.to_config()["zoom_in"] == [
        str(Binding.parse(text)) for text in mine
    ]


def test_the_updated_zoom_keys_keep_clear_of_the_players_other_choices() -> (
    None
):
    """If the wheel zoom is taken by another action in the file, it is not."""
    binds = ContextBinds(
        Context.GAME,
        {
            "zoom_in": ["key:EQUAL", "key:KP_ADD"],
            "hotbar_next": ["ctrl+wheel:UP"],
        },
    )
    assert binds.slots(Action.ZOOM_IN) == (Binding.key(keys.KEY_EQUAL), None)
    assert binds.slots(Action.HOTBAR_NEXT)[0] == Binding.wheel(1, Mod.CTRL)
