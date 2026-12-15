from __future__ import annotations

import os
from pathlib import Path

import pytest

from rapidata import __main__ as cli
from rapidata import _agent_hint, _skill_capabilities


@pytest.fixture(autouse=True)
def sandbox(agent_sandbox: Path) -> Path:
    return agent_sandbox


def test_skill_prints_the_bundled_guide(capsys: pytest.CaptureFixture[str]):
    assert cli.main(["skill"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("---\nname: rapidata\n")
    assert "python -m rapidata skill <guide>" in out


@pytest.mark.parametrize("guide", [g for g in cli.SKILL_GUIDES if g != "main"])
def test_skill_prints_each_companion_guide(
    guide: str, capsys: pytest.CaptureFixture[str]
):
    assert cli.main(["skill", guide]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# ")
    assert "<!--" not in out


def test_every_bundled_guide_is_printable():
    from importlib import resources

    bundled = {
        f.name
        for f in resources.files("rapidata").joinpath("_skill").iterdir()
        if f.name.endswith(".md")
    }
    assert bundled == set(cli.SKILL_GUIDES.values())


def test_main_guide_names_every_guide():
    main = cli.bundled_skill()
    for guide, file in cli.SKILL_GUIDES.items():
        if guide != "main" and file == f"{guide}.md":
            assert f"`{guide}`" in main, guide


def test_main_guide_states_the_task_design_rules_first():
    head = cli.bundled_skill().encode()[:2048].decode(errors="ignore")
    for rule in (
        "10 or more",
        "under 80 characters",
        "under 150 characters",
        "15 at most",
        "`min_responses_per_matchup` at 5 or more",
        "one guide per command",
        "Full index below",
    ):
        assert rule in head, rule


def test_main_guide_does_not_touch_the_network(monkeypatch: pytest.MonkeyPatch):
    import socket

    def no_network(*args, **kwargs):
        raise AssertionError("`rapidata skill` must not touch the network")

    monkeypatch.setattr(socket, "create_connection", no_network)
    assert cli.main(["skill"]) == 0


def test_skill_survives_a_closed_pipe(tmp_path: Path):
    import subprocess
    import sys

    result = subprocess.run(
        f'"{sys.executable}" -m rapidata skill | head -1',
        shell=True,
        cwd=tmp_path,
        env={**os.environ, "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert result.stdout == "---\n"
    assert "BrokenPipeError" not in result.stderr


@pytest.mark.parametrize("guide", ["main", "settings"])
def test_skill_prints_through_a_legacy_code_page(guide: str, tmp_path: Path):
    # Windows on Python < 3.15 writes piped or redirected output in the ANSI code
    # page, which has no arrows, comparison signs or check marks.
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "rapidata", "skill", guide],
        cwd=tmp_path,
        env={**os.environ, "HOME": str(tmp_path), "PYTHONIOENCODING": "cp1252"},
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    assert result.stdout.decode("utf-8") == cli.bundled_skill(guide) + os.linesep


def test_skill_keeps_the_stdout_encoding_when_it_fits(tmp_path: Path):
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "rapidata", "skill", "errors"],
        cwd=tmp_path,
        env={**os.environ, "HOME": str(tmp_path), "PYTHONIOENCODING": "cp1252"},
        capture_output=True,
    )
    assert result.returncode == 0
    assert result.stdout.decode("cp1252") == cli.bundled_skill("errors") + os.linesep


def test_no_command_prints_help(capsys: pytest.CaptureFixture[str]):
    assert cli.main([]) == 0
    assert "skill" in capsys.readouterr().out


def test_reading_the_skill_marks_this_session(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s1")
    assert _agent_hint.agent_hint() is not None
    assert cli.main(["skill"]) == 0
    assert _agent_hint.agent_hint() is None


def test_reading_a_companion_guide_does_not_mark_the_session(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s1")
    assert cli.main(["skill", "examples"]) == 0
    assert _agent_hint.agent_hint() is not None


def test_reading_guides_records_them_for_traces(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s1")
    for guide in ("main", "examples", "settings"):
        assert cli.main(["skill", guide]) == 0
    guides = _agent_hint.agent_trace_attributes()["agent.skill.guides"]
    assert guides == "main,reference,settings"


@pytest.fixture
def no_auth_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    for var in (
        "RAPIDATA_TOKEN_FILE",
        "RAPIDATA_CLIENT_ID",
        "RAPIDATA_CLIENT_SECRET",
        "RAPIDATA_ENVIRONMENT",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)


def test_status_without_credentials_points_at_login(
    no_auth_env, capsys: pytest.CaptureFixture[str]
):
    assert cli.main(["status"]) == 1
    assert "python -m rapidata login" in capsys.readouterr().out


def test_status_accepts_env_credentials(
    no_auth_env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setenv("RAPIDATA_CLIENT_ID", "id")
    monkeypatch.setenv("RAPIDATA_CLIENT_SECRET", "secret")
    assert cli.main(["status"]) == 0
    assert "RAPIDATA_CLIENT_ID" in capsys.readouterr().out


def test_login_runs_the_browser_flow_when_not_authenticated(
    no_auth_env, monkeypatch: pytest.MonkeyPatch
):
    from rapidata.service.credential_manager import CredentialManager

    calls: list[str] = []

    def fake_login(self: CredentialManager):
        calls.append(self.endpoint)
        return object()

    monkeypatch.setattr(CredentialManager, "get_client_credentials", fake_login)
    assert cli.main(["login", "--environment", "rapidata.ai"]) == 0
    assert calls == ["https://auth.rapidata.ai"]


@pytest.mark.parametrize("guide", sorted(set(cli.SKILL_GUIDES.values())))
def test_every_guide_fits_inline_in_a_coding_agent(guide: str):
    # Claude Code replaces longer command output with a 2 KB preview.
    from importlib import resources

    text = resources.files("rapidata").joinpath(f"_skill/{guide}").read_text("utf-8")
    assert len(text.encode()) < 20_000


PER_ITEM_LISTS = {
    "datapoints": ("contexts", "media_contexts", "private_metadata", "sentences"),
    "media": ("prompts", "identifiers"),
}


@pytest.mark.parametrize("guide", sorted(set(cli.SKILL_GUIDES.values())))
def test_guide_samples_pass_one_entry_per_datapoint(guide: str):
    # A sample with two datapoints and one context raises ValueError when an agent copies it.
    import ast
    import re
    from importlib import resources

    text = resources.files("rapidata").joinpath(f"_skill/{guide}").read_text("utf-8")
    for block in re.findall(r"```python\n(.*?)```", text, re.S):
        try:
            tree = ast.parse(block)
        except SyntaxError:
            continue
        for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
            lists = {
                keyword.arg: keyword.value.elts
                for keyword in call.keywords
                if isinstance(keyword.value, ast.List)
            }
            for per_item, paired in PER_ITEM_LISTS.items():
                for name in paired:
                    if per_item not in lists or name not in lists:
                        continue
                    if any(getattr(e, "value", None) is ... for e in lists[name]):
                        continue
                    assert len(lists[name]) == len(lists[per_item]), (
                        f"{guide}: {ast.unparse(call.func)} passes {len(lists[per_item])} "
                        f"{per_item} and {len(lists[name])} {name}"
                    )


def _print_capabilities(capsys: pytest.CaptureFixture[str]) -> str:
    assert cli.main(["skill", "capabilities"]) == 0
    return capsys.readouterr().out


def test_capabilities_ask_for_a_login_when_not_logged_in(
    no_auth_env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    def no_lookup(*args, **kwargs):
        raise AssertionError("no lookup without credentials")

    monkeypatch.setattr(cli, "fetch_granted_capabilities", no_lookup)
    out = _print_capabilities(capsys)
    assert out.count(_skill_capabilities.NOT_LOGGED_IN) == out.count("\n## ")
    assert "client.flow.preheat()  #" not in out


def test_capabilities_show_the_how_to_only_for_granted_ones(
    no_auth_env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setenv("RAPIDATA_CLIENT_ID", "id")
    monkeypatch.setenv("RAPIDATA_CLIENT_SECRET", "secret")
    monkeypatch.setattr(
        cli,
        "fetch_granted_capabilities",
        lambda *args: frozenset({"PreheatBoost", "NotInThisSdkYet"}),
    )
    out = _print_capabilities(capsys)
    assert out.count(_skill_capabilities.ENABLED) == 1
    assert out.count(_skill_capabilities.NOT_ENABLED) == out.count("\n## ") - 1
    assert "client.flow.preheat()  #" in out
    assert "checkForExplicitContent = False" not in out


def test_capabilities_say_so_when_the_lookup_fails(
    no_auth_env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setenv("RAPIDATA_CLIENT_ID", "id")
    monkeypatch.setenv("RAPIDATA_CLIENT_SECRET", "secret")
    monkeypatch.setattr(cli, "fetch_granted_capabilities", lambda *args: None)
    out = _print_capabilities(capsys)
    assert out.count(_skill_capabilities.LOOKUP_FAILED) == out.count("\n## ")


def test_capability_lookup_reads_the_organization_of_the_token(
    no_auth_env, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    import base64
    import json

    import requests

    claims = base64.urlsafe_b64encode(json.dumps({"org": "org_1"}).encode()).decode()
    token_file = tmp_path / "token.json"
    token_file.write_text(json.dumps({"access_token": f"h.{claims.rstrip('=')}.s"}))
    monkeypatch.setenv("RAPIDATA_TOKEN_FILE", str(token_file))
    calls: list[str] = []

    class Response:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"capabilities": ["PreheatBoost"]}

    def fake_get(url: str, **kwargs):
        calls.append(url)
        return Response()

    monkeypatch.setattr(requests, "get", fake_get)
    granted = _skill_capabilities.fetch_granted_capabilities(
        "rapidata.ai", cli._credential_manager("rapidata.ai")
    )
    assert granted == frozenset({"PreheatBoost"})
    assert calls == ["https://api.rapidata.ai/organizations/org_1/capabilities"]


def test_capability_lookup_survives_a_network_error(
    no_auth_env, monkeypatch: pytest.MonkeyPatch
):
    import requests

    def fail(*args, **kwargs):
        raise requests.ConnectionError("offline")

    monkeypatch.setenv("RAPIDATA_CLIENT_ID", "id")
    monkeypatch.setenv("RAPIDATA_CLIENT_SECRET", "secret")
    monkeypatch.setattr(requests, "post", fail)
    assert (
        _skill_capabilities.fetch_granted_capabilities(
            "rapidata.ai", cli._credential_manager("rapidata.ai")
        )
        is None
    )
