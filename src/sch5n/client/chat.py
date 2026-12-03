# Copyright (c) 2026 Schunche
"""The chat box: recent lines over the game, and a field to type in."""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.chat_style import (
    KIND_COLORS,
    Mark,
    clock_text,
    name_marks,
    whisper_verb,
)
from sch5n.client.nicknames import Nicknames
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.textedit import CTRL, TextEdit
from sch5n.client.window import (
    CharEvent,
    KeyEvent,
    MouseButtonEvent,
    ScrollEvent,
)
from sch5n.game.chat import MAX_CHAT_LENGTH, ChatKind, sanitize
from sch5n.game.commands import HELP_CHAT, suggestion_note, usage_line
from sch5n.i18n import tr, translate_line
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.render.text import TextRenderer
    from sch5n.client.style import Style
    from sch5n.client.ui import Measures
    from sch5n.client.window import Event
    from sch5n.game.achievements import AchievementDef
    from sch5n.net.protocol import ChatMessage

TEXT_SIZE = 16
PANEL_ALPHA = 0.9
"""Opacity of the open chat's panel, high enough to read it over snow."""
ROW_ALPHA = 0.8
"""Opacity of the dark band behind each recent line of the closed chat."""
ROW_SHADE = 0.5
"""How much of the theme's button colour the recent lines' band keeps: the
rest is black, so the colours of the lines read over a bright noon sky."""
LINE_GAP = 2
PADDING = 8
COUNTER_ROOM = 20
"""The counter of typed characters shows when this few are left."""
COUNTER_FLASH = 0.5
"""Seconds the counter flashes after typing was refused."""
SHOWN_LINES = 8
"""Lines visible at once while typing."""
RECENT_LINES = 6
"""Lines shown while the box is closed, as long as they are recent."""
SHOW_SECONDS = 10
"""How long a new line stays on screen while the box is closed."""
FADE_SECONDS = 1.5
MAX_WIDTH = 520
WIDTH_SHARE = 0.45
"""Largest share of the window the chat takes."""
DEFAULT_FITS = 60
"""Characters per line assumed before the chat has been drawn."""
MAX_SENT_HISTORY = 50
MAX_ENTRIES = 200
"""Lines kept to scroll back to, twice what the server sends on joining. The
open box wraps every one of them each frame (a few milliseconds for 200), so
a long session must not make it slower and slower."""
HINT_WORDS = 8
"""Suggestions listed above the box."""
PAGE_LINES = 4
"""Lines the page keys scroll."""
STRIPE = 3
"""Width in pixels of the bar before lines the game wrote."""
TIP_PREFIX = "Tip: "
"""Before the text of a tip, so it reads as one."""
PLACEHOLDER = "Type a message, or / for commands"
"""Shown dim in the empty box, so it says what it takes."""


@dataclass(frozen=True, slots=True)
class ShownLine:
    """One line of the chat as it is drawn."""

    text: str
    kind: ChatKind
    alpha: float
    """Opacity: lines fade out some time after they came."""
    marks: tuple[Mark, ...] = ()
    """Names in it that are drawn in the colour of their player."""
    stamp: int = 0
    """When it was said, in seconds since 1970; zero if unknown."""


@dataclass(frozen=True, slots=True)
class ChatShape:
    """What the chat shows in the room it has."""

    lines: list[ShownLine]
    """Screen lines, oldest first."""
    rows: int
    """Suggestions listed above the box."""
    hint: bool
    """Whether the usage line shows above the box."""
    height: float
    line_height: float
    char_width: int


@dataclass(frozen=True, slots=True)
class ChatFrame:
    """Where the chat is drawn, and the time that fades its old lines."""

    area: Rect
    tick: int
    tick_rate: int
    mouse: tuple[float, float] | None = None
    """Where the mouse is, to show the time of the line under it."""
    hang: bool = False
    """Whether the chat hangs from the top of `area`, as under the hotbar:
    the suggestions then go under the box instead of above it."""
    touch: bool = False
    """Whether it is on a touch screen, which has no Enter or Escape of its
    own: the box gets a button for them."""


def chat_width(screen_width: float) -> int:
    """Tell how wide the chat is in a window.

    Returns:
        int: Pixels.

    """
    return min(MAX_WIDTH, int(screen_width * WIDTH_SHARE))


ITEM_LINK = re.compile(r"\{item:([a-z0-9_]+)\}")
"""How an item is written in a chat message: `{item:oak_planks}`."""


def item_token(name: str) -> str:
    """Write an item as it travels in a chat message.

    Returns:
        str: The token.

    """
    return f"{{item:{name}}}"


LINK_BASE = 0xE000
"""First private character; item number `i` is `chr(LINK_BASE + i)`."""
LINK_CELLS = 2
"""Characters a link takes on a line: just room for the picture."""
LINK_ICON = 16
"""Side in pixels of the box an item picture is drawn in."""
LINK_RUN = re.compile(r"([\ue000-\uf8ff])\1")

ACHIEVEMENT_LINK = re.compile(r"\{achievement:([a-z0-9_]+)\}")
"""How an achievement is written in a chat message:
`{achievement:first_log}`. It shows as the title."""
TITLE_BASE = 0xF0000
"""Private characters from here mark where an achievement title starts;
achievement number `i` is `chr(TITLE_BASE + i)`."""
TITLE_END = chr(0xFFFFD)
"""Marks where an achievement title ends."""
TITLE_LIMIT = 0xFFFFD - TITLE_BASE
"""How many achievements the start marks can tell apart."""
LINK_UNDERLINE = 1
"""Height in pixels of the line under a linked title."""


class LinkKind(StrEnum):
    """What a hoverable part of a chat line stands for."""

    ITEM = "item"
    ACHIEVEMENT = "achievement"


