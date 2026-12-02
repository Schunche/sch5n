# Copyright (c) 2026 Schunche
"""A software OpenGL for Windows machines that have no graphics driver.

A virtual machine (or a remote desktop session) often offers nothing better
than Microsoft's OpenGL 1.1, and the game cannot start on that. Windows
itself still has a software renderer for Direct3D (WARP), and ANGLE, the
library browsers use, turns OpenGL ES calls into Direct3D ones. So when no
window with OpenGL 3.3 can be opened, the game fetches ANGLE once (three
DLLs, about 9 MB, kept in the data folder), and starts again with SDL and
OpenGL ES, which ANGLE provides.

The DLLs come from a pinned release of the `kivy-deps.angle` package on PyPI
(MIT licence, a ZIP file) and are only used when their SHA-256 matches.
"""

from __future__ import annotations

import hashlib
import io
import os
import platform
import shutil
import subprocess  # ruff: ignore[suspicious-subprocess-import]
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING
lazy import ctypes
lazy import urllib.request

from sch5n.client.window import BACKEND_VARIABLE, GL_VARIABLE
from sch5n.log.logger import LOGGER
from sch5n.utility.path import user_dirs

if TYPE_CHECKING:
    from collections.abc import (
        Callable,
        Mapping,
        MutableMapping,
        Sequence,
    )

VARIABLE = "SCH5N_ANGLE"
"""Set, to the folder of the DLLs, in the game started with ANGLE."""
WHEEL_URL = (
    "https://files.pythonhosted.org/packages/82/7e/"
    "d887c8f00289a808f847f0890223da9a54eed21cad90d0cc2424ecefd34d/"
    "kivy_deps_angle-0.5.0-cp314-cp314-win_amd64.whl"
)
"""The release to take the DLLs from (the DLLs are the same for every
Python version in the 0.5.0 wheels)."""
WHEEL_SHA256 = (
    "baaa35e153f053e23ef3de8c6f96e3aa6a59ea74d9d9b0bd104b7cb534f03f15"
)
WHEEL_FOLDER = "kivy_deps_angle-0.5.0.data/data/share/angle/bin/"
FILES = ("libEGL.dll", "libGLESv2.dll", "d3dcompiler_47.dll")
MARKER = "wheel.sha256"
"""Written last: its content is the hash of the wheel the DLLs came from."""
TIMEOUT = 60
"""Seconds to wait for the network."""
REPLACE_TRIES = 4
"""Times a new DLL is renamed before it is written directly."""
REPLACE_WAIT = 0.25
"""Seconds to wait after the first failed rename, more after each."""
CURL_TIMEOUT = 180
"""Seconds `curl` and PowerShell may take for the whole file."""
MACHINES = ("amd64", "x86_64")
"""The processors the DLLs are built for."""
ARGUMENT_OPTIONS = ("--window", "--gl")
"""The options that choose the window system and the kind of OpenGL."""


class SoftwareGLError(Exception):
    """The software OpenGL could not be fetched or used."""


def supported(system: str | None = None, machine: str | None = None) -> bool:
    """Tell whether this computer can use the software OpenGL.

    Returns:
        bool: Windows on a 64-bit Intel or AMD processor.

    """
    system = sys.platform if system is None else system
    machine = platform.machine() if machine is None else machine
    return system == "win32" and machine.lower() in MACHINES


def folder() -> Path:
    """Locate where the DLLs are kept.

    Returns:
        Path: A folder in the data directory.

    """
    return user_dirs().data / "angle"


def ready(target: Path) -> bool:
    """Tell whether `target` holds the DLLs of the pinned release.

    Returns:
        bool: Every DLL is there, and the marker names the right wheel.

    """
    try:
        marked = (target / MARKER).read_text(encoding="ascii").strip()
    except OSError, ValueError:
        return False
    return marked == WHEEL_SHA256 and all(
        (target / n).is_file() for n in FILES
    )


