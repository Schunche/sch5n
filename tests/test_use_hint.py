# Copyright (c) 2026 Schunche
"""The sentence that says why an item did nothing."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.client.feedback import Feedback
from sch5n.client.use_hint import unused_hint
from sch5n.game.content import AIR
from sch5n.game.effects import POTION_SECONDS, EffectKind
from sch5n.game.inventory import ItemStack
from sch5n.game.session import GameSetup, TickInput
from sch5n.game.vitals import MAX_HUNGER
from sch5n.i18n import set_language
from sch5n.server.server import Server
from tests.test_feedback import FLOOR, HIGH, SIZE, WARMUP, hold, me
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.game.player import Player
    from sch5n.net.client import ClientSession, ClientWorld

SETUP = GameSetup(seed=1, spawn=(0, 0))
RATE = 60


@pytest.fixture
def server(content: Content) -> Server:
    """Run a server on a flat world.

    Returns:
        Server: The server.

    """
    return Server(content, flat_world(content), SETUP, name="test")


def settled(
    server: Server, content: Content, item: str
) -> tuple[ClientSession, ClientWorld, Player, int]:
    """Join, stand on the floor and hold an item.

    Returns:
        tuple: The session, world, player, and the tile column of the player.

    """
    alice = join(server, content)
    step(server, [alice], WARMUP)
    hold(server, alice, content, item)
    world, player = me(alice)
    return alice, world, player, int(player.body.center[0] // SIZE)


@pytest.mark.parametrize(
    ("item", "click", "said"),
    [
        (
            "shears",
            ((0, FLOOR - 1), "place"),
            "There is no sheep there to shear",
        ),
        (
            "wooden_hoe",
            ((1, FLOOR - HIGH + 1), "place"),
            "Only bare dirt or grass can be tilled",
        ),
        ("bucket", ((1, FLOOR - 1), "place"), "Nothing there to fill it with"),
        (
            "bone_meal",
            ((1, FLOOR - 1), "place"),
            "Aim it at a growing plant or a young animal",
        ),
        (
            "fishing_rod",
            ((1, FLOOR), "place"),
            "Fishing needs water: aim the line at a lake",
        ),
        ("bread", ((1, FLOOR - 1), "use"), "You are not hungry"),
    ],
)
def test_an_item_that_does_nothing_says_why(
    server: Server,
    content: Content,
    item: str,
    click: tuple[tuple[int, int], str],
    said: str,
) -> None:
    """Each silent use answers with a sentence, once per press."""
    _, world, player, column = settled(server, content, item)
    player.vitals.hunger = MAX_HUNGER
    tile, button = click
    target = (column + tile[0], tile[1])
    assert player.can_reach(target, world.tilemap)
    feedback = Feedback()
    pressed = TickInput(
        target=target, use=button == "use", place=button == "place"
    )
    assert feedback.unused(world, player, pressed) == said
    assert feedback.unused(world, player, pressed) is None
    assert feedback.unused(world, player, TickInput(target=target)) is None
    assert feedback.unused(world, player, pressed) == said


def test_a_press_that_may_work_ends_the_notice_of_an_idle_one(
    server: Server, content: Content
) -> None:
    """`fine` is set by a press the held item may act on, and only by one."""
    _, world, player, column = settled(server, content, "bucket")
    feedback = Feedback()
    idle = TickInput(target=(column + 1, FLOOR - 1), place=True)
    assert feedback.unused(world, player, idle) is not None
    assert not feedback.fine
    assert feedback.unused(world, player, TickInput()) is None
    assert not feedback.fine
    water = world.tilemap.blocks.id_of("water")
    world.tilemap.set(column + 1, FLOOR - 1, water)
    assert feedback.unused(world, player, idle) is None
    assert feedback.fine
    assert feedback.unused(world, player, idle) is None
    assert not feedback.fine


def test_working_uses_stay_silent(server: Server, content: Content) -> None:
    """Hoe on dirt, bucket on water, food when hungry: nothing to say."""
    alice, world, player, column = settled(server, content, "wooden_hoe")
    ground = (column + 1, FLOOR)
    assert (
        unused_hint(world, player, use=False, place=True, target=ground)
        is None
    )
    hold(server, alice, content, "bread")
    player.vitals.hunger = MAX_HUNGER - 5
    air = (column + 1, FLOOR - 1)
    assert (
        unused_hint(world, player, use=True, place=False, target=air) is None
    )
    # Nothing held, nothing to say either.
    server.game.players[world.local_id].inventory.slots[0] = None  # type: ignore[index]
    step(server, [alice], 2)
    assert unused_hint(world, player, use=True, place=True, target=air) is None


def test_a_bow_without_arrows_says_so_and_with_them_does_not(
    server: Server, content: Content
) -> None:
    """The missing ammunition is named."""
    alice, world, player, column = settled(server, content, "bow")
    target = (column + 2, FLOOR - 2)
    assert (
        unused_hint(world, player, use=True, place=False, target=target)
        == "You have no Arrow to shoot"
    )
    inventory = server.game.players[world.local_id].inventory  # type: ignore[index]
    inventory.slots[1] = ItemStack(content.items["arrow"], 5)
    step(server, [alice], 2)
    assert (
        unused_hint(world, player, use=True, place=False, target=target)
        is None
    )


def test_the_sentences_are_in_hungarian(
    server: Server, content: Content
) -> None:
    """The notices go through the catalog."""
    set_language("hu")
    _, world, player, column = settled(server, content, "shears")
    said = unused_hint(
        world, player, use=False, place=True, target=(column, FLOOR - 1)
    )
    assert said is not None
    assert "birka" in said


def test_a_potion_that_would_add_nothing_says_so(
    server: Server, content: Content
) -> None:
    """Aimed at nothing, a potion under a better running effect explains."""
    alice, world, player, column = settled(server, content, "swiftness_potion")
    air = (column + 1, FLOOR - 1)
    assert (
        unused_hint(world, player, use=True, place=False, target=air) is None
    )
    mine = server.game.players[world.local_id]  # type: ignore[index]
    mine.vitals.effects.apply(EffectKind.SWIFTNESS, POTION_SECONDS * RATE)
    step(server, [alice], 2)
    said = unused_hint(world, player, use=True, place=False, target=air)
    assert said == "A stronger or longer lasting effect is already running"
    set_language("hu")
    assert unused_hint(world, player, use=True, place=False, target=air) == (
        "Erősebb vagy hosszabb hatás már tart"
    )


def test_a_notice_stays_long_enough_to_be_read() -> None:
    """The longest reason is up, at full strength, for its reading time."""
    import ast  # ruff: ignore[import-outside-top-level]
    from pathlib import Path  # ruff: ignore[import-outside-top-level]

    from sch5n.client import (  # ruff: ignore[import-outside-top-level]
        placement,
        use_hint,
    )
    from sch5n.client.scenes.play import (  # ruff: ignore[import-outside-top-level]
        UNUSED_NOTICE_TICKS,
    )

    words = 0
    for module in (placement, use_hint):
        assert module.__file__ is not None
        for node in ast.walk(
            ast.parse(Path(module.__file__).read_text("utf-8"))
        ):
            if (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", "") == "tr"
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                words = max(words, len(str(node.args[0].value).split()))
    assert words > 8, words  # ruff: ignore[magic-value-comparison]
    steady = (UNUSED_NOTICE_TICKS - RATE) / RATE  # the last second fades
    assert steady >= 0.3 * words + 0.5


@pytest.mark.parametrize(
    ("item", "block", "said"),
    [
        ("wooden_pickaxe", "iron", "Too hard: needs a stronger pickaxe"),
        ("wooden_axe", "stone", "This needs another tool: pickaxe"),
        ("stick", "stone", "This needs another tool: pickaxe"),
        ("wooden_pickaxe", "stone", None),
        ("iron_pickaxe", "iron", None),
        ("stick", "dirt", None),
        ("wooden_hoe", "oak_log", None),
        ("wooden_pickaxe", "deep_basalt", "Nothing can break this block"),
    ],
)
def test_a_blow_that_dents_nothing_says_why(
    server: Server,
    content: Content,
    item: str,
    block: str,
    said: str | None,
) -> None:
    """Too weak a tool, the wrong kind or bare hands on hard rock explain."""
    _, world, player, column = settled(server, content, item)
    target = (column + 1, FLOOR - 1)
    world.tilemap.set(*target, world.tilemap.blocks.id_of(block))
    assert player.can_reach(target, world.tilemap)
    assert (
        unused_hint(world, player, use=True, place=False, target=target)
        == said
    )


def test_bare_hands_and_creative_hit_hard_rock(
    server: Server, content: Content
) -> None:
    """A fist on stone is told; a creative player breaks anything."""
    alice, world, player, column = settled(server, content, "stick")
    target = (column + 1, FLOOR - 1)
    world.tilemap.set(*target, world.tilemap.blocks.id_of("stone"))
    server.game.players[world.local_id].inventory.slots[0] = None  # type: ignore[index]
    step(server, [alice], 2)
    assert (
        unused_hint(world, player, use=True, place=False, target=target)
        == "This needs another tool: pickaxe"
    )
    world.inventory.endless = True
    assert (
        unused_hint(world, player, use=True, place=False, target=target)
        is None
    )


def test_the_dig_hints_are_translated(
    server: Server, content: Content
) -> None:
    """The tool is named in Hungarian, in lower case."""
    _, world, player, column = settled(server, content, "wooden_pickaxe")
    target = (column + 1, FLOOR - 1)
    world.tilemap.set(*target, world.tilemap.blocks.id_of("iron"))
    set_language("hu")
    assert (
        unused_hint(world, player, use=True, place=False, target=target)
        == "Túl kemény: erősebb csákány kell hozzá"
    )


FAR = 12
"""Columns away: past the reach."""


@pytest.mark.parametrize(
    ("click", "said"),
    [
        (("wooden_pickaxe", "stone", "use"), "Out of reach"),
        (("dirt_block", "air", "place"), "Out of reach"),
        (("wooden_hoe", "chest", "place"), "Out of reach"),
        (("wooden_pickaxe", "air", "use"), None),
        (("wooden_hoe", "air", "place"), None),
        (("wooden_sword", "stone", "use"), None),
    ],
)
def test_a_click_beyond_reach_says_so_only_when_it_would_do_something(
    server: Server,
    content: Content,
    click: tuple[str, str, str],
    said: str | None,
) -> None:
    """A far block, a far build or a far chest are told; the sky is not."""
    item, block, button = click
    _, world, player, column = settled(server, content, item)
    target = (column + FAR, FLOOR - 1)
    world.tilemap.set(
        *target, AIR if block == "air" else world.tilemap.blocks.id_of(block)
    )
    assert not player.can_reach(target, world.tilemap)
    assert (
        unused_hint(
            world,
            player,
            use=button == "use",
            place=button == "place",
            target=target,
        )
        == said
    )


def test_using_a_chest_is_not_judged_by_the_held_item(
    server: Server, content: Content
) -> None:
    """A hoe in hand does not turn a click on a chest into a tilling hint."""
    _, world, player, column = settled(server, content, "wooden_hoe")
    target = (column + 1, FLOOR - 1)
    world.tilemap.set(*target, world.tilemap.blocks.id_of("chest"))
    assert (
        unused_hint(world, player, use=False, place=True, target=target)
        is None
    )