@dataclass(frozen=True, slots=True)
class ChatLink:
    """A hoverable part of a chat line."""

    kind: LinkKind
    name: str
    """Item name or achievement id."""


def link_label(index: int) -> str:
    """Write how an item link reads on screen: blank room for its picture.

    Each item has its own private character, so the picture can be found
    again in a wrapped line.

    Returns:
        str: The label, `LINK_CELLS` characters long.

    """
    return chr(LINK_BASE + index) * LINK_CELLS


def title_label(index: int, title: str) -> str:
    """Write how an achievement link reads on screen.

    It is the title, between marks that say which achievement it is.

    Returns:
        str: The label.

    """
    return f"{chr(TITLE_BASE + index)}{title}{TITLE_END}"


def show_links(
    text: str,
    labels: dict[str, str],
    titles: dict[str, str] | None = None,
) -> str:
    """Replace link tokens by how they show; unknown ones stay.

    Args:
        text: A chat message.
        labels: Every item by item name; its order numbers the items.
        titles: Every achievement title by achievement id; its order
            numbers the achievements.

    Returns:
        str: The text as shown.

    """
    names = list(labels)
    ids = list(titles or {})

    def label(found: re.Match[str]) -> str:
        name = found.group(1)
        if name not in labels:
            return found.group(0)
        return link_label(names.index(name))

    def title(found: re.Match[str]) -> str:
        name = found.group(1)
        if titles is None or name not in titles:
            return found.group(0)
        return title_label(ids.index(name), titles[name])

    return ACHIEVEMENT_LINK.sub(title, ITEM_LINK.sub(label, text))


def achievement_titles(
    achievements: Iterable[AchievementDef],
) -> dict[str, str]:
    """Name the achievements chat links can show, in the language in use.

    Returns:
        dict[str, str]: Each title, translated, by achievement id.

    """
    return {a.id: tr(a.title) for a in achievements}


def cell_positions(
    text: Measures, line: str, links: list[int], char_w: float
) -> Callable[[int], float]:
    """Find where each character of a chat line starts.

    Text is measured, so a name or title drawn over its place lines up in
    any font, not only in one whose letters are all as wide. An item link
    is `LINK_CELLS` cells of `char_w`.

    Returns:
        Callable[[int], float]: Pixels from the line's start to the
        character at an index.

    """
    starts = sorted(links)

    def x_at(index: int) -> float:
        width = 0.0
        done = 0
        for start in starts:
            if start >= index:
                break
            width += (
                text.measure(line[done:start], TEXT_SIZE)[0]
                if start > done
                else 0
            )
            width += LINK_CELLS * char_w
            done = start + LINK_CELLS
        if index > done:
            width += text.measure(line[done:index], TEXT_SIZE)[0]
        return width

    return x_at


def split_titles(
    line: str, ids: list[str]
) -> tuple[str, list[tuple[int, str, str]]]:
    """Take the marks out of a screen line.

    Returns:
        tuple[str, list[tuple[int, str, str]]]: The line as drawn and, for
        each achievement title in it, where it starts, its text and the
        achievement id.

    """
    plain: list[str] = []
    found: list[tuple[int, str, str]] = []
    start = 0
    name: str | None = None
    for char in line:
        index = ord(char) - TITLE_BASE
        if 0 <= index < TITLE_LIMIT:
            start = len(plain)
            name = ids[index] if index < len(ids) else None
        elif char == TITLE_END:
            if name is not None:
                found.append((start, "".join(plain[start:]), name))
            name = None
        else:
            plain.append(char)
    return "".join(plain), found


def carry_titles(lines: list[str]) -> list[str]:
    """Break titles over wrapped lines so each line knows its links.

    A title cut by the end of a line is closed there and opened again on
    the next.

    Returns:
        list[str]: The lines, with marks added where a title is broken.

    """
    carried: list[str] = []
    open_mark = ""
    for text in lines:
        line = open_mark + text
        open_mark = ""
        for char in line:
            if TITLE_BASE <= ord(char) < TITLE_BASE + TITLE_LIMIT:
                open_mark = char
            elif char == TITLE_END:
                open_mark = ""
        carried.append(line + TITLE_END if open_mark else line)
    return carried


def format_line(
    message: ChatMessage,
    labels: dict[str, str] | None = None,
    titles: dict[str, str] | None = None,
    chat_keys: str | None = None,
) -> str:
    """Write a chat message as shown on screen.

    `chat_keys` names the keys that open the chat when they are not the
    usual ones (empty for none), so the help line about them is right.

    Returns:
        str: The line.

    """
    match message.kind:
        case ChatKind.CHAT:
            text = show_links(message.text, labels or {}, titles)
            return f"<{message.sender}> {text}"
        case ChatKind.JOIN:
            return tr("{name} joined the game", name=message.sender)
        case ChatKind.LEAVE:
            return tr("{name} left the game", name=message.sender)
        case ChatKind.WHISPER:
            text = show_links(message.text, labels or {}, titles)
            verb = whisper_verb()
            return f"{message.sender}{verb}{message.target}: {text}"
        case ChatKind.SYSTEM | ChatKind.DEATH | ChatKind.ACHIEVEMENT:
            # Made by the game in English; translated now, so a language
            # change also applies to the lines already in the log.
            text = translate_line(message.text)
            if chat_keys is not None and message.text == HELP_CHAT:
                text = (
                    tr(
                        "Open the chat with {keys} or /, close it with Esc.",
                        keys=chat_keys,
                    )
                    if chat_keys
                    else tr("Open the chat with /, close it with Esc.")
                )
            elif message.text == HELP_CHAT:
                text = tr(HELP_CHAT)
            return show_links(text, labels or {}, titles)
        case ChatKind.TIP:
            return f"{tr(TIP_PREFIX)}{translate_line(message.text)}"


