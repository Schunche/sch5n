# Copyright (c) 2026 Schunche
"""Client entry points: the game and the map tools."""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

from sch5n.client import software_gl
from sch5n.client.crash import (
    GRAPHICS_ERRORS,
    crashed,
    startup_failed,
)
from sch5n.client.window import (
    BACKEND_VARIABLE,
    BACKENDS,
    GL_APIS,
    GL_VARIABLE,
    WindowError,
    backend_name,
    gl_api,
    request_window,
)
from sch5n.error.exceptions import ParseError
from sch5n.game.config import GameMode, load_model, option_of
from sch5n.game.content import BlockRegistry, BlocksFile
from sch5n.log.logger import LOGGER
from sch5n.log.logger import init as init_logging
from sch5n.utility.path import DATA_DIR, MAPS_DIR, is_developing
from sch5n.world.io import DEFAULT_MAP, is_protected, load_tilemap, map_file
lazy from sch5n.client.app import App, Options
lazy from sch5n.client.scenes.language import LanguageScene
lazy from sch5n.client.scenes.map_tools import MapScene
lazy from sch5n.client.scenes.menu import MainMenu
lazy from sch5n.client.scenes.multiplayer import MultiplayerScene

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from sch5n.client.scenes.base import Scene


INTERRUPTED = 130
"""Exit code of a program stopped with Ctrl+C, by the shells' convention."""


def add_common_arguments(parser: argparse.ArgumentParser) -> None:
    """Options shared by every windowed program."""
    parser.add_argument(
        "--frames",
        type=int,
        default=None,
        help="quit after this many frames (for automated runs)",
    )
    parser.add_argument(
        "--hidden", action="store_true", help="do not show the window"
    )
    parser.add_argument(
        "--window",
        choices=list(BACKENDS),
        default=None,
        help=(
            f"window system (default: ${BACKEND_VARIABLE}, else sdl on "
            "Android and glfw elsewhere)"
        ),
    )
    parser.add_argument(
        "--gl",
        choices=GL_APIS,
        default=None,
        help=(
            f"kind of OpenGL; es needs --window sdl (default: ${GL_VARIABLE}, "
            "else es on Android and desktop elsewhere)"
        ),
    )
    parser.add_argument(
        "--touch",
        action="store_true",
        help=(
            "show the touch controls, with the mouse as one finger "
            "(always on on Android)"
        ),
    )


def _missing_map(map_path: Path) -> str:
    """Word that a map named on the command line is not there.

    Returns:
        str: A name that is none of the maps shown with the ones there are;
        for a file given by its path, that path.

    """
    if map_path.parent != MAPS_DIR:
        return f"the map file {map_path} does not exist"
    names = sorted(file.stem for file in MAPS_DIR.glob("*.json"))
    found = f" (the maps are: {", ".join(names)})" if names else ""
    return f"there is no map named {map_path.stem!r}{found}"


def _unreadable_map(map_path: Path) -> str | None:
    """Say why an existing map file cannot be read, before a window opens.

    Returns:
        str | None: The reason, or None if the map loads.

    """
    blocks = BlockRegistry(load_model(BlocksFile, DATA_DIR / "blocks.json"))
    try:
        load_tilemap(map_path, blocks)
    except (OSError, ValueError, ParseError) as error:
        reason = error.strerror if isinstance(error, OSError) else None
        return f"cannot read the map {map_path}: {reason or error}"
    return None


def _apply_window_choice(
    parser: argparse.ArgumentParser, args: argparse.Namespace
) -> None:
    """Pass the window options on, before the window opens."""
    try:
        # The defaults count too: glfw is the window unless asked otherwise
        # (or $SCH5N_WINDOW says so), and it has no OpenGL ES.
        backend = backend_name(args.window)
        gl = gl_api(args.gl)
    except WindowError as error:
        parser.error(str(error))
    if gl == "es" and backend == "glfw":
        parser.error(
            "OpenGL ES needs the SDL window: add --window sdl, or drop --gl es"
        )
    request_window(args.window, args.gl)


def _init() -> None:
    init_logging()


def _play(
    options: Options,
    first: Callable[[App], Scene],
    arguments: Sequence[str] | None = None,
    program: str = "client",
) -> None:
    """Open the window and run until it closes.

    A failure to start, or an error that stops the game, is logged and
    shown in a dialog, not left as a traceback in a console nobody sees.
    Where no window with OpenGL 3.3 can be opened and `arguments` (the
    program's own) are given, Windows gets a software OpenGL and the game
    is started again with it (see `software_gl`).

    Raises:
        SystemExit: The game started again with the software OpenGL ended,
            or Ctrl+C stopped it.

    """
    try:
        app = App(options)
    except Exception as error:
        if arguments is not None and isinstance(error, GRAPHICS_ERRORS):
            LOGGER.warning("No window with OpenGL 3.3", exc_info=error)
            try:
                code = software_gl.retry(arguments, program=program)
            except software_gl.SoftwareGLError as failure:
                LOGGER.error(
                    "The software OpenGL is not available: %s",
                    failure,
                    exc_info=failure,
                )
                sys.stderr.write(f"sch5n: {failure}\n")
                startup_failed(
                    error, dialog=not options.hidden, failure=failure
                )
            if code is not None:
                raise SystemExit(code) from error
        startup_failed(error, dialog=not options.hidden)
    try:
        app.run(first)
    except KeyboardInterrupt:
        # Ctrl+C in the console: the game has already saved and closed (see
        # `App.run`), so this is a way to quit, not a failure to explain.
        LOGGER.info("Stopped with Ctrl+C")
        raise SystemExit(INTERRUPTED) from None
    except Exception as error:  # ruff: ignore[blind-except]
        crashed(error, dialog=not options.hidden)


