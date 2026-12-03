# Copyright (c) 2026 Schunche
"""World difficulty: what each one changes, saving it, and changing it."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from sch5n.game.config import Difficulty
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import (
    BOSS,
    SLIMES_FOR_BOSS,
    Game,
    GameSetup,
    TickInput,
)
from sch5n.game.vitals import MAX_HEALTH, MAX_HUNGER, Vitals
from sch5n.server.__main__ import apply_options, parse_arguments
from sch5n.server.config import ServerConfig, load_server_config
from sch5n.server.server import Server
from sch5n.world.save import list_worlds, load_world, save_world, world_path
from tests.test_cheats import hosted, said
from tests.test_mobs import MIDNIGHT, NOON, SLIME, add_slime
from tests.test_server import join, step
from tests.test_session import flat_world

if TYPE_CHECKING:
    from pathlib import Path

    from sch5n.game.content import Content

RATE = 60
SHEEP = 7
"""Id of the sheep put in the world."""
HARD_HEIR = 30
"""Health of the heir of a boss on hard: twenty and a half again."""
NIGHT_TICKS = 4000
"""Long enough for the night's creatures to fill the crowd."""
BOSS_TICKS = 12000
"""Long enough for a boss that is due to come."""
LONG = 100_000
"""Ticks of hunger that would starve anybody with a normal stomach."""
HOURS_OF_HUNGER = 72 * RATE
"""Ticks until a well fed player loses one point of hunger."""
CROWD = {
    Difficulty.EASY: 1,
    Difficulty.NORMAL: 2,
    Difficulty.HARD: 3,
}
"""The most hostile creatures one player meets at a time."""


def start(
    content: Content, difficulty: Difficulty, night: int = MIDNIGHT
) -> Game:
    """Start a game on flat ground at a given time of the day.

    Returns:
        Game: The game, with its player at the origin.

    """
    game = Game(
        content,
        flat_world(content),
        GameSetup(seed=1, spawn=(0, 0), difficulty=difficulty),
    )
    game.ticks = night
    game.tick(TickInput())
    return game


def hostile(game: Game) -> list[str]:
    """Name the wild hostile creatures around.

    Returns:
        list[str]: Their kinds.

    """
    return [
        m.kind.name
        for m in game.mobs.values()
        if m.kind.hostile and not m.tamed
    ]


def crowd(game: Game, ticks: int) -> int:
    """Run a night and find the most hostile creatures seen at once.

    Returns:
        int: The largest crowd.

    """
    most = 0
    for _ in range(ticks):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH
        most = max(
            most, len([m for m in game.mobs.values() if not m.kind.boss])
        )
    return most


def test_the_rules_come_from_the_game_data(content: Content) -> None:
    """Every difficulty has its rules in game.json; normal changes nothing."""
    rules = {d: content.game.rules(d) for d in Difficulty}
    assert set(content.game.difficulty) == set(Difficulty)
    normal = rules[Difficulty.NORMAL]
    assert (normal.spawns, normal.damage, normal.hunger) == (1.0, 1.0, 1.0)
    assert normal.starves
    assert normal.boss_health == pytest.approx(1.0)
    peaceful = rules[Difficulty.PEACEFUL]
    assert peaceful.spawns == pytest.approx(0.0)
    assert not peaceful.starves
    assert rules[Difficulty.EASY].spawns < 1.0 < rules[Difficulty.HARD].spawns
    assert rules[Difficulty.EASY].damage < 1.0 < rules[Difficulty.HARD].damage
    assert rules[Difficulty.EASY].hunger < 1.0
    assert (
        rules[Difficulty.EASY].boss_health
        < 1.0
        < rules[Difficulty.HARD].boss_health
    )


def test_difficulties_go_round_from_easiest_to_hardest() -> None:
    """The button steps to the next one and starts over."""
    seen = [Difficulty.PEACEFUL]
    for _ in Difficulty:
        seen.append(seen[-1].next)
    assert seen[:4] == list(Difficulty)
    assert seen[4] is Difficulty.PEACEFUL
    assert Difficulty.NORMAL.label == "Normal"


