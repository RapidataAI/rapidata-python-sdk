"""Guides printed at the same moment by one agent session are all recorded."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from rapidata import _agent_hint
from rapidata._agent_hint import mark_skill_read, require_agent_guide

GUIDES = ["main", "comparison", "settings", "flows", "audiences", "ranking"]
MARK = "import sys; from rapidata._agent_hint import mark_skill_read; mark_skill_read(sys.argv[1])"


@pytest.fixture(autouse=True)
def sandbox(agent_sandbox: Path) -> Path:
    return agent_sandbox


def test_guides_printed_at_once_are_all_recorded(tmp_path: Path):
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in (*_agent_hint._AGENT_ENV_VARS, *_agent_hint._SESSION_ENV_VARS)
    }
    env.update(
        CLAUDECODE="1",
        CLAUDE_CODE_SESSION_ID="s1",
        HOME=str(tmp_path),
        TMPDIR=str(tmp_path),
    )
    processes = [
        subprocess.Popen([sys.executable, "-c", MARK, guide], env=env, cwd=tmp_path)
        for guide in GUIDES
    ]
    assert [process.wait() for process in processes] == [0] * len(GUIDES)

    state_dir = tmp_path / ".config" / "rapidata"
    state = json.loads((state_dir / "agent-state.json").read_text(encoding="utf-8"))
    session = "CLAUDE_CODE_SESSION_ID:s1"
    assert session in state["reads"]
    assert sorted(state["guides"][session]) == sorted(GUIDES)
    assert [path.name for path in state_dir.iterdir()] == ["agent-state.json"]
    assert not list(tmp_path.glob("rapidata-agent-state.json*"))


def test_a_lock_left_by_a_killed_process_does_not_block_the_guide(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s1")
    monkeypatch.setattr(_agent_hint, "_LOCK_WAIT", 0.05)
    lock = _agent_hint.FALLBACK_STATE_FILE.with_name(
        f"{_agent_hint.FALLBACK_STATE_FILE.name}.lock"
    )
    lock.write_text("")

    mark_skill_read()

    require_agent_guide()
    assert not lock.exists()


def test_a_failed_write_leaves_no_partial_file(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")

    def refuse(source, target):
        raise OSError("read-only file system")

    monkeypatch.setattr(_agent_hint.os, "replace", refuse)
    mark_skill_read()

    leftovers = [
        path
        for folder in (
            _agent_hint.STATE_FILE.parent,
            _agent_hint.FALLBACK_STATE_FILE.parent,
        )
        if folder.exists()
        for path in folder.iterdir()
        if "agent-state" in path.name or "tmp-state" in path.name
    ]
    assert leftovers == []