def main(argv: Sequence[str] | None = None) -> None:
    """Play the game."""
    parser = argparse.ArgumentParser(
        prog="sch5n client",
        description="Play the game, alone or with others.",
        prefix_chars="-+",
    )
    parser.add_argument(
        "--map",
        type=map_file,
        default=None,
        help=(
            "map name or file behind the main menu and for the Start map "
            f"terrain of new worlds (default: {DEFAULT_MAP})"
        ),
    )
    parser.add_argument(
        "--game-mode",
        type=option_of(GameMode, "game mode"),
        choices=list(GameMode),
        default=GameMode.SURVIVAL,
        help=(
            "creative or admin replaces the mode of the world you open "
            "(both take no harm and jump without limit; creative also "
            "builds freely, admin also wall jumps); survival keeps the "
            "world's own (default: survival)"
        ),
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="seed for the game's random events, to repeat a run (default:"
        " a random one)",
    )
    parser.add_argument(
        "--connect",
        metavar="ADDRESS",
        default=None,
        help="join the server at ADDRESS (host or host:port) right away",
    )
    parser.add_argument(
        "+connect_lobby",
        dest="steam_lobby",
        metavar="LOBBY",
        type=int,
        default=None,
        help="join a Steam friend's lobby (Steam passes this for invites)",
    )
    add_common_arguments(parser)
    args = parser.parse_args(argv)
    if args.map is not None and not args.map.exists():
        parser.error(_missing_map(args.map))
    if args.map is not None and (problem := _unreadable_map(args.map)):
        parser.error(problem)

    software_gl.enter()
    _init()
    _apply_window_choice(parser, args)
    _play(
        Options(
            map_path=args.map,
            game_mode=args.game_mode,
            seed=args.seed,
            connect=args.connect,
            steam_lobby=args.steam_lobby,
            max_frames=args.frames,
            hidden=args.hidden,
            touch=args.touch,
        ),
        first_scene,
        arguments=list(sys.argv[1:] if argv is None else argv),
    )


def first_scene(app: App) -> Scene:
    """Pick the main menu, or the multiplayer screen to join right away.

    Returns:
        Scene: The scene to start with.

    """
    if app.options.connect is None:
        if app.settings.language is None:
            return LanguageScene(app, lambda: MainMenu(app))
        return MainMenu(app)
    menu = MainMenu(app)
    scene = MultiplayerScene(app, back=menu)
    scene.join(app.options.connect)
    return scene


def viewer_main(argv: Sequence[str] | None = None) -> None:
    """Look at a map, or edit it with `--edit`.

    While developing, `--edit-default` edits the default map; otherwise
    the option does not exist.
    """
    parser = argparse.ArgumentParser(
        prog="sch5n view",
        description=(
            "Look at a map. With --edit, change it: Ctrl+S saves, and Escape "
            "asks before quitting with unsaved changes."
        ),
    )
    parser.add_argument(
        "--map",
        type=map_file,
        default=None,
        help=(
            f"map name or file (default: {DEFAULT_MAP}); with --edit, a new "
            "name starts an empty map"
        ),
    )
    editing = parser.add_mutually_exclusive_group()
    editing.add_argument(
        "--edit",
        action="store_true",
        help=f"place and erase tiles, in any map but {DEFAULT_MAP}",
    )
    developing = is_developing()
    if developing:
        editing.add_argument(
            "--edit-default",
            action="store_true",
            help=(
                f"developers: edit the protected default map, {DEFAULT_MAP}; "
                "each save backs up the previous version"
            ),
        )
    parser.set_defaults(edit_default=False)
    add_common_arguments(parser)
    args = parser.parse_args(argv)

    map_path = args.map or map_file(DEFAULT_MAP)
    if not map_path.exists() and not (args.edit or args.edit_default):
        parser.error(f"{_missing_map(map_path)}; --edit starts a new one")
    if map_path.exists() and (problem := _unreadable_map(map_path)):
        parser.error(problem)
    if args.edit and is_protected(map_path):
        hint = (
            " To change it on purpose, use `view --edit-default`."
            if developing
            else ""
        )
        parser.error(
            f"{DEFAULT_MAP} is the default map and is protected. Name "
            f"another map with --map.{hint}"
        )
    if args.edit_default and not is_protected(map_path):
        parser.error("--edit-default only edits the default map; use --edit")

    software_gl.enter()
    _init()
    _apply_window_choice(parser, args)
    _play(
        Options(
            map_path=map_path,
            max_frames=args.frames,
            hidden=args.hidden,
            touch=args.touch,
        ),
        lambda app: MapScene(
            app,
            map_path,
            editing=args.edit or args.edit_default,
            edit_default=args.edit_default,
        ),
        arguments=list(sys.argv[1:] if argv is None else argv),
        program="view",
    )


if __name__ == "__main__":
    main()
