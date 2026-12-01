# Copyright (c) 2026 Schunche
"""Entry point of the Android app: python-for-android runs this file.

It starts the game like `sch5n` without arguments does on a desktop. On
Android the window opens with SDL and OpenGL ES by itself.

`sch5n`, `assets` and `data` sit next to this file in the APK; the
`p4a_hook.py` build hook puts them there.
"""

import faulthandler
import importlib
import sys
import traceback
import types
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
"""The app folder on the device, holding the game."""


CRASH_FILE = APP_DIR / "native-crash.txt"
"""Where a crash in native code leaves a stack of where Python was."""
REPORT_LIMIT = 4000
"""Most characters of a crash shown on screen: the end, where the cause
is."""
COPY = "Copy and close"


def show_crash(title: str, text: str) -> None:
    """Show a crash in a dialog, with a button that copies it.

    A phone shows no log, so this is how a player can pass a crash on. It
    is Android's own dialog (through SDL), which needs no OpenGL. Nothing
    is shown if even that fails.
    """
    sys.stderr.write(f"sch5n: {title}\n{text}\n")
    shown = text[-REPORT_LIMIT:]
    try:
        pygame = importlib.import_module("pygame")
        pygame.display.init()
        pressed = pygame.display.message_box(
            title,
            f"{shown}\n\nCopy this and send it to the developer.",
            message_type="error",
            buttons=(COPY, "Close"),
            return_button=0,
            escape_button=1,
        )
        if pressed == 0:
            pygame.scrap.put_text(f"{title}\n{shown}")
    except Exception:  # ruff: ignore[blind-except] - the report is a bonus.
        traceback.print_exc()


def watch_native_crashes() -> None:
    """Have a native crash write where Python was, and show the last one.

    python-for-android's stderr goes to the log but is no real file, which
    faulthandler needs, so it writes to `CRASH_FILE`. A native crash
    cannot show anything itself, so the next start shows it.
    """
    if CRASH_FILE.is_file() and CRASH_FILE.stat().st_size:
        show_crash(
            "sch5n crashed last time",
            CRASH_FILE.read_text(errors="replace"),
        )
    crash_log = CRASH_FILE.open("w")  # Open while the game runs.
    faulthandler.enable(crash_log, all_threads=True)


def android_library_name(name: str) -> str | None:
    """Name a library the way Android's loader finds it.

    Returns:
        str | None: `libname.so` for `name`, or `name` if it is a file name
        already; `None` for an empty name.

    """
    if not name:
        return None
    return name if name.endswith(".so") else f"lib{name}.so"


def provide_ctypes_util() -> None:
    """Make `ctypes.util` importable, as libraries expect.

    python-for-android's `ctypes.util` needs its own `android` package,
    which this app does not ship, so importing it fails, and with it
    everything that imports it (ifaddr, used by zeroconf and LAN
    discovery). A stand-in names libraries the way Android's loader finds
    them: `c` is `libc.so`.
    """
    try:
        importlib.import_module("ctypes.util")
    except ImportError:
        util = types.ModuleType("ctypes.util")
        util.find_library = android_library_name  # type: ignore[attr-defined]
        sys.modules["ctypes.util"] = util
        sys.modules["ctypes"].util = util  # type: ignore[attr-defined]


def run() -> None:
    """Start the game client.

    Its output goes to the Android log (tag `python`). A crash in Python
    shows its traceback in a dialog, and one in native code a stack of
    where Python was on the next start, so a player can copy either.

    Raises:
        SystemExit: When the game asks to quit.

    """
    sys.stderr.write(f"sch5n: starting from {APP_DIR}, Python {sys.version}\n")
    watch_native_crashes()
    provide_ctypes_util()
    # python-for-android puts only "." on the path; an absolute path keeps
    # imports working whatever the working directory.
    if str(APP_DIR) not in sys.path:
        sys.path.insert(0, str(APP_DIR))
    try:
        importlib.import_module("sch5n.__main__").main([])
    except SystemExit:
        raise
    except BaseException:
        show_crash("sch5n crashed", traceback.format_exc())
        sys.stderr.flush()
        raise


if __name__ == "__main__":
    run()
