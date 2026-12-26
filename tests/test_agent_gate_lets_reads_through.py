"""The guide gate stops writes; requests that only read pass, whatever their HTTP method."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest

from rapidata import _agent_hint
from rapidata.api_client.api_client import ApiClient
from rapidata.rapidata_client.api.rapidata_api_client import RapidataApiClient

HOST = "https://api.rapidata.ai"


@pytest.fixture(autouse=True)
def sandbox(agent_sandbox: Path) -> Path:
    return agent_sandbox


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> Mock:
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s1")
    send = Mock()
    monkeypatch.setattr(ApiClient, "call_api", send)
    return send


@pytest.mark.parametrize(
    "path",
    [
        "/pipeline/pip_1abc/preliminary-download",
        "/benchmark-view/query",
        "/benchmark-view/query?page=1",
    ],
)
def test_a_post_that_only_reads_is_sent_before_the_guide_was_read(sent: Mock, path):
    RapidataApiClient().call_api("POST", HOST + path)

    sent.assert_called_once()


@pytest.mark.parametrize(
    "method, path",
    [
        ("POST", "/job"),
        ("POST", "/pipeline/pip_1abc/preliminary-download/extra"),
        ("POST", "/job/job_1abc/pipeline/pip_1abc/preliminary-download"),
        ("DELETE", "/pipeline/pip_1abc/preliminary-download"),
        ("PUT", "/benchmark-view/query"),
    ],
)
def test_every_other_write_still_waits_for_the_guide(sent: Mock, method, path):
    with pytest.raises(_agent_hint.RapidataAgentGuideRequired):
        RapidataApiClient().call_api(method, HOST + path)

    sent.assert_not_called()
