# Copyright (c) 2026 Schunche
"""What items tell players holds together: the checks of `text_audit`."""

from __future__ import annotations

import pytest

from tests import text_audit

CHECKS = ("missing", "hygiene", "ore", "cooking", "drops", "numbers")
GRADED = ("wooden_",)
"""Items that say "slowly" where the rest of their kind do not."""


@pytest.fixture(scope="module")
def content() -> text_audit.Content:
    """Load the game data.

    Returns:
        Content: Everything in the data directory.

    """
    return text_audit.load()


@pytest.mark.parametrize("check", CHECKS)
def test_the_audit_finds_nothing(
    content: text_audit.Content, check: str
) -> None:
    """No slip, wrong claim or unstable number is left in the item texts."""
    assert text_audit.CHECKS[check](content) == []


def test_like_items_read_and_measure_alike(
    content: text_audit.Content,
) -> None:
    """Tools and armor of one kind have the same description and stats.

    Only the wooden tools, the first of their kind, say "slowly". Buckets
    and potions are not a kind that is measured alike.
    """
    odd = [
        f"{subject}: {message}"
        for _, subject, message in text_audit.siblings(content)
        if not subject.startswith(GRADED)
        and any(
            subject.endswith(f"_{kind}")
            for kind in text_audit.SAME_DESCRIPTION
        )
    ]
    assert odd == []


def test_the_hungarian_of_the_items_is_whole(
    content: text_audit.Content,
) -> None:
    """Every name, description and trait has Hungarian, and none is stale."""
    assert text_audit.hungarian(content) == []
    assert text_audit.stale_hungarian(content) == []
