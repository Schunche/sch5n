# Copyright (c) 2026 Schunche
"""Polish of the sky, the backdrops and the weather over them."""

from __future__ import annotations

from sch5n.client.render.daynight import (
    DARK_SIDE_ALPHA,
    MOON_CELL,
    draw_stars_and_moon,
)


class Recorder:
    """A batch that remembers the shapes drawn on it."""

    ui_pixel = 3

    def __init__(self) -> None:
        """Start with nothing drawn."""
        self.shapes: list[tuple[tuple[float, ...], tuple[float, ...]]] = []

    def shape(
        self,
        rect: tuple[float, ...],
        color: tuple[float, ...],
        *_args: float,
        **_options: float,
    ) -> None:
        """Remember a shape."""
        self.shapes.append((rect, color))


def test_the_dark_side_of_the_moon_lets_the_sky_shine_through() -> None:
    """A new moon is a faint ghost, not a dark hole in the sky."""
    batch = Recorder()
    # Midnight: the moon stands high, the sky is all night.
    draw_stars_and_moon(batch, (1280, 720), 400.0, 0.0, 0.0)  # type: ignore[arg-type]
    cells = [c for r, c in batch.shapes if r[2] == MOON_CELL]
    assert cells
    assert {round(c[3], 3) for c in cells} == {round(DARK_SIDE_ALPHA, 3)}
    batch = Recorder()
    draw_stars_and_moon(batch, (1280, 720), 400.0, 0.0, 0.5)  # type: ignore[arg-type]
    alphas = {round(c[3], 3) for r, c in batch.shapes if r[2] == MOON_CELL}
    # A full moon has lit cells at full strength.
    assert 1.0 in alphas