def wrap(text: str, fits: int) -> list[str]:
    """Break text into lines of at most `fits` characters.

    Words longer than a line are split. Wrapping counts characters, which
    suits the game's monospaced fonts.

    Returns:
        list[str]: At least one line.

    """
    fits = max(1, fits)
    lines: list[str] = []
    current = ""
    for word in text.split(" "):
        while len(word) > fits:
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:fits])
            word = word[fits:]  # ruff: ignore[redefined-loop-name]
        joined = f"{current} {word}" if current else word
        if len(joined) > fits:
            lines.append(current)
            current = word
        else:
            current = joined
    lines.append(current)
    return lines


@dataclass(slots=True)
class Entry:
    """A received line and when it arrived."""

    message: ChatMessage
    tick: int
    stamp: int = 0
    """When the line was said; the arrival if the server did not say."""


def clip(text: str, fits: int) -> str:
    """Cut text to `fits` characters, ending with `...` if it was cut.

    Returns:
        str: The text, or its start and `...`.

    """
    if len(text) <= fits:
        return text
    if fits <= len("..."):
        return text[:fits]
    return text[: fits - len("...")] + "..."


def word_start(text: str) -> int:
    """Find where the last word of a chat line starts, after any slash.

    Returns:
        int: Index into `text`.

    """
    start = text.rfind(" ") + 1
    return start or int(text.startswith("/"))


class Suggest:
    """The words the popup offers, and which one is lit."""

    def __init__(self, chat: ChatBox) -> None:
        """Offer words for what `chat` has typed."""
        self.chat = chat
        self.choice = 0
        """Index of the lit option."""
        self.moved = False
        """Whether the person picked one, so Enter should take it."""
        self._seen = ""
        self._hidden = ""
        self._cycle: tuple[list[str], str] | None = None
        """Options being stepped through with Tab, and the text they made."""

    def show(self) -> None:
        """Bring the popup back after it was dismissed."""
        self._hidden = ""

    def options(self) -> list[str]:
        """Find the words that could finish the word being typed.

        Returns:
            list[str]: Empty when nothing is offered or it was dismissed.

        """
        edit = self.chat.edit
        before = edit.text[: edit.caret]
        if self._cycle is not None:
            if before == self._cycle[1]:
                self._seen = before
                return self._cycle[0]
            self._cycle = None
        if before != self._seen:
            self._seen = before
            self.choice = 0
            self.moved = False
        if not before.startswith("/") or before == self._hidden:
            return []
        found = self.chat.complete(before)
        word = before[word_start(before) :]
        if found == [word]:
            return []
        self.choice = min(self.choice, max(0, len(found) - 1))
        return found

    def move(self, step: int) -> None:
        """Light another option, wrapping around."""
        found = self.options()
        if found:
            self.choice = (self.choice + step) % len(found)
            self.moved = True

    def accept(self) -> bool:
        """Complete the word with the lit option.

        Returns:
            bool: Whether there was an option to take.

        """
        found = self.options()
        if not found:
            return False
        edit = self.chat.edit
        self._cycle = None
        before = edit.text[: edit.caret]
        edit.anchor = word_start(before)
        edit.type(found[self.choice] + " ")
        return True

    def cycle(self, step: int) -> None:
        """Put the next (or previous) option in the word, Tab by Tab.

        A lone option is taken whole; the list stays up while cycling.
        """
        found = self.options()
        if not found:
            return
        if len(found) == 1:
            self.accept()
            return
        if self._cycle is not None or step < 0:
            self.choice = (self.choice + step) % len(found)
        edit = self.chat.edit
        edit.anchor = word_start(edit.text[: edit.caret])
        edit.type(found[self.choice])
        self.moved = True
        self._cycle = (found, edit.text[: edit.caret])
        self._seen = self._cycle[1]

    def dismiss(self) -> bool:
        """Hide the popup until the next key.

        Returns:
            bool: Whether a popup was showing.

        """
        if not self.options():
            return False
        edit = self.chat.edit
        self._hidden = edit.text[: edit.caret]
        return True

    def ghost(self) -> str:
        """Give the rest of the lit option, to show greyed out.

        Returns:
            str: Empty unless the caret is at the end of the text.

        """
        found = self.options()
        edit = self.chat.edit
        if not found or edit.caret != len(edit.text):
            return ""
        word = edit.text[word_start(edit.text) :]
        return found[self.choice][len(word) :]


