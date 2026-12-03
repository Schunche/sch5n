# Copyright (c) 2026 Schunche
"""Item tooltips: descriptions, stat lines from the data, and layout."""

from __future__ import annotations

import itertools
from typing import TYPE_CHECKING, cast

import pytest

from sch5n.client.hud import (
    TOOLTIP_WIDTH,
    LineKind,
    TooltipLine,
    item_tooltip,
    lay_out_tooltip,
)
from sch5n.client.scenes.play import with_palette_hint
from sch5n.client.style import Style
from sch5n.game.content import load_ui
from sch5n.game.inventory import ItemStack
from sch5n.math.rect import Rect
from sch5n.utility import path

if TYPE_CHECKING:
    from sch5n.client.render.text import TextRenderer
    from sch5n.game.content import Content

RATE = 60
MAX_FLAVOUR = 50
"""Most characters of a flavour line: it is a short line, not a story."""
SECRETS = ("craft", "recipe", "smelt", "found", "drop", "spawn", "boss")
"""Words that would tell players how to make or where to find things."""
SCREENS = ((1280, 720), (800, 600), (360, 640), (400, 300))
SCALES = (1.0, 2.0, 3.0)
MINIMUM_WINDOW = (400, 300)
GLIDE = 1.01
"""Most a tooltip may move sideways for a pixel of mouse."""