def _with_urllib(url: str) -> bytes:
    """Read a file from the net with Python's own HTTPS.

    Returns:
        bytes: Its content.

    """
    with urllib.request.urlopen(url, timeout=TIMEOUT) as response:  # ruff: ignore[suspicious-url-open-usage]
        return response.read()


def _with_curl(url: str) -> bytes:
    """Read a file with `curl`, which Windows 10 and 11 ship.

    It uses the system's own certificates and proxy settings, which Python's
    HTTPS may not.

    Returns:
        bytes: Its content.

    Raises:
        OSError: There is no `curl`, or it failed.

    """
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if curl is None:
        msg = "curl is not installed"
        raise OSError(msg)
    command = [curl, "--location", "--fail", "--silent", "--show-error"]
    if sys.platform == "win32":
        # Schannel fails when it cannot reach the revocation servers.
        command.append("--ssl-no-revoke")
    command += ["--max-time", str(CURL_TIMEOUT), url]
    done = subprocess.run(command, capture_output=True, check=False)  # ruff: ignore[subprocess-without-shell-equals-true]
    if done.returncode:
        detail = done.stderr.decode("utf-8", "replace").strip()
        msg = f"curl ended with {done.returncode}: {detail}"
        raise OSError(msg)
    return done.stdout


def _with_powershell(url: str) -> bytes:
    """Read a file with PowerShell's `Invoke-WebRequest`.

    Returns:
        bytes: Its content.

    Raises:
        OSError: There is no PowerShell, or it failed.

    """
    shell = shutil.which("powershell.exe") or shutil.which("pwsh")
    if shell is None:
        msg = "PowerShell is not installed"
        raise OSError(msg)
    with tempfile.TemporaryDirectory() as folder:
        saved = Path(folder) / "download"
        script = (
            "$ProgressPreference='SilentlyContinue';"
            "Invoke-WebRequest -UseBasicParsing -Uri $args[0] "
            "-OutFile $args[1]"
        )
        command = [shell, "-NoProfile", "-Command", script, url, str(saved)]
        done = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
            command, capture_output=True, check=False, timeout=CURL_TIMEOUT
        )
        if done.returncode:
            detail = done.stderr.decode("utf-8", "replace").strip()
            msg = f"PowerShell ended with {done.returncode}: {detail}"
            raise OSError(msg)
        return saved.read_bytes()


METHODS: tuple[tuple[str, Callable[[str], bytes]], ...] = (
    ("curl", _with_curl),
    ("PowerShell", _with_powershell),
    ("Python", _with_urllib),
)
"""Ways to read a file from the net, tried in this order: a network that
breaks one (a proxy, a certificate store) often leaves another working.
Windows' own tools come first: they fetch a missing root certificate by
themselves, which Python's HTTPS does not (a fresh virtual machine fails
with "unable to get local issuer certificate")."""


def read_url(url: str) -> bytes:
    """Read a file from the net, by the first of `METHODS` that works.

    Returns:
        bytes: Its content.

    Raises:
        OSError: Every way failed; the message says how each did.

    """
    failures: list[str] = []
    for name, method in METHODS:
        try:
            return method(url)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            LOGGER.warning("Downloading with %s failed: %s", name, error)
            failures.append(f"{name}: {type(error).__name__}: {error}")
    msg = "; ".join(failures)
    raise OSError(msg)


def fetch(
    target: Path,
    download: Callable[[str], bytes] = read_url,
) -> None:
    """Put the DLLs in `target`, unless they are there.

    Raises:
        SoftwareGLError: The download failed, or its content is not the
            pinned release.

    """
    if ready(target):
        return
    LOGGER.info("Fetching the software OpenGL from %s", WHEEL_URL)
    try:
        wheel = download(WHEEL_URL)
    except (OSError, ValueError) as error:
        msg = f"Could not download the software OpenGL ({error})"
        raise SoftwareGLError(msg) from error
    found = hashlib.sha256(wheel).hexdigest()
    if found != WHEEL_SHA256:
        msg = (
            "The download of the software OpenGL is not the expected file "
            f"({len(wheel)} bytes, SHA-256 {found[:16]}, expected "
            f"{WHEEL_SHA256[:16]})"
        )
        raise SoftwareGLError(msg)
    try:
        _unpack(wheel, target)
    except (OSError, KeyError, zipfile.BadZipFile) as error:
        msg = f"Could not unpack the software OpenGL: {error}"
        raise SoftwareGLError(msg) from error


