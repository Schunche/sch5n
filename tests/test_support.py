# Copyright (c) 2026 Schunche
"""The minimap store, the JSON log formatter and package metadata."""

from __future__ import annotations

import json
import logging
import os
import re
import zlib
from pathlib import Path

import pytest

import sch5n
from sch5n import about
from sch5n.client.map import Map
from sch5n.log import logger
from sch5n.log.formatter import JsonFormatter
from sch5n.log.logger import archive_latest, default_config, ensure_config
from sch5n.utility import path
from sch5n.world.save import user_worlds_dir

# The real setup, taken before the autouse fixture of the tests replaces it.
REAL_CONFIGURE = logger._configure  # ruff: ignore[private-member-access]
RED = (255, 0, 0)
KEPT = 3
OLDEST = 1_700_000_000
LIGHT = 7


def test_map_save_load_roundtrip(tmp_path: Path) -> None:
    """A saved minimap loads back with every tile."""
    saved = Map((10, 5))
    saved.set((3, 4), RED, LIGHT, check_bounds=True)
    saved.set((-1, 2), RED, 0, check_bounds=False)
    path = tmp_path / "maps" / "minimap.bin"
    saved.save(path)

    loaded = Map((1, 1))
    loaded.load(path)
    assert loaded.get((3, 4)) == saved.get((3, 4))
    assert loaded.get((-1, 2)) == saved.get((-1, 2))
    assert loaded.is_revealed((3, 4))
    assert not loaded.is_revealed((-1, 2))
    assert loaded.isinbound((9, 4))


def test_map_bounds_check() -> None:
    """With `check_bounds`, only positions on the map are recorded."""
    minimap = Map((4, 4))
    minimap.set((1, 1), RED, LIGHT, check_bounds=True)
    minimap.set((4, 0), RED, LIGHT, check_bounds=True)
    assert minimap.get((1, 1)) is not None
    assert minimap.get((4, 0)) is None


def test_map_rejects_bad_size() -> None:
    """A map needs a positive size."""
    with pytest.raises(ValueError, match="positive"):
        Map((0, 3))


@pytest.mark.parametrize(
    "content",
    [b"not zlib", zlib.compress(b"[]"), zlib.compress(b'{"size": [1]}')],
)
def test_corrupt_map_file_is_removed(tmp_path: Path, content: bytes) -> None:
    """A corrupt file is deleted and the map keeps its tiles."""
    path = tmp_path / "minimap.bin"
    path.write_bytes(content)
    minimap = Map((2, 2))
    minimap.set((0, 0), RED, LIGHT, check_bounds=True)
    minimap.load(path)
    assert not path.exists()
    assert minimap.get((0, 0)) is not None


def test_json_formatter_uses_configured_keys() -> None:
    """Records become JSON with the configured keys and extras."""
    formatter = JsonFormatter({"level": "levelname", "message": "message"})
    record = logging.makeLogRecord({
        "levelname": "INFO",
        "msg": "hello %s",
        "args": ("world",),
        "player": "me",
    })
    data = json.loads(formatter.format(record))
    assert data == {"level": "INFO", "message": "hello world", "player": "me"}


def test_json_formatter_timestamp_and_exception() -> None:
    """Timestamps are ISO 8601 and exceptions are formatted."""
    formatter = JsonFormatter({"timestamp": "timestamp"})
    error = RuntimeError("boom")
    record = logging.makeLogRecord({
        "msg": "failed",
        "exc_info": (RuntimeError, error, None),
    })
    data = json.loads(formatter.format(record))
    assert data["timestamp"].endswith("+00:00")
    assert "RuntimeError: boom" in data["exc_info"]


def test_package_metadata() -> None:
    """The package exposes its version and author."""
    assert sch5n.__version__
    assert sch5n.__author__ in sch5n.__authors__


def test_logging_config_is_made_once(tmp_path: Path) -> None:
    """The default logging setup is written to the user's config once."""
    config = tmp_path / "config" / "logging.json"
    log_file = tmp_path / "logs" / "sch5n.log.jsonl"
    ensure_config(config, log_file)
    data = json.loads(config.read_text(encoding="utf-8"))
    assert data["handlers"]["file_jsonl"]["filename"] == str(log_file)
    assert data == json.loads(json.dumps(default_config(log_file)))

    # The user's own changes are kept.
    config.write_text('{"version": 1}', encoding="utf-8")
    ensure_config(config, log_file)
    assert json.loads(config.read_text(encoding="utf-8")) == {"version": 1}


