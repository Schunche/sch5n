# Copyright (c) 2026 Schunche
"""Status effects and potions."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pytest

from sch5n.client.hud import item_tooltip
from sch5n.client.render.lightmap import night_pixels
from sch5n.game.crafting import crafted
from sch5n.game.effects import (
    FEATHER_FALL_SPEED,
    MAX_STRENGTH,
    NIGHT_VISION_DIM,
    POTION_SECONDS,
    REGEN_EFFECT_SECONDS,
    EffectKind,
    StatusEffects,
    format_duration,
)
from sch5n.game.inventory import MAX_CRAFTING_SIDE, Inventory, ItemStack
from sch5n.game.jelly import Puddle
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.game.vitals import MAX_HEALTH, Vitals
from sch5n.net.client import ClientSession
from sch5n.server.server import Server
from sch5n.utility import path
from sch5n.world.save import inventory_from_json, inventory_to_json
from tests.test_server import SETUP, join, step
from tests.test_session import flat_world, run

if TYPE_CHECKING:
    from sch5n.game.content import Content

RATE = 60
TILE = 32
HALF = 0.5
WALK_TICKS = 60
SWIFT_GAIN = 1.2
"""Least share of the usual distance a swift player covers."""
LEAP_GAIN = 1.2
"""Least share of the usual jump height a leaping player reaches."""
HIGH_UP = -10 * TILE
"""A y from which a fall is far longer than a safe one."""
FALL_TICKS = 300
SHORT = 5
HALF_HEALTH = 10
STRENGTH_TWO = 2
TICKS_LEFT = 100
SAVED_SECONDS = 20
GRID_SIDE = 3
THREE = 3
EXTRA_GLASS = 3
POTIONS = {
    "regeneration_potion": ("mushroom", EffectKind.REGENERATION),
    "swiftness_potion": ("carrot", EffectKind.SWIFTNESS),
    "leaping_potion": ("slime_ball", EffectKind.LEAPING),
    "featherfall_potion": ("feather", EffectKind.FEATHERFALL),
    "night_vision_potion": ("glow_crystal", EffectKind.NIGHT_VISION),
}
"""Each potion with its ingredient and the effect it gives."""


def survival(content: Content) -> Game:
    """Start a survival game on flat ground.

    Returns:
        Game: The game.

    """
    return Game(content, flat_world(content), GameSetup(seed=1, spawn=(0, 0)))


def hold(game: Game, content: Content, item: str, amount: int = 1) -> None:
    """Put an item in the selected slot of the game's player."""
    inventory = game.player.inventory
    inventory.slots[inventory.selected] = ItemStack(
        content.items[item], amount
    )


def count(inventory: Inventory, item: str) -> int:
    """Count an item over every slot.

    Returns:
        int: How many there are.

    """
    return sum(
        slot.amount
        for slot in inventory.slots
        if slot and slot.item.name == item
    )


def test_an_effect_runs_out() -> None:
    """Ticking counts an effect down until it is gone."""
    effects = StatusEffects()
    effects.apply(EffectKind.LEAPING, SHORT)
    for _ in range(SHORT - 1):
        effects.tick()
    assert effects.has(EffectKind.LEAPING)
    assert effects.ticks_left(EffectKind.LEAPING) == 1
    effects.tick()
    assert not effects.has(EffectKind.LEAPING)
    assert not effects


def test_applying_again_renews_but_never_weakens() -> None:
    """The longer time stays; a weaker effect does not replace a stronger."""
    effects = StatusEffects()
    effects.apply(EffectKind.SWIFTNESS, TICKS_LEFT, STRENGTH_TWO)
    effects.apply(EffectKind.SWIFTNESS, 2 * TICKS_LEFT, STRENGTH_TWO)
    assert effects.ticks_left(EffectKind.SWIFTNESS) == 2 * TICKS_LEFT
    effects.apply(EffectKind.SWIFTNESS, 3 * TICKS_LEFT)
    assert effects.strength(EffectKind.SWIFTNESS) == STRENGTH_TWO
    assert effects.ticks_left(EffectKind.SWIFTNESS) == 2 * TICKS_LEFT
    effects.apply(EffectKind.SWIFTNESS, 1, STRENGTH_TWO + 1)
    assert effects.strength(EffectKind.SWIFTNESS) == STRENGTH_TWO + 1
    effects.apply(EffectKind.LEAPING, 1, 10 * MAX_STRENGTH)
    assert effects.strength(EffectKind.LEAPING) == MAX_STRENGTH


def test_durations_read_as_seconds_or_minutes() -> None:
    """Below a minute it is seconds; from then on m:ss."""
    assert format_duration(45) == "45s"
    assert format_duration(60) == "1:00"
    assert format_duration(POTION_SECONDS) == "2:30"
    assert format_duration(125) == "2:05"


