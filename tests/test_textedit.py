# Copyright (c) 2026 Schunche
"""Text editing shared by every input, and chat command completion."""

from __future__ import annotations

from types import SimpleNamespace

from sch5n.client import keys
from sch5n.client.chat import ChatBox
from sch5n.client.textedit import TextEdit
from sch5n.client.ui import TextField
from sch5n.client.window import CharEvent, KeyEvent
from sch5n.game.commands import completions, usage_line
from sch5n.math.rect import Rect

CTRL = keys.MOD_CONTROL
SHIFT = keys.MOD_SHIFT


class Clip:
    """A fake clipboard."""

    def __init__(self, text: str = "") -> None:
        """Hold `text`."""
        self.text = text

    def get(self) -> str:
        """Read it.

        Returns:
            str: The text.

        """
        return self.text

    def set(self, text: str) -> None:
        """Replace it."""
        self.text = text


def key(
    edit: TextEdit, key_: int, mods: int = 0, clip: Clip | None = None
) -> None:
    """Press an editing key."""
    clip = clip or Clip()
    assert edit.handle_key(key_, mods, clip.get, clip.set)


def test_caret_moves_and_inserts_in_the_middle() -> None:
    """Arrows, Home and End move the caret; typing inserts there."""
    edit = TextEdit("hello", 20)
    key(edit, keys.KEY_LEFT)
    key(edit, keys.KEY_LEFT)
    edit.type("X")
    assert edit.text == "helXlo"
    key(edit, keys.KEY_HOME)
    edit.type(">")
    key(edit, keys.KEY_END)
    edit.type("<")
    assert edit.text == ">helXlo<"
    key(edit, keys.KEY_DELETE)
    key(edit, keys.KEY_BACKSPACE)
    assert edit.text == ">helXlo"


def test_ctrl_jumps_and_deletes_whole_words() -> None:
    """Ctrl skips words with the arrows and deletes them whole."""
    edit = TextEdit("one two  three", 40)
    key(edit, keys.KEY_LEFT, CTRL)
    assert edit.caret == len("one two  ")
    key(edit, keys.KEY_LEFT, CTRL)
    assert edit.caret == len("one ")
    key(edit, keys.KEY_RIGHT, CTRL)
    assert edit.caret == len("one two")
    key(edit, keys.KEY_BACKSPACE, CTRL)
    assert edit.text == "one   three"
    key(edit, keys.KEY_DELETE, CTRL)
    assert edit.text == "one "


def test_selection_copy_cut_paste_and_replace() -> None:
    """Shift selects; Ctrl+A, C, X and V work; typing replaces."""
    clip = Clip()
    edit = TextEdit("abc def", 40)
    key(edit, keys.KEY_LEFT, CTRL | SHIFT)
    assert edit.selected_text() == "def"
    key(edit, keys.KEY_C, CTRL, clip)
    assert clip.text == "def"
    key(edit, keys.KEY_X, CTRL, clip)
    assert edit.text == "abc "
    key(edit, keys.KEY_HOME)
    key(edit, keys.KEY_V, CTRL, clip)
    assert edit.text == "defabc "
    key(edit, keys.KEY_A, CTRL)
    edit.type("z")
    assert edit.text == "z"
    key(edit, keys.KEY_LEFT, SHIFT)
    assert edit.selected_text() == "z"
    key(edit, keys.KEY_RIGHT)
    assert edit.caret == 1
    assert not edit.selected_text()


def test_length_limit_and_unprintable_input() -> None:
    """Typing stops at the limit and ignores control characters."""
    edit = TextEdit("", 5)
    edit.type("ab\x07cdefg")
    assert edit.text == "abcde"


