# Copyright (c) 2026 Schunche
"""The later bosses: their data, calls, attacks and natural coming."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sch5n.game.inventory import ItemStack
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import LATER_BOSSES, SPAWN_EVERY, TickInput
from tests.test_mobs import GROUND, MIDNIGHT, make_game

if TYPE_CHECKING:
    from sch5n.game.content import Content
    from sch5n.game.session import Game

NAMES = ("frost_warden", "dune_pharaoh", "bog_hag", "abyss_wyrm")
SUMMONERS = ("frost_totem", "sun_sigil", "bog_idol", "abyss_beacon")


def test_the_line_up_is_complete_and_consistent(content: Content) -> None:
    """Every later boss names things that exist, and a summoning item."""
    assert tuple(k.name for k in LATER_BOSSES) == NAMES
    items = content.items
    summoners = {items[name].spec.summons: name for name in SUMMONERS}
    for name in NAMES:
        kind = KINDS[name]
        assert kind.boss
        assert kind.weight == 0
        assert kind.trigger in KINDS
        assert kind.minion in KINDS
        assert kind.drop in items
        assert kind.shot_item in items
        assert name in summoners


def place_player_in(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every spot count as the home of a later boss."""
    monkeypatch.setattr(game, "_boss_place", lambda _kind, _player: True)


def test_kills_count_towards_a_boss(content: Content) -> None:
    """Killing its trigger kind counts for the boss, and only that."""
    game = make_game(content)
    kind = KINDS["frost_warden"]
    game.mobs[900] = Mob(KINDS[kind.trigger], (0, 0))
    game._mob_died(900)  # ruff: ignore[private-member-access]
    assert game.boss_counts == {"frost_warden": 1}


def test_a_boss_comes_of_its_own_accord(
    content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the kills in, a boss may come at night, then the count resets."""
    game = make_game(content)
    place_player_in(game, monkeypatch)
    game.ticks = MIDNIGHT
    kind = KINDS["frost_warden"]
    game.boss_counts[kind.name] = kind.trigger_kills
    for _ in range(12000):
        game.tick(TickInput())
        if any(m.kind is kind for m in game.mobs.values()):
            break
    assert any(m.kind is kind for m in game.mobs.values())
    assert game.boss_counts[kind.name] == 0
    assert any("come to call" in text for text in game.announcements)


def test_no_boss_comes_before_its_kills(
    content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the kills nothing comes, however long the night."""
    game = make_game(content)
    place_player_in(game, monkeypatch)
    game.ticks = MIDNIGHT
    for _ in range(SPAWN_EVERY * 60):
        game.tick(TickInput())
    assert not any(m.kind.name in NAMES for m in game.mobs.values())


def test_a_summoning_item_calls_its_boss(
    content: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Using the item brings the boss and uses the item up."""
    game = make_game(content)
    place_player_in(game, monkeypatch)
    item = content.items["frost_totem"]
    game.player.inventory.add(ItemStack(item))
    game.player.use_cooldown = 1000
    game._summon(game.player, item, TickInput(place=True, target=(0, 0)))  # ruff: ignore[private-member-access]
    assert any(m.kind.name == "frost_warden" for m in game.mobs.values())
    assert game.player.inventory.held is None
    assert any("answers" in text for text in game.announcements)


def test_a_summoning_item_does_nothing_out_of_place(
    content: Content,
) -> None:
    """Outside its lands the call goes unanswered and the item stays."""
    game = make_game(content)
    item = content.items["frost_totem"]
    game.player.inventory.add(ItemStack(item))
    game.player.use_cooldown = 1000
    game._summon(game.player, item, TickInput(place=True, target=(0, 0)))  # ruff: ignore[private-member-access]
    assert not any(m.kind.boss for m in game.mobs.values())
    assert game.player.inventory.held is not None


@pytest.mark.parametrize("name", NAMES)
def test_a_boss_fires_a_fan_and_calls_helpers(
    content: Content, name: str
) -> None:
    """Near a player a boss fires its volley, then calls its helpers."""
    game = make_game(content)
    kind = KINDS[name]
    x = game.player.body.x + 200
    mob = Mob(kind, (x, GROUND - kind.size[1] - 40))
    game.mobs[500] = mob
    mob.shoot_wait = 0
    game._boss_volley(mob, game.player)  # ruff: ignore[private-member-access]
    assert len(game.projectiles) == kind.shots
    shots = game.projectiles.values()
    assert all(p.hostile and p.item == kind.shot_item for p in shots)
    assert all(p.sticky == kind.shot_sticky for p in game.projectiles.values())
    game._boss_calls(mob, game.player)  # ruff: ignore[private-member-access]
    helpers = [m for m in game.mobs.values() if m.kind.name == kind.minion]
    assert len(helpers) == 1
    for _ in range(kind.minion_wait * kind.minion_cap + 1):
        game._boss_calls(mob, game.player)  # ruff: ignore[private-member-access]
    helpers = [m for m in game.mobs.values() if m.kind.name == kind.minion]
    assert len(helpers) <= kind.minion_cap


def test_a_later_boss_stays_for_the_day_and_its_fall_is_told(
    content: Content,
) -> None:
    """Killing the boss drops its loot and names it."""
    game = make_game(content)
    kind = KINDS["dune_pharaoh"]
    game.mobs[500] = Mob(kind, (0, GROUND - kind.size[1]))
    game.announcements.clear()
    game._mob_died(500)  # ruff: ignore[private-member-access]
    assert any(
        f.stack.item.name == kind.drop and f.stack.amount == kind.drop_amount
        for f in game.floating_items
    )
    assert "The Dune Pharaoh fell!" in game.announcements