def test_regeneration_heals_over_time_then_stops() -> None:
    """Health comes back at a steady pace while it lasts, even starving."""
    vitals = Vitals(health=HALF_HEALTH, hunger=0)
    vitals.effects.apply(EffectKind.REGENERATION, 10 * RATE)
    for _ in range(round(REGEN_EFFECT_SECONDS * RATE) - 1):
        vitals.tick(RATE)
    assert vitals.health == HALF_HEALTH
    vitals.tick(RATE)
    assert vitals.health == HALF_HEALTH + 1
    for _ in range(10 * RATE):
        vitals.tick(RATE)
    assert not vitals.effects
    healed = vitals.health
    assert HALF_HEALTH + 1 < healed <= HALF_HEALTH + 1 + 5
    for _ in range(2 * RATE):
        vitals.tick(RATE)
    assert vitals.health == healed


def test_regeneration_never_overheals() -> None:
    """Health stops at the top."""
    vitals = Vitals(health=MAX_HEALTH - 1)
    vitals.effects.apply(EffectKind.REGENERATION, 10 * RATE)
    for _ in range(10 * RATE):
        vitals.tick(RATE)
    assert vitals.health == MAX_HEALTH


def test_dying_takes_effects_away_but_an_admin_keeps_them() -> None:
    """Restoring after death clears them; an admin's upkeep does not."""
    vitals = Vitals()
    vitals.effects.apply(EffectKind.LEAPING, TICKS_LEFT)
    vitals.tick(RATE, immune=True)
    assert vitals.effects.has(EffectKind.LEAPING)
    vitals.restore()
    assert not vitals.effects


def test_swiftness_covers_more_ground(content: Content) -> None:
    """A swift player walks farther in the same time."""
    plain, swift = survival(content), survival(content)
    swift.player.vitals.effects.apply(EffectKind.SWIFTNESS, 10 * RATE)
    run(plain, WALK_TICKS, move_x=1)
    run(swift, WALK_TICKS, move_x=1)
    assert swift.player.body.x > SWIFT_GAIN * plain.player.body.x


def jump_height(game: Game) -> float:
    """Jump once, holding the key, and measure how high the feet get.

    Returns:
        float: Pixels above the ground.

    """
    body = game.player.body
    ground = body.y
    game.tick(TickInput(jump=True, jump_held=True))
    top = body.y
    for _ in range(WALK_TICKS):
        game.tick(TickInput(jump_held=True))
        top = min(top, body.y)
    return ground - top


def test_leaping_jumps_higher(content: Content) -> None:
    """A leaping player rises clearly higher."""
    plain, leaper = survival(content), survival(content)
    leaper.player.vitals.effects.apply(EffectKind.LEAPING, 10 * RATE)
    assert jump_height(leaper) > LEAP_GAIN * jump_height(plain)


def fall_from_high_up(game: Game) -> float:
    """Drop the player from far above the ground.

    Returns:
        float: The fastest downward speed on the way.

    """
    body = game.player.body
    body.y = HIGH_UP
    game.player.reset_fall()
    fastest = 0.0
    for _ in range(FALL_TICKS):
        game.tick(TickInput())
        fastest = max(fastest, body.vy)
    return fastest


def test_a_long_fall_hurts(content: Content) -> None:
    """The control: without featherfall the landing costs health."""
    game = survival(content)
    fall_from_high_up(game)
    assert game.player.vitals.health < MAX_HEALTH


def test_featherfall_falls_slowly_and_safely(content: Content) -> None:
    """With featherfall the fall is slow and the landing harmless."""
    game = survival(content)
    game.player.vitals.effects.apply(EffectKind.FEATHERFALL, 100 * RATE)
    fastest = fall_from_high_up(game)
    assert fastest <= FEATHER_FALL_SPEED
    assert game.player.vitals.health == MAX_HEALTH


def test_night_vision_lifts_the_dark() -> None:
    """The light map is far less opaque with night vision."""
    light = np.zeros((2, 2), dtype=np.float32)
    dark = night_pixels(light, 0.8)
    seen = night_pixels(light, 0.8, dim=NIGHT_VISION_DIM)
    assert dark[0, 0, 3] > 0
    assert seen[0, 0, 3] < HALF * dark[0, 0, 3]


def test_potions_come_with_ingredients_and_effects(content: Content) -> None:
    """Every potion has a recipe, an effect and gives the bottle back."""
    for name, (ingredient, kind) in POTIONS.items():
        spec = content.items[name].spec
        assert spec.effect is kind
        assert spec.becomes == "glass_bottle"
        assert spec.effect_seconds == POTION_SECONDS
        inventory = Inventory(content.game.inventory.size)
        inventory.crafting[0] = ItemStack(content.items["water_bottle"])
        inventory.crafting[-1] = ItemStack(content.items[ingredient])
        assert crafted(inventory, content) is None  # needs an alembic
        inventory.stations = frozenset({"alembic"})
        result = crafted(inventory, content)
        assert result is not None
        assert result.item.name == name