class ChatBox:
    """Chat lines, the typed text, and how both are drawn."""

    def __init__(self) -> None:
        """Start closed and empty."""
        self.entries: list[Entry] = []
        self.open = False
        self.edit = TextEdit("", MAX_CHAT_LENGTH)
        self.refused_at: float | None = None
        """When typing last hit the longest message (`time.monotonic`), for
        the counter to flash."""
        self.scroll = 0
        """Lines scrolled back from the newest."""
        self.complete: Callable[[str], list[str]] = lambda _text: []
        """Words that could finish the text before the caret."""
        self.cheats = True
        """Whether the world has cheats on: the hints leave out what only
        works with them when not."""
        self.chat_keys: Callable[[], str | None] = lambda: None
        """Names of the keys that open the chat when they are not the
        usual ones; `None` for the usual ones."""
        self.labels: dict[str, str] = {}
        """Display name of every item by item name, for item links."""
        self.draw_icon: Callable[
            [SpriteBatch, str, tuple[float, float, float], float], None
        ] = lambda _batch, _item, _box, _alpha: None
        """Draws an item's picture in a square `(x, y, size)`."""
        self.titles: dict[str, str] = {}
        """Title of every achievement by id, for achievement links."""
        self.nicknames = Nicknames()
        """The viewer's Steam nicknames for the players, shown in place of
        their names."""
        self.link_rects: list[
            tuple[tuple[float, float, float, float], ChatLink]
        ] = []
        """Where links were drawn last, with what they stand for."""
        self.sent: list[str] = []
        self.suggest = Suggest(self)
        """The popup of words that could finish the typed one."""
        self._recall: int | None = None
        self.draft = ""
        """What was typed when Escape closed the box, given back when it
        opens again to type a message (not a command prefix)."""
        self._pending = ""
        self._fits = DEFAULT_FITS
        """Characters per line as the chat was last drawn, so scrolling
        counts the lines the way they were broken."""
        self.field_rect: Rect | None = None
        """Where the typing field was drawn last, for the on-screen
        keyboard."""
        self.button_rect: Rect | None = None
        """Where the Send (Close, with nothing typed) button of a touch
        screen was drawn last, beside the field; it presses Enter."""
        self.log_rect: Rect | None = None
        """Where the open box showed its lines last, for a finger to drag
        along and scroll them."""

    @property
    def text(self) -> str:
        """What is typed."""
        return self.edit.text

    @text.setter
    def text(self, value: str) -> None:
        self.edit.text = value

    def add(self, message: ChatMessage, tick: int) -> None:
        """Take in a line. A scrolled back view stays where it is."""
        self.entries.append(
            Entry(message, tick, message.stamp or int(time.time()))
        )
        if self.scroll:
            self.scroll += 1
        if len(self.entries) > MAX_ENTRIES:
            del self.entries[: len(self.entries) - MAX_ENTRIES]

    def start(self, prefix: str = "") -> None:
        """Open the box to type: with `prefix`, or with the draft kept."""
        self.open = True
        self.text = prefix or self.draft
        self.draft = ""
        self.scroll = 0
        self._recall = None

    def close(self) -> None:
        """Stop typing, dropping what was typed."""
        self.open = False
        self.text = ""
        self.scroll = 0
        self._recall = None

    def type(self, chars: str) -> None:
        """Add printable characters, up to the longest message.

        What does not fit is dropped, and the counter flashes.
        """
        before = len(self.edit.text)
        selected = len(self.edit.selected_text())
        self.edit.type(chars)
        wanted = sum(c.isprintable() for c in chars)
        if len(self.edit.text) - before + selected < wanted:
            self.refused_at = time.monotonic()

    def _counter(self) -> str:
        """Tell how much of the longest message is typed, near the limit.

        Returns:
            str: Like "152/160"; empty while there is plenty of room.

        """
        used = len(self.edit.text)
        if used + COUNTER_ROOM < MAX_CHAT_LENGTH:
            return ""
        return f"{used}/{MAX_CHAT_LENGTH}"

    def _flashing(self) -> bool:
        """Whether typing was just refused for being too long.

        Returns:
            bool: True for a moment after the limit was hit.

        """
        return (
            self.refused_at is not None
            and time.monotonic() - self.refused_at < COUNTER_FLASH
        )

    def insert_item(self, name: str) -> None:
        """Put a link to an item at the caret, opening the box if needed."""
        if not self.open:
            self.start()
        self.edit.type(f"{item_token(name)} ")

    def backspace(self) -> None:
        """Delete the character before the caret."""
        self.edit.backspace()

    def tab(self, *, back: bool = False) -> None:
        """Cycle through the options, backwards with shift."""
        self.suggest.cycle(-1 if back else 1)

    def submit(self) -> str:
        """Finish typing.

        Returns:
            str: The cleaned message to send, empty if there is none.

        """
        text = sanitize(self.text)
        if text and (not self.sent or self.sent[-1] != text):
            self.sent.append(text)
            del self.sent[:-MAX_SENT_HISTORY]
        self.close()
        return text

    def recall(self, step: int) -> None:
        """Bring back an earlier sent message (`step` -1) or return (+1)."""
        if not self.sent:
            return
        if self._recall is None:
            if step >= 0:
                return
            self._pending = self.text
            self._recall = len(self.sent)
        self._recall += step
        if self._recall >= len(self.sent):
            self._recall = None
            self.text = self._pending
            return
        self._recall = max(0, self._recall)
        self.text = self.sent[self._recall]

    def scroll_by(self, lines: int, total: int) -> None:
        """Look further back (positive) or forward, within `total` lines."""
        limit = max(0, total - SHOWN_LINES)
        self.scroll = max(0, min(limit, self.scroll + lines))

    def handle(  # ruff: ignore[complex-structure, too-many-branches]
        self,
        event: Event,
        clipboard: Callable[[], str],
        set_clipboard: Callable[[str], None] = lambda _text: None,
    ) -> str:
        """React to input while the box is open.

        Returns:
            str: A message to send, empty for none.

        """
        if not (isinstance(event, KeyEvent) and event.key == keys.KEY_ESCAPE):
            self.suggest.show()
        match event:
            case CharEvent(char=char):
                self.type(char)
            # A held Escape or Enter acts once: not a second time after the
            # suggestions went away or a completion was taken.
            case (
                KeyEvent(action=keys.RELEASE)
                | KeyEvent(
                    key=keys.KEY_ESCAPE | keys.KEY_ENTER | keys.KEY_KP_ENTER,
                    action=keys.REPEAT,
                )
            ):
                pass
            case KeyEvent(key=keys.KEY_ESCAPE):
                if not self.suggest.dismiss():
                    # Not lost: the player may have wanted to look at the
                    # world, or at the log, first. A lone "/" is no draft.
                    draft = self.text if self.text.strip("/ ") else ""
                    self.close()
                    self.draft = draft
            case KeyEvent(key=keys.KEY_ENTER | keys.KEY_KP_ENTER):
                if self.suggest.moved and self.suggest.accept():
                    return ""
                return self.submit()
            case KeyEvent(key=keys.KEY_TAB, mods=mods):
                self.tab(back=bool(mods & keys.MOD_SHIFT))
            case KeyEvent(key=keys.KEY_V, mods=mods) if mods & CTRL:
                # Through `type`, so a paste cut at the longest message
                # flashes the counter like typing does.
                self.type(clipboard())
            case KeyEvent(key=key, mods=mods):
                if not self.edit.handle_key(
                    key, mods, clipboard, set_clipboard
                ):
                    self._on_key(key)
            case ScrollEvent(dy=dy) if dy:
                # A smooth wheel sends fractions: each still moves a line.
                step = round(dy * 3) or (1 if dy > 0 else -1)
                self.scroll_by(step, self.total_lines())
            case _:
                pass
        return ""

    def _on_key(self, key: int) -> None:
        match key:
            case keys.KEY_UP | keys.KEY_DOWN if self.suggest.options():
                self.suggest.move(-1 if key == keys.KEY_UP else 1)
            case keys.KEY_UP:
                self.recall(-1)
            case keys.KEY_DOWN:
                self.recall(1)
            case keys.KEY_PAGE_UP:
                self.scroll_by(PAGE_LINES, self.total_lines())
            case keys.KEY_PAGE_DOWN:
                self.scroll_by(-PAGE_LINES, self.total_lines())
            case _:
                pass

    # Drawing

    def _format(self, message: ChatMessage) -> str:
        return format_line(
            self.nicknames.message(message),
            self.labels,
            self.titles,
            self.chat_keys(),
        )

    def _wrapped(
        self, tick: int, tick_rate: int, fits: int
    ) -> list[ShownLine]:
        """Break the lines that count into screen lines.

        Returns:
            list[ShownLine]: Oldest first. Player names are marked in the
            first line of a message only.

        """
        shown: list[ShownLine] = []
        for entry in self.entries:
            if self.open:
                alpha = 1.0
            else:
                left = ((SHOW_SECONDS * tick_rate) - (tick - entry.tick)) / (
                    FADE_SECONDS * tick_rate
                )
                alpha = min(1.0, left)
                if alpha <= 0:
                    continue
            marks = name_marks(entry.message, self.nicknames.shown)
            for index, line in enumerate(
                carry_titles(wrap(self._format(entry.message), fits))
            ):
                shown.append(
                    ShownLine(
                        line,
                        entry.message.kind,
                        alpha,
                        tuple(m for m in marks if index == 0),
                        entry.stamp,
                    )
                )
        return shown

    def total_lines(self, fits: int | None = None) -> int:
        """Screen lines the whole log takes, for scrolling.

        Args:
            fits: Characters per line; those of the last drawing if unset.

        Returns:
            int: The count.

        """
        fits = self._fits if fits is None else fits
        return sum(
            len(wrap(self._format(entry.message), fits))
            for entry in self.entries
        )

    @staticmethod
    def _recent(lines: list[ShownLine], rows: int) -> list[ShownLine]:
        """Pick the lines a closed box shows in `rows` rows.

        A tip is never cut short, whatever the width: it is the only line
        the player needs all of. It is shown whole, or not at all where the
        room is short.

        Returns:
            list[ShownLine]: The newest lines, none if a tip would be cut.

        """
        tip = 0
        for line in reversed(lines):
            if line.kind is not ChatKind.TIP:
                break
            tip += 1
        if tip > rows:
            return []
        shown = lines[max(0, len(lines) - max(RECENT_LINES, tip)) :]
        return shown[len(shown) - min(len(shown), rows) :]

    def shape(
        self,
        text: TextRenderer,
        width: float,
        clock: tuple[int, int],
        room: float = math.inf,
    ) -> ChatShape | None:
        """Work out what the chat shows in a width and height.

        The lines go first when there is little room, then the list of
        suggestions above the box, so the box itself stays.

        Args:
            text: To measure the lines.
            width: Width of the chat.
            clock: The tick and the tick rate, which fade old lines.
            room: Height there is for it.

        Returns:
            ChatShape | None: What is shown, or `None` when nothing is, or
            when even the box alone does not fit in `room`.

        """
        char_w = max(1, text.measure("M", TEXT_SIZE)[0])
        fits = max(8, int((width - 2 * PADDING) // char_w))
        self._fits = fits
        lines = self._wrapped(clock[0], clock[1], fits)
        end = len(lines) - self.scroll
        line_h = text.measure("Mg", TEXT_SIZE)[1] + LINE_GAP
        if not self.open:
            shown = self._recent(lines[: max(0, end)], int(room // line_h))
            if not shown:
                return None
            return ChatShape(
                lines=shown,
                rows=0,
                hint=False,
                height=len(shown) * line_h,
                line_height=line_h,
                char_width=char_w,
            )
        field = line_h + 2 * PADDING
        count = min(SHOWN_LINES, max(0, end))
        found = self.suggest.options()
        rows = min(len(found), HINT_WORDS)
        hint = not found and bool(self.hint())
        base = 3 * PADDING + field

        def tall() -> float:
            above = rows or int(hint)
            return base + (count + above) * line_h

        while tall() > room and count > 1:
            count -= 1
        while tall() > room and (rows or hint):
            rows = max(0, rows - 1)
            hint = hint and rows > 0
        while tall() > room and count > 0:
            count -= 1
        if tall() > room:
            return None
        shown = lines[max(0, end - count) : max(0, end)]
        return ChatShape(
            lines=shown,
            rows=rows,
            hint=hint,
            height=tall(),
            line_height=line_h,
            char_width=char_w,
        )

    def height(
        self,
        text: TextRenderer,
        width: float,
        clock: tuple[int, int],
        room: float,
    ) -> float:
        """Tell how tall the chat is in `room`.

        Returns:
            float: Pixels, 0 if it shows nothing.

        """
        shape = self.shape(text, width, clock, room)
        return 0.0 if shape is None else shape.height

    def draw(
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        frame: ChatFrame,
        *,
        caret: bool,
    ) -> None:
        """Queue the chat in `area`, which the layout found for it.

        The newest line is the lowest, right over the box. The area ends
        at the bottom of the box, or of the last line while the box is
        closed; with `frame.hang` it starts at the top of the lines
        instead, and the suggestions go under the box.
        """
        self.link_rects = []
        self.log_rect = self.button_rect = None
        area = frame.area
        shape = self.shape(text, area.w, (frame.tick, frame.tick_rate), area.h)
        if shape is None:
            return
        width, char_w, line_h = area.w, shape.char_width, shape.line_height
        margin = area.x
        field_h = line_h + 2 * PADDING
        panel_h = 3 * PADDING + field_h + len(shape.lines) * line_h
        if not self.open:
            panel_h = len(shape.lines) * line_h
        panel = area.y if frame.hang else area.bottom - panel_h
        top = panel + PADDING if self.open else panel
        if self.open:
            batch.shape(
                (margin, panel, width, panel_h),
                rgba(style.color("button_inner"), PANEL_ALPHA),
                radius=6,
            )
        for i, shown in enumerate(shape.lines):
            row = (margin, top + i * line_h, width, line_h)
            if not self.open:
                band = tuple(
                    int(c * ROW_SHADE) for c in style.color("button_inner")
                )
                batch.shape(row, rgba(band, ROW_ALPHA * shown.alpha))
            self._draw_stripe(batch, style, shown, row)
            self._draw_line(
                batch,
                text,
                style,
                shown,
                ((margin + PADDING, top + i * line_h), char_w),
            )
            if frame.mouse is not None and self.open:
                self._draw_time(batch, text, style, shown, (row, frame.mouse))
        if self.open:
            self._draw_suggestions(
                batch,
                text,
                style,
                (shape, Rect(margin, panel, width, panel_h), frame.hang),
            )
            field_y = panel + panel_h - PADDING - field_h
            field_w = width - PADDING
            if frame.touch:
                # A touch screen has no Enter or Escape of its own.
                field_w -= self._draw_button(
                    batch,
                    text,
                    style,
                    Rect(margin + PADDING // 2, field_y, field_w, field_h),
                )
            self.field_rect = Rect(
                margin + PADDING // 2, field_y, field_w, field_h
            )
            self.log_rect = Rect(margin, panel, width, field_y - panel)
            batch.shape(
                (margin + PADDING // 2, field_y, field_w, field_h),
                rgba(style.color("accent")),
                radius=4,
                border=1.5,
            )
            count_w = self._draw_counter(
                batch, text, style, Rect(margin, field_y, field_w, field_h)
            )
            self._draw_field(
                batch,
                text,
                style,
                (margin + 2 * PADDING, field_y + field_h / 2),
                field_w - 3 * PADDING - count_w,
                caret=caret,
            )
            self._draw_scrolled(batch, text, style, self.field_rect, count_w)

    def _draw_button(
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        field: Rect,
    ) -> float:
        """Queue the button at the right end of the field's row.

        It says Send while something is typed and Close while not, and
        presses Enter either way. The field gives it room.

        Returns:
            float: The width the field gives up for it.

        """
        label = tr("Send") if self.text.strip() else tr("Close")
        wide = max(
            text.measure(word, TEXT_SIZE)[0]
            for word in (tr("Send"), tr("Close"))
        )
        taken = wide + 3 * PADDING
        rect = Rect(field.right - taken, field.y, taken, field.h)
        self.button_rect = rect
        box = (rect.x, rect.y, rect.w, rect.h)
        batch.shape(box, rgba(style.color("button_inner")), radius=4)
        batch.shape(
            box, rgba(style.color("button_border")), radius=4, border=1.5
        )
        text.draw(
            batch,
            label,
            rect.center,
            TextStyle(
                size=TEXT_SIZE,
                color=rgba(style.color("text")),
                anchor=Anchor.CENTER,
            ),
        )
        return taken + PADDING // 2

    def keyed(self, event: Event) -> Event:
        """Turn a press on the touch button into the Enter it stands in for.

        Returns:
            Event: The Enter press, or the event as it is.

        """
        rect = self.button_rect
        if (
            rect is not None
            and isinstance(event, MouseButtonEvent)
            and event.pressed
            and event.button == keys.MOUSE_BUTTON_LEFT
            and rect.contains_point(*event.pos)
        ):
            return KeyEvent(keys.KEY_ENTER, keys.PRESS, 0)
        return event

    def _draw_suggestions(
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        where: tuple[ChatShape, Rect, bool],
    ) -> None:
        """Queue the suggestions, or else the usage line, next to the box.

        `where` is what the chat shows, the panel of the open box and
        whether the chat hangs: they go above the panel, or under it when
        the chat hangs from the top.
        """
        shape, panel, hang = where
        rows, line_h = shape.rows, shape.line_height
        if rows:
            bottom = panel.bottom + rows * line_h if hang else panel.y
            self._draw_popup(
                batch,
                text,
                style,
                self.suggest.options(),
                (panel.x, bottom),
                (panel.w, rows),
            )
        elif shape.hint:
            top = panel.bottom if hang else panel.y - line_h
            self._draw_hint(batch, text, style, (panel.x, top), panel.w)

    @staticmethod
    def _line_color(style: Style, kind: ChatKind) -> tuple[int, ...]:
        """Pick the colour a line is written in.

        Returns:
            tuple[int, ...]: Players speak in the plain text colour, the
            game in a colour for what happened.

        """
        if kind is ChatKind.CHAT:
            return style.color("text")
        if kind is ChatKind.SYSTEM:
            return style.color("accent")
        return KIND_COLORS[kind]

    def _draw_stripe(
        self,
        batch: SpriteBatch,
        style: Style,
        shown: ShownLine,
        row: tuple[float, float, float, float],
    ) -> None:
        """Queue the bar at the left edge of a line the game wrote.

        It sets those lines apart from what players say.
        """
        if shown.kind is ChatKind.CHAT:
            return
        x, y, _width, height = row
        batch.shape(
            (x, y, STRIPE, height),
            rgba(self._line_color(style, shown.kind), shown.alpha),
            pixel=0,
        )

    @staticmethod
    def _draw_time(
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        shown: ShownLine,
        where: tuple[tuple[float, float, float, float], tuple[float, float]],
    ) -> None:
        """Queue the time of a line at its right end, if the mouse is on it."""
        (x, y, width, height), (mx, my) = where
        when = clock_text(shown.stamp)
        if not when or not (x <= mx < x + width and y <= my < y + height):
            return
        batch.shape(
            (x, y, width, height), rgba(style.color("accent"), 0.18), pixel=0
        )
        text.draw(
            batch,
            when,
            (x + width - PADDING, y),
            TextStyle(
                size=TEXT_SIZE,
                color=rgba(style.color("text_dim")),
                anchor=Anchor.TOP_RIGHT,
            ),
        )

    def _draw_line(
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        shown: ShownLine,
        look: tuple[tuple[float, float], int],
    ) -> None:
        """Queue one line.

        An item link is a picture and nothing else, an achievement link is
        its title, lit and underlined. A player's name has their colour.
        """
        (x, y), char_w = look
        alpha = shown.alpha
        line = shown.text
        names = list(self.labels)
        line, titles = split_titles(line, list(self.titles))
        links = [
            (found.start(), names[ord(found.group(1)) - LINK_BASE])
            for found in LINK_RUN.finditer(line)
            if ord(found.group(1)) - LINK_BASE < len(names)
        ]
        x_at = cell_positions(text, line, [s for s, _ in links], char_w)
        special = sorted([
            *((m.start, m.length) for m in shown.marks),
            *((start, len(title)) for start, title, _ in titles),
            *((start, LINK_CELLS) for start, _ in links),
        ])
        plain = TextStyle(
            size=TEXT_SIZE,
            color=rgba(self._line_color(style, shown.kind), alpha),
        )
        done = 0
        for start, length in [*special, (len(line), 0)]:
            if start > done:
                text.draw(batch, line[done:start], (x + x_at(done), y), plain)
            done = max(done, start + length)
        for mark in shown.marks:
            text.draw(
                batch,
                line[mark.start : mark.start + mark.length],
                (x + x_at(mark.start), y),
                TextStyle(size=TEXT_SIZE, color=rgba(mark.color, alpha)),
            )
        line_h = text.measure("Mg", TEXT_SIZE)[1]
        for start, title, name in titles:
            left = x + x_at(start)
            width = x_at(start + len(title)) - x_at(start)
            text.draw(
                batch,
                title,
                (left, y),
                TextStyle(
                    size=TEXT_SIZE, color=rgba(style.color("text"), alpha)
                ),
            )
            batch.shape(
                (left, y + line_h, width, LINK_UNDERLINE),
                rgba(style.color("text"), 0.6 * alpha),
            )
            if self.open:
                self.link_rects.append((
                    (left, y, width, line_h),
                    ChatLink(LinkKind.ACHIEVEMENT, name),
                ))
        for start, item in links:
            left = x + x_at(start)
            width = LINK_CELLS * char_w
            self.draw_icon(
                batch,
                item,
                (
                    left + (width - LINK_ICON) / 2,
                    y + (line_h - LINK_ICON) / 2,
                    LINK_ICON,
                ),
                alpha,
            )
            if self.open:
                self.link_rects.append((
                    (left, y, width, line_h),
                    ChatLink(LinkKind.ITEM, item),
                ))

    def link_at(self, pos: tuple[float, float]) -> ChatLink | None:
        """Find the link drawn at `pos`.

        Returns:
            ChatLink | None: What it stands for, `None` if no link is there.

        """
        px, py = pos
        for (x, y, w, h), link in self.link_rects:
            if x <= px < x + w and y <= py < y + h:
                return link
        return None

    def _visible_slice(
        self, text: TextRenderer, room: float
    ) -> tuple[int, int]:
        """Part of the typed text to show so the caret stays in view.

        Returns:
            tuple[int, int]: Start and end indexes.

        """
        full = self.edit.text
        start = 0
        while start < self.edit.caret and (
            text.measure(full[start : self.edit.caret], TEXT_SIZE)[0] > room
        ):
            start += 1
        end = len(full)
        while end > self.edit.caret and (
            text.measure(full[start:end], TEXT_SIZE)[0] > room
        ):
            end -= 1
        return start, end

    def _draw_field(  # ruff: ignore[too-many-arguments]
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        origin: tuple[float, float],
        room: float,
        *,
        caret: bool,
    ) -> None:
        """Queue the typed text with its selection and caret."""
        edit = self.edit
        first, last = self._visible_slice(text, room)
        shown = edit.text[first:last]
        x, y = origin
        height = text.measure("Mg", TEXT_SIZE)[1]

        def at(index: int) -> float:
            part = edit.text[first : max(first, min(last, index))]
            return x + (text.measure(part, TEXT_SIZE)[0] if part else 0)

        start, end = edit.selection
        if start != end:
            left, right = at(start), at(end)
            batch.shape(
                (left, y - height / 2, right - left, height),
                rgba(style.color("accent"), 0.4),
            )
        # Scrolled back, the box says how far; the hint would run under that.
        hint = (
            "" if self.scroll else text.fit(tr(PLACEHOLDER), TEXT_SIZE, room)
        )
        text.draw(
            batch,
            shown or hint,
            (x, y),
            TextStyle(
                size=TEXT_SIZE,
                color=rgba(style.color("text" if shown else "text_dim")),
                anchor=Anchor.MIDDLE_LEFT,
            ),
        )
        ghost = self.suggest.ghost()
        if ghost and last == len(edit.text):
            text.draw(
                batch,
                ghost,
                (at(len(edit.text)) + 1, y),
                TextStyle(
                    size=TEXT_SIZE,
                    color=rgba(style.color("text_dim"), 0.7),
                    anchor=Anchor.MIDDLE_LEFT,
                ),
            )
        if caret:
            batch.shape(
                (at(edit.caret), y - height / 2, 2, height),
                rgba(style.color("text")),
            )

    def _draw_counter(
        self, batch: SpriteBatch, text: TextRenderer, style: Style, field: Rect
    ) -> float:
        """Queue the count of typed characters, at the end of the field.

        Returns:
            float: The width it takes, for the typed text to keep clear.

        """
        label = self._counter()
        if not label:
            return 0
        width = text.measure(label, TEXT_SIZE)[0] + PADDING
        if self._flashing():
            color = style.color("accent")
        elif len(self.edit.text) >= MAX_CHAT_LENGTH:
            color = style.color("text")
        else:
            color = style.color("text_dim")
        height = text.measure(label, TEXT_SIZE)[1]
        text.draw(
            batch,
            label,
            (field.right - PADDING, field.y + (field.h - height) / 2),
            TextStyle(
                size=TEXT_SIZE, color=rgba(color), anchor=Anchor.TOP_RIGHT
            ),
        )
        return width

    def _draw_scrolled(
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        field: Rect,
        keep_clear: float,
    ) -> None:
        """Say at the end of the box how far back the lines are scrolled.

        Nothing is said when the typed text would run under it. `keep_clear`
        is the width at the end that the counter takes.
        """
        if not self.scroll:
            return
        label = (
            tr("{count} newer lines (PgDn)", count=self.scroll)
            if self.scroll > 1
            else tr("1 newer line (PgDn)")
        )
        room = field.w - 2 * PADDING - keep_clear
        taken = text.measure(self.edit.text, TEXT_SIZE)[0]
        width, height = text.measure(label, TEXT_SIZE)
        if taken + width + 2 * PADDING > room:
            return
        text.draw(
            batch,
            label,
            (
                field.right - PADDING - keep_clear,
                field.y + (field.h - height) / 2,
            ),
            TextStyle(
                size=TEXT_SIZE,
                color=rgba(style.color("text_dim")),
                anchor=Anchor.TOP_RIGHT,
            ),
        )

    def hint(self) -> str:
        """Possible words or the usage, for the line above the box.

        Returns:
            str: Empty when there is nothing to suggest.

        """
        if self.suggest.options():
            return ""
        return usage_line(self.edit.text, cheats=self.cheats)

    def _draw_popup(  # ruff: ignore[too-many-arguments, too-many-positional-arguments, too-many-locals]
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        found: list[str],
        origin: tuple[float, float],
        size: tuple[float, int],
    ) -> None:
        """Queue the list of suggestions, the chosen one lit, above the box.

        `origin` is the bottom left corner of the list, `size` its width and
        how many suggestions it shows.
        """
        width, rows = size
        char_w = max(1, text.measure("M", TEXT_SIZE)[0])
        height = text.measure("Mg", TEXT_SIZE)[1] + LINE_GAP
        choice = self.suggest.choice
        first = max(0, min(choice - rows // 2, len(found) - rows))
        shown = found[first : first + rows]
        x, bottom = origin
        top = bottom - len(shown) * height
        batch.shape(
            (x, top, width, bottom - top),
            rgba(style.color("button_inner"), 0.92),
            radius=4,
        )
        before = self.edit.text[: self.edit.caret]
        room = int((width - 2 * PADDING) // char_w)
        word_w = max(len(w) for w in shown) + 3
        for i, word in enumerate(shown):
            y = top + i * height
            chosen = first + i == choice
            if chosen:
                batch.shape(
                    (x + 2, y, width - 4, height),
                    rgba(style.color("accent"), 0.35),
                )
            line = f"/{word}" if " " not in before else word
            lead = len(line) + 2
            pad = max(0, word_w + (1 if " " not in before else 0) - len(line))
            note = suggestion_note(
                before,
                word,
                cheats=self.cheats,
                room=max(0, room - lead - pad),
            )
            point = x + PADDING
            text.draw(
                batch,
                line,
                (point, y),
                TextStyle(
                    size=TEXT_SIZE,
                    color=rgba(style.color("accent" if chosen else "text")),
                ),
            )
            if note and lead < room:
                text.draw(
                    batch,
                    clip(note, max(0, room - lead - pad)),
                    (point + (len(line) + pad) * char_w, y),
                    TextStyle(
                        size=TEXT_SIZE, color=rgba(style.color("text_dim"))
                    ),
                )

    def _draw_hint(
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        origin: tuple[float, float],
        width: float,
    ) -> None:
        """Queue the suggestions line above the chat."""
        hint = self.hint()
        if not hint:
            return
        char_w = max(1, text.measure("M", TEXT_SIZE)[0])
        hint = clip(hint, max(8, int((width - 2 * PADDING) // char_w)))
        x, y = origin
        height = text.measure("Mg", TEXT_SIZE)[1] + LINE_GAP
        batch.shape(
            (x, y, width, height), rgba(style.color("button_inner"), 0.85)
        )
        text.draw(
            batch,
            hint,
            (x + PADDING, y),
            TextStyle(size=TEXT_SIZE, color=rgba(style.color("accent"))),
        )