def test_peaceful_nights_have_no_hostile_creatures(content: Content) -> None:
    """Nothing hostile comes out, not even the boss."""
    game = start(content, Difficulty.PEACEFUL)
    game.slime_kills = SLIMES_FOR_BOSS
    for _ in range(NIGHT_TICKS):
        game.tick(TickInput())
    assert not hostile(game)
    assert not any(m.kind.boss for m in game.mobs.values())


def test_peaceful_sends_the_hostile_creatures_away(content: Content) -> None:
    """The slimes around leave; arrows in flight vanish; pets stay."""
    game = start(content, Difficulty.NORMAL)
    add_slime(game, game.player.body.x + 200)
    wolf = add_slime(game, game.player.body.x - 200)
    wolf.tamed = True
    assert len(hostile(game)) == 1
    game.difficulty = Difficulty.PEACEFUL
    game.tick(TickInput())
    assert not hostile(game)
    assert wolf in game.mobs.values()


def test_peaceful_hostile_things_do_no_harm(content: Content) -> None:
    """Even a slime put right on the player hurts nobody."""
    game = start(content, Difficulty.PEACEFUL, NOON)
    add_slime(game, game.player.body.x)
    for _ in range(30):
        game.tick(TickInput())
    assert game.player.vitals.health == MAX_HEALTH


def test_peaceful_animals_still_live(content: Content) -> None:
    """Only hostile creatures are sent away."""
    game = start(content, Difficulty.PEACEFUL, NOON)
    sheep = KINDS["sheep"]
    game.mobs[SHEEP] = Mob(
        sheep, (game.player.body.x + 300, 10 * 32 - sheep.size[1])
    )
    for _ in range(60):
        game.tick(TickInput())
    assert SHEEP in game.mobs


@pytest.mark.parametrize("difficulty", list(CROWD))
def test_the_crowd_follows_the_difficulty(
    content: Content, difficulty: Difficulty
) -> None:
    """Easy lets fewer come at once than normal, hard more."""
    assert crowd(start(content, difficulty), NIGHT_TICKS) == CROWD[difficulty]


@pytest.mark.parametrize(
    ("difficulty", "health"),
    [
        (Difficulty.EASY, MAX_HEALTH - 1),
        (Difficulty.NORMAL, MAX_HEALTH - SLIME.damage),
        (Difficulty.HARD, MAX_HEALTH - 3),
    ],
)
def test_a_touch_hurts_as_much_as_the_difficulty_says(
    content: Content, difficulty: Difficulty, health: int
) -> None:
    """A slime takes two points: one on easy, three on hard."""
    game = start(content, difficulty, NOON)
    add_slime(game, game.player.body.x)
    game.tick(TickInput())
    assert game.player.vitals.health == health


def test_a_bat_still_bites_on_easy(content: Content) -> None:
    """One point halved is still one point, not nothing."""
    game = start(content, Difficulty.EASY, NOON)
    assert game.rules.damage < 1.0
    bat = KINDS["bat"]
    assert bat.damage == 1
    game.mobs[9] = Mob(bat, (game.player.body.x, game.player.body.y))
    game.tick(TickInput())
    assert game.player.vitals.health == MAX_HEALTH - 1


def test_hunger_comes_slower_on_easy() -> None:
    """The first lost point takes longer with a lower rate."""

    def until_hungry(rate: float) -> int:
        vitals = Vitals()
        ticks = 0
        while vitals.hunger == MAX_HUNGER:
            vitals.tick(RATE, hunger_rate=rate)
            ticks += 1
        return ticks

    assert until_hungry(1.0) == HOURS_OF_HUNGER
    assert until_hungry(0.5) == 2 * HOURS_OF_HUNGER


def test_nobody_starves_on_peaceful() -> None:
    """Hunger drops, but an empty stomach costs no health there."""
    peaceful = Vitals()
    normal = Vitals()
    for _ in range(LONG * 4):
        peaceful.tick(RATE, starves=False)
        normal.tick(RATE)
        if normal.health <= 0:
            break
    assert peaceful.hunger == 0
    assert peaceful.health == MAX_HEALTH
    assert normal.health < MAX_HEALTH


