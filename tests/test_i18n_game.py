# Copyright (c) 2026 Schunche
"""The Hungarian catalog of the lines the server sends in English."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

import pytest

from sch5n.game.chat import ChatKind
from sch5n.game.commands import (
    COMMANDS,
    HELP_SCROLL,
    NOTES,
    PLAIN_NOTES,
    help_lines,
    suggestion_note,
    usage,
    usage_line,
)
from sch5n.game.session import GameSetup
from sch5n.i18n import (
    localized_duration,
    set_language,
    translate_line,
    translate_usage,
)
from sch5n.net.notices import describe_connect_error, describe_end
from sch5n.utility import path
from tests.test_cheats import hosted, said, type_lines
from tests.test_server import step

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content

PLACEHOLDER = re.compile(r"\{(\w+)\}")
CATALOG = path.DATA_DIR / "lang" / "hu" / "game.json"


@pytest.fixture(autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def hungarian(tmp_path: Path) -> None:
    """Use this catalog alone, so other files' templates cannot shadow it."""
    folder = tmp_path / "lang" / "hu"
    folder.mkdir(parents=True)
    (folder / "game.json").write_text(CATALOG.read_text(encoding="utf-8"))
    set_language("hu", tmp_path)


def catalog() -> dict[str, str]:
    """Read the catalog the tests check.

    Returns:
        dict[str, str]: English text to Hungarian.

    """
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def sample(template: str) -> str:
    """Fill a template's placeholders with made up values.

    Returns:
        str: A line the template would match.

    """
    return PLACEHOLDER.sub(lambda found: f"v{found.group(1)}", template)


def test_placeholders_match_in_every_pair() -> None:
    """A translation keeps the placeholders of its English text."""
    for english, hungarian in catalog().items():
        assert set(PLACEHOLDER.findall(english)) == set(
            PLACEHOLDER.findall(hungarian)
        ), english


def test_every_template_resolves_to_itself() -> None:
    """No template is shadowed by another that matches its own sample."""
    for english, hungarian in catalog().items():
        line = sample(english)
        assert translate_line(line) == sample(hungarian), english


def test_templates_keep_their_values() -> None:
    """Values in a line carry over to the translation."""
    assert translate_line("Gave 3 Sticks to Bob.") == (
        "Átadva Bob játékosnak: 3 Sticks."
    )
    assert "Bob" in translate_line("Bob was shot")
    assert translate_line("Bob was shot") != "Bob was shot"


def test_command_replies_translate(content: Content) -> None:
    """Every reply to a command has a translation."""
    server, alice, bob = hosted(content, GameSetup(seed=1, cheats=True))
    lines = (
        "/help",
        "/players",
        "/seed",
        "/pos",
        "/biome",
        "/recipes torch",
        "/recipes nothing_like_this",
        "/frobnicate",
        "/give stick 5",
        "/give",
        "/effect swiftness 30",
        "/effect clear",
        "/tp bob",
        "/time set midnight",
        "/time add 100",
        "/time speed 4",
        "/time query",
        "/weather storm",
        "/weather auto",
        "/weather",
        "/clear",
        "/home",
        "/home bob",
        "/sort",
        "/sign hello",
        "/pets",
        "/difficulty",
        "/difficulty hard",
        "/mute bob",
        "/unmute bob",
        "/banlist",
        "/unban nobody",
        "/kick alice",
    )
    type_lines(server, [alice, bob], alice, lines)
    heard = said(alice) + said(bob)
    assert len(heard) > len(lines)
    untouched = [
        line
        for line in heard
        if translate_line(line) == line and "Torches:" not in line
    ]
    assert untouched == [], untouched


def test_chosen_server_lines() -> None:
    """Some lines the server sends come out as written."""
    cases = {
        "You are muted.": "Némítva vagy.",
        "The server is full. Try again later.": (
            "A szerver megtelt. Próbáld újra később."
        ),
        "Day 3 begins": "3. nap kezdődik",
        "Bob is in bed (1/2 sleeping)": "Bob ágyban van (1/2 alszik)",
        "Bob was slain by a slime": "Bob elesett: egy nyálka megölte",
        "Bob unlocked {achievement:first_log}": (
            "Bob megszerezte: {achievement:first_log}"
        ),
        "The difficulty is now Hard": "A nehézség mostantól: Nehéz",
        "Kicked by the host: griefing": None,
    }
    for english, hungarian in cases.items():
        if hungarian is None:
            assert translate_line(english) == english
        else:
            assert translate_line(english) == hungarian


def test_deaths_and_achievements_from_a_game(content: Content) -> None:
    """A death line a real game sends is translated."""
    server, alice, bob = hosted(content, GameSetup(seed=1))
    game = server.game
    player = game.players[next(iter(game.players))]
    game.hurt_player(player, 1000, "drowned")
    step(server, [alice, bob], 2)
    deaths = [m.text for m in alice.chat if m.kind is ChatKind.DEATH]
    assert deaths
    assert all(translate_line(text) != text for text in deaths)


