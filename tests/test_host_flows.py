# Copyright (c) 2026 Schunche
"""Typing an address, opening to LAN and the Steam fallbacks."""

from __future__ import annotations

import socket
from typing import TYPE_CHECKING

import pytest

from sch5n.i18n import set_language
from sch5n.net.client import DEFAULT_PORT, parse_address
from sch5n.net.notices import describe_connect_error

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture(params=["en", "hu"])
def language(request: pytest.FixtureRequest) -> Iterator[str]:
    """Run a test in English and in Hungarian.

    Yields:
        str: The language code.

    """
    set_language(request.param)
    yield request.param
    set_language("en")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("example.org", ("example.org", DEFAULT_PORT)),
        ("example.org:", ("example.org", DEFAULT_PORT)),
        (" host :5 ", ("host", 5)),
        ("[::1]", ("::1", DEFAULT_PORT)),
        ("[::1]:", ("::1", DEFAULT_PORT)),
        ("[fe80::1%eth0]:6", ("fe80::1%eth0", 6)),
        ("::1", ("::1", DEFAULT_PORT)),
        ("10.0.0.2:65535", ("10.0.0.2", 65535)),
    ],
)
def test_addresses_that_work(text: str, expected: tuple[str, int]) -> None:
    """Hostnames, IPv4 and IPv6 are read, with or without a port."""
    assert parse_address(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "[::1",
        "[::1]x",
        "[]:5",
        "a:b:c",
        "fe80:::1:5",
        "http://example.org",
        "host:65536",
        "host:0",
        "host:²",
        "host:١٢",
    ],
)
def test_addresses_that_say_what_is_wrong(text: str, language: str) -> None:
    """Bad input gets a sentence in the language in use, no Python error."""
    with pytest.raises(ValueError, match=r".") as caught:
        parse_address(text)
    message = str(caught.value)
    assert "literal" not in message
    assert "{" not in message
    english = ("is not a port", "missing a closing", "Put an IPv6", "Type ")
    assert any(word in message for word in english) == (language == "en")


def test_a_port_error_names_the_range(language: str) -> None:
    """A port out of range tells what is allowed."""
    with pytest.raises(ValueError, match=r"65535") as caught:
        parse_address("host:70000")
    expected = "use 1 to 65535" if language == "en" else "nem érvényes port"
    assert expected in str(caught.value)


def test_a_silent_server_hints_at_the_firewall(language: str) -> None:
    """A connection that never answers mentions the firewall."""
    text = describe_connect_error(TimeoutError(), "pc", 1)
    assert ("firewall" if language == "en" else "tűzfal") in text


def test_a_name_that_is_not_found_is_said(language: str) -> None:
    """An unknown host is named, with what to do."""
    text = describe_connect_error(socket.gaierror(), "nowhere", 1)
    assert "nowhere" in text
    assert ("Check" if language == "en" else "Ellenőrizd") in text