class FakeText:
    """Measures text like a pixel font: 8 pixels a letter at size 14."""

    @staticmethod
    def measure(text: str, size: int) -> tuple[int, int]:
        """Size of text in pixels.

        Returns:
            tuple[int, int]: Width and height.

        """
        return (len(text) * size * 8 // 14, size)


TEXT = cast("TextRenderer", FakeText())


@pytest.fixture(scope="module")
def style() -> Style:
    """Use the default theme.

    Returns:
        Style: The GUI style, at the 100% scale.

    """
    config = load_ui(path.DATA_DIR)
    return Style(config, config.default_theme)


def tooltip(content: Content, name: str, wear: int = 0) -> list[TooltipLine]:
    """Describe one of an item.

    Returns:
        list[TooltipLine]: Its tooltip.

    """
    return item_tooltip(ItemStack(content.items[name], 1, wear), RATE, content)


def texts(lines: list[TooltipLine], kind: LineKind) -> list[str]:
    """Pick the lines of one kind.

    Returns:
        list[str]: Their texts, in order.

    """
    return [line.text for line in lines if line.kind is kind]


def test_every_item_is_described(content: Content) -> None:
    """Each item says how to use it and what it is like, in a short line."""
    for item in content.items:
        spec = item.spec
        assert spec.description, item.name
        assert spec.flavour, item.name
        assert spec.flavour.endswith((".", "?", "!")), item.name
        assert len(spec.flavour) <= MAX_FLAVOUR, item.name
        lowered = spec.flavour.lower()
        assert not any(word in lowered for word in SECRETS), item.name


def test_tooltips_run_title_description_then_flavour(content: Content) -> None:
    """The title comes first, the description second, the flavour last."""
    for item in content.items:
        lines = tooltip(content, item.name)
        assert lines[0].kind is LineKind.TITLE
        assert lines[-1] == TooltipLine(item.spec.flavour, LineKind.FLAVOUR)
        assert lines[1].text == item.spec.description


def test_tool_stats_follow_the_data(content: Content) -> None:
    """A pickaxe lists its harm, speed, power and wear, in that order."""
    spec = content.items["iron_pickaxe"].spec
    uses = spec.uses or 0
    seconds = spec.use_time / RATE
    assert texts(tooltip(content, "iron_pickaxe", 10), LineKind.STAT) == [
        f"Damage {spec.damage}",
        f"Knockback {spec.knockback}",
        f"Swings in {seconds:.2f} s",
        f"Pickaxe power {spec.tool_power["pickaxe"]}",
        f"Durability {uses - 10}/{uses}",
    ]
    sword = texts(tooltip(content, "iron_sword"), LineKind.STAT)
    assert not any("Sword power" in text for text in sword)


def test_gear_names_take_their_tier_colour(content: Content) -> None:
    """Tiered gear is named in its tier's colour; other items are not."""
    tiers = content.items.tiers
    title = tooltip(content, "gold_chestplate")[0]
    assert title.color == tiers["gold"]
    assert tooltip(content, "dirt_block")[0].color is None
    for item in content.items:
        if item.spec.tier is not None:
            assert item.spec.tier in tiers, item.name


def test_armor_food_and_potions_say_what_they_give(content: Content) -> None:
    """Worn, eaten and drunk items list their slot, food and effect."""
    plate = content.items["gold_chestplate"].spec
    assert texts(tooltip(content, "gold_chestplate"), LineKind.STAT) == [
        "Worn on the body",
        f"Defense {plate.defense}",
    ]
    claws = texts(tooltip(content, "climbing_claws"), LineKind.STAT)
    assert claws == ["Worn as an accessory"]
    meat = content.items["cooked_meat"].spec
    assert f"Restores {meat.food} hunger" in texts(
        tooltip(content, "cooked_meat"), LineKind.STAT
    )
    assert "Swiftness for 2:30" in texts(
        tooltip(content, "swiftness_potion"), LineKind.STAT
    )


def test_placed_blocks_show_light_storage_and_tags(content: Content) -> None:
    """Light and storage come from the placed block; tags from the data."""
    light = content.blocks.by_name("lantern").spec.light
    lantern = tooltip(content, "lantern")
    assert f"Lights {light} tiles around it" in texts(lantern, LineKind.STAT)
    assert "Can be placed" in texts(lantern, LineKind.TAG)
    room = content.blocks.by_name("chest").spec.container
    assert f"Holds {room} stacks" in texts(
        tooltip(content, "chest"), LineKind.STAT
    )
    furnace = texts(tooltip(content, "furnace"), LineKind.STAT)
    assert not any(text.startswith("Holds") for text in furnace)
    wall = texts(tooltip(content, "dirt_backwall"), LineKind.TAG)
    assert wall == ["Can be placed as a wall"]


def test_fuel_materials_and_ammunition(content: Content) -> None:
    """Fuel time is hidden; materials and ammunition are tagged."""
    charcoal = tooltip(content, "charcoal")
    assert not any("fuel" in text for text in texts(charcoal, LineKind.STAT))
    assert "Material" in texts(charcoal, LineKind.TAG)
    assert "Ammunition" in texts(tooltip(content, "arrow"), LineKind.TAG)
    snowball = texts(tooltip(content, "snowball"), LineKind.STAT)
    assert snowball[0].startswith("Thrown for")
    assert "Ammunition" not in texts(
        tooltip(content, "snowball"), LineKind.TAG
    )
    assert "Material" not in texts(tooltip(content, "bow"), LineKind.TAG)


def test_tooltips_fit_on_screen(content: Content, style: Style) -> None:
    """At any scale, on any screen and at any corner the tooltip is shown."""
    for scale in SCALES:
        style.scale = scale
        for screen in SCREENS:
            corners = (
                (0.0, 0.0),
                (screen[0] - 1.0, 0.0),
                (0.0, screen[1] - 1.0),
                (screen[0] - 1.0, screen[1] - 1.0),
            )
            for item in content.items:
                lines = tooltip(content, item.name)
                for mouse in corners:
                    layout = lay_out_tooltip(TEXT, style, lines, mouse, screen)
                    rect = layout.rect
                    assert rect.x >= 0, item.name
                    assert rect.y >= 0, item.name
                    assert rect.right <= screen[0], item.name
                    assert rect.bottom <= screen[1], (item.name, screen)
                    for row in layout.rows:
                        width, _ = TEXT.measure(row.text, row.style.size)
                        assert row.pos[0] + width <= rect.right, item.name
    style.scale = 1.0


def test_tooltips_wrap_and_grow_with_the_gui_scale(
    content: Content, style: Style
) -> None:
    """Long lines wrap at a sensible width, and everything scales."""
    lines = tooltip(content, "climbing_claws")
    screen, mouse = (3000, 2000), (10.0, 10.0)
    style.scale = 1.0
    small = lay_out_tooltip(TEXT, style, lines, mouse, screen)
    assert len(small.rows) > len(lines)
    for row in small.rows:
        assert TEXT.measure(row.text, row.style.size)[0] <= TOOLTIP_WIDTH
    style.scale = 2.0
    large = lay_out_tooltip(TEXT, style, lines, mouse, screen)
    style.scale = 1.0
    assert large.rect.w == pytest.approx(2 * small.rect.w, rel=0.1)
    assert large.rect.h == pytest.approx(2 * small.rect.h, rel=0.1)


def test_single_stack_storage_is_not_pluralised(content: Content) -> None:
    """A container of one stack says so in the singular."""
    stats = texts(tooltip(content, "trash_can"), LineKind.STAT)
    assert "Holds a single stack" in stats
    assert "Holds 1 stacks" not in stats


@pytest.mark.parametrize("screen", SCREENS)
@pytest.mark.parametrize("scale", SCALES)
def test_a_tooltip_keeps_off_the_slot_under_the_mouse(
    content: Content, style: Style, screen: tuple[int, int], scale: float
) -> None:
    """Whatever part of a slot the mouse is on, the tooltip leaves it free."""
    style.scale = scale
    lines = tooltip(content, "iron_pickaxe")
    side = 12 * 4 * scale
    for fx in (0.05, 0.3, 0.5, 0.95):
        for fy in (0.05, 0.5, 0.95):
            for corner in ((20.0, 20.0), (screen[0] / 2, screen[1] / 2)):
                slot = Rect(corner[0], corner[1], side, side)
                mouse = (slot.x + fx * side, slot.y + fy * side)
                layout = lay_out_tooltip(
                    TEXT, style, lines, mouse, screen, slot
                )
                rect = layout.rect
                # A tooltip as big as the screen has nowhere to go.
                roomy = (
                    max(slot.x, screen[0] - slot.right) >= rect.w + 8
                    or max(slot.y, screen[1] - slot.bottom) >= rect.h + 8
                )
                assert not roomy or not rect.collides(slot), (mouse, rect)
                assert layout.rect.x >= 0
                assert layout.rect.right <= screen[0]
    style.scale = 1.0


def test_a_tooltip_glides_along_the_slot_instead_of_jumping(
    style: Style, content: Content
) -> None:
    """Crossing the slot moves the tooltip a little at a time."""
    lines = tooltip(content, "stick")
    screen = (1280, 720)
    slot = Rect(100, 100, 48, 48)
    xs = [
        lay_out_tooltip(
            TEXT, style, lines, (100.0 + step, 120.0), screen, slot
        ).rect.x
        for step in range(80)
    ]
    assert all(b - a <= GLIDE for a, b in itertools.pairwise(xs))


def test_a_tooltip_taller_than_the_screen_widens_then_loses_rows(
    content: Content, style: Style
) -> None:
    """In a low window the tooltip is wider, and cut if that is not enough."""
    lines = tooltip(content, "climbing_claws")
    mouse = (10.0, 10.0)
    roomy = lay_out_tooltip(TEXT, style, lines, mouse, (3000, 2000))
    low = (800, int(roomy.rect.h * 0.8))
    wide = lay_out_tooltip(TEXT, style, lines, mouse, low)
    assert wide.rect.w > roomy.rect.w
    assert len(wide.rows) < len(roomy.rows)
    assert wide.rect.bottom <= low[1]
    style.scale = 3.0
    try:
        tiny = lay_out_tooltip(TEXT, style, lines, mouse, MINIMUM_WINDOW)
    finally:
        style.scale = 1.0
    assert tiny.rect.bottom <= MINIMUM_WINDOW[1]
    assert tiny.rows[-1].text.endswith("...")


def test_a_worn_piece_does_not_say_where_to_wear_it(content: Content) -> None:
    """In the armor slot the description says how to take it off."""
    stack = ItemStack(content.items["leather_cap"], 1)
    bag = item_tooltip(stack, RATE, content)
    worn = item_tooltip(stack, RATE, content, worn=True)
    assert "Wear it in an armor slot" in bag[1].text
    assert worn[1].text == "Worn. Click to take it off."
    assert [line.text for line in worn[2:]] == [line.text for line in bag[2:]]


def test_the_palette_hint_sits_with_the_description(content: Content) -> None:
    """It comes before the stats and the flavour, which stays last."""
    lines = with_palette_hint(tooltip(content, "iron_pickaxe"))
    assert lines[1].text == content.items["iron_pickaxe"].spec.description
    assert lines[2].text.startswith("Click for a full stack")
    assert lines[2].kind is LineKind.TEXT
    assert lines[-1].kind is LineKind.FLAVOUR
    assert len(lines) == len(tooltip(content, "iron_pickaxe")) + 1