def _unpack(wheel: bytes, target: Path) -> None:
    """Write the DLLs of a wheel into `target`, the marker last."""
    with zipfile.ZipFile(io.BytesIO(wheel)) as archive:
        contents = {n: archive.read(WHEEL_FOLDER + n) for n in FILES}
    target.mkdir(parents=True, exist_ok=True)
    # Without the marker the folder counts as unfinished.
    (target / MARKER).unlink(missing_ok=True)
    for name, content in contents.items():
        write_dll(target / name, content)
    (target / MARKER).write_text(WHEEL_SHA256, encoding="ascii")


def write_dll(path: Path, content: bytes) -> None:
    """Write a DLL, through a temporary name when the system allows.

    A virus scanner may hold a new file for a moment, so the rename is tried
    a few times and then given up for a plain write.
    """
    part = path.with_name(path.name + ".part")
    part.write_bytes(content)
    for attempt in range(REPLACE_TRIES):
        try:
            part.replace(path)
        except OSError:
            time.sleep(REPLACE_WAIT * (attempt + 1))
        else:
            return
    path.write_bytes(content)
    part.unlink(missing_ok=True)


def enter(environ: MutableMapping[str, str] | None = None) -> bool:
    """Let this process find the DLLs, if it was started to use them.

    Windows looks for a DLL by name in its own folders first, then in the
    folder given to `SetDllDirectoryW`, so this must run before the first
    window opens.

    Returns:
        bool: It is the game started with ANGLE.

    """
    environ = os.environ if environ is None else environ
    given = environ.get(VARIABLE)
    if not given:
        return False
    where = Path(given)
    environ["PATH"] = f"{where}{os.pathsep}{environ.get("PATH", "")}"
    try:
        ctypes.CDLL("kernel32").SetDllDirectoryW(str(where))
    except AttributeError, OSError:
        LOGGER.warning("Could not add %s to the DLL search path", where)
    return True


def without_window_options(arguments: Sequence[str]) -> list[str]:
    """Drop the options that choose the window system and kind of OpenGL.

    Returns:
        list[str]: `arguments` without them, in `--window sdl` and
            `--window=sdl` form.

    """
    kept: list[str] = []
    skip = False
    for argument in arguments:
        if skip:
            skip = False
        elif argument in ARGUMENT_OPTIONS:
            skip = True
        elif not argument.startswith(tuple(f"{o}=" for o in ARGUMENT_OPTIONS)):
            kept.append(argument)
    return kept


def retry(  # ruff: ignore[too-many-arguments]
    arguments: Sequence[str],
    *,
    program: str = "client",
    environ: Mapping[str, str] | None = None,
    target: Path | None = None,
    run: Callable[..., int] = subprocess.call,
    download: Callable[[str], bytes] = read_url,
) -> int | None:
    """Start the game again with the software OpenGL.

    `arguments` are those of `program` (`client` or `view`), as typed.

    Returns:
        int | None: The exit code of the game started again; `None` when it
            is not possible here (another system, or the game already is
            the one started with ANGLE).

    """
    environ = dict(os.environ if environ is None else environ)
    if not supported() or environ.get(VARIABLE):
        return None
    target = folder() if target is None else target
    if not ready(target):
        sys.stderr.write(
            "sch5n: no graphics driver with OpenGL 3.3 was found. Fetching "
            "a software renderer (once, about 9 MB)...\n"
        )
    fetch(target, download)
    environ[VARIABLE] = str(target)
    environ[BACKEND_VARIABLE] = "sdl"
    environ[GL_VARIABLE] = "es"
    command = [
        sys.executable,
        "-m",
        "sch5n",
        program,
        *without_window_options(arguments),
    ]
    LOGGER.warning("Starting again with the software OpenGL: %s", command)
    return run(command, env=environ)
