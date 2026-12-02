# Copyright (c) 2026 Schunche
"""Headless creature audit: run generated worlds and measure how creatures act.

Not a test (pytest does not collect it). From the repo root:

    PYTHONPATH=. uv run python tests/mob_audit.py --seeds 1-8 --ticks 6000

It starts a survival game on generated land for every seed, lets a player
pace about (or stand still), and tracks every creature each tick: stuck while
hunting, flipping to face the other way, swimmers out of water, flyers in
blocks, creatures in lava, creatures that live too long, and pile ups.
"""

from __future__ import annotations

import argparse
import math
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sch5n.game.content import Content
from sch5n.game.daylight import DAY_SECONDS, START
from sch5n.game.mobs import KINDS, Mob
from sch5n.game.session import Game, GameSetup, TickInput
from sch5n.utility import path
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from collections.abc import Callable

TILE = 32
CAVE_ROWS = 30
ZOO_TICK = 60
PACE_TICKS = 240
LABEL = [""]
"""Which scenario is running, for the notes."""
MIDNIGHT = int(((0.0 - START) % 1) * DAY_SECONDS * 60)
NOON = int(((0.5 - START) % 1) * DAY_SECONDS * 60)
CLOSE = 0.7
"""Share of its sight within which a creature should be making headway."""
STUCK_WINDOW = 300
"""Ticks a creature that knows where a player is may stand still."""
STUCK_DISTANCE = 12.0
"""Pixels of travel under which a creature counts as standing still."""
FLIP_WINDOW = 60
"""Ticks in which facing flips are counted."""
FLIP_LIMIT = 6
TWITCH_STEP = 0.05
"""Pixels of sideways travel in a tick that count as a move."""
TWITCH_LIMIT = 10
"""Reversals of the sideways move in one window that count as shaking."""
"""Flips in one window that count as jitter."""
OLD_AGE = 12000
"""Ticks (200 s) after which a creature counts as long lived."""
CLUMP = 3
"""Creatures of a kind within one tile of each other that count as a pile."""


@dataclass(frozen=True)
class Scenario:
    """One run: how the player acts and where and when it starts."""

    mode: str
    """`still`, `pace` (back and forth), `travel` (always right) or `cave`
    (standing still in open rock below the surface)."""
    spot: int
    start_x: float
    night: bool
    ticks: int
    bosses: bool = False


@dataclass
class Tally:
    """What was seen of one kind."""

    seen: int = 0
    ticks: int = 0
    stuck: int = 0
    jitter: int = 0
    dry_swim: int = 0
    in_block: int = 0
    in_lava: int = 0
    old: int = 0
    pile: int = 0
    peak: int = 0
    twitch: int = 0
    longest: int = 0
    notes: list[str] = field(default_factory=list)


@dataclass
class Track:
    """The recent past of one creature."""

    born: int
    trail: list[tuple[float, float]] = field(default_factory=list)
    flips: list[int] = field(default_factory=list)
    face: bool = False
    stuck_flag: bool = False
    jitter_flag: bool = False
    twitches: list[int] = field(default_factory=list)
    twitch_flag: bool = False
    step: float = 0.0
    dry: int = 0
    lava: int = 0
    block: int = 0
    old_flag: bool = False
    last: tuple[float, float] = (0.0, 0.0)


def make_game(content: Content, seed: int, start: tuple[float, float]) -> Game:
    """Start a survival game on the generated land of a seed.

    Returns:
        Game: The game, with a wide view.

    """
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, seed)
    game = Game(content, tilemap, GameSetup(seed=seed, spawn=start))
    game.views[0] = (1280, 720)
    return game


def solid_overlap(game: Game, mob: Mob) -> bool:
    """Whether a creature's body is inside a solid block.

    Returns:
        bool: True if so.

    """
    body = mob.body
    return game.tilemap.any_solid(
        math.floor((body.x + 1) / TILE),
        math.floor((body.y + 1) / TILE),
        math.floor((body.x + body.w - 1) / TILE) + 1,
        math.floor((body.y + body.h - 1) / TILE) + 1,
    )


