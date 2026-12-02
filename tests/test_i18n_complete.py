# Copyright (c) 2026 Schunche
"""Every `tr("...")` text in the source has a Hungarian translation."""

import ast
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from sch5n.i18n import load_catalog

if TYPE_CHECKING:
    from collections.abc import Iterator

SRC = Path(__file__).parent.parent / "src" / "sch5n"
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _is_literal_call(node: ast.AST) -> bool:
    """Whether `node` is `tr("...", ...)` with a plain string.

    Returns:
        bool: True for such a call.

    """
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "tr"
        and bool(node.args)
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    )


def _literals() -> dict[str, str]:
    found: dict[str, str] = {}
    for file in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and _is_literal_call(node):
                first = node.args[0]
                assert isinstance(first, ast.Constant)
                found[str(first.value)] = f"{file.name}:{node.lineno}"
    return found


def _root_names(node: ast.AST) -> list[str]:
    """Find the constants a `tr` argument is looked up in.

    Returns:
        list[str]: `[NAME]` for `NAME`, `NAME[key]` and `NAME.get(key)`, and
        the names of both branches of `a if c else b`; empty otherwise.

    """
    while True:
        if isinstance(node, ast.Subscript):
            node = node.value
        elif isinstance(node, ast.Call) and isinstance(
            node.func, ast.Attribute
        ):
            node = node.func.value
        elif isinstance(node, ast.IfExp):
            return [*_root_names(node.body), *_root_names(node.orelse)]
        else:
            return [node.id] if isinstance(node, ast.Name) else []


def _texts(node: ast.AST) -> Iterator[str]:
    """List the strings of a constant's value (a string, a dict's values).

    Yields:
        str: Each text.

    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.Dict):
        for value in node.values:
            yield from _texts(value)
    elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        for item in node.elts:
            yield from _texts(item)


def _named_texts() -> dict[str, str]:
    """Collect the texts of module constants that are passed to `tr`.

    Returns:
        dict[str, str]: Each text and the file and constant it is in.

    """
    found: dict[str, str] = {}
    for file in SRC.rglob("*.py"):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        constants = {
            node.targets[0].id: node.value
            for node in tree.body
            if isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name)
        }
        used = {
            name
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "tr"
            and node.args
            for name in _root_names(node.args[0])
        }
        for name in used & constants.keys():
            for text in _texts(constants[name]):
                found[text] = f"{file.name}:{name}"
    return found


def test_every_named_text_is_translated() -> None:
    """Texts kept in a constant and given to `tr` later are translated."""
    catalog = load_catalog("hu")
    missing = {
        text: where
        for text, where in _named_texts().items()
        if text not in catalog
    }
    assert _named_texts()
    assert not missing


def test_every_literal_is_translated() -> None:
    """Each text passed to `tr` is in the Hungarian catalog."""
    catalog = load_catalog("hu")
    missing = {
        text: where
        for text, where in _literals().items()
        if text not in catalog
    }
    assert not missing


def test_placeholders_match() -> None:
    """A translation keeps the placeholders of its English text."""
    bad = [
        key
        for key, value in load_catalog("hu").items()
        if set(PLACEHOLDER.findall(key)) != set(PLACEHOLDER.findall(value))
    ]
    assert not bad


def test_no_text_is_in_two_catalog_files() -> None:
    """A text lives in one file, so a later file cannot override it."""
    owners: dict[str, list[str]] = {}
    for file in sorted(
        (SRC.parent.parent / "data" / "lang" / "hu").glob("*.json")
    ):
        for text in json.loads(file.read_text(encoding="utf-8")):
            owners.setdefault(text, []).append(file.name)
    assert not {text: n for text, n in owners.items() if len(n) > 1}