def test_logging_is_set_up_from_the_config_for_real(tmp_path: Path) -> None:
    """The configuration of the entry points writes the log file.

    The tests stub `_configure` out (it would hang handlers on the whole
    run), so this one runs it by hand and puts the root logger back.
    """
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    config = tmp_path / "logging.json"
    ensure_config(config, tmp_path / "logs" / path.LATEST_LOG)
    try:
        REAL_CONFIGURE(config, None)
        listener = logging.getHandlerByName("queue_handler").listener  # type: ignore[union-attr]
        logging.getLogger("sch5n").warning("written for real")
        assert listener is not None
        listener.stop()
        for handler in listener.handlers:
            handler.close()
    finally:
        for handler in list(root.handlers):
            root.removeHandler(handler)
        for handler in handlers:
            root.addHandler(handler)
        root.setLevel(level)
    text = (tmp_path / "logs" / path.LATEST_LOG).read_text(encoding="utf-8")
    assert "written for real" in text


def test_data_lives_next_to_assets() -> None:
    """Game data and maps are outside the assets, which draw the game."""
    assert path.DATA_DIR.parent == path.ASSETS_DIR.parent
    assert (path.DATA_DIR / "game.json").is_file()
    assert (path.MAPS_DIR / "map1.json").is_file()
    assert (path.SHADER_DIR / "desktop" / "sky.frag").is_file()
    assert path.user_logging_file().parent == path.user_settings_file().parent


def test_developing_keeps_everything_in_the_game_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """While developing, settings, worlds and logs stay in `dev/user`."""
    monkeypatch.setenv(path.DEV_ENV_VAR, "1")
    assert path.is_developing()
    written = [
        path.user_settings_file(),
        path.user_logging_file(),
        path.user_log_file(),
        user_worlds_dir(),
    ]
    for file in written:
        assert file.is_relative_to(path.DEV_USER_DIR)
        assert file.is_relative_to(path.GAME_DIR)

    monkeypatch.setenv(path.DEV_ENV_VAR, "0")
    assert not path.is_developing()
    assert not path.user_settings_file().is_relative_to(path.GAME_DIR)

    # Without the variable, a git checkout counts as developing.
    monkeypatch.delenv(path.DEV_ENV_VAR)
    assert path.is_developing() == (path.GAME_DIR / ".git").exists()


def test_each_start_gets_a_latest_log(tmp_path: Path) -> None:
    """The last start's log is kept under its time; only a few are."""
    latest = tmp_path / path.LATEST_LOG
    assert archive_latest(latest)  # Nothing to move yet.
    for start in range(KEPT + 2):
        latest.write_text(f"start {start}", encoding="utf-8")
        written = OLDEST + start * 60
        os.utime(latest, (written, written))
        assert archive_latest(latest, keep=KEPT)
        assert not latest.exists()
    old = sorted(tmp_path.glob("*.log.jsonl"))
    assert len(old) == KEPT
    assert old[-1].read_text(encoding="utf-8") == f"start {KEPT + 1}"
    assert old[0].name.startswith("20")


def test_old_logging_config_is_replaced(tmp_path: Path) -> None:
    """A config from before latest.log.jsonl gets the new defaults."""
    config = tmp_path / "logging.json"
    old = default_config(tmp_path / "sch5n.log.jsonl")
    config.write_text(json.dumps(old), encoding="utf-8")
    ensure_config(config, tmp_path / path.LATEST_LOG)
    data = json.loads(config.read_text(encoding="utf-8"))
    filename = data["handlers"]["file_jsonl"]["filename"]
    assert filename.endswith(path.LATEST_LOG)


def test_version_matches_pyproject() -> None:
    """The package version is the one the project declares."""
    root = Path(__file__).resolve().parents[1]
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version = "([^"]+)"', text, re.MULTILINE)
    assert match is not None
    assert sch5n.__version__ == match.group(1)


def test_build_suffix_in_a_git_checkout(tmp_path: Path) -> None:
    """A checkout shows the dev build and short commit, others plain."""
    commit = "0123456789abcdef0123456789abcdef01234567"
    assert not about.build_suffix(tmp_path)
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    assert not about.build_suffix(tmp_path)
    (git / "refs" / "heads" / "main").write_text(commit, encoding="utf-8")
    assert about.build_suffix(tmp_path) == "-dev (0123456)"
    (git / "HEAD").write_text(commit, encoding="utf-8")
    assert about.build_suffix(tmp_path) == "-dev (0123456)"