def test_command_completions() -> None:
    """Tab candidates for commands, subcommands, players and items."""
    players = ["Alice", "Bob"]
    items = ["iron_axe", "iron_pickaxe", "stick"]
    assert "time" in completions("/ti", players, items)
    assert "give" in completions("/", players, items)
    assert completions("/time s", players, items) == ["set", "speed"]
    assert completions("/time set ni", players, items) == ["night"]
    assert completions("/give iron_", players, items) == [
        "iron_axe",
        "iron_pickaxe",
    ]
    assert completions("/msg a", players, items) == ["Alice"]
    assert completions("hello", players, items) == []
    assert usage_line("/give").startswith("/give [player] <item>")


def _key(key: int, mods: int = 0) -> KeyEvent:
    return KeyEvent(key, keys.PRESS, mods)


def _box() -> ChatBox:
    box = ChatBox()
    box.complete = lambda text: completions(
        text, [], ["iron_axe", "iron_pickaxe"]
    )
    return box


def test_tab_completes_in_the_chat_box() -> None:
    """Tab takes the highlighted suggestion and moves on to the next word."""
    box = _box()
    box.start("/giv")
    box.handle(_key(keys.KEY_TAB), lambda: "")
    assert box.text == "/give "
    box.type("iron_a")
    box.handle(_key(keys.KEY_TAB), lambda: "")
    assert box.text == "/give iron_axe "
    assert box.hint().startswith("/give")


def test_popup_lists_and_cycles_suggestions() -> None:
    """Up, Down and Shift+Tab move the highlight; Enter takes it."""
    box = _box()
    box.start("/give iron_")
    assert box.suggest.options() == ["iron_axe", "iron_pickaxe"]
    assert box.suggest.ghost() == "axe"
    box.handle(_key(keys.KEY_DOWN), lambda: "")
    assert box.suggest.choice == 1
    assert box.suggest.ghost() == "pickaxe"
    box.handle(_key(keys.KEY_TAB, keys.MOD_SHIFT), lambda: "")
    assert box.suggest.choice == 0
    box.handle(_key(keys.KEY_UP), lambda: "")
    assert box.suggest.choice == 1
    assert not box.handle(_key(keys.KEY_ENTER), lambda: "")
    assert box.text == "/give iron_pickaxe "
    assert box.open


def test_repeated_tab_cycles_the_options() -> None:
    """Each Tab swaps in the next match, Shift+Tab the previous one."""
    box = _box()
    box.start("/give iron_")
    tab = _key(keys.KEY_TAB)
    back = _key(keys.KEY_TAB, keys.MOD_SHIFT)
    box.handle(tab, lambda: "")
    assert box.text == "/give iron_axe"
    box.handle(tab, lambda: "")
    assert box.text == "/give iron_pickaxe"
    box.handle(tab, lambda: "")
    assert box.text == "/give iron_axe"
    box.handle(back, lambda: "")
    assert box.text == "/give iron_pickaxe"
    assert box.suggest.options() == ["iron_axe", "iron_pickaxe"]
    box.handle(_key(keys.KEY_ENTER), lambda: "")
    assert box.text == "/give iron_pickaxe "
    box.start("/")
    assert len(box.suggest.options()) > len("iron_axe")
    first = box.suggest.options()[0]
    box.handle(tab, lambda: "")
    assert box.text == f"/{first}"


def test_give_and_tp_complete_players() -> None:
    """/give takes an optional player first, then the item."""
    players = ["Alice", "Bob"]
    items = ["iron_axe", "stick"]
    assert completions("/give ", players, items) == [
        "Alice",
        "Bob",
        "iron_axe",
        "stick",
    ]
    assert completions("/give Alice i", players, items) == ["iron_axe"]
    assert completions("/give stick ", players, items) == []
    assert completions("/tp Alice ", players, items) == ["Bob"]
    assert completions("/home ", players, items) == ["Alice", "Bob"]
    assert completions("/clear b", players, items) == ["Bob"]


