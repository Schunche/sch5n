# Copyright (c) 2026 Schunche
"""Chat lines and client text follow the language."""

import json
from typing import TYPE_CHECKING

from sch5n.client import steam
from sch5n.client.chat import format_line
from sch5n.game.chat import ChatKind
from sch5n.game.commands import HELP_CHAT
from sch5n.i18n import set_language, tr
from sch5n.net.protocol import ChatMessage

if TYPE_CHECKING:
    from pathlib import Path


def test_system_line_is_translated_through_its_template(
    tmp_path: Path,
) -> None:
    """A system line is matched to a template and its values kept."""
    folder = tmp_path / "lang" / "hu"
    folder.mkdir(parents=True)
    (folder / "x.json").write_text(
        json.dumps({
            "{player} used {command}": "{player} használta: {command}"
        }),
        encoding="utf-8",
    )
    line = ChatMessage(kind=ChatKind.SYSTEM, text="Ann used /time")
    set_language("hu", tmp_path)
    assert format_line(line) == "Ann használta: /time"
    set_language("en", tmp_path)
    assert format_line(line) == "Ann used /time"


def test_player_chat_is_never_translated(tmp_path: Path) -> None:
    """What players type is shown as they typed it."""
    folder = tmp_path / "lang" / "hu"
    folder.mkdir(parents=True)
    (folder / "x.json").write_text(
        json.dumps({"hello": "szia"}), encoding="utf-8"
    )
    set_language("hu", tmp_path)
    chat = ChatMessage(kind=ChatKind.CHAT, sender="Ann", text="hello")
    assert format_line(chat) == "<Ann> hello"


def test_join_and_whisper_follow_the_language() -> None:
    """Join and whisper lines are built from the language in use."""
    join = ChatMessage(kind=ChatKind.JOIN, sender="Ann")
    set_language("hu")
    assert format_line(join) == "Ann csatlakozott a játékhoz"
    whisper = ChatMessage(
        kind=ChatKind.WHISPER, sender="Ann", target="Bob", text="psst"
    )
    assert format_line(whisper) == "Ann -> Bob: psst"
    set_language("en")
    assert format_line(join) == "Ann joined the game"


def test_help_line_names_the_keys_that_open_the_chat() -> None:
    """With the chat keys changed the help line names the ones in use."""
    line = ChatMessage(kind=ChatKind.SYSTEM, text=HELP_CHAT)
    set_language("en")
    assert format_line(line) == HELP_CHAT
    assert format_line(line, chat_keys="Y, F2") == (
        "Open the chat with Y, F2 or /, close it with Esc."
    )
    assert format_line(line, chat_keys="") == (
        "Open the chat with /, close it with Esc."
    )
    set_language("hu")
    try:
        assert format_line(line, chat_keys="Y") == (
            "Csevegés megnyitása: Y vagy /, bezárás: Esc."
        )
    finally:
        set_language("en")


def test_a_steam_reason_reads_as_a_hungarian_sentence() -> None:
    """The reason of a build without Steam is said with the right order."""
    set_language("hu")
    assert tr(steam.NO_LIBRARY) == "Ez a játékpéldány nem támogatja a Steamet"
