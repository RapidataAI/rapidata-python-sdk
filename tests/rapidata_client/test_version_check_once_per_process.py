"""The latest release is read from GitHub once per process, not once per client.

GitHub answers 60 unauthenticated API requests an hour per address, so a process
that builds many clients used the allowance up for everything behind that address.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
import requests

import rapidata.rapidata_client.rapidata_client as client_module
from rapidata.rapidata_client.rapidata_client import RapidataClient


@pytest.fixture
def github(monkeypatch) -> MagicMock:
    cached = getattr(client_module, "_latest_release_version", None)
    if cached is not None:
        cached.cache_clear()
    monkeypatch.setattr(client_module, "mark_sdk_outdated", MagicMock())
    monkeypatch.setattr(client_module, "managed_print", MagicMock())
    get = MagicMock()
    monkeypatch.setattr(client_module.requests, "get", get)
    yield get
    if cached is not None:
        cached.cache_clear()


def _answer(status_code: int, tag: str = "v999.0.0") -> MagicMock:
    response = MagicMock(status_code=status_code)
    response.json.return_value = {"tag_name": tag}
    return response


def _build_clients(count: int) -> int:
    """Run the version check of ``count`` clients; return how many were told they are outdated."""
    for _ in range(count):
        RapidataClient._check_version(MagicMock())
    return client_module.mark_sdk_outdated.call_count  # type: ignore[attr-defined]


def test_later_clients_do_not_ask_github_again(github) -> None:
    github.return_value = _answer(200)

    assert _build_clients(3) == 3
    assert github.call_count == 1


def test_a_refused_check_is_not_repeated(github) -> None:
    github.return_value = _answer(403)

    assert _build_clients(3) == 0
    assert github.call_count == 1


def test_an_unreachable_github_is_asked_once_and_fails_no_client(github) -> None:
    github.side_effect = requests.ConnectionError("no route to host")

    assert _build_clients(3) == 0
    assert github.call_count == 1
