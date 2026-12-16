from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from rapidata import __version__, _agent_hint
from rapidata._agent_hint import (
    AGENT_HINT,
    agent_hint,
    agent_trace_attributes,
    detected_coding_agent,
    installed_version,
    mark_skill_read,
    print_agent_hint,
)

SKILL = "---\nname: rapidata\ndescription: guide\n---\n# Rapidata\n"


def stamp_skill(content: str, version: str = __version__) -> str:
    """Stamp ``content`` the way the removed ``skill --install`` did."""
    field = f'metadata:\n  rapidata-sdk-version: "{version}"\n'
    return content.replace("\n---\n", f"\n{field}---\n", 1)


@pytest.fixture(autouse=True)
def sandbox(agent_sandbox: Path) -> Path:
    return agent_sandbox


def _agent(monkeypatch: pytest.MonkeyPatch, session: str | None = "s1") -> None:
    monkeypatch.setenv("CLAUDECODE", "1")
    if session:
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", session)
    else:
        monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)


def _install(
    base: Path, content: str, rel: str = ".claude/skills/rapidata/SKILL.md"
) -> Path:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    return target


def _after(monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    later = time.time() + seconds
    monkeypatch.setattr(_agent_hint.time, "time", lambda: later)


def test_not_detected_in_a_plain_shell():
    assert detected_coding_agent() is None
    assert agent_hint() is None


@pytest.mark.parametrize("var", _agent_hint._AGENT_ENV_VARS)
def test_detected_by_agent_env_var(monkeypatch: pytest.MonkeyPatch, var: str):
    monkeypatch.setenv(var, "1")
    assert agent_hint() == AGENT_HINT


@pytest.mark.parametrize("value", ["0", "1"])
def test_former_override_has_no_effect(monkeypatch: pytest.MonkeyPatch, value: str):
    monkeypatch.setenv("RAPIDATA_AGENT_HINT", value)
    assert agent_hint() is None
    _agent(monkeypatch)
    assert agent_hint() == AGENT_HINT


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, None),
        ({"CLAUDECODE": "1", "AI_AGENT": "claude-code/2"}, "claude-code"),
        ({"CURSOR_AGENT": "1"}, "cursor"),
        ({"CODEX_SANDBOX": "seatbelt"}, "codex"),
        ({"T3CODE_THREAD_ID": "t1"}, "t3code"),
        ({"CLAUDECODE": "1", "T3CODE_THREAD_ID": "t1"}, "claude-code"),
        ({"AI_AGENT": "something-new"}, "unknown"),
    ],
)
def test_detected_coding_agent_names_the_runtime(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, str], expected: str | None
):
    for var, value in env.items():
        monkeypatch.setenv(var, value)
    assert detected_coding_agent() == expected


def test_silent_once_this_session_read_the_guide(monkeypatch: pytest.MonkeyPatch):
    _agent(monkeypatch, "s1")
    mark_skill_read()
    assert agent_hint() is None


def test_a_new_session_on_the_same_machine_is_hinted_again(
    monkeypatch: pytest.MonkeyPatch,
):
    _agent(monkeypatch, "s1")
    mark_skill_read()
    _agent(monkeypatch, "s2")
    assert agent_hint() == AGENT_HINT


