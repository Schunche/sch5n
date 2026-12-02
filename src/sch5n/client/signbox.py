# Copyright (c) 2026 Schunche
"""The small text box that opens to write on a sign."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.client import keys
from sch5n.client.render.batch import rgba
from sch5n.client.render.text import Anchor, TextStyle
from sch5n.client.textedit import TextEdit
from sch5n.client.window import CharEvent, KeyEvent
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
        self.field_rect: Rect | None = None
        """Where the field was drawn last, for the on-screen keyboard."""

    @property
    def open(self) -> bool:
        """Whether a sign is being written on."""
        return self.tile is not None

    def start(self, tile: tuple[int, int], text: str = "") -> None:
        """Open the box for the sign at `tile`, with its current text."""
        self.tile = tile
        self.edit.text = text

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

    def draw(
        self,
        batch: SpriteBatch,
        text: TextRenderer,
        style: Style,
        screen: tuple[int, int],
        *,
        caret: bool,
    ) -> None:
        """Queue the box in the upper middle of the screen.

        Its sizes follow the GUI scale (`style.px`).
        """
        if self.tile is None:
            return
        px = style.px
        size, padding = style.font(TEXT_SIZE), px(PADDING)
        width = min(px(WIDTH), screen[0] - 2 * padding)
        line_h = text.measure("Mg", size)[1]
        height = 3 * padding + 2 * line_h + px(8)
        left = (screen[0] - width) / 2
        top = screen[1] * 0.3
        batch.shape(
            (left, top, width, height),
            rgba(style.color("button_inner"), 0.9),
            radius=px(6),
        )
        text.draw(
            batch,
            tr(self.title),
            (left + padding, top + padding),
            TextStyle(size=size, color=rgba(style.color("text_dim"))),
        )
        field = Rect(
            left + padding,
            top + 2 * padding + line_h,
            width - 2 * padding,
            line_h + px(8),
        )
        self.field_rect = field
        self._draw_field(batch, text, style, field, caret=caret)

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
        start, end = edit.selection
        if start != end:
            a = text.measure(edit.text[:start], size)[0] if start else 0
            b = text.measure(edit.text[:end], size)[0]
            batch.shape(
                (x + a, y - line_h / 2, b - a, line_h),
                rgba(style.color("accent"), 0.4),
            )
        text.draw(
            batch,
            edit.text,
            (x, y),
            TextStyle(
                size=size,
                color=rgba(style.color("text")),
                anchor=Anchor.MIDDLE_LEFT,
            ),
        )
        if caret:
            cx = (
                text.measure(edit.text[: edit.caret], size)[0]
                if edit.caret
                else 0
            )
            batch.shape(
                (x + cx, y - line_h / 2, px(2), line_h),
                rgba(style.color("text")),
            )
