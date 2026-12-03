# Copyright (c) 2026 Schunche
"""Finds textures by name through the resource packs in use."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from sch5n.client.render.image import load_rgba
from sch5n.client.resourcepacks import ResourceStack

if TYPE_CHECKING:
    from pathlib import Path

    import numpy as np

    from sch5n.client.resourcepacks import Source

LOGGER = logging.getLogger(__name__)

TEXTURES = "textures"
"""Folder of the textures, inside the game's assets and inside a pack."""


class TextureSource:
    """Textures by key, from the first pack that has them.

    A key is a path relative to the textures folder, without extension.
    """

    def __init__(self, stack: ResourceStack, prefix: str = TEXTURES) -> None:
        """Read textures from `prefix` inside every layer of `stack`."""
        self.stack = stack
        self.prefix = prefix
        self._pinned: dict[str, Source] = {}
        self._warned: set[str] = set()

    @classmethod
    def of(cls, source: TextureSource | Path) -> TextureSource:
        """Accept a texture source, or the folder of the game's textures.

        Returns:
            TextureSource: The source itself, or one reading the folder.

        """
        if isinstance(source, TextureSource):
            return source
        return cls(ResourceStack.plain(source), "")

    def _path(self, key: str, suffix: str = ".png") -> str:
        name = f"{key}{suffix}"
        return f"{self.prefix}/{name}" if self.prefix else name

    def exists(self, key: str) -> bool:
        """Whether any pack or the game has a texture.

        Returns:
            bool: Whether the texture exists.

        """
        return self.stack.exists(self._path(key))

    def read(self, key: str, suffix: str = ".png") -> bytes | None:
        """Read the file of a texture or of something next to it.

        Returns:
            bytes | None: The contents, if any layer has the file.

        """
        pinned = self._pinned.get(key)
        if pinned is not None:
            return pinned.read(self._path(key, suffix))
        return self.stack.read(self._path(key, suffix))

    def read_file(self, name: str) -> bytes:
        """Read a file of the textures folder by its whole name.

        Returns:
            bytes: The contents.

        Raises:
            FileNotFoundError: No pack and not the game has it.

        """
        data = self.stack.read(
            f"{self.prefix}/{name}" if self.prefix else name
        )
        if data is None:
            msg = f"No file {name!r} in the textures"
            raise FileNotFoundError(msg)
        return data

    def load(
        self,
        key: str,
        colorkey: tuple[int, int, int] | None = None,
        size: tuple[int, int] | None = None,
    ) -> np.ndarray:
        """Load a texture of any size.

        Returns:
            np.ndarray: RGBA pixels.

        Raises:
            FileNotFoundError: No pack and not the game has it.

        """
        data = self.read(key)
        if data is None:
            msg = f"No texture {key!r}"
            raise FileNotFoundError(msg)
        try:
            return load_rgba(data, colorkey, size)
        except Exception as error:
            origin = self.stack.origin(self._path(key)) or "the game"
            if origin == "the game":
                LOGGER.warning("Cannot decode %r from the game", key)
                raise
            self.stack.report(origin, self._path(key), error)
            # A broken picture in a pack: use the game's own.
            fallback = self.stack.base.read(self._path(key))
            if fallback is None:
                raise
            return load_rgba(fallback, colorkey, size)

    def frames(self, directory: str) -> list[str]:
        """List the numbered frames of an animation, in order.

        The frames all come from one pack, the first that has exactly the
        frames the game has: a different number would not fit what the
        game knows about the animation, like where its rig is.

        Returns:
            list[str]: Keys of the frames. Empty if there are none.

        """
        folder = self._path(directory, "")
        wanted = _numbered(self.stack.base.listdir(folder))
        for pack_id, layer in self.stack.layers:
            # The game's own layer is the one just listed.
            have = (
                wanted
                if layer is self.stack.base
                else _numbered(layer.listdir(folder))
            )
            if not have:
                continue
            if wanted and have != wanted:
                if directory not in self._warned:
                    self._warned.add(directory)
                    LOGGER.warning(
                        "%s: %s has %s frames, not %s; ignored",
                        pack_id or "game",
                        directory,
                        len(have),
                        len(wanted),
                    )
                continue
            keys = [f"{directory}/{stem}" for stem in have]
            for key in keys:
                self._pinned[key] = layer
            return keys
        return []


def _numbered(names: list[str]) -> list[str]:
    """Stems of PNG files with numeric names, in numeric order.

    Returns:
        list[str]: The stems, like `["0", "1", "10"]`.

    """
    stems = [name[:-4] for name in names if name.lower().endswith(".png")]
    return sorted((s for s in stems if s.isdigit()), key=int)
