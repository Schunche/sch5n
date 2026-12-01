# Copyright (c) 2026 Schunche
"""The GUI style in use: `ui.json` sizes plus the selected theme."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sch5n.game.config import ThemeColors
from sch5n.log.logger import LOGGER

if TYPE_CHECKING:
    from sch5n.game.config import (
        ButtonStyle,
        MainMenuStyle,
        Rgba,
        SlotStyle,
        Theme,
        UiConfig,
    )

COLOR_NAMES = frozenset(ThemeColors.model_fields)
BUTTON_PADDING = 4
"""Pixels kept free between a button's edge and its label, at the 100% GUI
scale."""
FIELD_HEIGHT = 36
"""Height of text fields, and of the list rows beside them, at the 100% GUI
scale."""
BUTTON_LABEL_PADDING = 12
"""Pixels beside a label in a button sized to it, each side."""


class Style:
    """GUI style with a switchable theme.

    Widgets keep a reference to one `Style`; switching the theme changes
    them all at once.
    """

    def __init__(self, config: UiConfig, theme: str) -> None:
        """Use `theme`, or the default theme if it does not exist."""
        self.config = config
        self.theme_name = config.default_theme
        self.scale = 1.0
        """How much bigger than at the 100% GUI scale menus are drawn; the
        app sets it from the GUI scale."""
        self.font_step = 0.0
        """Font size per whole magnification of the pixel font in use; 0
        for a smooth font. The app sets it with the font."""
        self.set_theme(theme)

    def px(self, size: float) -> int:
        """Scale a size meant for the 100% GUI scale to the scale in use.

        Returns:
            int: Whole pixels, at least 1 for a size above 0.

        """
        if size <= 0:
            return round(size * self.scale)
        return max(1, round(size * self.scale))

    def font(self, size: float) -> int:
        """Scale a font size meant for the 100% GUI scale.

        A pixel font only grows by whole magnifications, so its size is
        the one at 100% magnified as near to the scale as whole steps go:
        small text grows along with the rest instead of staying put.

        Returns:
            int: The size to ask for.

        """
        if self.font_step <= 0:
            return self.px(size)
        whole = max(1, round(size / self.font_step))
        return round(max(1, round(whole * self.scale)) * self.font_step)

    def button_padding(self) -> int:
        """Give the space kept free round a button's label.

        It never shrinks so far that a chunky pixel font touches the border.

        Returns:
            int: Whole pixels.

        """
        return max(
            self.px(BUTTON_PADDING),
            round(self.font(self.button.font_size) / 5),
        )

    def fit_height(self, base: float) -> int:
        """Give the height of a button-like row of `base` at the 100% scale.

        That, or what a label needs with the padding above and below where a
        pixel font cannot shrink as far as the scale does.

        Returns:
            int: Whole pixels.

        """
        label = self.font(self.button.font_size) + 2 * self.button_padding()
        return max(self.px(base), label)

    def button_height(self) -> int:
        """Give the height of a standard button.

        Returns:
            int: Whole pixels (see `fit_height`).

        """
        return self.fit_height(self.button.height)

    def field_height(self) -> int:
        """Give the height of a text field and of the list rows beside it.

        Returns:
            int: Whole pixels (see `fit_height`).

        """
        return self.fit_height(FIELD_HEIGHT)

    @property
    def theme(self) -> Theme:
        """The active theme."""
        return self.config.themes[self.theme_name]

    @property
    def theme_names(self) -> list[str]:
        """Every theme, in `ui.json` order."""
        return list(self.config.themes)

    def set_theme(self, name: str) -> None:
        """Switch themes. Unknown names select the default theme."""
        if name not in self.config.themes:
            LOGGER.warning("Unknown theme %r, using the default", name)
            name = self.config.default_theme
        self.theme_name = name

    @property
    def font_names(self) -> list[str]:
        """Every font, in `ui.json` order."""
        return list(self.config.fonts)

    def font_name(self, name: str) -> str:
        """Pick a font that exists: `name`, or the default font.

        Returns:
            str: The font's name in `ui.json`.

        """
        if name in self.config.fonts:
            return name
        LOGGER.warning("Unknown font %r, using the default", name)
        return self.config.default_font

    def color(self, name: str) -> Rgba:
        """Look up a color of the active theme.

        Returns:
            Rgba: The color, with or without alpha.

        Raises:
            KeyError: Unknown color name.

        """
        if name not in COLOR_NAMES:
            msg = f"Unknown UI color: {name!r}"
            raise KeyError(msg)
        color: tuple[int, int, int] | tuple[int, int, int, int] = getattr(
            self.theme.colors, name
        )
        return color

    @property
    def outer_padding(self) -> int:
        """Distance of GUI elements from the window edge."""
        return self.config.outer_padding

    @property
    def button(self) -> ButtonStyle:
        """Button sizes."""
        return self.config.button

    @property
    def slot(self) -> SlotStyle:
        """Inventory slot sizes."""
        return self.config.slot

    @property
    def main_menu(self) -> MainMenuStyle:
        """Main menu layout."""
        return self.config.main_menu