def test_join_notices_translate() -> None:
    """The notices about joining and leaving are translated."""
    kicked = describe_end("Kicked by the host: spam", joined=True)
    assert kicked == "A házigazda kirúgott: spam"
    assert describe_end("The server closed", joined=True) == (
        "A szervert leállították."
    )
    assert describe_end(
        "The server is full. Try again later.", joined=False
    ) == ("A szerver megtelt. Próbáld újra később.")
    error = ConnectionRefusedError()
    text = describe_connect_error(error, "example.test", 1234)
    assert "example.test:1234" in text
    assert "Nobody" not in text


def test_every_creature_name_is_translated() -> None:
    """Boss and creature names, with their English articles, have entries."""
    from sch5n.game.mobs import KINDS  # ruff: ignore[import-outside-top-level]

    names = catalog()
    for kind in KINDS.values():
        assert kind.display_name in names, kind.display_name
        assert kind.article_name in names, kind.article_name


def test_the_names_of_creatures_in_a_line_are_translated() -> None:
    """A death or a boss line shows the creature's Hungarian name.

    Only creature names are translated, never the values around them, so a
    player called like an item keeps their name.
    """
    assert translate_line("The Slime Baron fell") == ("A Nyálkabáró elbukott")
    assert translate_line("Torch was slain by a zombie") == (
        "Torch elesett: egy zombi megölte"
    )
    assert translate_line("Bob was slain by the Bog Hag") == (
        "Bob elesett: a Mocsárboszorkány megölte"
    )


def test_boss_names_start_with_a_consonant() -> None:
    """The boss lines say "A", which only fits a name that starts like that."""
    from sch5n.game.mobs import KINDS  # ruff: ignore[import-outside-top-level]

    names = catalog()
    for kind in KINDS.values():
        if kind.boss:
            assert names[kind.display_name][0].lower() not in "aáeéiíoóöőuúüű"


def test_every_command_note_is_translated() -> None:
    """The note beside a command in the suggestions has a translation."""
    translated = catalog()
    assert not [
        note
        for note in (*NOTES.values(), *PLAIN_NOTES.values())
        if not translated.get(note, "").strip()
    ]
    assert suggestion_note("", "players") == "Kik vannak online"


def test_every_use_line_is_translated() -> None:
    """A command used wrongly answers in Hungarian, whichever it is."""
    for command in COMMANDS:
        line = f"Use {usage(command)}."
        if command == "tp":
            line = line.removesuffix(".") + ", with players who are here."
        assert translate_line(line) != line, command


def test_usage_lines_name_their_arguments_in_hungarian() -> None:
    """The words in brackets are translated; the ones typed are not."""
    assert translate_usage("/kick <player> [reason]") == (
        "/kick <játékos> [indok]"
    )
    assert translate_usage("/weather [clear|cloudy|rain]") == (
        "/weather [clear|cloudy|rain]"
    )
    assert usage_line("/ban") == "/ban <játékos> [indok]"
    assert suggestion_note("", "unban").startswith("<játékos>")
    # A usage given to a template is translated too.
    assert translate_line("Name an item first. Use /give <item> [n].") == (
        "Add meg előbb a tárgyat. Használat: /give <tárgy> [n]."
    )


@pytest.mark.parametrize("cheats", [True, False])
def test_help_for_one_command_is_translated(*, cheats: bool) -> None:
    """`/help <command>` answers in Hungarian, with or without cheats."""
    for command in COMMANDS:
        for line in help_lines(command, cheats=cheats):
            assert translate_line(line) != line, line


def test_the_whole_help_ends_by_saying_how_to_read_it_all() -> None:
    """The closed chat shows only the end of the list, so that says how."""
    lines = help_lines("")
    assert lines[-1] == HELP_SCROLL
    assert all(translate_line(line) != line for line in lines)
    assert HELP_SCROLL not in help_lines("give")


def test_no_translation_hedges_its_article() -> None:
    """A "a(z)" before a value reads as unfinished; words around it change.

    The line is worded so the value needs no article, whatever it is.
    """
    for file in sorted((path.DATA_DIR / "lang" / "hu").glob("*.json")):
        texts = json.loads(file.read_text(encoding="utf-8"))
        hedged = [k for k, v in texts.items() if "a(z)" in v.lower()]
        assert hedged == [], (file.name, hedged)


def test_the_time_speed_has_a_decimal_comma_in_hungarian() -> None:
    """The server writes "0.5"; a Hungarian screen reads "0,5"."""
    line = "It is 100 ticks into day 2; speed 0.5."
    assert translate_line(line) == "2. nap, 100. tick; sebesség: 0,5."
    assert translate_line("Time now passes at speed 2") == (
        "Az idő mostantól 2 sebességgel telik"
    )


def test_short_times_take_the_unit_word_of_the_language() -> None:
    """A time of "45s" reads "45 mp" in Hungarian."""
    set_language("en")
    assert localized_duration("45s") == "45s"
    set_language("hu")
    assert localized_duration("45s") == "45 mp"
    assert localized_duration("2:30") == "2:30"
    assert translate_line("You have Sticky for 45s.") == (
        "Ragacsos hatása alatt állsz még: 45 mp."
    )
    set_language("en")
