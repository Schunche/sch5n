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
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
"""The app folder on the device, holding the game."""


CRASH_FILE = APP_DIR / "native-crash.txt"
"""Where a crash in native code leaves a stack of where Python was."""


def watch_native_crashes() -> None:
    """Have a native crash write where Python was, and show the last one.

    python-for-android's stderr goes to the log but is no real file, which
    faulthandler needs, so it writes to `CRASH_FILE`, and the next start
    copies that into the log.
    """
    if CRASH_FILE.is_file() and CRASH_FILE.stat().st_size:
        sys.stderr.write("sch5n: the last run crashed in native code:\n")
        sys.stderr.write(CRASH_FILE.read_text(errors="replace"))
    crash_log = CRASH_FILE.open("w")  # Open while the game runs.
    faulthandler.enable(crash_log, all_threads=True)


def run() -> None:
    """Start the game client.

    Its output goes to the Android log (tag `python`). A crash in Python
    prints the whole traceback there, and one in native code a stack of
    where Python was, so the log shows what went wrong.
    """
    sys.stderr.write(f"sch5n: starting from {APP_DIR}, Python {sys.version}\n")
    watch_native_crashes()
    # python-for-android puts only "." on the path; an absolute path keeps
    # imports working whatever the working directory.
    if str(APP_DIR) not in sys.path:
        sys.path.insert(0, str(APP_DIR))
    try:
        importlib.import_module("sch5n.__main__").main([])
    except BaseException:
        traceback.print_exc()
        sys.stderr.flush()
        raise


if __name__ == "__main__":
    run()