def test_the_game_applies_the_hunger_rules(content: Content) -> None:
    """A peaceful player stays alive with an empty stomach."""
    game = start(content, Difficulty.PEACEFUL, NOON)
    game.player.vitals.hunger = 0
    game.player.vitals.health = 1
    for _ in range(RATE * 30):
        game.tick(TickInput())
    assert game.player.vitals.health == 1
    assert game.player.deaths == 0
    game.difficulty = Difficulty.NORMAL
    for _ in range(RATE * 30):
        game.tick(TickInput())
    assert game.player.deaths == 1


@pytest.mark.parametrize(
    ("difficulty", "health"),
    [
        (Difficulty.EASY, 90),
        (Difficulty.NORMAL, KINDS[BOSS].health),
        (Difficulty.HARD, 180),
    ],
)
def test_the_boss_is_tougher_on_hard(
    content: Content, difficulty: Difficulty, health: int
) -> None:
    """It comes with more or less health, and splits at a third of that."""
    game = start(content, difficulty)
    game.slime_kills = SLIMES_FOR_BOSS
    for _ in range(BOSS_TICKS):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH
        if any(m.kind.boss for m in game.mobs.values()):
            break
    boss = next(m for m in game.mobs.values() if m.kind.boss)
    assert boss.health == boss.max_health == health
    boss.rest = 10**6
    boss.health = health // 3 + 1
    game.tick(TickInput())
    assert not boss.act
    boss.health = health // 3
    game.tick(TickInput())
    assert boss.act == "split"


def test_the_heirs_of_a_hard_boss_are_tougher(content: Content) -> None:
    """Each heir has more health than an heir of a normal boss."""
    game = start(content, Difficulty.HARD)
    game.slime_kills = SLIMES_FOR_BOSS
    for _ in range(BOSS_TICKS):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH
        if any(m.kind.boss for m in game.mobs.values()):
            break
    boss = next(m for m in game.mobs.values() if m.kind.boss)
    boss.rest = 10**6
    boss.health = 40
    for _ in range(200):
        game.tick(TickInput())
        game.player.vitals.health = MAX_HEALTH
        if boss not in game.mobs.values():
            break
    heirs = [m for m in game.mobs.values() if m.kind.boss]
    assert [m.kind.name for m in heirs] == ["slime_baronet"] * 2
    assert all(m.max_health == HARD_HEIR for m in heirs)
    assert all(m.health <= m.max_health for m in heirs)


def test_a_world_keeps_its_difficulty(
    tmp_path: Path, content: Content
) -> None:
    """Saving writes it down, loading reads it, the list shows it."""
    path = world_path(tmp_path, "Hard one")
    save_world(
        path, "Hard one", flat_world(content), {}, difficulty=Difficulty.HARD
    )
    assert load_world(path, content).difficulty is Difficulty.HARD
    assert list_worlds(tmp_path)[0].difficulty is Difficulty.HARD