def test_popup_escape_and_enter_without_choosing() -> None:
    """Esc hides the popup first; Enter sends if nothing was picked."""
    box = _box()
    box.start("/he")
    assert box.suggest.options() == ["help"]
    box.handle(_key(keys.KEY_ESCAPE), lambda: "")
    assert box.open
    assert not box.suggest.options()
    box.handle(CharEvent("x"), lambda: "")
    box.handle(_key(keys.KEY_BACKSPACE), lambda: "")
    assert box.suggest.options() == ["help"]
    assert box.handle(_key(keys.KEY_ENTER), lambda: "") == "/he"


def test_help_explains_one_command() -> None:
    """/help <command> shows its usage and note; typos get a suggestion."""
    from sch5n.game.commands import help_lines, unknown_command  # ruff: ignore[import-outside-top-level]

    assert help_lines("give") == (
        "/give [player] <item> [amount]  Give items, to you by default (host)",
    )
    assert help_lines("/w") == ("/msg <player> <text>  Whisper to one player",)
    assert "Did you mean /time?" in unknown_command("tiem")
    assert "Try /help" in unknown_command("zzzz")


def test_locked_text_can_be_selected_and_copied_but_not_changed() -> None:
    """A locked edit ignores typing, deleting, cutting and pasting."""
    clip = Clip("pasted")
    edit = TextEdit("Gabe", 20)
    edit.locked = True
    edit.type("x")
    key(edit, keys.KEY_BACKSPACE, clip=clip)
    key(edit, keys.KEY_HOME, clip=clip)
    key(edit, keys.KEY_DELETE, clip=clip)
    key(edit, keys.KEY_DELETE, CTRL, clip=clip)
    key(edit, keys.KEY_V, CTRL, clip=clip)
    assert edit.text == "Gabe"
    key(edit, keys.KEY_A, CTRL, clip=clip)
    key(edit, keys.KEY_X, CTRL, clip=clip)
    assert clip.text == "Gabe"
    assert edit.text == "Gabe"
    edit.type("new")
    key(edit, keys.KEY_BACKSPACE, CTRL, clip=clip)
    assert edit.text == "Gabe"


def test_pasting_line_breaks_and_nothing() -> None:
    """Line breaks and tabs paste as spaces; an empty paste changes nothing."""
    clip = Clip("a\r\nb\tc\nd")
    edit = TextEdit("", 20)
    key(edit, keys.KEY_V, CTRL, clip=clip)
    assert edit.text == "a b c d"
    key(edit, keys.KEY_A, CTRL, clip=clip)
    clip.text = ""
    key(edit, keys.KEY_V, CTRL, clip=clip)
    assert edit.text == "a b c d"


def test_a_field_counts_near_its_limit_and_notes_refused_typing() -> None:
    """A count like 8/10 shows near the end; refused typing lights it."""
    field = TextField("name", "Name", Rect(0, 0, 100, 30), "", 10)
    field.type("abcdefg")
    assert not field.counter()
    field.type("h")
    assert field.counter() == "8/10"
    assert field.refused_at is None
    field.type("ijk")
    assert field.text == "abcdefghij"
    assert field.counter() == "10/10"
    assert field.refused_at is not None
    field.locked = True
    assert not field.counter()


def test_a_click_puts_the_caret_between_the_nearest_letters() -> None:
    """A click left of a letter's middle is before it, right of it after."""
    field = TextField("name", "Name", Rect(100, 0, 200, 30), "hello", 20)
    # Ten pixels to a letter and no padding.
    ruler = SimpleNamespace(measure=lambda text, _size: (10 * len(text), 10))
    style = SimpleNamespace(
        button=SimpleNamespace(font_size=10),
        font=lambda size: size,
        px=lambda _size: 0,
    )
    for x, caret in (
        (90, 0),
        (104, 0),
        (106, 1),
        (124, 2),
        (149, 5),
        (290, 5),
    ):
        field.click((x, 10), ruler, style)  # pyright: ignore[reportArgumentType]
        assert field.caret == caret
        assert field.selection == (caret, caret)