def observe(
    game: Game, tick: int, tracks: dict[int, Track], tallies: dict[str, Tally]
) -> None:
    """Record one tick of every creature."""
    lava = game.fluids.lava
    tilemap = game.tilemap
    for mob_id, mob in game.mobs.items():
        kind = mob.kind
        tally = tallies[kind.name + ("(pet)" if mob.tamed else "")]
        track = tracks.get(mob_id)
        cx, cy = mob.body.center
        if track is None:
            track = tracks[mob_id] = Track(tick, face=mob.facing_left)
            tally.seen += 1
        tally.ticks += 1
        tally.longest = max(tally.longest, tick - track.born)
        tile = (math.floor(cx / TILE), math.floor(cy / TILE))
        if (
            kind.swims
            and not mob.leaping
            and not tilemap.any_liquid(
                tile[0], tile[1], tile[0] + 1, tile[1] + 1
            )
        ):
            track.dry += 1
            if track.dry == FLIP_WINDOW:
                tally.dry_swim += 1
                tally.notes.append(
                    LABEL[0] + " " + f"dry swimmer at {tile} tick {tick}"
                )
        else:
            track.dry = 0
        if (
            lava is not None
            and tilemap.get(*tile) == lava
            and not kind.fireproof
        ):
            track.lava += 1
            if track.lava == 1:
                tally.in_lava += 1
                tally.notes.append(
                    LABEL[0] + " " + f"in lava at {tile} tick {tick}"
                )
        if solid_overlap(game, mob):
            track.block += 1
            if track.block == FLIP_WINDOW:
                tally.in_block += 1
                tally.notes.append(
                    LABEL[0] + " " + f"inside blocks at {tile} tick {tick}"
                )
        else:
            track.block = 0
        if mob.facing_left != track.face:
            track.face = mob.facing_left
            track.flips.append(tick)
        track.flips = [t for t in track.flips if tick - t < FLIP_WINDOW]
        if len(track.flips) >= FLIP_LIMIT and not track.jitter_flag:
            track.jitter_flag = True
            tally.jitter += 1
            tally.notes.append(
                note(f"flipping facing at {tile} tick {tick}", game, mob)
            )
        step = cx - track.last[0] if track.trail else 0.0
        if abs(step) > TWITCH_STEP and step * track.step < 0:
            track.twitches.append(tick)
        track.twitches = [t for t in track.twitches if tick - t < FLIP_WINDOW]
        if abs(step) > TWITCH_STEP:
            track.step = step
        track.last = (cx, cy)
        if len(track.twitches) >= TWITCH_LIMIT and not track.twitch_flag:
            track.twitch_flag = True
            tally.twitch += 1
            tally.notes.append(
                note(f"shaking sideways at {tile} tick {tick}", game, mob)
            )
        track.trail.append((cx, cy))
        if len(track.trail) > STUCK_WINDOW:
            old = track.trail.pop(0)
            gap = nearest_gap(game, mob)
            hunting = (
                mob.alert and not mob.roosting and not kind.ranged
            ) and 3 * TILE < gap < kind.sight * TILE * CLOSE
            if (
                hunting
                and not track.stuck_flag
                and math.dist(old, (cx, cy)) < STUCK_DISTANCE
            ):
                track.stuck_flag = True
                tally.stuck += 1
                tally.notes.append(
                    note(
                        f"stuck while alert at {tile} tick {tick}",
                        game,
                        mob,
                        drawing=True,
                    )
                )
        if tick - track.born > OLD_AGE and not track.old_flag:
            track.old_flag = True
            tally.old += 1
            tally.notes.append(
                LABEL[0] + " " + f"alive {tick - track.born} ticks at {tile}, "
                f"{nearest_gap(game, mob) / TILE:.0f} tiles from the player"
            )
    if tick % 60 == 0:
        piles(game, tallies)
    for mob_id in [i for i in tracks if i not in game.mobs]:
        del tracks[mob_id]


