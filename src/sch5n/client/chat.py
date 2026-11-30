# Copyright (c) 2026 Schunche
"""The chat box: recent lines over the game, and a field to type in."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

import glfw

from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.textedit import TextEdit
from sch5n.client.window import CharEvent, KeyEvent, ScrollEvent
from sch5n.game.chat import MAX_CHAT_LENGTH, ChatKind, sanitize
from sch5n.game.commands import suggestion_note, usage_line

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.render.text import TextRenderer
    from sch5n.client.style import Style
    from sch5n.client.window import Event
    from sch5n.net.protocol import ChatMessage

TEXT_SIZE = 16
LINE_GAP = 2
PADDING = 8
SHOWN_LINES = 8
"""Lines visible at once while typing."""
RECENT_LINES = 6
"""Lines shown while the box is closed, as long as they are recent."""
SHOW_SECONDS = 10
"""How long a new line stays on screen while the box is closed."""
FADE_SECONDS = 1.5
MAX_WIDTH = 520
WIDTH_SHARE = 0.5
"""Largest share of the window the chat takes."""
MAX_SENT_HISTORY = 50
HINT_WORDS = 8
"""Suggestions listed above the box."""
PAGE_LINES = 4
"""Lines the page keys scroll."""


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


def link_label(index: int) -> str:
    """Write how an item link reads on screen: blank room for its picture.

    Each item has its own private character, so the picture can be found
    again in a wrapped line.

    Returns:
        str: The label, `LINK_CELLS` characters long.

    """
    return chr(LINK_BASE + index) * LINK_CELLS


def show_links(text: str, labels: dict[str, str]) -> str:
    """Replace item tokens by the room for their picture; unknown items stay.

    Args:
        text: A chat message.
        labels: Every item by item name; its order numbers the items.

    Returns:
        str: The text as shown.

    """
    names = list(labels)

    def label(found: re.Match[str]) -> str:
        name = found.group(1)
        if name not in labels:
            return found.group(0)
        return link_label(names.index(name))

    return ITEM_LINK.sub(label, text)


def format_line(
    message: ChatMessage, labels: dict[str, str] | None = None
) -> str:
    """Write a chat message as shown on screen.

    Returns:
        str: The line.

    """
    match message.kind:
        case ChatKind.CHAT:
            text = show_links(message.text, labels or {})
            return f"<{message.sender}> {text}"
        case ChatKind.JOIN:
            return f"{message.sender} joined the game"
        case ChatKind.LEAVE:
            return f"{message.sender} left the game"
        case ChatKind.SYSTEM:
            return message.text


def _shared_start(words: list[str]) -> str:
    """Find the longest start that all `words` share.

    Returns:
        str: The shared start, possibly empty.

    """
    first, last = min(words), max(words)
    size = 0
    while size < len(first) and first[size] == last[size]:
        size += 1
    return first[:size]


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
        self.scroll = 0
        """Lines scrolled back from the newest."""
        self.complete: Callable[[str], list[str]] = lambda _text: []
        """Words that could finish the text before the caret."""
        self.labels: dict[str, str] = {}
        """Display name of every item by item name, for item links."""
        self.draw_icon: Callable[
            [SpriteBatch, str, tuple[float, float, float], float], None
        ] = lambda _batch, _item, _box, _alpha: None
        """Draws an item's picture in a square `(x, y, size)`."""
        self.link_rects: list[
            tuple[tuple[float, float, float, float], str]
        ] = []
        """Where item links were drawn last, with their item names."""
        self.sent: list[str] = []
        self.suggest = Suggest(self)
        """The popup of words that could finish the typed one."""
        self._recall: int | None = None
        self._pending = ""

    @property
    def text(self) -> str:
        """What is typed."""
        return self.edit.text

    @text.setter
    def text(self, value: str) -> None:
        self.edit.text = value

    def add(self, message: ChatMessage, tick: int) -> None:
        """Take in a line. A scrolled back view stays where it is."""
        self.entries.append(Entry(message, tick))
        if self.scroll:
            self.scroll += 1

    def start(self, prefix: str = "") -> None:
        """Open the box to type."""
        self.open = True
        self.text = prefix
        self.scroll = 0
        self._recall = None

    def close(self) -> None:
        """Stop typing, dropping what was typed."""
        self.open = False
        self.text = ""
        self.scroll = 0
        self._recall = None

    def type(self, chars: str) -> None:
        """Add printable characters, up to the longest message."""
        self.edit.type(chars)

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

    def handle(  # ruff: ignore[complex-structure]
        self,
        event: Event,
        clipboard: Callable[[], str],
        set_clipboard: Callable[[str], None] = lambda _text: None,
    ) -> str:
        """React to input while the box is open.

        Returns:
            str: A message to send, empty for none.

        """
        if not (isinstance(event, KeyEvent) and event.key == glfw.KEY_ESCAPE):
            self.suggest.show()
        match event:
            case CharEvent(char=char):
                self.type(char)
            case KeyEvent(action=glfw.RELEASE):
                pass
            case KeyEvent(key=glfw.KEY_ESCAPE):
                if not self.suggest.dismiss():
                    self.close()
            case KeyEvent(key=glfw.KEY_ENTER | glfw.KEY_KP_ENTER):
                if self.suggest.moved and self.suggest.accept():
                    return ""
                return self.submit()
            case KeyEvent(key=glfw.KEY_TAB, mods=mods):
                self.tab(back=bool(mods & glfw.MOD_SHIFT))
            case KeyEvent(key=key, mods=mods):
                if not self.edit.handle_key(
                    key, mods, clipboard, set_clipboard
                ):
                    self._on_key(key)
            case ScrollEvent(dy=dy) if dy:
                self.scroll_by(round(dy) * 3, self.total_lines())
            case _:
                pass
        return ""

    def _on_key(self, key: int) -> None:
        match key:
            case glfw.KEY_UP | glfw.KEY_DOWN if self.suggest.options():
                self.suggest.move(-1 if key == glfw.KEY_UP else 1)
            case glfw.KEY_UP:
                self.recall(-1)
            case glfw.KEY_DOWN:
                self.recall(1)
            case glfw.KEY_PAGE_UP:
                self.scroll_by(PAGE_LINES, self.total_lines())
            case glfw.KEY_PAGE_DOWN:
                self.scroll_by(-PAGE_LINES, self.total_lines())
            case _:
                pass

    # Drawing

    def _wrapped(
        self, tick: int, tick_rate: int, fits: int
    ) -> list[tuple[str, ChatKind, float]]:
        """Break the lines that count into screen lines.

        Returns:
            list[tuple[str, ChatKind, float]]: Text, kind and opacity,
            oldest first.

        """
        shown: list[tuple[str, ChatKind, float]] = []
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
            shown.extend(
                (line, entry.message.kind, alpha)
                for line in wrap(format_line(entry.message, self.labels), fits)
            )
        return shown

    def total_lines(self, fits: int = 60) -> int:
        """Screen lines the whole log takes, for scrolling.

        Returns:
            int: The count.

        """
        return sum(
            len(wrap(format_line(entry.message, self.labels), fits))
            for entry in self.entries
        )

    def draw(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        screen: tuple[int, int],
        tick: int,
        tick_rate: int,
        *,
        caret: bool,
        bottom_inset: float = 0,
    ) -> None:
        """Queue the chat in the lower left corner.

        `bottom_inset` keeps it that far above the bottom margin, clear of
        the health and hunger bars.
        """
        width = min(MAX_WIDTH, int(screen[0] * WIDTH_SHARE))
        char_w = max(1, text.measure("M", TEXT_SIZE)[0])
        fits = max(8, (width - 2 * PADDING) // char_w)
        self.link_rects = []
        lines = self._wrapped(tick, tick_rate, fits)
        count = SHOWN_LINES if self.open else RECENT_LINES
        end = len(lines) - self.scroll
        visible = lines[max(0, end - count) : max(0, end)]
        if not visible and not self.open:
            return
        line_h = text.measure("Mg", TEXT_SIZE)[1] + LINE_GAP
        margin = style.outer_padding
        field_h = line_h + 2 * PADDING
        bottom = screen[1] - margin - bottom_inset
        if self.open:
            bottom -= field_h + PADDING
        top = bottom - len(visible) * line_h
        if self.open:
            batch.shape(
                (
                    margin,
                    top - PADDING,
                    width,
                    bottom - top + 2 * PADDING + field_h + PADDING,
                ),
                rgba(style.color("button_inner"), 0.75),
                radius=6,
            )
        for i, (line, kind, alpha) in enumerate(visible):
            name = "text" if kind is ChatKind.CHAT else "text_dim"
            if kind is ChatKind.SYSTEM:
                name = "accent"
            if not self.open:
                batch.shape(
                    (margin, top + i * line_h, width, line_h),
                    rgba(style.color("button_inner"), 0.45 * alpha),
                )
            self._draw_line(
                batch,
                text,
                style,
                line,
                (margin + PADDING, top + i * line_h),
                (name, alpha, char_w),
            )
        if self.open:
            found = self.suggest.options()
            if found:
                self._draw_popup(
                    batch, text, style, found, (margin, top - PADDING), width
                )
            else:
                self._draw_hint(
                    batch, text, style, (margin, top - PADDING - line_h), width
                )
            field_y = bottom + PADDING
            batch.shape(
                (margin + PADDING // 2, field_y, width - PADDING, field_h),
                rgba(style.color("accent")),
                radius=4,
                border=1.5,
            )
            self._draw_field(
                batch,
                text,
                style,
                (margin + 2 * PADDING, field_y + field_h / 2),
                width - 4 * PADDING,
                caret=caret,
            )

    def _draw_line(  # ruff: ignore[too-many-arguments, too-many-positional-arguments]
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        line: str,
        origin: tuple[float, float],
        look: tuple[str, float, int],
    ) -> None:
        """Queue one line; each item link is a picture and nothing else."""
        color_name, alpha, char_w = look
        x, y = origin
        names = list(self.labels)
        links = [
            (found.start(), names[ord(found.group(1)) - LINK_BASE])
            for found in LINK_RUN.finditer(line)
            if ord(found.group(1)) - LINK_BASE < len(names)
        ]
        plain = LINK_RUN.sub(" " * LINK_CELLS, line)
        text.draw(
            batch,
            plain,
            (x, y),
            TextStyle(
                size=TEXT_SIZE, color=rgba(style.color(color_name), alpha)
            ),
        )
        line_h = text.measure("Mg", TEXT_SIZE)[1]
        for start, item in links:
            left = x + start * char_w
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
                    item,
                ))

    def link_at(self, pos: tuple[float, float]) -> str | None:
        """Find the item whose link is drawn at `pos`.

        Returns:
            str | None: The item name, `None` if no link is there.

        """
        px, py = pos
        for (x, y, w, h), item in self.link_rects:
            if x <= px < x + w and y <= py < y + h:
                return item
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
        text.draw(
            batch,
            shown,
            (x, y),
            TextStyle(
                size=TEXT_SIZE,
                color=rgba(style.color("text")),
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

    def hint(self) -> str:
        """Possible words or the usage, for the line above the box.

        Returns:
            str: Empty when there is nothing to suggest.

        """
        if self.suggest.options():
            return ""
        return usage_line(self.edit.text)

    def _draw_popup(  # ruff: ignore[too-many-arguments, too-many-positional-arguments, too-many-locals]
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        found: list[str],
        origin: tuple[float, float],
        width: float,
    ) -> None:
        """Queue the list of suggestions, the chosen one lit, above the box.

        `origin` is the bottom left corner of the list.
        """
        char_w = max(1, text.measure("M", TEXT_SIZE)[0])
        height = text.measure("Mg", TEXT_SIZE)[1] + LINE_GAP
        choice = self.suggest.choice
        first = max(0, min(choice - HINT_WORDS // 2, len(found) - HINT_WORDS))
        shown = found[first : first + HINT_WORDS]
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
            note = suggestion_note(before, word)
            lead = len(line) + 2
            pad = max(0, word_w + (1 if " " not in before else 0) - len(line))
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
                    note[: max(0, room - lead - pad)],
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
        hint = hint[: max(8, int((width - 2 * PADDING) // char_w))]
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
