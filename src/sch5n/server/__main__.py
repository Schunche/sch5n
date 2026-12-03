# Copyright (c) 2026 Schunche
"""The dedicated server: `sch5n server`. Runs without a window."""

from __future__ import annotations

import argparse
import logging
import queue
import signal
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

from sch5n.error.exceptions import ParseError
from sch5n.game.config import (
    DEFAULT_PORT,
    MAX_PLAYERS,
    Difficulty,
    GameMode,
    option_of,
)
from sch5n.game.content import Content
from sch5n.game.session import GameSetup
from sch5n.log.logger import LOGGER
from sch5n.log.logger import init as init_logging
from sch5n.net.connection import finish_closing
from sch5n.net.discovery import lan_addresses
from sch5n.server.config import (
    SERVER_CONFIG_FILE,
    ServerConfig,
    load_server_config,
)
from sch5n.server.server import Server
from sch5n.utility import path
from sch5n.utility.files import write_atomic
from sch5n.world.bans import bans_path
from sch5n.world.chatlog import chat_log_path
from sch5n.world.io import DEFAULT_MAP, load_tilemap, map_file
from sch5n.world.save import (
    DamagedWorldError,
    World,
    describe_save_error,
    load_world,
    user_worlds_dir,
    world_path,
)
from sch5n.world.saver import log_failed_save

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

AUTOSAVE_SECONDS = 180.0
"""Seconds between the saves of a running dedicated server."""
MAX_PORT = 65535
ANY_ADDRESS = frozenset({"", "0" + ".0.0.0", "::"})
"""Hosts that mean every interface, which is no address to join."""
MAX_ADDRESSES_SHOWN = 3
"""Most addresses of this computer named at start, with VPNs and bridges."""
MAX_CATCH_UP_TICKS = 5
"""Ticks skipped instead of run late after a stall, like a slow disk."""


def parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    """Read the command line.

    Returns:
        argparse.Namespace: The options.

    """
    parser = argparse.ArgumentParser(
        prog="sch5n server",
        description="Run a game that players join over the network.",
    )
    parser.add_argument(
        "--host",
        default="",
        help="address to listen on (default: every interface)",
    )
    parser.add_argument(
        "--port",
        type=_port,
        default=DEFAULT_PORT,
        help=f"TCP port (default: {DEFAULT_PORT}, 0 picks a free one)",
    )
    parser.add_argument(
        "--name",
        default="sch5n server",
        help="shown to players; the world is saved under this name",
    )
    parser.add_argument(
        "--map",
        type=map_file,
        default=map_file(DEFAULT_MAP),
        help="map name or file a new world starts from",
    )
    parser.add_argument(
        "--worlds-dir",
        type=Path,
        default=None,
        help="where worlds are saved (default: your user data directory)",
    )
    parser.add_argument(
        "--game-mode",
        type=option_of(GameMode, "game mode"),
        choices=list(GameMode),
        default=GameMode.SURVIVAL,
        help="mode of a new world (creative and admin take no harm and jump"
        " without limit; creative also builds freely, admin also wall"
        " jumps); a saved world keeps its own unless this names another",
    )
    parser.add_argument(
        "--difficulty",
        type=option_of(Difficulty, "difficulty"),
        choices=list(Difficulty),
        default=None,
        help="how hard the world is (default: the world's own, normal for a"
        " new one); it is saved with the world",
    )
    parser.add_argument(
        "--cheats",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="allow or forbid cheat commands (default: the world's own, off"
        " for a new one); it is saved with the world",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="seed for the game's random events, to repeat a run (default:"
        " a random one)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help=f"options file (default: {SERVER_CONFIG_FILE} in the worlds"
        " directory); options given here win",
    )
    parser.add_argument(
        "--max-players",
        type=_player_limit,
        default=None,
        metavar=f"1-{MAX_PLAYERS}",
        help=f"players admitted at once (default: {MAX_PLAYERS})",
    )
    parser.add_argument(
        "--motd",
        default=None,
        help="message shown in chat to players who join; \\n starts a line",
    )
    parser.add_argument(
        "--whitelist",
        nargs="+",
        default=None,
        metavar="NAME",
        help="only these player names may join",
    )
    parser.add_argument(
        "--no-lan",
        action="store_true",
        help="do not announce the game on the local network",
    )
    parser.add_argument(
        "--ticks",
        type=int,
        default=None,
        help="stop after this many ticks (for automated runs)",
    )
    return parser.parse_args(argv)


def _port(text: str) -> int:
    """Read a TCP port number for the command line.

    Returns:
        int: The port, 0 to 65535.

    Raises:
        argparse.ArgumentTypeError: It is not a number in that range.

    """
    try:
        port = int(text)
    except ValueError:
        port = -1
    if not 0 <= port <= MAX_PORT:
        msg = f"{text!r} is not a port number (0 to {MAX_PORT})"
        raise argparse.ArgumentTypeError(msg)
    return port


def _player_limit(text: str) -> int:
    """Read the most players for the command line.

    Returns:
        int: The number, 1 to `MAX_PLAYERS`.

    Raises:
        argparse.ArgumentTypeError: It is not a number in that range.

    """
    try:
        limit = int(text)
    except ValueError:
        limit = 0
    if not 1 <= limit <= MAX_PLAYERS:
        msg = f"{text!r} is not a number of players (1 to {MAX_PLAYERS})"
        raise argparse.ArgumentTypeError(msg)
    return limit


def read_console(commands: queue.SimpleQueue[str]) -> None:
    """Pass what the operator types to `commands`, until input ends."""
    for line in sys.stdin:
        if line.strip():
            commands.put(line)


def start_console() -> queue.SimpleQueue[str] | None:
    """Listen for commands typed in the terminal.

    Returns:
        queue.SimpleQueue[str] | None: Where the lines typed arrive, `None`
        when the server does not run in a terminal.

    """
    if not sys.stdin or not sys.stdin.isatty():
        return None
    commands: queue.SimpleQueue[str] = queue.SimpleQueue()
    LOGGER.info(
        "Type a command here, like players or kick NAME; help lists them."
    )
    threading.Thread(
        target=read_console,
        args=(commands,),
        name="sch5n-console",
        daemon=True,
    ).start()
    return commands


def run_console(server: Server, commands: queue.SimpleQueue[str]) -> None:
    """Run the commands the operator typed, and log what they say."""
    while True:
        try:
            line = commands.get_nowait()
        except queue.Empty:
            return
        for reply in server.run_console(line):
            LOGGER.info("%s", reply)


def run(
    server: Server,
    tick_rate: int,
    ticks: int | None = None,
    autosave: Callable[[], None] | None = None,
    console: queue.SimpleQueue[str] | None = None,
) -> None:
    """Step the server at `tick_rate` until interrupted or `ticks` ran.

    `autosave` is called every `AUTOSAVE_SECONDS`, so a crash that skips
    the final save loses little. It must not hold the loop up: the clients
    give up on a server that is silent for long. Commands arriving in
    `console` run between ticks.
    """
    period = 1.0 / tick_rate
    deadline = time.perf_counter()
    done = 0
    while ticks is None or done < ticks:
        if console is not None:
            run_console(server, console)
        server.step()
        done += 1
        if (
            autosave is not None
            and done % max(1, round(AUTOSAVE_SECONDS * tick_rate)) == 0
        ):
            try:
                autosave()
            except Exception as error:  # ruff: ignore[blind-except]
                # A save that fails for any reason must not stop the game
                # that is being served; the next one may work.
                log_failed_save("Autosave failed", error)
        deadline += period
        now = time.perf_counter()
        if now - deadline > period * MAX_CATCH_UP_TICKS:
            deadline = now
        elif deadline > now:
            time.sleep(deadline - now)


def check_writable(directory: Path) -> None:
    """End the server at once if worlds cannot be saved in `directory`.

    Serving on would show nothing wrong until the first autosave, minutes
    later, and every hour played since would be lost with the process.
    """
    probe = directory / ".write-test"
    try:
        write_atomic(probe, b"")
        probe.unlink(missing_ok=True)
    except OSError as error:
        LOGGER.error(
            "Cannot save worlds in %s: %s. Choose another folder with "
            "--worlds-dir, or fix this one's permissions.",
            directory,
            describe_save_error(error),
        )
        sys.exit(1)


def open_world(
    args: argparse.Namespace, content: Content, path: Path
) -> World:
    """Load the saved world, or start one from the map.

    A new world is played in the mode asked for on the command line; a
    saved one keeps its own unless the command line asks for another.

    Returns:
        World: The world to serve.

    """
    if path.exists():
        try:
            world = load_world(path, content)
        except ParseError as error:
            hint = (
                ". There is no earlier save to fall back on: restore a "
                "backup of the file, or move it away to start a new world"
                if isinstance(error, DamagedWorldError)
                else ""
            )
            LOGGER.error("%s%s", error, hint)
            sys.exit(1)
        LOGGER.info("Continuing the world saved in %s", path)
        return world
    if not args.map.exists():
        LOGGER.error(
            "The map %s does not exist. Name an existing map with --map.",
            args.map,
        )
        sys.exit(1)
    try:
        tilemap = load_tilemap(args.map, content.blocks)
    except (ParseError, ValueError, OSError) as error:
        LOGGER.error(
            "Cannot read the map %s: %s. Name another with --map.",
            args.map,
            str(error).rstrip("."),
        )
        sys.exit(1)
    LOGGER.info("New world from %s", args.map.stem)
    return World(args.name, tilemap, {}, mode=args.game_mode)


def apply_options(
    world: World, args: argparse.Namespace, options: ServerConfig
) -> None:
    """Set the difficulty and cheats the operator asked for on the world.

    The command line wins over the options file, which wins over what the
    world was saved with.
    """
    for choice in (args.difficulty, options.difficulty):
        if choice is not None:
            world.difficulty = choice
            break
    for choice in (args.cheats, options.cheats):
        if choice is not None:
            world.cheats = choice
            break


def read_options(args: argparse.Namespace, worlds_dir: Path) -> ServerConfig:
    """Read the options file, ending the server if it cannot be used.

    Returns:
        ServerConfig: The options; the defaults if the file is not there.

    """
    config_file = args.config or worlds_dir / SERVER_CONFIG_FILE
    if args.config is not None and not args.config.is_file():
        # The default file may be missing, but one named on the command line
        # that is not there is a typo; carrying on would ignore its options.
        LOGGER.error(
            "The options file %s does not exist. Check the name given to "
            "--config, or leave it out to use %s in the worlds directory.",
            args.config,
            SERVER_CONFIG_FILE,
        )
        sys.exit(1)
    try:
        return load_server_config(config_file)
    except ParseError as error:
        LOGGER.error("%s", error)
        sys.exit(1)


def main(argv: Sequence[str] | None = None) -> None:
    """Run the dedicated server until Ctrl+C."""
    args = parse_arguments(argv)
    init_logging()
    console = logging.getHandlerByName("stderr")
    if console is not None:
        console.setLevel(logging.INFO)

    content = Content.load(path.DATA_DIR)
    worlds_dir = args.worlds_dir or user_worlds_dir()
    options = read_options(args, worlds_dir)
    check_writable(worlds_dir)
    save_path = world_path(worlds_dir, args.name)
    world = open_world(args, content, save_path)
    apply_options(world, args, options)
    server = Server(
        content,
        world.tilemap,
        GameSetup(
            mode=world.play_mode(args.game_mode),
            seed=args.seed,
            cheats=world.cheats,
            difficulty=world.difficulty,
        ),
        name=args.name,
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
    server.friends_open = world.friends_open
    server.saved_mode = world.mode
    server.attach_chat_log(chat_log_path(save_path), save_path)
    server.attach_bans(bans_path(save_path))
    server.max_players = args.max_players or options.max_players
    server.motd = (
        options.motd if args.motd is None else args.motd.replace("\\n", "\n")
    )
    server.set_whitelist(
        options.whitelist if args.whitelist is None else args.whitelist
    )
    LOGGER.info(
        "Up to %s players%s%s; %s banned",
        server.max_players,
        ", whitelist of " + str(len(server.whitelist))
        if server.whitelist
        else "",
        ", with a message of the day" if server.motd else "",
        len(server.bans.bans),
    )
    try:
        port = server.listen(args.host, args.port, announce=not args.no_lan)
    except OSError as error:
        LOGGER.error(
            "Cannot listen on port %s: %s. Another server may be using it;"
            " choose another with --port.",
            args.port,
            error,
        )
        sys.exit(1)
    # A service manager or `docker stop` ends the server with SIGTERM: stop
    # and save as for Ctrl+C, not die with the last minutes unsaved. The
    # handler is in place before the line below tells anyone (a script, a
    # test) that the server is ready to be stopped.
    previous = signal.signal(signal.SIGTERM, _interrupt)
    if previous is None:
        previous = signal.SIG_DFL
    try:
        LOGGER.info(
            "%s Press Ctrl+C to stop and save.",
            join_hint(args.host, port),
        )
        run(
            server,
            content.game.tick_rate,
            args.ticks,
            lambda: server.save_in_background(save_path),
            start_console(),
        )
    except KeyboardInterrupt:
        # Shutting down takes a moment; another Ctrl+C must not cut it.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        LOGGER.info(
            "Stopping and saving the world. Wait for this to finish; "
            "pressing Ctrl+C again does nothing."
        )
    finally:
        # However the run ended, a SIGTERM must not cut the closing save.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        server.close()
        finish_closing()
        _save_at_close(server, save_path)
        signal.signal(signal.SIGTERM, previous)
    LOGGER.info("Stopped")


def join_hint(host: str, port: int) -> str:
    """Tell players where to join.

    Returns:
        str: The addresses to type, `host:port`, when this computer's are
        known; else only the port.

    """
    if host in ANY_ADDRESS:
        addresses = lan_addresses()[:MAX_ADDRESSES_SHOWN]
    else:
        addresses = [host]
    if not addresses:
        return f"Players join with this computer's address and port {port}."
    return (
        "Players join at "
        + " or ".join(f"{a}:{port}" for a in addresses)
        + "."
    )


def _save_at_close(server: Server, save_path: Path) -> None:
    """Save the world once more as the server stops, telling if it fails."""
    try:
        server.save(save_path)
    except Exception as error:  # ruff: ignore[blind-except]
        log_failed_save(
            "Could not save the world; the last minutes are lost", error
        )


def _interrupt(_signum: int, _frame: object) -> None:
    """Stop the server as Ctrl+C does.

    Raises:
        KeyboardInterrupt: Always.

    """
    raise KeyboardInterrupt


if __name__ == "__main__":
    main()
