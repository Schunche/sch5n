# Copyright (c) 2026 Schunche
# ruff: file-ignore[magic-value-comparison, any-type, compare-to-empty-string, shared-clock-mock, no-self-use]
"""Command line entry points: dispatcher, client, viewer, server, generate."""

from __future__ import annotations

import argparse
import queue
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
lazy from pathlib import Path

import pytest

import sch5n.__main__ as entry
import sch5n.client.__main__ as client_entry
import sch5n.server.__main__ as server_entry
import sch5n.world.__main__ as world_entry
from sch5n.game.config import Difficulty, GameMode
from sch5n.server.config import ServerConfig
from sch5n.world.io import DEFAULT_MAP

if TYPE_CHECKING:
    from collections.abc import Sequence


def _record(
    monkeypatch: pytest.MonkeyPatch, module: Any, name: str
) -> list[Any]:
    """Replace `module.name` with a function that records its argument.

    Returns:
        list[Any]: The arguments received.

    """
    calls: list[Any] = []
    monkeypatch.setattr(module, name, calls.append)
    return calls


@pytest.mark.parametrize(
    ("argv", "target", "rest"),
    [
        ([], "client_main", []),
        (["--hidden"], "client_main", ["--hidden"]),
        (["client", "--seed", "3"], "client_main", ["--seed", "3"]),
        (["server", "--ticks", "1"], "server_main", ["--ticks", "1"]),
        (["view", "--edit"], "viewer_main", ["--edit"]),
        (["generate", "x"], "world_generate_main", ["x"]),
    ],
)
def test_dispatch_picks_the_program(
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
    target: str,
    rest: list[str],
) -> None:
    """The first word names the program; the client is the default."""
    calls = {
        name: _record(monkeypatch, entry, name)
        for name in (
            "client_main",
            "server_main",
            "viewer_main",
            "world_generate_main",
        )
    }
    entry.main(argv)
    for name, got in calls.items():
        assert got == ([rest] if name == target else [])


def test_dispatch_reads_sys_argv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without arguments given, the process command line is used."""
    calls = _record(monkeypatch, entry, "server_main")
    monkeypatch.setattr("sys.argv", ["sch5n", "server", "--no-lan"])
    entry.main()
    assert calls == [["--no-lan"]]


def test_dispatch_help_prints_usage(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--help` shows the usage without starting anything."""
    entry.main(["--help"])
    assert "program" in capsys.readouterr().out


def test_dispatch_rejects_unknown_program() -> None:
    """A program that does not exist is a usage error."""
    with pytest.raises(SystemExit) as raised:
        entry.main(["nonsense"])
    assert raised.value.code == 2


