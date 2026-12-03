# Copyright (c) 2026 Schunche
"""The chat box: wrapping, typing, history and the lines it shows."""

from __future__ import annotations

from sch5n.client import keys
from sch5n.client.chat import (
    COUNTER_ROOM,
    MAX_ENTRIES,
    RECENT_LINES,
    SHOW_SECONDS,
    SHOWN_LINES,
    TIP_PREFIX,
    ChatBox,
    cell_positions,
    clip,
    format_line,
    wrap,
)
from sch5n.client.chat_style import KIND_COLORS, name_marks
from sch5n.client.window import CharEvent, KeyEvent, ScrollEvent
from sch5n.game.chat import MAX_CHAT_LENGTH, ChatKind, sanitize
from sch5n.net.protocol import ChatMessage

TICK_RATE = 60


def press(box: ChatBox, key: int) -> str:
    """Press a key in an open chat box.

    Returns:
        str: What it sent.

    """
    return box.handle(KeyEvent(key, keys.PRESS, 0), lambda: "")


def type_text(box: ChatBox, text: str) -> None:
    """Type characters into the box."""
    for char in text:
        box.handle(CharEvent(char), lambda: "")


def test_sanitize() -> None:
    """Control, bidi and format characters go; spaces collapse."""
    assert sanitize("  a \t b\n\nc\x00 ") == "a b c"
    assert sanitize("x" + chr(0x200B) + chr(0x202E) + "y") == "xy"
    assert sanitize("é漢😀") == "é漢😀"
    assert sanitize("y" * 500) == "y" * MAX_CHAT_LENGTH
    assert sanitize("a" * 3 + " " * 5, limit=4) == "aaa"
    assert not sanitize("\x07\x08")


def test_wrap() -> None:
    """Lines break at spaces, and overlong words are split."""
    assert wrap("one two three", 7) == ["one two", "three"]
    assert wrap("a" * 10, 4) == ["aaaa", "aaaa", "aa"]
    assert wrap("", 5) == [""]


def test_format_lines() -> None:
    """Every kind of line reads naturally."""
    assert format_line(ChatMessage(sender="a", text="hi")) == "<a> hi"
    join = ChatMessage(kind=ChatKind.JOIN, sender="a")
    assert format_line(join) == "a joined the game"
    leave = ChatMessage(kind=ChatKind.LEAVE, sender="a")
    assert format_line(leave) == "a left the game"
    system = ChatMessage(kind=ChatKind.SYSTEM, text="hello")
    assert format_line(system) == "hello"


def test_a_tip_reads_as_one_and_fades_like_any_line() -> None:
    """A tip has no sender, its own colour, and stays in the history."""
    tip = ChatMessage(kind=ChatKind.TIP, text="Eat something.")
    assert format_line(tip) == f"{TIP_PREFIX}Eat something."
    assert not name_marks(tip)
    assert KIND_COLORS[ChatKind.TIP] not in {
        KIND_COLORS[ChatKind.ACHIEVEMENT],
        KIND_COLORS[ChatKind.DEATH],
    }
    box = ChatBox()
    box.add(tip, 0)
    (line,) = box._wrapped(1, TICK_RATE, 60)  # ruff: ignore[private-member-access]
    assert line.kind is ChatKind.TIP
    late = SHOW_SECONDS * TICK_RATE * 2
    assert not box._wrapped(late, TICK_RATE, 60)  # ruff: ignore[private-member-access]
    box.start()
    assert box._wrapped(late, TICK_RATE, 60)  # ruff: ignore[private-member-access]


def test_the_log_keeps_only_the_latest_lines() -> None:
    """A long session does not grow what the open box wraps each frame."""
    box = ChatBox()
    for number in range(MAX_ENTRIES + 20):
        box.add(ChatMessage(sender="a", text=f"line {number}"), 0)
    assert len(box.entries) == MAX_ENTRIES
    assert box.entries[-1].message.text == f"line {MAX_ENTRIES + 19}"
    assert box.entries[0].message.text == "line 20"


def test_a_long_tip_is_not_cut_short_in_a_narrow_box() -> None:
    """The closed box shows a tip whole, even past the usual six lines."""
    box = ChatBox()
    box.add(ChatMessage(kind=ChatKind.SYSTEM, text="Player joined"), 0)
    tip = "a tip " * 12
    box.add(ChatMessage(kind=ChatKind.TIP, text=tip), 0)
    text = NarrowSpaces()
    # 8 pixels per letter, so a box this wide fits about ten letters.
    shape = box.shape(
        text,  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
        112,
        (1, TICK_RATE),
        1000.0,
    )
    assert shape is not None
    tip_lines = [line for line in shape.lines if line.kind is ChatKind.TIP]
    assert len(tip_lines) > RECENT_LINES
    assert tip_lines[0].text.startswith(TIP_PREFIX)
    assert tip_lines[-1].text.strip().endswith("tip")


