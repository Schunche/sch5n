# Copyright (c) 2026 Schunche
"""A Windows machine with no OpenGL driver gets a software renderer."""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from sch5n.client import __main__ as client_entry
from sch5n.client import crash, software_gl
from sch5n.client.render import gles
from sch5n.client.window import WindowError
from sch5n.i18n import set_language

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.usefixtures("english")


@pytest.fixture
def english() -> Iterator[None]:
    """Use English text, and leave it so.

    Yields:
        None: Once the language is set.

    """
    set_language("en")
    yield
    set_language("en")


EXIT = 5
"""A made-up exit code of the restarted game."""


def wheel_of(files: dict[str, bytes]) -> bytes:
    """Make a ZIP file like the release, with `files` in its DLL folder.

    Returns:
        bytes: The file.

    """
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(software_gl.WHEEL_FOLDER + name, content)
    return buffer.getvalue()


@pytest.fixture
def wheel(monkeypatch: pytest.MonkeyPatch) -> bytes:
    """Make a stand-in release, which the module takes for the pinned one.

    Returns:
        bytes: Its content.

    """
    content = wheel_of(dict.fromkeys(software_gl.FILES, b"dll" * 50))
    monkeypatch.setattr(
        software_gl, "WHEEL_SHA256", hashlib.sha256(content).hexdigest()
    )
    return content


def test_only_windows_on_intel_or_amd_can_use_it() -> None:
    """The DLLs are 64-bit Windows ones."""
    assert software_gl.supported("win32", "AMD64")
    assert not software_gl.supported("win32", "ARM64")
    assert not software_gl.supported("linux", "x86_64")
    assert not software_gl.supported("darwin", "arm64")


def test_the_dlls_are_fetched_checked_and_kept(
    tmp_path: Path, wheel: bytes
) -> None:
    """A second start does not download again."""
    calls: list[str] = []

    def download(url: str) -> bytes:
        calls.append(url)
        return wheel

    assert not software_gl.ready(tmp_path)
    software_gl.fetch(tmp_path, download)
    assert software_gl.ready(tmp_path)
    for name in software_gl.FILES:
        assert (tmp_path / name).read_bytes() == b"dll" * 50
    assert not list(tmp_path.glob("*.part"))
    software_gl.fetch(tmp_path, download)
    assert calls == [software_gl.WHEEL_URL]


@pytest.mark.usefixtures("wheel")
def test_a_download_that_is_not_the_pinned_file_is_refused(
    tmp_path: Path,
) -> None:
    """Nothing is written, and nothing is trusted."""
    tampered = wheel_of(dict.fromkeys(software_gl.FILES, b"evil"))
    with pytest.raises(software_gl.SoftwareGLError, match="expected"):
        software_gl.fetch(tmp_path, lambda _url: tampered)
    assert not software_gl.ready(tmp_path)
    assert not list(tmp_path.iterdir())


def test_a_download_that_fails_is_an_error_not_a_crash(tmp_path: Path) -> None:
    """No network, a proxy or a timeout all end the same way."""

    def offline(_url: str) -> bytes:
        msg = "no route to host"
        raise OSError(msg)

    with pytest.raises(software_gl.SoftwareGLError, match="no route"):
        software_gl.fetch(tmp_path, offline)


