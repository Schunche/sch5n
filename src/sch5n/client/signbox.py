# Copyright (c) 2026 Schunche
"""The small text box that opens to write on a sign."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.textedit import TextEdit
from sch5n.client.ui import visible_part, wrap_to_width
from sch5n.client.window import CharEvent, KeyEvent, MouseButtonEvent
from sch5n.game.session import MAX_SIGN
from sch5n.i18n import tr
from sch5n.math.rect import Rect

if TYPE_CHECKING:
    from collections.abc import Callable

    from sch5n.client.render.batch import SpriteBatch
    from sch5n.client.render.text import TextRenderer
    from sch5n.client.style import Style
    from sch5n.client.window import Event

TEXT_SIZE = 18
PADDING = 12
WIDTH = 520


SIGN_TITLE = "Write on the sign (Enter to save, Esc to cancel)"


class SignBox:
    """A one line text field for the sign being written on.

    The world map uses it too, to name a waypoint.
    """

    def __init__(
        self, title: str = SIGN_TITLE, max_length: int = MAX_SIGN
    ) -> None:
        """Start closed. `title` is shown above the field."""
        self.tile: tuple[int, int] | None = None
        self.title = title
        self.edit = TextEdit("", max_length)
        self.frame: Rect | None = None
        """Where the box was drawn last, to keep other things from it."""
        self.field_rect: Rect | None = None
        """Where the field was drawn last, for the on-screen keyboard."""
        self.buttons: list[tuple[Rect, str, int]] = []
        """The Save and Cancel buttons of a touch screen as drawn last:
        where each is, its label and the key it stands in for."""

    @property
    def open(self) -> bool:
        """Whether a sign is being written on."""
        return self.tile is not None

    def start(self, tile: tuple[int, int], text: str = "") -> None:
        """Open the box for the sign at `tile`, with its current text."""
        self.tile = tile
        self.edit.text = text

    def keyed(self, event: Event) -> Event:
        """Turn a press on a button into the key it stands in for.

        Returns:
            Event: The Enter or Escape press of a button the event pressed;
            any other event as it is.

        """
        if (
            isinstance(event, MouseButtonEvent)
            and event.pressed
            and event.button == keys.MOUSE_BUTTON_LEFT
        ):
            for rect, _label, key in self.buttons:
                if rect.contains_point(*event.pos):
                    return KeyEvent(key, keys.PRESS, 0)
        return event

    def handle(
        self,
        event: Event,
        clipboard: Callable[[], str],
        set_clipboard: Callable[[str], None] = lambda _text: None,
    ) -> tuple[tuple[int, int], str] | None:
        """React to input while open.

        Returns:
            tuple[tuple[int, int], str] | None: The sign and its new text
            once Enter is pressed, `None` otherwise. Escape closes the box
            and keeps the old text.

        """
        match event:
            case CharEvent(char=char):
                self.edit.type(char)
            case KeyEvent(action=keys.RELEASE):
                pass
            # A held Enter or Escape acts once.
            case KeyEvent(
                key=keys.KEY_ESCAPE | keys.KEY_ENTER | keys.KEY_KP_ENTER,
                action=keys.REPEAT,
            ):
                pass
            case KeyEvent(key=keys.KEY_ESCAPE):
                self.tile = None
            case KeyEvent(key=keys.KEY_ENTER | keys.KEY_KP_ENTER):
                done = (self.tile, self.edit.text) if self.tile else None
                self.tile = None
                return done
            case KeyEvent(key=key, mods=mods):
                self.edit.handle_key(key, mods, clipboard, set_clipboard)
            case _:
                pass
        return None

    def draw(  # ruff: ignore[too-many-arguments]
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        screen: tuple[int, int],
        *,
        caret: bool,
        touch: bool = False,
    ) -> None:
        """Queue the box in the upper middle of the screen.

        Its sizes follow the GUI scale (`style.px`). With `touch`, which
        has no Enter or Escape of its own to press, a row of buttons
        saves or cancels.
        """
        self.buttons = []
        self.frame = None
        if self.tile is None:
            return
        px = style.px
        size, padding = style.font(TEXT_SIZE), px(PADDING)
        width = min(px(WIDTH), screen[0] - 2 * padding)
        line_h = text.measure("Mg", size)[1]
        row_h = line_h + px(8)
        title = wrap_to_width(text, tr(self.title), size, width - 2 * padding)
        height = 3 * padding + (1 + len(title)) * line_h + px(8)
        if touch:
            height += padding + row_h
        left = (screen[0] - width) / 2
        top = screen[1] * 0.3
        self.frame = Rect(left, top, width, height)
        batch.shape(
            (left, top, width, height),
            rgba(style.color("button_inner"), 0.9),
            radius=px(6),
        )
        for number, line in enumerate(title):
            text.draw(
                batch,
                line,
                (left + padding, top + padding + number * line_h),
                TextStyle(size=size, color=rgba(style.color("text_dim"))),
            )
        field = Rect(
            left + padding,
            top + 2 * padding + len(title) * line_h,
            width - 2 * padding,
            line_h + px(8),
        )
        self.field_rect = field
        self._draw_field(batch, text, style, field, caret=caret)
        if touch:
            self._draw_buttons(batch, text, style, field)

    def _draw_buttons(
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        field: Rect,
    ) -> None:
        """Queue the Cancel and Save buttons under the field, side by side."""
        px = style.px
        gap = px(PADDING)
        each = (field.w - gap) / 2
        top = field.bottom + gap
        size = style.font(TEXT_SIZE)
        for i, (label, key) in enumerate((
            (tr("Cancel"), keys.KEY_ESCAPE),
            (tr("Save"), keys.KEY_ENTER),
        )):
            rect = Rect(field.x + i * (each + gap), top, each, field.h)
            self.buttons.append((rect, label, key))
            box = (rect.x, rect.y, rect.w, rect.h)
            batch.shape(box, rgba(style.color("button_inner")), radius=px(4))
            batch.shape(
                box,
                rgba(style.color("button_border")),
                radius=px(4),
                border=1.5 * style.scale,
            )
            text.draw(
                batch,
                text.fit(label, size, rect.w - gap),
                rect.center,
                TextStyle(
                    size=size,
                    color=rgba(style.color("text")),
                    anchor=Anchor.CENTER,
                ),
            )

    def _draw_field(
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        field: Rect,
        *,
        caret: bool,
    ) -> None:
        """Queue the framed field with the text, selection and caret."""
        px = style.px
        size = style.font(TEXT_SIZE)
        line_h = text.measure("Mg", size)[1]
        batch.shape(
            (field.x, field.y, field.w, field.h),
            rgba(style.color("accent")),
            radius=px(4),
            border=1.5 * style.scale,
        )
        edit = self.edit
        x, y = field.x + px(6), field.center[1]
        # A long line shows its end, where the caret is, not off the box.
        first, shown = visible_part(
            text, edit.text, edit.caret, size, field.w - px(12)
        )
        last = first + len(shown)
        start, end = (min(max(edge, first), last) for edge in edit.selection)
        if start != end:
            a = (
                text.measure(edit.text[first:start], size)[0]
                if start > first
                else 0
            )
            b = text.measure(edit.text[first:end], size)[0]
            batch.shape(
                (x + a, y - line_h / 2, b - a, line_h),
                rgba(style.color("accent"), 0.4),
            )
        text.draw(
            batch,
            shown,
            (x, y),
            TextStyle(
                size=size,
                color=rgba(style.color("text")),
                anchor=Anchor.MIDDLE_LEFT,
            ),
        )
        if caret:
            cx = (
                text.measure(edit.text[first : edit.caret], size)[0]
                if edit.caret > first
                else 0
            )
            batch.shape(
                (x + cx, y - line_h / 2, px(2), line_h),
                rgba(style.color("text")),
            )