def note(text: str, game: Game, mob: Mob, *, drawing: bool = False) -> str:
    """Write a finding, with the scenario and the creature's state.

    Returns:
        str: The note.

    """
    more = f"\n{sketch(game, mob)}" if drawing else ""
    return f"{LABEL[0]} {text}: {describe(game, mob)}{more}"


def describe(game: Game, mob: Mob) -> str:
    """Say what a creature is up to, for a note.

    Returns:
        str: Its state and where the nearest player is, in tiles.

    """
    player = min(
        game.players.values(),
        key=lambda p: math.dist(p.body.center, mob.body.center),
    )
    dx = (player.body.center[0] - mob.body.center[0]) / TILE
    dy = (player.body.center[1] - mob.body.center[1]) / TILE
    return (
        f"player at ({dx:.0f}, {dy:.0f}) tiles, alert={mob.alert} "
        f"blocked={mob.blocked} sulk={mob.sulk} stroll={mob.stroll} "
        f"hop_wait={mob.hop_wait} hurt={mob.hurt} "
        f"down={mob.body.collisions.down}"
    )


def sketch(game: Game, mob: Mob) -> str:
    """Draw the tiles round a creature: `#` solid, `~` liquid, `M`, `P`.

    Returns:
        str: Rows of text, the creature in the middle.

    """
    tilemap = game.tilemap
    cx, cy = (math.floor(v / TILE) for v in mob.body.center)
    spots = {
        (
            math.floor(p.body.center[0] / TILE),
            math.floor(p.body.center[1] / TILE),
        )
        for p in game.players.values()
    }
    rows = []
    for y in range(cy - 6, cy + 7):
        row = ""
        for x in range(cx - 22, cx + 23):
            if (x, y) == (cx, cy):
                row += "M"
            elif (x, y) in spots:
                row += "P"
            elif tilemap.any_solid(x, y, x + 1, y + 1):
                row += "#"
            elif tilemap.any_liquid(x, y, x + 1, y + 1):
                row += "~"
            else:
                row += "."
        rows.append(row)
    return "\n".join(rows)


def nearest_player(game: Game, mob: Mob) -> tuple[float, float]:
    """Find the centre of the player nearest to a creature.

    Returns:
        tuple[float, float]: Where it is.

    """
    return min(
        (p.body.center for p in game.players.values()),
        key=lambda c: math.dist(c, mob.body.center),
    )


def nearest_gap(game: Game, mob: Mob) -> float:
    """Distance from a creature to the nearest player, in pixels.

    Returns:
        float: The distance.

    """
    return min(
        (
            math.dist(player.body.center, mob.body.center)
            for player in game.players.values()
        ),
        default=math.inf,
    )


