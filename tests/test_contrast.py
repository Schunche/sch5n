# Copyright (c) 2026 Schunche
"""Text drawn straight over the world stays readable over a bright sky."""

from __future__ import annotations

from sch5n.client.chat import KIND_COLORS, ROW_ALPHA, ROW_SHADE

SNOW_NOON = (232, 240, 250)
"""About the brightest thing behind the chat: snow, or the sky over it."""
DESERT_NOON = (235, 225, 190)
MIN_CONTRAST = 3.5
"""WCAG asks 3 for large text and 4.5 for small; the pixel font is both."""
FULL = 255
SMALL_TEXT = 4.5


def luminance(color: tuple[int, ...]) -> float:
    """Work out the relative luminance of an sRGB colour.

    Returns:
        float: 0 for black, 1 for white.

    """
    linear = [
        c / FULL / 12.92
        if c / FULL <= 0.03928  # ruff: ignore[magic-value-comparison]
        else ((c / FULL + 0.055) / 1.055) ** 2.4
        for c in color[:3]
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first: tuple[int, ...], second: tuple[float, ...]) -> float:
    """Work out the contrast ratio of two colours.

    Returns:
        float: From 1 (the same) to 21 (black on white).

    """
    light, dark = sorted(
        (luminance(first), luminance(tuple(round(c) for c in second))),
        reverse=True,
    )
    return (light + 0.05) / (dark + 0.05)


def test_recent_chat_lines_read_over_snow_and_sand() -> None:
    """Every colour a line is written in, in every theme, over noon."""
    from sch5n.game.content import load_ui  # ruff: ignore[import-outside-top-level]
    from sch5n.utility import path  # ruff: ignore[import-outside-top-level]

    ui = load_ui(path.DATA_DIR)
    for name, theme in ui.themes.items():
        inner = theme.colors.button_inner
        band = tuple(int(c * ROW_SHADE) for c in inner[:3])
        colors = {
            "text": theme.colors.text,
            "text_dim": theme.colors.text_dim,
            "accent": theme.colors.accent,
            **{kind.name: rgb for kind, rgb in KIND_COLORS.items()},
        }
        for sky in (SNOW_NOON, DESERT_NOON):
            shown = tuple(
                b * ROW_ALPHA + s * (1 - ROW_ALPHA)
                for b, s in zip(band, sky, strict=True)
            )
            for kind, color in colors.items():
                assert contrast(color, shown) >= MIN_CONTRAST, (
                    name,
                    kind,
                    sky,
                )


def test_theme_text_reads_on_panels_and_buttons() -> None:
    """Every theme's text colours pass 4.5 on its panel and button fill."""
    from sch5n.game.content import load_ui  # ruff: ignore[import-outside-top-level]
    from sch5n.utility import path  # ruff: ignore[import-outside-top-level]

    ui = load_ui(path.DATA_DIR)
    for name, theme in ui.themes.items():
        colors = theme.colors
        for fill in (colors.panel, colors.button_inner):
            for ink in (colors.text, colors.text_dim, colors.accent):
                ratio = contrast(ink, fill)
                assert ratio >= SMALL_TEXT, (name, ink, fill, ratio)
