# Copyright (c) 2026 Schunche
"""Telling the player when the game cannot start or stops by itself.

A player who starts the game from a shortcut sees no console, so a failure
is shown in a dialog (SDL's own, which needs no OpenGL), as well as logged.
"""

from __future__ import annotations

import contextlib
import os
import sys
from typing import NoReturn

import glfw
import moderngl
import pygame

from sch5n.client import software_gl
from sch5n.client.window import WindowError
from sch5n.i18n import tr
from sch5n.log.logger import LOGGER
from sch5n.utility.path import LATEST_LOG, user_dirs

GRAPHICS_ERRORS = (WindowError, moderngl.Error, glfw.GLFWError, pygame.error)
"""What a window or an OpenGL context that cannot be made raises."""
DETAIL_LIMIT = 600
"""Most characters of the error shown in the dialog."""
EXIT_CODE = 1


def describe_startup_failure(
    error: BaseException, failure: BaseException | None = None
) -> str:
    """Word why the game could not start, with what the player can try.

    `failure` is why the software OpenGL, tried on Windows after this
    error, could not be set up.

    Returns:
        str: A few lines.

    """
    if isinstance(error, GRAPHICS_ERRORS):
        explanation = tr(
            "The game needs a graphics driver with OpenGL 3.3 or newer, and "
            "could not get a window with one. Update the graphics driver. "
            "On an old or virtual machine, starting the game with the "
            "options --window sdl --gl es may work."
        )
        if software_gl.VARIABLE in os.environ:
            explanation += "\n\n" + tr(
                "The software renderer, started because the graphics driver "
                "did not work, could not open a window either. See "
                'GETTING_STARTED.md, section "Problems".'
            )
        elif failure is not None:
            explanation += "\n\n" + tr(
                "The game also tried a software renderer, which needs a "
                "one-time download, and could not set it up: {reason}. "
                "Check the internet connection and start the game again.",
                reason=failure,
            )
    else:
        explanation = tr("Something went wrong while starting the game.")
    return _with_details(explanation, error)


def describe_crash(error: BaseException) -> str:
    """Word why the game stopped by itself.

    Returns:
        str: A few lines.

    """
    explanation = tr(
        "The game ran into an error and has to close. It tried to save "
        "your world before closing."
    )
    return _with_details(explanation, error)


def _with_details(explanation: str, error: BaseException) -> str:
    """Add the error and where the log is to a sentence.

    Returns:
        str: The text for the dialog.

    """
    detail = f"{type(error).__name__}: {error}"[:DETAIL_LIMIT]
    where = tr("The log is in {folder}", folder=user_dirs().logs)
    if sys.platform == "android":
        # No file manager reaches the game's folder on a phone.
        return f"{explanation}\n\n{detail}\n\n{where}"
    attach = tr(
        "When you report this, attach {file} from there: it is the log of "
        "this start.",
        file=LATEST_LOG,
    )
    return f"{explanation}\n\n{detail}\n\n{where}\n{attach}"


def show_dialog(title: str, text: str) -> None:
    """Show a message in the window system's own dialog, if there is one.

    Nothing is shown (and nothing raised) without a screen to show it on.
    """
    try:
        pygame.display.init()
        pygame.display.message_box(
            title, text, message_type="error", buttons=(tr("Close"),)
        )
    except pygame.error, OSError, TypeError, AttributeError:
        LOGGER.debug("No dialog to show the failure in")


def _write_to_console(text: str) -> None:
    """Print a failure on stderr, if there is one."""
    if sys.stderr is None:
        return
    with contextlib.suppress(OSError, ValueError):
        sys.stderr.write(f"sch5n: {text}\n")


def startup_failed(
    error: BaseException,
    *,
    dialog: bool = True,
    failure: BaseException | None = None,
) -> NoReturn:
    """Report that the game could not start, and end it.

    `dialog` is off for a run that nobody watches (`--hidden`): a dialog
    would wait for a click for ever.

    Raises:
        SystemExit: Always.

    """
    LOGGER.error("The game could not start", exc_info=error)
    text = describe_startup_failure(error, failure)
    _write_to_console(text)
    if dialog:
        show_dialog(tr("sch5n could not start"), text)
    raise SystemExit(EXIT_CODE)


def crashed(error: BaseException, *, dialog: bool = True) -> NoReturn:
    """Report that the game stopped by itself, and end it.

    `dialog` is off for a run that nobody watches (`--hidden`).

    Raises:
        SystemExit: Always.

    """
    LOGGER.error("The game stopped on an error", exc_info=error)
    text = describe_crash(error)
    _write_to_console(text)
    if dialog:
        show_dialog(tr("sch5n stopped"), text)
    raise SystemExit(EXIT_CODE)
