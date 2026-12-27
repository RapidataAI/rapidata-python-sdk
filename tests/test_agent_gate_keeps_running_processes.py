"""A process that passed the guide gate is not cut off when the read marker goes away."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from rapidata import _agent_hint
from rapidata._agent_hint import (
    ANON_READ_TTL,
    RapidataAgentGuideRequired,
    mark_skill_read,
    require_agent_guide,
)


@pytest.fixture(autouse=True)
def sandbox(agent_sandbox: Path) -> Path:
    return agent_sandbox


def _start_a_new_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_agent_hint, "_gate_passed_for", None)


def _blocked() -> bool:
    try:
        require_agent_guide()
    except RapidataAgentGuideRequired:
        return True
    return False


def test_a_running_process_outlives_the_anonymous_marker(monkeypatch):
    monkeypatch.setenv("CURSOR_AGENT", "1")
    mark_skill_read()
    assert not _blocked()

    later = time.time() + ANON_READ_TTL + 1
    monkeypatch.setattr(_agent_hint.time, "time", lambda: later)

    assert not _blocked()
    _start_a_new_process(monkeypatch)
    assert _blocked()


def test_a_running_process_outlives_a_pruned_session_marker(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "training-run")
    mark_skill_read()
    assert not _blocked()

    _agent_hint.STATE_FILE.unlink()

    assert not _blocked()
    _start_a_new_process(monkeypatch)
    assert _blocked()


def test_a_process_that_never_passed_stays_blocked(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s1")
    assert _blocked()
    assert _blocked()

    mark_skill_read()
    assert not _blocked()


def test_another_session_in_the_same_process_is_checked_again(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s1")
    mark_skill_read()
    assert not _blocked()

    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s2")
    assert _blocked()

    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s1")
    assert not _blocked()