def test_dispatch_refuses_unsupported_system(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An operating system outside the list exits with an error."""
    monkeypatch.setattr(entry.platform, "system", lambda: "Plan9")
    with pytest.raises(SystemExit) as raised:
        entry.main([])
    assert raised.value.code == 1


def test_program_values() -> None:
    """Program names are the words typed on the command line."""
    assert [*entry.Program] == ["client", "server", "view", "generate"]


class FakeApp:
    """Stands in for the window application."""

    instances: list[FakeApp] = []  # ruff: ignore[mutable-class-default]

    def __init__(self, options: Any) -> None:
        """Remember the options."""
        self.options = options
        FakeApp.instances.append(self)

    def run(self, first: Any) -> None:
        """Remember the scene factory."""
        self.first = first


@pytest.fixture
def fake_app(monkeypatch: pytest.MonkeyPatch) -> type[FakeApp]:
    """Replace the window, logging and application with fakes.

    Returns:
        type[FakeApp]: The fake application class.

    """
    FakeApp.instances = []
    monkeypatch.setattr(client_entry, "App", FakeApp)
    monkeypatch.setattr(client_entry, "init_logging", lambda: None)
    monkeypatch.setattr(client_entry, "request_window", lambda *_: None)
    return FakeApp


def test_client_main_builds_options(fake_app: type[FakeApp]) -> None:
    """Command line flags end up in the application options."""
    client_entry.main([
        "--seed",
        "7",
        "--connect",
        "host:1",
        "--game-mode",
        "admin",
        "--frames",
        "2",
        "--hidden",
        "--touch",
        "+connect_lobby",
        "99",
    ])
    options = fake_app.instances[0].options
    assert options.seed == 7
    assert options.connect == "host:1"
    assert options.game_mode == GameMode.ADMIN
    assert options.max_frames == 2
    assert options.hidden
    assert options.touch
    assert options.steam_lobby == 99


def test_client_main_defaults(fake_app: type[FakeApp]) -> None:
    """Without flags the game starts in survival with no extras."""
    client_entry.main([])
    options = fake_app.instances[0].options
    assert options.game_mode == GameMode.SURVIVAL
    assert options.map_path is None
    assert options.connect is None
    assert not options.hidden


def test_common_arguments_reject_bad_window() -> None:
    """Only known window systems are accepted."""
    parser = argparse.ArgumentParser()
    client_entry.add_common_arguments(parser)
    with pytest.raises(SystemExit):
        parser.parse_args(["--window", "nonsense"])
    assert parser.parse_args([]).frames is None


def test_first_scene_without_connect_is_menu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With nothing to join, the main menu opens."""
    monkeypatch.setattr(client_entry, "MainMenu", lambda app: ("menu", app))
    app = SimpleNamespace(
        options=SimpleNamespace(connect=None),
        settings=SimpleNamespace(language="en"),
    )
    assert client_entry.first_scene(app) == ("menu", app)  # type: ignore[arg-type]


def test_first_scene_with_connect_joins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With an address, the multiplayer screen joins at once."""
    joined: list[str] = []

    class Scene:
        """Records the join."""

        def __init__(self, app: object, back: object) -> None:
            """Keep the arguments."""
            self.app = app
            self.back = back

        def join(self, address: str) -> None:
            """Record the address."""
            joined.append(address)

    monkeypatch.setattr(client_entry, "MainMenu", lambda _app: "menu")
    monkeypatch.setattr(client_entry, "MultiplayerScene", Scene)
    app = SimpleNamespace(options=SimpleNamespace(connect="h:5"))
    scene = client_entry.first_scene(app)  # type: ignore[arg-type]
    assert isinstance(scene, Scene)
    assert scene.back == "menu"
    assert joined == ["h:5"]


def test_viewer_main_opens_map_scene(
    fake_app: type[FakeApp],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The viewer starts a map scene on the map asked for."""
    path = tmp_path / "a.json"
    scenes: list[tuple[Any, ...]] = []
    monkeypatch.setattr(
        client_entry,
        "MapScene",
        lambda *args, **kwargs: scenes.append((args, kwargs)),
    )
    client_entry.viewer_main(["--map", str(path), "--edit"])
    app = fake_app.instances[0]
    assert app.options.map_path == path
    app.first("app")
    assert scenes == [
        (("app", path), {"editing": True, "edit_default": False})
    ]


def test_viewer_main_defaults_to_default_map(
    fake_app: type[FakeApp],
) -> None:
    """Without --map, the default map is shown, read only."""
    client_entry.viewer_main([])
    assert client_entry.map_file(DEFAULT_MAP) == (
        fake_app.instances[0].options.map_path
    )


def test_viewer_refuses_to_edit_protected_map(
    fake_app: type[FakeApp],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--edit` on the default map is an error."""
    with pytest.raises(SystemExit) as raised:
        client_entry.viewer_main(["--edit"])
    assert raised.value.code == 2
    assert "protected" in capsys.readouterr().err
    assert not fake_app.instances


def test_viewer_edit_default_needs_default_map(
    fake_app: type[FakeApp],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--edit-default` on another map is an error while developing."""
    monkeypatch.setattr(client_entry, "is_developing", lambda: True)
    with pytest.raises(SystemExit):
        client_entry.viewer_main([
            "--edit-default",
            "--map",
            str(tmp_path / "b.json"),
        ])
    assert "--edit-default" in capsys.readouterr().err
    assert not fake_app.instances


def test_viewer_edit_default_when_developing(
    fake_app: type[FakeApp],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Developers may edit the default map."""
    monkeypatch.setattr(client_entry, "is_developing", lambda: True)
    client_entry.viewer_main(["--edit-default"])
    assert len(fake_app.instances) == 1


def test_viewer_protected_hint_when_developing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The protection error points developers at --edit-default."""
    monkeypatch.setattr(client_entry, "is_developing", lambda: True)
    with pytest.raises(SystemExit):
        client_entry.viewer_main(["--edit"])
    assert "--edit-default" in capsys.readouterr().err


def test_client_init_and_window_choice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The helpers pass the window options and set up logging."""
    seen: list[Any] = []
    monkeypatch.setattr(client_entry, "init_logging", lambda: seen.append(1))
    monkeypatch.setattr(
        client_entry, "request_window", lambda *a: seen.append(a)
    )
    client_entry._init()  # ruff: ignore[private-member-access]
    client_entry._apply_window_choice(  # ruff: ignore[private-member-access]
        argparse.ArgumentParser(),
        SimpleNamespace(window="sdl", gl="es"),  # type: ignore[arg-type]
    )
    assert seen == [1, ("sdl", "es")]


def test_opengl_es_with_glfw_is_refused_by_name(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Not a graphics driver complaint, but what is wrong with the options."""
    with pytest.raises(SystemExit) as stopped:
        client_entry.main(["--window", "glfw", "--gl", "es", "--hidden"])
    assert stopped.value.code == 2
    assert "needs the SDL window" in capsys.readouterr().err


def test_opengl_es_with_the_default_window_is_refused_too(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Leaving out --window picks glfw, which cannot do ES: say so up front."""
    monkeypatch.delenv("SCH5N_WINDOW", raising=False)
    with pytest.raises(SystemExit) as stopped:
        client_entry.main(["--gl", "es", "--hidden"])
    assert stopped.value.code == 2
    assert "--window sdl" in capsys.readouterr().err


def test_a_map_that_is_not_there_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Playing or viewing one says so at once; only editing may start it."""
    missing = str(tmp_path / "nowhere.json")
    for start in (client_entry.main, client_entry.viewer_main):
        with pytest.raises(SystemExit) as stopped:
            start(["--map", missing, "--hidden"])
        assert stopped.value.code == 2
        assert "does not exist" in capsys.readouterr().err


# Server


def _args(argv: Sequence[str] = ()) -> argparse.Namespace:
    return server_entry.parse_arguments(argv)


@pytest.mark.parametrize("port", ["99999", "-1", "http"])
def test_server_port_must_be_a_port(
    port: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """A number out of range is a usage error, not a traceback."""
    with pytest.raises(SystemExit) as stopped:
        _args(["--port", port])
    assert stopped.value.code == 2
    assert "is not a port number" in capsys.readouterr().err


def test_server_defaults() -> None:
    """With no flags the server listens everywhere on the default port."""
    args = _args()
    assert args.host == ""
    assert args.port == server_entry.DEFAULT_PORT
    assert args.game_mode == GameMode.SURVIVAL
    assert args.cheats is None
    assert args.whitelist is None
    assert not args.no_lan


def test_server_flags() -> None:
    """Flags are parsed to their types."""
    args = _args([
        "--port",
        "0",
        "--difficulty",
        "hard",
        "--no-cheats",
        "--max-players",
        "2",
        "--whitelist",
        "a",
        "b",
        "--no-lan",
        "--ticks",
        "3",
    ])
    assert args.port == 0
    assert args.difficulty == Difficulty.HARD
    assert args.cheats is False
    assert args.max_players == 2
    assert args.whitelist == ["a", "b"]
    assert args.ticks == 3


def test_server_rejects_too_many_players() -> None:
    """More players than allowed is a usage error."""
    with pytest.raises(SystemExit):
        _args(["--max-players", str(server_entry.MAX_PLAYERS + 1)])


def test_server_says_what_is_wrong_with_the_player_limit(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The error names the value and the range, not every number."""
    with pytest.raises(SystemExit):
        _args(["--max-players", "99"])
    error = capsys.readouterr().err
    assert f"(1 to {server_entry.MAX_PLAYERS})" in error


def test_read_console_queues_non_blank_lines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Typed lines are queued, blank ones skipped."""
    monkeypatch.setattr("sys.stdin", ["help\n", "  \n", "list\n"])
    commands: queue.SimpleQueue[str] = queue.SimpleQueue()
    server_entry.read_console(commands)
    assert commands.get_nowait() == "help\n"
    assert commands.get_nowait() == "list\n"
    assert commands.empty()


def test_start_console_without_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Outside a terminal there is no console."""
    monkeypatch.setattr("sys.stdin", None)
    assert server_entry.start_console() is None
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
    assert server_entry.start_console() is None


def test_start_console_in_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In a terminal a reader thread feeds a queue."""
    monkeypatch.setattr(
        "sys.stdin", SimpleNamespace(isatty=lambda: True, __iter__=iter)
    )
    started: list[Any] = []

    class FakeThread:
        """Records instead of starting."""

        def __init__(self, **kwargs: Any) -> None:
            """Keep the arguments."""
            started.append(kwargs)

        def start(self) -> None:
            """Do nothing."""

    monkeypatch.setattr(server_entry.threading, "Thread", FakeThread)
    commands = server_entry.start_console()
    assert commands is not None
    assert started[0]["daemon"]
    assert started[0]["args"] == (commands,)


class FakeServer:
    """Counts steps and answers console lines."""

    def __init__(self) -> None:
        """Start with no steps."""
        self.steps = 0
        self.lines: list[str] = []

    def step(self) -> None:
        """Count a tick."""
        self.steps += 1

    def run_console(self, line: str) -> list[str]:
        """Record the line.

        Returns:
            list[str]: One reply.

        """
        self.lines.append(line)
        return [f"ran {line.strip()}"]


def test_run_console_drains_queue() -> None:
    """Every queued command runs."""
    server = FakeServer()
    commands: queue.SimpleQueue[str] = queue.SimpleQueue()
    commands.put("a\n")
    commands.put("b\n")
    server_entry.run_console(server, commands)  # type: ignore[arg-type]
    assert server.lines == ["a\n", "b\n"]


def test_the_start_message_names_the_address_to_join(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Players are told what to type, not just a port."""
    monkeypatch.setattr(server_entry, "lan_addresses", lambda: ["10.0.0.5"])
    assert "10.0.0.5:4000" in server_entry.join_hint("", 4000)
    assert "10.0.0.5" not in server_entry.join_hint("example.org", 4000)
    assert "example.org:4000" in server_entry.join_hint("example.org", 4000)
    monkeypatch.setattr(server_entry, "lan_addresses", list)
    assert "port 4000" in server_entry.join_hint("", 4000)


def test_run_steps_and_autosaves(monkeypatch: pytest.MonkeyPatch) -> None:
    """The loop runs the ticks, console lines and periodic saves."""
    monkeypatch.setattr(server_entry, "AUTOSAVE_SECONDS", 2.0)
    monkeypatch.setattr(server_entry.time, "sleep", lambda _s: None)
    server = FakeServer()
    saves: list[int] = []
    commands: queue.SimpleQueue[str] = queue.SimpleQueue()
    commands.put("x\n")
    server_entry.run(
        server,  # type: ignore[arg-type]
        1000,
        ticks=4000,
        autosave=lambda: saves.append(1),
        console=commands,
    )
    assert server.steps == 4000
    assert server.lines == ["x\n"]
    assert len(saves) == 2


def test_run_survives_failed_autosave(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A disk error while saving does not stop the server."""
    monkeypatch.setattr(server_entry, "AUTOSAVE_SECONDS", 0.001)

    def broken() -> None:
        raise OSError

    server = FakeServer()
    server_entry.run(server, 1000, ticks=3, autosave=broken)  # type: ignore[arg-type]
    assert server.steps == 3


def test_run_catches_up_after_a_stall(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A long stall resets the schedule instead of bursting ticks."""
    clock = iter([0.0, 100.0, 100.0, 100.0, 100.0])
    monkeypatch.setattr(server_entry.time, "perf_counter", lambda: next(clock))
    server = FakeServer()
    server_entry.run(server, 10, ticks=2)  # type: ignore[arg-type]
    assert server.steps == 2


def test_open_world_new_and_saved(content: Any, tmp_path: Path) -> None:
    """A missing file starts a new world; a saved one is loaded."""
    from sch5n.world.io import map_file  # ruff: ignore[import-outside-top-level]
    from sch5n.world.save import world_path  # ruff: ignore[import-outside-top-level]

    args = _args(["--name", "t", "--game-mode", "admin"])
    args.map = map_file(DEFAULT_MAP)
    save = world_path(tmp_path, "t")
    world = server_entry.open_world(args, content, save)
    assert world.name == "t"
    assert world.mode == GameMode.ADMIN


def test_open_world_bad_save_exits(content: Any, tmp_path: Path) -> None:
    """A corrupt save ends the program with an error."""
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    with pytest.raises(SystemExit) as raised:
        server_entry.open_world(_args(), content, bad)
    assert raised.value.code == 1


def test_apply_options_precedence() -> None:
    """Command line wins over the options file, which wins over the world."""
    world = SimpleNamespace(difficulty=Difficulty.NORMAL, cheats=False)
    args = SimpleNamespace(difficulty=None, cheats=None)
    server_entry.apply_options(world, args, ServerConfig())  # type: ignore[arg-type]
    assert world.difficulty == Difficulty.NORMAL
    assert world.cheats is False
    options = ServerConfig(difficulty=Difficulty.HARD, cheats=True)
    server_entry.apply_options(world, args, options)  # type: ignore[arg-type]
    assert world.difficulty == Difficulty.HARD
    assert world.cheats is True
    args = SimpleNamespace(difficulty=Difficulty.EASY, cheats=False)
    server_entry.apply_options(world, args, options)  # type: ignore[arg-type]
    assert world.difficulty == Difficulty.EASY
    assert world.cheats is False


def test_server_main_runs_and_saves(tmp_path: Path) -> None:
    """A short real run listens, ticks, stops and saves the world."""
    server_entry.main([
        "--worlds-dir",
        str(tmp_path),
        "--port",
        "0",
        "--no-lan",
        "--ticks",
        "2",
        "--motd",
        "hi\\nthere",
        "--whitelist",
        "bob",
        "--max-players",
        "3",
        "--cheats",
        "--difficulty",
        "easy",
    ])
    assert list(tmp_path.glob("*.json"))


def test_server_main_bad_config_exits(tmp_path: Path) -> None:
    """A broken options file stops the server before it starts."""
    config = tmp_path / "bad.json"
    config.write_text("{{{", encoding="utf-8")
    with pytest.raises(SystemExit) as raised:
        server_entry.main([
            "--worlds-dir",
            str(tmp_path),
            "--config",
            str(config),
        ])
    assert raised.value.code == 1


def test_server_main_missing_named_config_exits(tmp_path: Path) -> None:
    """A --config that is not there is refused, not silently ignored."""
    with pytest.raises(SystemExit) as raised:
        server_entry.main([
            "--worlds-dir",
            str(tmp_path),
            "--config",
            str(tmp_path / "typo.json"),
        ])
    assert raised.value.code == 1


def test_server_main_listen_failure_exits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A port that cannot be opened ends the program with an error."""

    def refuse(*_args: Any, **_kwargs: Any) -> int:
        raise OSError

    monkeypatch.setattr(server_entry.Server, "listen", refuse)
    with pytest.raises(SystemExit) as raised:
        server_entry.main(["--worlds-dir", str(tmp_path), "--ticks", "1"])
    assert raised.value.code == 1


def test_server_main_stops_on_ctrl_c(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ctrl+C stops the loop, then the world is still saved."""
    import signal  # ruff: ignore[import-outside-top-level]

    def interrupt(*_args: Any, **_kwargs: Any) -> None:
        raise KeyboardInterrupt

    previous = signal.getsignal(signal.SIGINT)
    monkeypatch.setattr(server_entry, "run", interrupt)
    try:
        server_entry.main([
            "--worlds-dir",
            str(tmp_path),
            "--port",
            "0",
            "--no-lan",
        ])
    finally:
        signal.signal(signal.SIGINT, previous)
    assert list(tmp_path.glob("*.json"))


# World generator


def test_generate_writes_map(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A small map is generated and saved under the maps directory."""
    monkeypatch.setattr(world_entry.path, "MAPS_DIR", tmp_path)
    world_entry.main([
        "tiny",
        "--seed",
        "1",
        "--width",
        "16",
        "--height",
        "16",
    ])
    assert (tmp_path / "tiny.json").exists()


@pytest.mark.parametrize("size", ["0", "-5", "wide"])
def test_generate_needs_a_real_size(
    size: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """A width or height that is no size is a usage error."""
    for option in ("--width", "--height"):
        with pytest.raises(SystemExit) as stopped:
            world_entry.main(["x", option, size])
        assert stopped.value.code == 2
        assert "is not a size" in capsys.readouterr().err


def test_generate_random_seed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Without --seed one is drawn at random."""
    monkeypatch.setattr(world_entry.path, "MAPS_DIR", tmp_path)
    world_entry.main(["r", "--width", "8", "--height", "8"])
    assert (tmp_path / "r.json").exists()


@pytest.mark.parametrize("developing", [False, True])
def test_generate_protects_default_map(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    developing: bool,  # ruff: ignore[boolean-type-hint-positional-argument]
) -> None:
    """The default map cannot be replaced by accident."""
    monkeypatch.setattr(world_entry.path, "is_developing", lambda: developing)
    with pytest.raises(SystemExit) as raised:
        world_entry.main([DEFAULT_MAP])
    assert raised.value.code == 2
    err = capsys.readouterr().err
    assert ("--overwrite-default" in err) == developing


def test_generate_says_what_it_did(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A run that finishes in silence leaves the player guessing."""
    monkeypatch.setattr(world_entry.path, "MAPS_DIR", tmp_path)
    arguments = ["said", "--seed", "4", "--width", "8", "--height", "8"]
    world_entry.main(arguments)
    out = capsys.readouterr().out
    assert "seed 4" in out
    assert "Saved" in out
    assert "sch5n view --map said" in out
    world_entry.main(arguments)
    assert "Replaced" in capsys.readouterr().out


def test_generate_takes_a_name_not_a_path(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A name with folders in it is refused, not crashed on."""
    with pytest.raises(SystemExit) as raised:
        world_entry.main(["../elsewhere"])
    assert raised.value.code == 2
    assert "is a name, not a path" in capsys.readouterr().err


def test_generate_reports_a_folder_that_cannot_be_written(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A read-only game folder ends in a line, not a traceback."""
    monkeypatch.setattr(world_entry.path, "MAPS_DIR", tmp_path)

    def refuse(*_: object) -> None:
        raise PermissionError(13, "Permission denied", "x.json")

    monkeypatch.setattr(world_entry, "save_tilemap", refuse)
    with pytest.raises(SystemExit) as raised:
        world_entry.main(["ro", "--width", "8", "--height", "8"])
    assert raised.value.code == 1
    assert "could not save" in capsys.readouterr().err


def test_a_map_name_that_is_not_there_lists_the_maps_there_are(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A typo in a map name is answered with the names that work."""
    with pytest.raises(SystemExit):
        client_entry.main(["--map", "nope", "--hidden"])
    err = capsys.readouterr().err
    assert "there is no map named 'nope' (the maps are: " in err
    assert DEFAULT_MAP in err
    with pytest.raises(SystemExit):
        client_entry.viewer_main(["--map", "nope", "--hidden"])
    assert "--edit starts a new one" in capsys.readouterr().err


def test_generate_refuses_a_map_too_big_to_make(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A huge size is a usage error, not a run that never ends."""
    monkeypatch.setattr(world_entry.path, "MAPS_DIR", tmp_path)
    with pytest.raises(SystemExit) as raised:
        world_entry.main(["big", "--width", "99999999", "--height", "99999"])
    assert raised.value.code == 2
    assert "is too big" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_generate_needs_a_name(capsys: pytest.CaptureFixture[str]) -> None:
    """An empty name is said to be missing, not to be a path."""
    with pytest.raises(SystemExit) as raised:
        world_entry.main([""])
    assert raised.value.code == 2
    assert "needs a name" in capsys.readouterr().err