def test_a_release_without_the_dlls_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file with the right hash but the wrong content is not used."""
    broken = wheel_of({"libEGL.dll": b"x"})
    monkeypatch.setattr(
        software_gl, "WHEEL_SHA256", hashlib.sha256(broken).hexdigest()
    )
    with pytest.raises(software_gl.SoftwareGLError, match="unpack"):
        software_gl.fetch(tmp_path, lambda _url: broken)
    assert not software_gl.ready(tmp_path)


def test_a_folder_missing_its_marker_or_a_dll_is_not_ready(
    tmp_path: Path, wheel: bytes
) -> None:
    """Half a download is fetched again."""
    software_gl.fetch(tmp_path, lambda _url: wheel)
    (tmp_path / "libGLESv2.dll").unlink()
    assert not software_gl.ready(tmp_path)
    software_gl.fetch(tmp_path, lambda _url: wheel)
    assert software_gl.ready(tmp_path)
    (tmp_path / software_gl.MARKER).write_text("old", encoding="ascii")
    assert not software_gl.ready(tmp_path)


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        (["--seed", "3", "--window", "glfw"], ["--seed", "3"]),
        (["--window=glfw", "--gl=desktop", "--touch"], ["--touch"]),
        (["--gl", "desktop", "--map", "x", "--window", "sdl"], ["--map", "x"]),
        ([], []),
    ],
)
def test_the_window_options_are_not_passed_on(
    given: list[str], kept: list[str]
) -> None:
    """The restarted game must take the software OpenGL, not the old choice."""
    assert software_gl.without_window_options(given) == kept


def test_the_game_starts_again_with_sdl_es_and_the_dlls(
    tmp_path: Path, wheel: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The child has the folder in its environment and no window options."""
    monkeypatch.setattr(software_gl, "supported", lambda *_: True)
    started: list[tuple[list[str], dict[str, str]]] = []

    def run(command: list[str], env: dict[str, str]) -> int:
        started.append((command, env))
        return EXIT

    code = software_gl.retry(
        ["--window", "glfw", "--seed", "2"],
        environ={"PATH": "x"},
        target=tmp_path,
        run=run,
        download=lambda _url: wheel,
    )
    assert code == EXIT
    ((command, env),) = started
    assert command[1:] == ["-m", "sch5n", "client", "--seed", "2"]
    started.clear()
    software_gl.retry(
        ["--map", "m"],
        program="view",
        environ={"PATH": "x"},
        target=tmp_path,
        run=run,
        download=lambda _url: wheel,
    )
    assert started[0][0][1:] == ["-m", "sch5n", "view", "--map", "m"]
    assert env["SCH5N_WINDOW"] == "sdl"
    assert env["SCH5N_GL"] == "es"
    assert env[software_gl.VARIABLE] == str(tmp_path)
    assert software_gl.ready(tmp_path)


