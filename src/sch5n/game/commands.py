# Copyright (c) 2026 Schunche
"""Chat commands that need no knowledge of the connections.

These are `/help`, `/players`, `/recipes` and `/me`. The server itself
handles the host's `/kick`, `/ban`, `/unban`, `/banlist`, `/mute`,
`/unmute` and `/difficulty`, and the cheat commands that work only in a
world with cheats on.

Commands run on the server. Each returns the lines to show only to the
one who typed it, or a line to tell everyone.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sch5n.game.config import Difficulty
from sch5n.game.effects import EffectKind
from sch5n.game.weather import KINDS
from sch5n.i18n import plain, tr, translate_usage
from sch5n.plural import counted
from sch5n.world.biomes import BIOMES

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sch5n.game.content import Content, RecipeSpec, SmeltSpec

MAX_RECIPE_LINES = 6
"""Most recipes `/recipes` lists at once."""
TIMES = {
    "sunrise": 0.25,
    "day": 0.35,
    "noon": 0.5,
    "sunset": 0.75,
    "night": 0.9,
    "midnight": 0.0,
}
"""Moments of the day `/time` knows, see `daylight.phase`."""
DAY_TICKS = 24000
"""Ticks in a day as `/time` counts them, whatever the real tick rate."""
MAX_TIME_SPEED = 100.0
COMMANDS = {
    "help": "[command]",
    "players": "",
    "seed": "",
    "pos": "",
    "biome": "",
    "pets": "[call]",
    "sign": "<text>",
    "recipes": "<item>",
    "me": "<action>",
    "msg": "<player> <text>",
    "sort": "",
    "weather": "[clear|cloudy|rain|storm|fog|snow|auto]",
    "time": "set <moment|ticks> | add <ticks> | speed <n> | query",
    "difficulty": "[peaceful|easy|normal|hard]",
    "locate": "<vault|hut|mine|well|shrine|biome-name>",
    "home": "[player]",
    "tp": "<player> [to-player]",
    "clear": "[player]",
    "kick": "<player> [reason]",
    "ban": "<player> [reason]",
    "unban": "<player>",
    "banlist": "",
    "mute": "<player>",
    "unmute": "<player>",
    "give": "[player] <item> [amount]",
    "effect": "[player] <name|clear> [seconds]",
}
"""Commands and how they are used, in the order `/help` lists them: the ones
everyone uses, then the ones that are for the host."""
MAX_ARGS_SHOWN = 18
"""Longest usage shown beside a suggestion; longer ones are left to /help."""
NOTES = {
    "help": "List the commands",
    "players": "Who is online",
    "seed": "The seed of the generated world",
    "pos": "Where you are, in tiles",
    "biome": "The biome you stand in",
    "pets": "List your tamed wolves, or call them to you",
    "sign": "Write on the nearest sign in reach",
    "locate": "Find the nearest vault, hut, mine, well, shrine, biome (host)",
    "recipes": "How an item is crafted",
    "me": "Do an action in chat",
    "msg": "Whisper to one player",
    "home": "Go to spawn (host: send a player)",
    "weather": "Look at the weather (host: or change it)",
    "tp": "Teleport to a player (host)",
    "sort": "Merge and order your backpack",
    "clear": "Empty an inventory (host)",
    "kick": "Remove a player (host)",
    "ban": "Remove a player for good (host)",
    "unban": "Let a banned player join again (host)",
    "banlist": "List the banned players (host)",
    "mute": "Silence a player (host)",
    "unmute": "Let a player talk again (host)",
    "give": "Give items, to you by default (host)",
    "effect": "Give a status effect or clear them (host)",
    "time": "Look at the time (host: or change it)",
    "difficulty": "Look at how hard the world is (host: or change it)",
}
"""One line on what each command does, shown beside its suggestion."""
PLAIN_NOTES = {
    "time": "Look at the time",
    "weather": "Look at the weather",
    "pets": "List your tamed wolves",
}
"""What the `PLAIN_USAGE` commands do without cheats, where only part of
`NOTES` is true."""
CHEAT_COMMANDS = frozenset({"give", "effect", "tp", "locate", "clear", "home"})
"""Commands that do nothing unless the world has cheats on: they change the
world or give an advantage, whoever they are aimed at."""
PLAIN_USAGE = {"time": "query", "weather": "", "pets": ""}
"""What the commands that are only partly cheats take without cheats: the
rest of their use (setting the time or the sky, calling the wolves over)
needs them."""
ALIASES = {
    "?": "help",
    "list": "players",
    "recipe": "recipes",
    "w": "msg",
    "whisper": "msg",
    "tell": "msg",
}
PLAYER_COMMANDS = frozenset({
    "msg",
    "kick",
    "ban",
    "mute",
    "unmute",
    "tp",
    "home",
    "clear",
})
PLACES = ("vault", "hut", "mine", "well", "shrine")
"""Structures `/locate` finds, besides the biomes."""
FIRST_CHOICES = {
    "difficulty": tuple(difficulty.value for difficulty in Difficulty),
    "weather": (*KINDS, "auto"),
    "locate": (*PLACES, *BIOMES),
    "pets": ("call",),
}
"""The values a command takes as its one argument."""
TP_ARGUMENTS = 2
"""`/tp <who> [to-player]` takes two players."""
TIME_WORDS = ("set", "add", "speed", "query")
HELP_CHAT = "T, Enter or / opens the chat, Esc closes it."
"""The help line on opening the chat; a client with other keys for it words
the line again."""
HELP = (
    "Commands (type / to browse them, Tab to complete):",
    HELP_CHAT,
)
HELP_SCROLL = (
    "Open the chat and scroll up (PgUp) to read the list from the top."
)
"""The last line of the whole list: the closed chat shows only its end."""


@dataclass(frozen=True, slots=True)
class CommandResult:
    """What a command wants shown."""

    private: tuple[str, ...] = ()
    """Lines for the sender alone."""
    public: str = ""
    """A line for everyone."""


def describe_recipe(recipe: RecipeSpec, content: Content) -> str:
    """Write a recipe in one line, like `2 Oak Planks: 2x2 stick`.

    Returns:
        str: The description.

    """
    items = content.items

    def label(names: Iterable[str]) -> str:
        return "/".join(items[name].spec.name for name in names)

    made = items[recipe.result.item].spec.name
    if recipe.result.amount > 1:
        made = counted(recipe.result.amount, made)
    if recipe.pattern:
        needs = ", ".join(
            f"{symbol} = {label(recipe.choices(symbol))}"
            for symbol in sorted(recipe.key)
        )
        shape = f"{len(recipe.pattern[0])}x{len(recipe.pattern)}"
        return f"{made}: {shape} grid, {needs}"
    counts: dict[str, int] = {}
    for name in recipe.ingredients:
        counts[name] = counts.get(name, 0) + 1
    needs = ", ".join(
        counted(amount, label([name])) for name, amount in counts.items()
    )
    return f"{made}: {needs}"


def describe_smelting(smelt: SmeltSpec, content: Content) -> str:
    """Write what a furnace makes of an item in one line.

    Returns:
        str: Like `Iron Ingot: smelt Iron Ore in a furnace`.

    """
    items = content.items
    made = items[smelt.result.item].spec.name
    if smelt.result.amount > 1:
        made = counted(smelt.result.amount, made)
    return f"{made}: smelt {items[smelt.input].spec.name} in a furnace"


def recipes_for(query: str, content: Content) -> tuple[str, ...]:
    """Find recipes, crafted or smelted, whose result matches a name.

    Returns:
        tuple[str, ...]: Descriptions; a hint when nothing matches.

    """
    query = plain(query.strip().replace("_", " "))

    def called(name: str) -> bool:
        spec = content.items[name].spec
        # The id too, which is what completion offers: "mason table" for
        # the Mason's Table, "glass block" for Glass.
        words = f"{name.replace("_", " ")} {spec.name} {tr(spec.name)}"
        return query in plain(words)

    found = [
        describe_recipe(recipe, content)
        for recipe in content.recipes
        if not query or called(recipe.result.item)
    ]
    found += [
        describe_smelting(smelt, content)
        for smelt in content.smelting.values()
        if query and called(smelt.result.item)
    ]
    if not found:
        return (f"No recipe makes {quoted(query)}.",)
    shown = found[:MAX_RECIPE_LINES]
    if len(found) > len(shown):
        shown.append(f"...and {len(found) - len(shown)} more. Be specific.")
    return tuple(shown)


def craftable(content: Content) -> list[str]:
    """Name the items `/recipes` has something to say about.

    Returns:
        list[str]: Items a recipe makes or a furnace smelts.

    """
    return sorted({
        *(recipe.result.item for recipe in content.recipes),
        *(smelt.result.item for smelt in content.smelting.values()),
    })


def needs_cheats(text: str) -> bool:
    """Tell whether a command line is a cheat, refused in a world without.

    The server asks this before running any command, whoever sent it, so a
    cheat is refused the same way for the host and for guests. Moderation,
    `/difficulty` and the commands that only tell something are no cheats.

    Returns:
        bool: Whether the line needs a world with cheats on.

    """
    command, _, argument = text.strip().removeprefix("/").partition(" ")
    command = ALIASES.get(command.lower(), command.lower())
    if command in CHEAT_COMMANDS:
        return True
    if command not in PLAIN_USAGE:
        return False
    word = argument.strip().lower().partition(" ")[0]
    return word not in {"", *PLAIN_USAGE[command].split()}


def note(command: str, *, cheats: bool = True) -> str:
    """Say what a command does.

    Returns:
        str: Its line from `NOTES`; without `cheats`, only what works
        without them.

    """
    if not cheats and command in PLAIN_NOTES:
        return PLAIN_NOTES[command]
    return NOTES[command]


def quoted(text: str) -> str:
    """Put what a player typed in single quotes, as it was typed.

    Returns:
        str: The text in quotes, never the escaped form `repr` gives a
        word with an apostrophe or a backslash.

    """
    return f"'{text}'"


def usage(command: str, *, cheats: bool = True) -> str:
    """How a command is used.

    Returns:
        str: Like `/give <item> [amount]`; without `cheats` only what works
        without them.

    """
    args = COMMANDS[command]
    if not cheats:
        args = PLAIN_USAGE.get(command, args)
    return f"/{command} {args}".strip()


def listed(*, cheats: bool) -> list[str]:
    """Name the commands to show, hiding the cheat ones when they are off.

    Returns:
        list[str]: The commands, in their usual order.

    """
    return [
        command
        for command in COMMANDS
        if cheats or command not in CHEAT_COMMANDS
    ]


def completions(  # ruff: ignore[too-many-arguments]
    text: str,
    players: Iterable[str],
    items: Iterable[str],
    *,
    cheats: bool = True,
    made: Iterable[str] | None = None,
    me: str = "",
) -> list[str]:
    """Words that could finish the last word of a chat line.

    Only lines that start with a slash complete. What is offered follows the
    command's arguments: only values valid at that position, none once the
    command is complete, and never a word already typed. Names with spaces
    are skipped for players; items use underscores. Without `cheats` the
    cheat commands and their cheat arguments are left out. `/recipes` offers
    the items in `made` (those with a recipe) instead of all of `items`.
    `/msg` leaves out `me`, the sender, who cannot whisper to themselves.

    Returns:
        list[str]: Sorted candidates for the word being typed.

    """
    if not text.startswith("/"):
        return []
    words = text[1:].split(" ")
    prefix = words[-1].lower()
    if len(words) == 1:
        pool: Iterable[str] = listed(cheats=cheats)
    else:
        command = ALIASES.get(words[0].lower(), words[0].lower())
        typed = [word.lower() for word in words[1:-1]]
        if command in {"recipes", "recipe"} and made is not None:
            items = made
        if command == "msg":
            players = [name for name in players if name != me]
        pool = [
            word
            for word in _arguments(
                command, typed, players, items, cheats=cheats
            )
            if word.lower() not in typed
        ]
    return sorted(w for w in set(pool) if w.lower().startswith(prefix))


def _time_arguments(typed: list[str]) -> Iterable[str]:
    if not typed:
        return tuple(TIME_WORDS)
    if typed == ["set"]:
        return TIMES
    return ()


def _give_arguments(
    typed: list[str], names: list[str], items: Iterable[str], players: set[str]
) -> Iterable[str]:
    if not typed:
        return (*items, *names)
    if len(typed) == 1 and typed[0] in players:
        return items
    return ()


def _effect_arguments(
    typed: list[str], names: list[str], players: set[str]
) -> Iterable[str]:
    kinds = (*(kind.value for kind in EffectKind), "clear")
    if not typed:
        return (*kinds, *names)
    if len(typed) == 1 and typed[0] in players:
        return kinds
    return ()


def _arguments(
    command: str,
    typed: list[str],
    players: Iterable[str],
    items: Iterable[str],
    *,
    cheats: bool,
) -> Iterable[str]:
    """Find what may come after the arguments already `typed` (lowercase).

    Returns:
        Iterable[str]: The values valid at that position, maybe none.

    """
    names = _names(players)
    first = not typed
    pool: Iterable[str] = ()
    if not cheats and (command in CHEAT_COMMANDS or command in PLAIN_USAGE):
        return _plain_arguments(command, typed)
    match command:
        case "time":
            pool = _time_arguments(typed)
        case _ if first and command in FIRST_CHOICES:
            pool = FIRST_CHOICES[command]
        case "recipes" if first:
            pool = items
        case "give":
            pool = _give_arguments(typed, names, items, _lower(players))
        case "effect":
            pool = _effect_arguments(typed, names, _lower(players))
        case "tp" if len(typed) < TP_ARGUMENTS:
            pool = names
        case _ if first and command in PLAYER_COMMANDS:
            pool = names
    return pool


def _plain_arguments(command: str, typed: list[str]) -> Iterable[str]:
    """Find what may come after `typed` in a world without cheats.

    Returns:
        Iterable[str]: Only `query` after `/time`, else nothing.

    """
    return ("query",) if command == "time" and not typed else ()


def _names(players: Iterable[str]) -> list[str]:
    return [name for name in players if " " not in name]


def _lower(players: Iterable[str]) -> set[str]:
    return {name.lower() for name in players}


def suggestion_note(
    before: str, word: str, *, cheats: bool = True, room: int | None = None
) -> str:
    """Say what a suggested word is, if it is a command.

    With little `room` (characters) its arguments go first, so what the
    command does is not cut off, which is what tells commands apart.

    Returns:
        str: Its arguments and what it does; empty for other words and,
        without `cheats`, for the cheat commands.

    """
    if " " in before or word not in listed(cheats=cheats):
        return ""
    args = usage(word, cheats=cheats).removeprefix(f"/{word}").strip()
    args = translate_usage(args)
    text = tr(note(word, cheats=cheats)) if word in NOTES else ""
    short = args if len(args) <= MAX_ARGS_SHOWN else ""
    if room is not None and len(short) + 2 + len(text) > room:
        short = ""
    return f"{short}  {text}".strip()


def usage_line(text: str, *, cheats: bool = True) -> str:
    """Find the usage of the command being typed, for a hint.

    Returns:
        str: Empty if `text` is not a known command, or is a cheat command
        and `cheats` is off.

    """
    if not text.startswith("/"):
        return ""
    name = text[1:].split(" ", maxsplit=1)[0].lower()
    name = ALIASES.get(name, name)
    if name not in listed(cheats=cheats):
        return ""
    return translate_usage(usage(name, cheats=cheats))


def _help_line(command: str, *, cheats: bool) -> str:
    """Write how a command is used and what it does, as `/help` lists it.

    Returns:
        str: The usage and the note, two spaces apart.

    """
    return f"{usage(command, cheats=cheats)}  {note(command, cheats=cheats)}"


def help_lines(topic: str, *, cheats: bool = True) -> tuple[str, ...]:
    """Explain all commands, or the usage of one.

    Returns:
        tuple[str, ...]: Lines to show. A cheat command is left out when
        `cheats` is off, as if it did not exist.

    """
    name = (topic.split() or [""])[0].lstrip("/").lower()
    name = ALIASES.get(name, name)
    shown = listed(cheats=cheats)
    if name in shown:
        return (_help_line(name, cheats=cheats),)
    if name:
        return (unknown_command(name, cheats=cheats),)
    return (
        *HELP,
        *(_help_line(name, cheats=cheats) for name in shown),
        HELP_SCROLL,
    )


def unknown_command(command: str, *, cheats: bool = True) -> str:
    """Tell that a command does not exist, suggesting a close one.

    Returns:
        str: The message.

    """
    close = difflib.get_close_matches(
        command.lower(), listed(cheats=cheats), n=1
    )
    hint = f" Did you mean /{close[0]}?" if close else " Try /help."
    return f"Unknown command /{command}.{hint}"


def run_command(
    text: str,
    sender: str,
    players: list[str],
    content: Content,
    *,
    cheats: bool = True,
) -> CommandResult:
    """Run a chat line that starts with a slash.

    `cheats` is whether the world has cheats on, which `/help` tells of.

    Returns:
        CommandResult: What to show.

    """
    command, _, argument = text.removeprefix("/").partition(" ")
    argument = argument.strip()
    match command.lower():
        case "" | "help" | "?":
            return CommandResult(help_lines(argument, cheats=cheats))
        case "players" | "list":
            return CommandResult((
                f"{len(players)} online: {", ".join(players)}",
            ))
        case "recipes" | "recipe":
            return CommandResult(
                recipes_for(argument, content)
                if argument
                else (f"Name an item first. Use {usage("recipes")}.",)
            )
        case "me" if argument:
            return CommandResult(public=f"* {sender} {argument}")
        case "me":
            return CommandResult((f"Say what you do. Use {usage("me")}.",))
        case _:
            return CommandResult((unknown_command(command, cheats=cheats),))
