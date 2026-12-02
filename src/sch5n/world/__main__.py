# Copyright (c) 2026 Schunche
"""Generate a world and save it as a map."""

from __future__ import annotations

import argparse
import secrets
from typing import TYPE_CHECKING

from sch5n.game.config import load_model
from sch5n.game.content import BlockRegistry, BlocksFile
from sch5n.log.logger import LOGGER
from sch5n.log.logger import init as init_logging
from sch5n.utility import path
from sch5n.world.generator import WorldSpec, generate
from sch5n.world.io import DEFAULT_MAP, is_protected, save_tilemap

if TYPE_CHECKING:
    from collections.abc import Sequence


def _size(text: str) -> int:
    """Read a size in tiles for the command line.

    Returns:
        int: The size, at least 1.

    Raises:
        argparse.ArgumentTypeError: It is not a whole number above 0.

    """
    try:
        size = int(text)
    except ValueError:
        size = 0
    if size < 1:
        msg = f"{text!r} is not a size (a whole number above 0)"
        raise argparse.ArgumentTypeError(msg)
    return size


def main(argv: Sequence[str] | None = None) -> None:
    """Generate a map file."""
    defaults = WorldSpec()
    parser = argparse.ArgumentParser(
        prog="sch5n generate",
        description="Generate a world and save it as a map, to look at or "
        "edit with `view`, or to start new worlds from.",
    )
    parser.add_argument(
        "name",
        nargs="?",
        default="procedural",
        help="name of the map, saved in the maps folder (default: procedural)",
    )
    parser.add_argument(
        "--seed", type=int, default=None, help="default: a random one"
    )
    parser.add_argument(
        "--width",
        type=_size,
        default=defaults.right,
        help=f"columns (default: {defaults.right})",
    )
    parser.add_argument(
        "--height",
        type=_size,
        default=defaults.bottom,
        help=f"rows (default: {defaults.bottom})",
    )
    developing = path.is_developing()
    if developing:
        parser.add_argument(
            "--overwrite-default",
            action="store_true",
            help=(
                "developers: allow replacing the protected default map, "
                f"{DEFAULT_MAP}"
            ),
        )
    parser.set_defaults(overwrite_default=False)
    args = parser.parse_args(argv)

    target = path.MAPS_DIR / f"{args.name}.json"
    if is_protected(target) and not args.overwrite_default:
        hint = " Or add --overwrite-default." if developing else ""
        parser.error(
            f"{DEFAULT_MAP} is the default map and is protected. Pick another "
            f"name.{hint}"
        )

    init_logging()
    seed = args.seed if args.seed is not None else secrets.randbelow(2**32)
    blocks = BlockRegistry(
        load_model(BlocksFile, path.DATA_DIR / "blocks.json")
    )
    tilemap = generate(
        blocks, WorldSpec(right=args.width, bottom=args.height), seed
    )

    save_tilemap(target, tilemap)
    LOGGER.info(
        "Saved %s tiles to %s. Look at it with `sch5n view --map %s`.",
        len(tilemap),
        target,
        args.name,
    )


if __name__ == "__main__":
    main()