def test_it_is_not_tried_twice_or_where_it_does_not_apply(
    tmp_path: Path, wheel: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The game started with the software OpenGL does not start itself."""

    def run(*_a: object, **_k: object) -> int:
        pytest.fail("the game must not start again")

    monkeypatch.setattr(software_gl, "supported", lambda *_: False)
    assert (
        software_gl.retry(
            [], environ={}, target=tmp_path, run=run, download=lambda _u: wheel
        )
        is None
    )
    monkeypatch.setattr(software_gl, "supported", lambda *_: True)
    assert (
        software_gl.retry(
            [],
            environ={software_gl.VARIABLE: "x"},
            target=tmp_path,
            run=run,
            download=lambda _u: wheel,
        )
        is None
    )


def test_the_started_again_game_puts_the_dlls_on_its_search_path() -> None:
    """Only the game started with the variable does."""
    plain: dict[str, str] = {"PATH": "p"}
    assert not software_gl.enter(plain)
    assert plain == {"PATH": "p"}
    given = {software_gl.VARIABLE: "dlls", "PATH": "p"}
    assert software_gl.enter(given)
    assert given["PATH"].startswith("dlls")
    assert given["PATH"].endswith("p")


class NoWindowApp:
    """An application that cannot open a window."""

    def __init__(self, options: object) -> None:
        """Fail to start.

        Raises:
            WindowError: Always.

        """
        del options
        msg = "no OpenGL 3.3"
        raise WindowError(msg)


@pytest.fixture
def entry(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Set up the client's entry point, with no window and nothing shown.

    Returns:
        list[str]: The titles of the dialogs shown.

    """
    shown: list[str] = []
    monkeypatch.setattr(client_entry, "App", NoWindowApp)
    monkeypatch.setattr(client_entry, "init_logging", lambda: None)
    monkeypatch.setattr(client_entry, "request_window", lambda *_: None)
    monkeypatch.setattr(
        crash, "show_dialog", lambda title, _text: shown.append(title)
    )
    return shown


def test_a_missing_opengl_starts_the_game_again_with_the_software_one(
    entry: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The exit code is the restarted game's, with no dialog of ours."""
    given: list[list[str]] = []

    def retry(arguments: list[str], program: str = "client") -> int:
        given.append([program, *arguments])
        return EXIT

    monkeypatch.setattr(software_gl, "retry", retry)
    with pytest.raises(SystemExit) as ended:
        client_entry.main(["--seed", "4"])
    assert ended.value.code == EXIT
    assert given == [["client", "--seed", "4"]]
    assert not entry


def test_the_map_viewer_starts_again_with_the_software_one_too(
    entry: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The viewer is started again as `view`, with its own options."""
    given: list[list[str]] = []

    def retry(arguments: list[str], program: str = "client") -> int:
        given.append([program, *arguments])
        return EXIT

    monkeypatch.setattr(software_gl, "retry", retry)
    with pytest.raises(SystemExit) as ended:
        client_entry.viewer_main(["--edit", "--map", "nothing_here"])
    assert ended.value.code == EXIT
    assert given == [["view", "--edit", "--map", "nothing_here"]]
    assert not entry


def test_a_failed_download_is_told_in_the_dialog(
    entry: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The player learns what to check."""

    def retry(arguments: list[str], program: str = "client") -> int:
        del arguments, program
        msg = "Could not download the software OpenGL: offline"
        raise software_gl.SoftwareGLError(msg)

    monkeypatch.setattr(software_gl, "retry", retry)
    with pytest.raises(SystemExit) as ended:
        client_entry.main([])
    assert ended.value.code == 1
    assert entry == ["sch5n could not start"]
    text = capsys.readouterr().err
    assert "OpenGL 3.3" in text
    assert "offline" in text
    assert "internet" in text


def test_where_it_cannot_help_the_old_message_stays(
    entry: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """Linux and macOS: nothing is started again, nothing is added."""
    with pytest.raises(SystemExit):
        client_entry.main([])
    assert entry == ["sch5n could not start"]
    assert "software renderer" not in capsys.readouterr().err


def test_the_software_game_that_cannot_open_a_window_says_so(
    entry: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The last resort failing points at the guide, and does not loop."""
    monkeypatch.setenv(software_gl.VARIABLE, "dlls")
    monkeypatch.setattr(software_gl, "enter", lambda: True)
    with pytest.raises(SystemExit):
        client_entry.main([])
    assert "GETTING_STARTED.md" in capsys.readouterr().err
    assert entry == ["sch5n could not start"]


def test_a_network_that_breaks_one_way_may_leave_another(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Python, then curl, then PowerShell: the first that works wins."""
    tried: list[str] = []

    def broken(url: str) -> bytes:
        del url
        tried.append("Python")
        msg = "certificate verify failed"
        raise OSError(msg)

    def works(url: str) -> bytes:
        tried.append("curl")
        return url.encode()

    monkeypatch.setattr(
        software_gl,
        "METHODS",
        (("Python", broken), ("curl", works), ("PowerShell", broken)),
    )
    assert software_gl.read_url("u") == b"u"
    assert tried == ["Python", "curl"]


def test_when_every_way_fails_the_message_says_how_each_did(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The dialog can tell what to fix, not just that it failed."""

    def refuse(reason: str) -> object:
        def method(url: str) -> bytes:
            del url
            raise OSError(reason)

        return method

    monkeypatch.setattr(
        software_gl,
        "METHODS",
        (("Python", refuse("no certificate")), ("curl", refuse("exit 6"))),
    )
    with pytest.raises(software_gl.SoftwareGLError) as failed:
        software_gl.fetch(tmp_path)
    text = str(failed.value)
    assert "Python: OSError: no certificate" in text
    assert "curl: OSError: exit 6" in text


def test_a_wrong_file_says_what_it_got(tmp_path: Path) -> None:
    """The size and the start of the hash help to see what was served."""
    with pytest.raises(software_gl.SoftwareGLError, match=r"3 bytes"):
        software_gl.fetch(tmp_path, lambda _url: b"abc")


def test_a_file_a_scanner_holds_is_written_directly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rename that keeps failing does not fail the whole set-up."""

    def locked(self: Path, target: object) -> Path:
        del self, target
        msg = "held by another process"
        raise PermissionError(msg)

    monkeypatch.setattr("pathlib.Path.replace", locked)
    monkeypatch.setattr(software_gl, "REPLACE_WAIT", 0)
    software_gl.write_dll(tmp_path / "libEGL.dll", b"dll")
    assert (tmp_path / "libEGL.dll").read_bytes() == b"dll"
    assert not list(tmp_path.glob("*.part"))


def test_the_es_loader_looks_for_the_angle_dlls_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On Windows the loader tries the DLL in the ANGLE folder first."""
    monkeypatch.setattr(gles.sys, "platform", "win32")
    monkeypatch.setenv(gles.ANGLE_VARIABLE, "angle")
    names = gles._names(gles.GLES_LIBRARIES, "libGLESv2.dll")  # ruff: ignore[private-member-access]
    assert names == (str(Path("angle") / "libGLESv2.dll"), "libGLESv2.dll")
    monkeypatch.delenv(gles.ANGLE_VARIABLE)
    assert gles._names(gles.EGL_LIBRARIES, "libEGL.dll") == ("libEGL.dll",)  # ruff: ignore[private-member-access]
    monkeypatch.setattr(gles.sys, "platform", "linux")
    assert gles._names(gles.EGL_LIBRARIES, "libEGL.dll") == gles.EGL_LIBRARIES  # ruff: ignore[private-member-access]