def piles(game: Game, tallies: dict[str, Tally]) -> None:
    """Count creatures of one kind squeezed into the same place."""
    tallies["(all)"].peak = max(tallies["(all)"].peak, len(game.mobs))
    spots: dict[tuple[str, int, int], int] = Counter()
    for name, count in Counter(
        m.kind.name for m in game.mobs.values()
    ).items():
        tallies[name].peak = max(tallies[name].peak, count)
    for mob in game.mobs.values():
        cx, cy = mob.body.center
        spots[mob.kind.name, int(cx // TILE), int(cy // TILE)] += 1
    for (name, x, y), count in spots.items():
        if count >= CLUMP:
            tally = tallies[name]
            tally.pile += 1
            tally.notes.append(
                LABEL[0] + " " + f"{count} together at {(x, y)}"
            )


def zoo(game: Game) -> None:
    """Bring one of every land kind near the player, and a pet."""
    for kind in KINDS.values():
        if kind.swims or kind.boss:
            continue
        for _ in range(20):
            if game._spawn_mob(kind, hidden=False):
                break
    pet = Mob(KINDS["wolf"], (game.player.body.x, game.player.body.y))
    pet.tamed = True
    game.mobs[max(game.mobs, default=0) + 1000] = pet


def cave_spot(game: Game, column: int) -> tuple[int, int]:
    """Find open cave floor below the surface, searching along the world.

    Returns:
        tuple[int, int]: Column and row of an air tile standing on rock.

    """
    tilemap = game.tilemap
    low = int(game.surface / TILE) + CAVE_ROWS
    for step in range(400):
        x = column + (step // 2) * (1 if step % 2 else -1)
        for y in range(low, low + 60):
            if (
                not tilemap.any_solid(x, y - 2, x + 1, y + 1)
                and not tilemap.any_liquid(x, y - 2, x + 1, y + 1)
                and tilemap.any_solid(x, y + 1, x + 1, y + 2)
            ):
                return x, y
    return column, low


def run(
    content: Content,
    seed: int,
    where: Scenario,
    tallies: dict[str, Tally],
    after: Callable[[Game, int], None] | None = None,
) -> Game:
    """Run one scenario.

    Returns:
        Game: The game after it, to look at.

    """
    # Hops and strolls draw on `random`: the same seed must replay the same.
    random.seed(seed)
    game = make_game(content, seed, (where.start_x, 0.0))
    game.ticks = MIDNIGHT if where.night else NOON
    tracks: dict[int, Track] = {}
    player = game.player
    if where.mode == "cave":
        column, row = cave_spot(game, int(where.start_x / TILE))
        player.body.x, player.body.y = column * TILE, row * TILE
    for tick in range(where.ticks):
        if tick == ZOO_TICK:
            zoo(game)
            for kind in KINDS.values():
                if (
                    kind.boss
                    and where.bosses
                    and kind.caves == (where.mode == "cave")
                ):
                    game._spawn_mob(kind, hidden=False)
        move = 0
        if where.mode == "pace":
            move = 1 if (tick // PACE_TICKS) % 2 == 0 else -1
        elif where.mode == "travel":
            move = 1
        game.tick(
            TickInput(
                move_x=move, jump=tick % 90 == 0, jump_held=tick % 90 < 12
            )
        )
        player.vitals.health = 20
        player.vitals.hunger = 20
        observe(game, tick, tracks, tallies)
        if after is not None:
            after(game, tick)
    return game


def parse_range(text: str) -> range:
    """Read `3` or `1-8` as a range of seeds.

    Returns:
        range: The seeds.

    """
    low, _, high = text.partition("-")
    return range(int(low), int(high or low) + 1)


def main() -> None:
    """Run the audit and print what it found."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", default="1-4")
    parser.add_argument("--ticks", type=int, default=6000)
    parser.add_argument("--notes", type=int, default=3)
    parser.add_argument(
        "--modes",
        default="pace,still,travel,cave",
        help="Comma separated: pace, still, travel, cave.",
    )
    args = parser.parse_args()
    content = Content.load(path.DATA_DIR)
    tallies: dict[str, Tally] = defaultdict(Tally)
    for seed in parse_range(args.seeds):
        for mode in args.modes.split(","):
            for spot, start_x in enumerate((640.0, 90000.0 + seed * 4000)):
                for night in (True, False):
                    where = Scenario(
                        mode, spot, start_x, night, args.ticks, bosses=night
                    )
                    LABEL[0] = (
                        f"[seed {seed} {mode} spot {spot} night {int(night)}]"
                    )
                    run(content, seed, where, tallies)
    print(
        f"{"kind":16}{"seen":>6}{"stuck":>7}{"jitter":>7}{"twitch":>7}{"dry":>5}"
        f"{"block":>6}{"lava":>6}{"old":>5}{"pile":>6}{"peak":>6}"
        f"{"longest":>9}"
    )
    for name, tally in sorted(tallies.items()):
        print(
            f"{name:16}{tally.seen:6}{tally.stuck:7}{tally.jitter:7}{tally.twitch:7}"
            f"{tally.dry_swim:5}{tally.in_block:6}{tally.in_lava:6}"
            f"{tally.old:5}{tally.pile:6}{tally.peak:6}{tally.longest:9}"
        )
    for name, tally in sorted(tallies.items()):
        for note in tally.notes[: args.notes]:
            print(f"  {name}: {note}")


if __name__ == "__main__":
    main()
