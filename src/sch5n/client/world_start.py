# Copyright (c) 2026 Schunche
"""Everything it takes to start a single player world except the screen.

Reading the world, generating the land around the spawn, starting the
server and getting the welcome with every chunk is slow for a big world, so
it is written to run on a worker thread (see `loading.py`): it never
touches the GPU, the window or the settings of the app. `PlayScene.adopt`
makes the scene from the result on the main thread.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from sch5n.client.loading import Progress
from sch5n.client.world_view import read_start_map
from sch5n.game.config import Difficulty, GameMode
from sch5n.game.inventory import Inventory
from sch5n.game.session import STREAM_RADIUS, GameSetup
from sch5n.net.client import ClientSession
from sch5n.server.server import Server
from sch5n.world.bans import bans_path
from sch5n.world.chatlog import chat_log_path
from sch5n.world.save import World, load_world
from sch5n.world.terrain import Terrain
from sch5n.world.tilemap import TileMap

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from sch5n.client.app import App
    from sch5n.game.content import Content

SPAWN_CHUNKS = (2 * STREAM_RADIUS[0] + 1) * (2 * STREAM_RADIUS[1] + 1)
"""Chunks made around the spawn point: roughly what the first stage counts."""

READ_END = 0.15
"""Where reading the world file ends on the progress bar."""
PREPARE_END = 0.3
"""Where the server's setup ends."""
TERRAIN_END = 0.85
"""Where making the land around the spawn ends."""


@dataclass(frozen=True, slots=True)
class WorldPlan:
    """What to start, with everything the worker needs from the app."""

    content: Content
    name: str
    """The world's name, for messages."""
    player_name: str
    steam_id: int | None
    """The player's Steam id, `None` without Steam."""
    game_mode: GameMode
    """The mode asked for on the command line, which beats the world's."""
    seed: int | None
    source: Callable[[Progress], World]
    """Makes or reads the world."""
    save_path: Path | None
    """Where leaving saves the world. `None` never saves."""


@dataclass(slots=True)
class Launch:
    """A started world: its server, and the player's own session in it."""

    world: World
    server: Server
    session: ClientSession
    save_path: Path | None

    def discard(self) -> None:
        """Throw the started world away unsaved, if nobody wants it."""
        self.session.close()
        self.server.close("The world was not opened")


def _given(world: World, _progress: Progress) -> World:
    return world


def given_source(world: World) -> Callable[[Progress], World]:
    """Use a world that is already in memory.

    Returns:
        Callable[[Progress], World]: The world, once called.

    """
    return partial(_given, world)


def plan_for(
    app: App,
    name: str,
    source: Callable[[Progress], World],
    save_path: Path | None,
) -> WorldPlan:
    """Describe starting a world of the app's player.

    Returns:
        WorldPlan: What `launch` needs.

    """
    return WorldPlan(
        content=app.content,
        name=name,
        player_name=app.settings.player_name,
        steam_id=app.steam.own_id(),
        game_mode=app.options.game_mode,
        seed=app.options.seed,
        source=source,
        save_path=save_path,
    )


def _read_world(path: Path, content: Content, progress: Progress) -> World:
    progress.advance("Reading the world", 0.0)
    return load_world(path, content)


def read_source(path: Path, content: Content) -> Callable[[Progress], World]:
    """Read a saved world.

    Returns:
        Callable[[Progress], World]: The world, once called.

    """
    return partial(_read_world, path, content)


@dataclass(frozen=True, slots=True)
class WorldOptions:
    """What a new world is set up with, saved with it."""

    mode: GameMode = GameMode.SURVIVAL
    difficulty: Difficulty = Difficulty.NORMAL
    cheats: bool = False
    """Whether the host may use cheat commands. Off unless asked for."""


def _start_map(
    name: str,
    options: WorldOptions,
    map_path: Path | None,
    content: Content,
    progress: Progress,
) -> World:
    progress.advance("Reading the map", 0.0)
    tilemap = read_start_map(map_path, content)
    return World(
        name,
        tilemap,
        {},
        mode=options.mode,
        difficulty=options.difficulty,
        cheats=options.cheats,
    )