def test_a_tip_that_does_not_fit_the_room_is_not_shown_cut() -> None:
    """With little room the closed box shows no tip rather than its tail."""
    box = ChatBox()
    box.add(ChatMessage(kind=ChatKind.TIP, text="a tip " * 12), 0)
    text = NarrowSpaces()
    whole = box.shape(
        text,  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
        112,
        (1, TICK_RATE),
        1000.0,
    )
    assert whole is not None
    tip = whole.lines
    for lines in range(len(tip) + 1):
        shape = box.shape(
            text,  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
            112,
            (1, TICK_RATE),
            lines * whole.line_height,
        )
        assert shape is None or shape.lines == tip


def test_typing_and_sending() -> None:
    """Enter sends the cleaned text and closes the box."""
    box = ChatBox()
    box.start()
    type_text(box, "hi  there")
    press(box, keys.KEY_BACKSPACE)
    assert box.text == "hi  ther"
    assert press(box, keys.KEY_ENTER) == "hi ther"
    assert not box.open
    assert not box.text


def test_empty_and_cancelled_messages_send_nothing() -> None:
    """Blank text sends nothing; Escape closes without sending."""
    box = ChatBox()
    box.start()
    type_text(box, "   ")
    assert not press(box, keys.KEY_ENTER)
    box.start()
    type_text(box, "nope")
    assert not press(box, keys.KEY_ESCAPE)
    assert not box.open
    assert not box.sent


def test_escape_keeps_the_draft_for_the_next_time() -> None:
    """Typing resumes where it stopped; a prefix or a send starts clean."""
    box = ChatBox()
    box.start()
    type_text(box, "half a thought")
    press(box, keys.KEY_ESCAPE)
    assert not box.text
    box.start("/")
    assert box.text == "/"
    press(box, keys.KEY_ESCAPE)
    box.start()
    assert not box.text
    type_text(box, "half a thought")
    press(box, keys.KEY_ESCAPE)
    box.start()
    assert box.text == "half a thought"
    assert press(box, keys.KEY_ENTER) == "half a thought"
    box.start()
    assert not box.text


def test_typing_is_limited() -> None:
    """Typing stops at the longest message, and control chars are ignored."""
    box = ChatBox()
    box.start()
    type_text(box, "x" * (MAX_CHAT_LENGTH + 10) + "\x00")
    assert len(box.text) == MAX_CHAT_LENGTH


def test_a_counter_shows_near_the_limit_and_flashes_at_it() -> None:
    """A count like 152/160 shows near the end; refused typing flashes it."""
    box = ChatBox()
    box.start()
    counter, flashing = box._counter, box._flashing  # ruff: ignore[private-member-access]
    type_text(box, "x" * (MAX_CHAT_LENGTH - COUNTER_ROOM - 1))
    assert not counter()
    type_text(box, "x")
    assert counter() == f"{MAX_CHAT_LENGTH - COUNTER_ROOM}/{MAX_CHAT_LENGTH}"
    type_text(box, "x" * (COUNTER_ROOM - 1))
    assert counter() == f"{MAX_CHAT_LENGTH - 1}/{MAX_CHAT_LENGTH}"
    assert not flashing()
    type_text(box, "x")  # fits exactly: not refused yet
    assert counter() == f"{MAX_CHAT_LENGTH}/{MAX_CHAT_LENGTH}"
    assert not flashing()
    type_text(box, "y")
    assert flashing()
    assert box.text == "x" * MAX_CHAT_LENGTH
    assert box.refused_at is not None
    box.refused_at -= 10
    assert not flashing()
    box.close()
    assert not counter()


def test_earlier_messages_can_be_recalled() -> None:
    """Up brings back what was sent, down returns to what was typed."""
    box = ChatBox()
    for text in ("first", "second"):
        box.start()
        type_text(box, text)
        press(box, keys.KEY_ENTER)
    box.start()
    type_text(box, "draft")
    press(box, keys.KEY_UP)
    assert box.text == "second"
    press(box, keys.KEY_UP)
    assert box.text == "first"
    press(box, keys.KEY_UP)
    assert box.text == "first"
    press(box, keys.KEY_DOWN)
    press(box, keys.KEY_DOWN)
    assert box.text == "draft"


def test_paste_and_scrollback() -> None:
    """Pasting flattens lines; scrolling stays within the log."""
    box = ChatBox()
    box.start()
    box.handle(
        KeyEvent(keys.KEY_V, keys.PRESS, keys.MOD_CONTROL), lambda: "a\nb"
    )
    assert box.text == "a b"
    assert not box._flashing()  # ruff: ignore[private-member-access]
    box.handle(
        KeyEvent(keys.KEY_V, keys.PRESS, keys.MOD_CONTROL),
        lambda: "x" * (MAX_CHAT_LENGTH * 2),
    )
    assert len(box.text) == MAX_CHAT_LENGTH
    assert box._flashing()  # ruff: ignore[private-member-access]
    for number in range(30):
        box.add(ChatMessage(sender="x", text=str(number)), 0)
    total = box.total_lines()
    box.handle(ScrollEvent(0, 1000), lambda: "")
    assert 0 < box.scroll <= total
    box.handle(ScrollEvent(0, -1000), lambda: "")
    assert box.scroll == 0
    box.handle(ScrollEvent(0, 0.1), lambda: "")  # a smooth wheel's notch
    assert box.scroll == 1
    box.handle(ScrollEvent(0, -0.1), lambda: "")
    assert box.scroll == 0