def test_glass_makes_bottles(content: Content) -> None:
    """Three glass in a V make three glass bottles on the big grid."""
    inventory = Inventory(content.game.inventory.size)
    inventory.resize_crafting(MAX_CRAFTING_SIDE)
    inventory.stations = frozenset({"alembic"})
    glass = ItemStack(content.items["glass_block"])
    for index in (0, 2, GRID_SIDE + 1):
        inventory.crafting[index] = glass
    result = crafted(inventory, content)
    assert result is not None
    assert (result.item.name, result.amount) == ("glass_bottle", EXTRA_GLASS)


def test_a_bottle_scoops_water_and_leaves_the_lake(content: Content) -> None:
    """Right clicking water fills a bottle; the water stays."""
    game = survival(content)
    water = content.blocks.id_of("water")
    game.tilemap.set(1, 9, water)
    hold(game, content, "glass_bottle", 2)
    run(game, 40, place=True, target=(1, 9))
    inventory = game.player.inventory
    assert count(inventory, "water_bottle") == 1
    assert count(inventory, "glass_bottle") == 1
    assert game.tilemap.get(1, 9) == water


@pytest.mark.parametrize("name", POTIONS)
def test_drinking_gives_the_effect_and_the_bottle_back(
    content: Content, name: str
) -> None:
    """One potion is used up, its effect lasts, an empty bottle is left."""
    game = survival(content)
    hold(game, content, name, 2)
    run(game, 40, use=True)
    inventory = game.player.inventory
    kind = POTIONS[name][1]
    effects = game.player.vitals.effects
    assert effects.has(kind)
    assert effects.ticks_left(kind) > (POTION_SECONDS - 2) * RATE
    assert count(inventory, name) == 1
    assert count(inventory, "glass_bottle") == 1


def test_plain_water_is_not_drunk(content: Content) -> None:
    """A water bottle does nothing when used."""
    game = survival(content)
    hold(game, content, "water_bottle")
    run(game, 40, use=True)
    assert not game.player.vitals.effects
    assert count(game.player.inventory, "water_bottle") == 1


def test_potion_tooltips_name_the_effect(content: Content) -> None:
    """A potion says what it gives and for how long."""
    lines = item_tooltip(ItemStack(content.items["night_vision_potion"]), RATE)
    assert "Night Vision for 2:30" in [line.text for line in lines]


def test_every_effect_has_an_icon() -> None:
    """The HUD has a picture for each kind."""
    for kind in EffectKind:
        assert (
            path.GAME_DIR / f"assets/textures/effect/{kind.value}.png"
        ).exists()


def test_effects_are_saved_with_the_player(content: Content) -> None:
    """Effects survive saving; unreadable ones are dropped."""
    inventory = Inventory(content.game.inventory.size)
    inventory.vitals.effects.apply(
        EffectKind.SWIFTNESS, SAVED_SECONDS * RATE, STRENGTH_TWO
    )
    data = inventory_to_json(inventory)
    loaded = inventory_from_json(
        data, content.items, content.game.inventory.size
    )
    effects = loaded.vitals.effects
    assert effects.strength(EffectKind.SWIFTNESS) == STRENGTH_TWO
    assert effects.ticks_left(EffectKind.SWIFTNESS) == SAVED_SECONDS * RATE
    data["effects"] = [["nonsense", 5, 1], ["leaping", -3, 1], "junk"]
    assert not inventory_from_json(
        data, content.items, content.game.inventory.size
    ).vitals.effects
    del data["effects"]
    assert not inventory_from_json(
        data, content.items, content.game.inventory.size
    ).vitals.effects


@pytest.fixture
def server(content: Content) -> Server:
    """Run a server on a flat world.

    Returns:
        Server: The server.

    """
    return Server(content, flat_world(content), SETUP, name="test")


def test_effects_reach_the_client_and_its_prediction(
    server: Server, content: Content
) -> None:
    """The client shows the effect and predicts the faster walk exactly."""
    alice = join(server, content)
    assert alice.world is not None
    player = next(iter(server.game.players.values()))
    player.vitals.effects.apply(EffectKind.SWIFTNESS, 20 * RATE)
    step(server, [alice])
    mine = alice.world.player
    assert mine is not None
    assert mine.vitals.effects.has(EffectKind.SWIFTNESS)
    for _ in range(WALK_TICKS):
        alice.send_input(TickInput(move_x=1))
        step(server, [alice])
    assert (mine.body.x, mine.body.y) == (player.body.x, player.body.y)
    assert alice.world.corrections == 0