def start_map_source(
    name: str,
    options: WorldOptions,
    map_path: Path | None,
    content: Content,
) -> Callable[[Progress], World]:
    """Read the map from the command line, or the default one.

    Returns:
        Callable[[Progress], World]: The world, once called.

    """
    return partial(_start_map, name, options, map_path, content)


@dataclass(frozen=True, slots=True)
class NewWorld:
    """A world to make from generated land."""

    name: str
    seed: int
    options: WorldOptions
    player: str
    """Whose inventory starts empty."""


def _new_world(spec: NewWorld, content: Content, progress: Progress) -> World:
    progress.advance("Preparing the world", 0.0)
    tilemap = TileMap(content.blocks)
    tilemap.terrain = Terrain(content.blocks, spec.seed)
    # Generated worlds start from nothing; only the start map keeps the
    # starting items.
    inventories = {spec.player: Inventory(content.game.inventory.size)}
    return World(
        spec.name,
        tilemap,
        inventories,
        mode=spec.options.mode,
        difficulty=spec.options.difficulty,
        cheats=spec.options.cheats,
    )


def generated_source(
    spec: NewWorld, content: Content
) -> Callable[[Progress], World]:
    """Make a new world of generated land.

    Returns:
        Callable[[Progress], World]: The world, once called.

    """
    return partial(_new_world, spec, content)


class _Terrain:
    """Counts the chunks made around the spawn for the progress bar."""

    def __init__(self, progress: Progress) -> None:
        self.progress = progress
        self.count = 0

    def made_one(self) -> None:
        """Count a chunk, and stop if cancelled."""
        self.count += 1
        share = min(1.0, self.count / SPAWN_CHUNKS)
        stage = (
            "Shaping the terrain"
            if self.count < SPAWN_CHUNKS
            else "Finding a spawn point"
        )
        self.progress.advance(
            stage,
            min(
                TERRAIN_END, PREPARE_END + (TERRAIN_END - PREPARE_END) * share
            ),
        )


def launch(plan: WorldPlan, progress: Progress | None = None) -> Launch:
    """Make or read the world, start its server and join it.

    Slow: call it from a worker thread. `progress` is told how it goes and
    may stop it by raising.

    Returns:
        Launch: The world, running, with the player welcomed.

    """
    progress = progress or Progress()
    world = plan.source(progress)
    world.hand_over(plan.player_name)
    progress.advance("Preparing the world", READ_END)
    server = Server(
        plan.content,
        world.tilemap,
        GameSetup(
            mode=world.play_mode(plan.game_mode),
            seed=plan.seed,
            cheats=world.cheats,
            difficulty=world.difficulty,
        ),
        name=world.name,
        inventories=world.inventories,
        chests=world.chests,
        clock=world.clock,
        slime_kills=world.slime_kills,
        boss_day=world.boss_day,
        boss_counts=world.boss_counts,
        pets=world.pets,
        signs=world.signs,
        rally=world.rally,
        furnaces=world.furnaces,
    )
    started = False
    try:
        server.host = plan.player_name
        if plan.save_path is not None:
            server.attach_chat_log(
                chat_log_path(plan.save_path), plan.save_path
            )
            server.attach_bans(bans_path(plan.save_path))
        progress.advance("Preparing the world", PREPARE_END)
        counter = _Terrain(progress)
        world.tilemap.on_generate = counter.made_one
        server.game.prepare_spawn()
        world.tilemap.on_generate = None
        progress.advance("Starting the game", TERRAIN_END)
        session = ClientSession(
            server.connect_local(),
            plan.content,
            plan.player_name,
            plan.steam_id,
        )
        server.step()
        session.poll()
        server.friends_open = world.friends_open
        server.saved_mode = world.mode
        progress.check()
        started = True
        return Launch(world, server, session, plan.save_path)
    finally:
        world.tilemap.on_generate = None
        if not started:
            server.close("The world was not opened")