class NarrowSpaces:
    """A font whose spaces are narrower than its letters."""

    def measure(  # ruff: ignore[no-self-use]
        self, text: str, size: int
    ) -> tuple[int, int]:
        """Measure text: letters 8 pixels, spaces 3.

        Returns:
            tuple[int, int]: Width and height.

        """
        return (sum(3 if c == " " else 8 for c in text), size)


def test_names_line_up_in_a_font_with_narrow_spaces() -> None:
    """The rest of a join line starts after the name, not under it."""
    line = "Schunche left the game"
    x_at = cell_positions(NarrowSpaces(), line, [], 8)
    name_end = x_at(len("Schunche"))
    assert name_end == NarrowSpaces().measure("Schunche", 16)[0]
    assert x_at(len("Schunche ")) > name_end


def test_a_held_escape_or_enter_acts_once() -> None:
    """Repeats of Escape and Enter do nothing.

    So a held key closes or sends once and not again.
    """
    box = ChatBox()
    box.start()
    type_text(box, "hi")
    for code in (keys.KEY_ENTER, keys.KEY_ESCAPE):
        held = KeyEvent(code, keys.REPEAT, 0)
        assert not box.handle(held, lambda: "")
        assert box.open
        assert box.text == "hi"


def test_clipped_text_ends_with_dots_and_short_text_is_left_alone() -> None:
    """A suggestion's note that does not fit says so with dots."""
    assert clip("Remove a player", 20) == "Remove a player"
    assert clip("Whisper to one player", 12) == "Whisper t..."
    assert clip("Whisper to one player", 2) == "Wh"


class Mono:
    """A font of letters 8 pixels wide and 16 tall."""

    def measure(  # ruff: ignore[no-self-use]
        self, text: str, size: int
    ) -> tuple[int, int]:
        """Measure text.

        Returns:
            tuple[int, int]: Width and height.

        """
        return (8 * len(text), size)


def test_scrolling_counts_lines_as_they_were_wrapped() -> None:
    """In a narrow chat the whole log can be scrolled back to."""
    box = ChatBox()
    box.start()
    for number in range(20):
        box.add(ChatMessage(sender="x", text=f"{number} " + "word " * 20), 0)
    box.shape(Mono(), 240, (0, TICK_RATE))  # type: ignore[arg-type]
    fits = (240 - 16) // 8
    assert box.total_lines() == box.total_lines(fits)
    assert box.total_lines() > box.total_lines(60)
    box.handle(ScrollEvent(0, 1000), lambda: "")
    assert box.scroll == box.total_lines() - SHOWN_LINES


class Drawn(Mono):
    """A font that notes what is drawn, and cuts nothing."""

    def __init__(self) -> None:
        """Start with nothing drawn."""
        self.said: list[str] = []

    def draw(self, _batch: object, text: str, *_rest: object) -> None:
        """Note a text."""
        self.said.append(text)

    def fit(self, text: str, size: int, width: float) -> str:
        """Cut a text that is wider than the room.

        Returns:
            str: The text, or its start.

        """
        return text if self.measure(text, size)[0] <= width else text[:1]


class Palette:
    """A style whose every colour is white."""

    def color(self, *_name: str) -> tuple[int, int, int]:  # ruff: ignore[no-self-use]
        """Give a colour.

        Returns:
            tuple[int, int, int]: White.

        """
        return (255, 255, 255)


def test_the_empty_box_says_what_it_takes() -> None:
    """A placeholder fills the empty field, and goes with the first letter."""
    box = ChatBox()
    box.start()
    font = Drawn()
    draw = box._draw_field  # ruff: ignore[private-member-access]
    draw(None, font, Palette(), (0, 0), 1000, caret=False)  # type: ignore[arg-type]
    assert font.said == ["Type a message, or / for commands"]
    type_text(box, "h")
    font.said.clear()
    draw(None, font, Palette(), (0, 0), 1000, caret=False)  # type: ignore[arg-type]
    assert font.said == ["h"]


def test_the_placeholder_gives_way_to_the_scrolled_note() -> None:
    """Scrolled back, the empty field is left to the line count."""
    box = ChatBox()
    box.start()
    box.scroll = 3
    font = Drawn()
    draw = box._draw_field  # ruff: ignore[private-member-access]
    draw(None, font, Palette(), (0, 0), 1000, caret=False)  # type: ignore[arg-type]
    assert font.said == [""]