def test_sticky_jelly_reaches_the_client_and_its_prediction(
    server: Server, content: Content
) -> None:
    """A puddle is seen by the client, which predicts its slowdown exactly."""
    alice = join(server, content)
    assert alice.world is not None
    player = next(iter(server.game.players.values()))
    server.game.puddles.append(
        Puddle(player.body.center[0], player.body.y + player.body.h)
    )
    step(server, [alice])
    assert len(alice.world.puddles) == 1
    mine = alice.world.player
    assert mine is not None
    assert mine.vitals.effects.has(EffectKind.STICKY)
    for _ in range(WALK_TICKS):
        alice.send_input(TickInput(move_x=1))
        step(server, [alice])
    assert (mine.body.x, mine.body.y) == (player.body.x, player.body.y)
    assert alice.world.corrections == 0


def test_the_host_sets_and_clears_effects(
    server: Server, content: Content
) -> None:
    """/effect works for the host only, and `clear` takes them all away."""
    server.host = "alice"
    alice = join(server, content, "alice")
    bob = join(server, content, "bob")
    step(server, [alice, bob])
    players = {p.name: p for p in server.game.players.values()}
    alice.say("/effect night vision 30")
    alice.say("/effect bob leaping")
    alice.say("/effect nonsense")
    bob.say("/effect swiftness")
    step(server, [alice, bob], 2)
    mine = players["alice"].vitals.effects
    assert mine.ticks_left(EffectKind.NIGHT_VISION) > 29 * RATE
    assert players["bob"].vitals.effects.has(EffectKind.LEAPING)
    assert not players["bob"].vitals.effects.has(EffectKind.SWIFTNESS)
    assert any("Only the host" in m.text for m in bob.chat)
    assert any("No effect called" in m.text for m in alice.chat)
    alice.say("/effect clear")
    step(server, [alice, bob], 2)
    assert not mine


def test_a_player_joining_with_effects_keeps_them(content: Content) -> None:
    """Effects of a saved player come back through the inventory."""
    inventory = Inventory(content.game.inventory.size)
    inventory.vitals.effects.apply(EffectKind.FEATHERFALL, TICKS_LEFT)
    server = Server(
        content,
        flat_world(content),
        SETUP,
        name="test",
        inventories={"alice": inventory},
    )
    alice = ClientSession(server.connect_local(), content, "alice")
    server.step()
    alice.poll()
    assert alice.world is not None
    mine = alice.world.player
    assert mine is not None
    assert mine.vitals.effects.has(EffectKind.FEATHERFALL)


def test_a_potion_that_adds_nothing_is_not_wasted(content: Content) -> None:
    """Drinking again at once, or under a stronger effect, keeps the potion."""
    game = survival(content)
    hold(game, content, "regeneration_potion", 3)
    effects = game.player.vitals.effects
    kind = EffectKind.REGENERATION
    run(game, 40, use=True)
    assert count(game.player.inventory, "regeneration_potion") == THREE - 1
    # Full length already: another would change nothing, so it stays.
    effects.apply(kind, POTION_SECONDS * RATE)
    run(game, 40, use=True)
    assert count(game.player.inventory, "regeneration_potion") == THREE - 1
    # With some time gone it lengthens the effect, so it is drunk.
    effects.clear()
    effects.apply(kind, SAVED_SECONDS * RATE)
    run(game, 40, use=True)
    assert count(game.player.inventory, "regeneration_potion") == THREE - 2
    assert effects.ticks_left(kind) > (POTION_SECONDS - 2) * RATE
    # A stronger effect carries on, even with little time left.
    effects.clear()
    effects.apply(kind, SHORT * RATE, STRENGTH_TWO)
    run(game, 40, use=True)
    assert count(game.player.inventory, "regeneration_potion") == THREE - 2
    assert effects.strength(kind) == STRENGTH_TWO
    assert effects.ticks_left(kind) <= SHORT * RATE


def test_renewing_an_effect_says_whether_it_changes_anything() -> None:
    """`apply` returns False when the old effect is as good or better."""
    effects = StatusEffects()
    assert effects.apply(EffectKind.SWIFTNESS, 100)
    assert not effects.apply(EffectKind.SWIFTNESS, 100)
    assert not effects.apply(EffectKind.SWIFTNESS, 50)
    assert effects.apply(EffectKind.SWIFTNESS, 200)
    assert effects.apply(EffectKind.SWIFTNESS, 10, STRENGTH_TWO)
    assert not effects.apply(EffectKind.SWIFTNESS, 1000)
    assert effects.ticks_left(EffectKind.SWIFTNESS) == SHORT * 2