def test_codex_sessions_are_keyed_by_thread_id(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CODEX_THREAD_ID", "t1")
    mark_skill_read()
    assert agent_hint() is None
    monkeypatch.setenv("CODEX_THREAD_ID", "t2")
    assert agent_hint() == AGENT_HINT


def test_t3code_sessions_are_keyed_by_thread_id(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("T3CODE_THREAD_ID", "t1")
    mark_skill_read()
    assert agent_hint() is None
    monkeypatch.setenv("T3CODE_THREAD_ID", "t2")
    assert agent_hint() == AGENT_HINT


def test_read_without_a_session_id_expires(monkeypatch: pytest.MonkeyPatch):
    _agent(monkeypatch, session=None)
    mark_skill_read()
    assert agent_hint() is None
    _after(monkeypatch, _agent_hint.ANON_READ_TTL + 1)
    assert agent_hint() == AGENT_HINT


def test_read_is_kept_when_home_is_read_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    _agent(monkeypatch)
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("")
    monkeypatch.setattr(_agent_hint, "STATE_FILE", blocker / "agent-state.json")
    mark_skill_read()
    assert _agent_hint.FALLBACK_STATE_FILE.is_file()
    assert agent_hint() is None


def test_silent_while_running_the_skill_cli(monkeypatch: pytest.MonkeyPatch):
    _agent(monkeypatch)
    monkeypatch.setattr(sys, "orig_argv", ["python", "-m", "rapidata", "skill"])
    assert agent_hint() is None


def test_an_unrelated_agents_md_does_not_count_as_installed(
    monkeypatch: pytest.MonkeyPatch, sandbox: Path
):
    _agent(monkeypatch)
    _install(sandbox, "# Our repo conventions\n", "AGENTS.md")
    assert agent_hint() == AGENT_HINT


@pytest.mark.parametrize("where", ["project", "home"])
@pytest.mark.parametrize("version", [__version__, "3.0.0"])
def test_a_leftover_copy_asks_to_be_deleted(
    monkeypatch: pytest.MonkeyPatch, sandbox: Path, where: str, version: str
):
    _agent(monkeypatch)
    base = sandbox if where == "project" else Path.home()
    path = _install(base, stamp_skill(SKILL, version=version))
    mark_skill_read()
    hint = agent_hint()
    assert hint is not None and str(path) in hint and version in hint
    assert "Delete that file" in hint
    assert hint.endswith("python -m rapidata skill")


def test_an_unstamped_copy_does_not_count_as_installed(
    monkeypatch: pytest.MonkeyPatch, sandbox: Path
):
    _agent(monkeypatch)
    _install(sandbox, SKILL)
    assert agent_hint() == AGENT_HINT


def test_silent_while_running_the_console_script(monkeypatch: pytest.MonkeyPatch):
    _agent(monkeypatch)
    monkeypatch.setattr(sys, "orig_argv", ["python", "/venv/bin/rapidata", "skill"])
    monkeypatch.setattr(sys, "argv", ["/venv/bin/rapidata", "skill"])
    assert agent_hint() is None


def test_a_stamp_in_the_front_matter_is_read_as_the_version():
    assert installed_version(stamp_skill(SKILL, version="3.0.0")) == "3.0.0"


def test_a_stamp_in_the_body_is_not_read_as_the_version():
    assert installed_version(SKILL + '  rapidata-sdk-version: "1.0"\n') is None


def test_hint_needs_no_network(monkeypatch: pytest.MonkeyPatch, sandbox: Path):
    import socket

    def no_network(*args, **kwargs):
        raise AssertionError("the import hint must not touch the network")

    monkeypatch.setattr(socket, "create_connection", no_network)
    _agent(monkeypatch)
    _install(sandbox, stamp_skill(SKILL, version="3.0.0"))
    assert agent_hint() is not None


def test_import_prints_the_hint_to_stderr(tmp_path: Path):
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in (*_agent_hint._AGENT_ENV_VARS, *_agent_hint._SESSION_ENV_VARS)
    }
    env.update(CLAUDECODE="1", HOME=str(tmp_path), TMPDIR=str(tmp_path))
    result = subprocess.run(
        [sys.executable, "-c", "import rapidata"],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "python -m rapidata skill" in result.stderr
    assert result.stdout == ""


@pytest.fixture
def hint_not_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_agent_hint, "_hint_shown", False)


def test_no_trace_attributes_outside_an_agent():
    assert agent_trace_attributes() == {}


def test_a_guide_read_outside_a_detected_agent_is_reported(
    monkeypatch: pytest.MonkeyPatch,
):
    mark_skill_read("comparison")
    assert agent_trace_attributes() == {
        "agent.skill.read": False,
        "agent.skill.guides": "comparison",
    }
    _after(monkeypatch, 1)
    mark_skill_read()
    assert agent_trace_attributes() == {
        "agent.skill.read": True,
        "agent.skill.guides": "comparison,main",
    }
    _after(monkeypatch, _agent_hint.ANON_READ_TTL + 2)
    assert agent_trace_attributes() == {}


def test_system_attributes_report_a_guide_read_outside_a_detected_agent():
    from rapidata.rapidata_client.config.tracer import get_system_attributes

    mark_skill_read()
    attrs = get_system_attributes()
    assert attrs["agent.detected"] is False
    assert attrs["agent.skill.read"] is True
    assert "agent.name" not in attrs
    assert "agent.hint.shown" not in attrs


def test_trace_reports_whether_this_session_read_the_skill(
    monkeypatch: pytest.MonkeyPatch, hint_not_shown: None
):
    _agent(monkeypatch, "s1")
    assert agent_trace_attributes()["agent.skill.read"] is False
    mark_skill_read()
    assert agent_trace_attributes()["agent.skill.read"] is True
    _agent(monkeypatch, "s2")
    assert agent_trace_attributes()["agent.skill.read"] is False


def test_trace_lists_the_guides_this_session_read_in_order(
    monkeypatch: pytest.MonkeyPatch, hint_not_shown: None
):
    _agent(monkeypatch, "s1")
    assert "agent.skill.guides" not in agent_trace_attributes()
    mark_skill_read("comparison")
    _after(monkeypatch, 1)
    mark_skill_read()
    _after(monkeypatch, 2)
    mark_skill_read("comparison")
    attrs = agent_trace_attributes()
    assert attrs["agent.skill.guides"] == "comparison,main"
    assert attrs["agent.skill.read"] is True
    _agent(monkeypatch, "s2")
    assert "agent.skill.guides" not in agent_trace_attributes()


def test_guides_read_without_a_session_id_expire(
    monkeypatch: pytest.MonkeyPatch, hint_not_shown: None
):
    _agent(monkeypatch, None)
    mark_skill_read("settings")
    assert agent_trace_attributes()["agent.skill.guides"] == "settings"
    _after(monkeypatch, _agent_hint.ANON_READ_TTL + 1)
    assert "agent.skill.guides" not in agent_trace_attributes()


def test_trace_session_id_is_shared_within_an_agent_session(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("CODEX_THREAD_ID", "t1")
    first = agent_trace_attributes()["agent.session.id"]
    assert first == agent_trace_attributes()["agent.session.id"]
    assert "t1" not in str(first)
    monkeypatch.setenv("CODEX_THREAD_ID", "t2")
    assert agent_trace_attributes()["agent.session.id"] != first


def test_trace_has_no_session_id_when_the_runtime_exports_none(
    monkeypatch: pytest.MonkeyPatch,
):
    _agent(monkeypatch, session=None)
    assert "agent.session.id" not in agent_trace_attributes()


def test_trace_reports_the_installed_skill_version(
    monkeypatch: pytest.MonkeyPatch, sandbox: Path
):
    _agent(monkeypatch)
    assert "agent.skill.installed_version" not in agent_trace_attributes()
    _install(sandbox, stamp_skill(SKILL, version="3.0.0"))
    assert agent_trace_attributes()["agent.skill.installed_version"] == "3.0.0"


def test_trace_reports_whether_the_hint_was_printed(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    hint_not_shown: None,
):
    _agent(monkeypatch, "s1")
    mark_skill_read()
    print_agent_hint()
    assert capsys.readouterr().err == ""
    assert agent_trace_attributes()["agent.hint.shown"] is False
    _agent(monkeypatch, "s2")
    print_agent_hint()
    assert capsys.readouterr().err.strip() == AGENT_HINT
    assert agent_trace_attributes()["agent.hint.shown"] is True


def test_system_attributes_carry_the_agent_state(
    monkeypatch: pytest.MonkeyPatch, hint_not_shown: None
):
    from rapidata.rapidata_client.config.tracer import get_system_attributes

    _agent(monkeypatch, "s1")
    attrs = get_system_attributes()
    assert attrs["agent.name"] == "claude-code"
    assert attrs["agent.skill.read"] is False
    assert "agent.session.id" in attrs


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_writes_require_main_guide_in_current_session(monkeypatch, method):
    from unittest.mock import Mock
    from rapidata.api_client.api_client import ApiClient
    from rapidata.rapidata_client.api.rapidata_api_client import RapidataApiClient

    send = Mock()
    monkeypatch.setattr(ApiClient, "call_api", send)
    client = RapidataApiClient()
    url = "https://api.rapidata.ai/flow/ranking"
    client.call_api(method, url)
    send.assert_called_once()
    send.reset_mock()

    _agent(monkeypatch)
    client.call_api("GET", url)
    client.call_api("POST", "https://api.rapidata.ai/benchmark-view/query?page=1")
    assert send.call_count == 2
    send.reset_mock()

    def check_blocked():
        with pytest.raises(
            _agent_hint.RapidataAgentGuideRequired, match="python -m rapidata skill"
        ):
            client.call_api(method, url)
        send.assert_not_called()

    check_blocked()
    check_blocked()
    mark_skill_read("flows")
    check_blocked()
    mark_skill_read()
    client.call_api(method, url)
    client.call_api(method, url)
    assert send.call_count == 2
    send.reset_mock()
    _agent(monkeypatch, "s2")
    check_blocked()
