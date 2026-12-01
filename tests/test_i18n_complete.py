# Copyright (c) 2026 Schunche
"""Every `tr("...")` text in the source has a Hungarian translation."""

import ast
import re
from pathlib import Path

from sch5n.i18n import load_catalog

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