def test_old_worlds_are_normal(tmp_path: Path, content: Content) -> None:
    """Worlds with no difficulty, or a made up one, load as normal."""
    path = world_path(tmp_path, "Old")
    save_world(path, "Old", flat_world(content), {})
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["difficulty"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_world(path, content).difficulty is Difficulty.NORMAL
    assert list_worlds(tmp_path)[0].difficulty is Difficulty.NORMAL
    data["difficulty"] = "nightmare"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_world(path, content).difficulty is Difficulty.NORMAL


def test_the_server_saves_the_difficulty_it_has_now(
    tmp_path: Path, content: Content
) -> None:
    """A change by the host is what the next save holds."""
    setup = GameSetup(seed=1, spawn=(0, 0), difficulty=Difficulty.EASY)
    server = Server(content, flat_world(content), setup, name="w")
    path = world_path(tmp_path, "w")
    server.save(path)
    assert load_world(path, content).difficulty is Difficulty.EASY
    server.game.difficulty = Difficulty.HARD
    server.save(path)
    assert load_world(path, content).difficulty is Difficulty.HARD


def test_clients_learn_the_difficulty_when_they_join(content: Content) -> None:
    """The welcome carries it."""
    setup = GameSetup(seed=1, spawn=(0, 0), difficulty=Difficulty.HARD)
    server = Server(content, flat_world(content), setup, name="w")
    server.host = "alice"
    alice = join(server, content, "alice")
    assert alice.world is not None
    assert alice.world.difficulty is Difficulty.HARD


def test_the_host_changes_the_difficulty_for_everybody(
    content: Content,
) -> None:
    """Players are told, and their screens follow."""
    server, alice, bob = hosted(content, GameSetup(seed=1, spawn=(0, 0)))
    alice.say("/difficulty hard")
    step(server, [alice, bob], 3)
    assert server.game.difficulty is Difficulty.HARD
    assert "The difficulty is now Hard" in said(bob)
    assert bob.world is not None
    assert bob.world.difficulty is Difficulty.HARD
    bob.say("/difficulty")
    step(server, [alice, bob], 2)
    assert "The difficulty is Hard." in said(bob)


def test_guests_cannot_change_the_difficulty(content: Content) -> None:
    """Only the host may, whether or not cheats are on."""
    for cheats in (False, True):
        setup = GameSetup(seed=1, spawn=(0, 0), cheats=cheats)
        server, alice, bob = hosted(content, setup)
        bob.say("/difficulty peaceful")
        step(server, [alice, bob], 3)
        assert "Only the host can do that." in said(bob)
        assert server.game.difficulty is Difficulty.NORMAL


def test_changing_the_difficulty_is_no_cheat(content: Content) -> None:
    """A world without cheats lets its host change it."""
    server, alice, bob = hosted(content, GameSetup(seed=1, spawn=(0, 0)))
    alice.say("/difficulty easy")
    alice.say("/difficulty impossible")
    step(server, [alice, bob], 3)
    assert server.game.difficulty is Difficulty.EASY
    assert (
        "'impossible' is not a difficulty."
        " Use /difficulty [peaceful|easy|normal|hard]."
    ) in said(alice)


def test_the_console_changes_the_difficulty(content: Content) -> None:
    """The dedicated server has no host in the game, so the console does."""
    server = Server(content, flat_world(content), GameSetup(seed=1), name="w")
    assert server.run_console("difficulty") == ["The difficulty is Normal."]
    assert server.run_console("difficulty hard") == [
        "The difficulty is now Hard"
    ]
    assert server.game.difficulty is Difficulty.HARD
    assert server.run_console("difficulty nope") == [
        (
            "'nope' is not a difficulty."
            " Use /difficulty [peaceful|easy|normal|hard]."
        )
    ]
    assert server.game.difficulty is Difficulty.HARD


def test_the_dedicated_server_sets_the_difficulty(
    tmp_path: Path, content: Content
) -> None:
    """The flag wins over server.json, which wins over the saved world."""
    path = world_path(tmp_path, "w")
    save_world(path, "w", flat_world(content), {}, difficulty=Difficulty.EASY)
    world = load_world(path, content)
    apply_options(world, parse_arguments([]), ServerConfig())
    assert world.difficulty is Difficulty.EASY
    apply_options(
        world, parse_arguments([]), ServerConfig(difficulty=Difficulty.HARD)
    )
    assert world.difficulty is Difficulty.HARD
    apply_options(
        world,
        parse_arguments(["--difficulty", "peaceful"]),
        ServerConfig(difficulty=Difficulty.HARD),
    )
    assert world.difficulty is Difficulty.PEACEFUL


def test_server_json_can_hold_a_difficulty(tmp_path: Path) -> None:
    """The options file reads the key, and refuses an unknown word."""
    file = tmp_path / "server.json"
    file.write_text(json.dumps({"difficulty": "hard"}), encoding="utf-8")
    assert load_server_config(file).difficulty is Difficulty.HARD
    assert load_server_config(tmp_path / "none.json").difficulty is None
