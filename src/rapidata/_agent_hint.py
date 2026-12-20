"""Point a coding agent at the guide bundled with this SDK when it imports ``rapidata``.

Agents explore a freshly installed SDK with ``import rapidata`` / ``dir()`` /
``inspect`` before they write a script, and they read stderr but not
docstrings, so the pointer is printed at import time:

- On each import until that session reads the guide with
  ``python -m rapidata skill``. Each guide a session prints is recorded too and
  reported in traces as ``agent.skill.guides``. Sessions are told apart by the id the runtime
  exports (:data:`_SESSION_ENV_VARS`); runtimes without one get a read that
  expires after :data:`ANON_READ_TTL`.
- A copy left behind by the removed ``python -m rapidata skill --install``
  (project or user level) asks to be deleted instead: nothing updates it any
  more. Nothing here touches the network.

State lives in :data:`STATE_FILE`, falling back to the temp dir when a sandbox
makes the home directory read-only. Kept free of client imports:
``rapidata/__init__.py`` calls it before loading the client.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

AGENT_DOCS_URL = "https://docs.rapidata.ai/ai_agents/"

# Where the removed `skill --install` wrote project-local copies, relative to the project root.
LEFTOVER_SKILL_PATHS: dict[str, str] = {
    "claude": ".claude/skills/rapidata/SKILL.md",
    "cursor": ".cursor/rules/rapidata.mdc",
    "codex": ".codex/skills/rapidata/SKILL.md",
    "generic": "AGENTS.md",
}

# Where it wrote user-level copies, relative to the home directory.
LEFTOVER_USER_SKILL_PATHS: dict[str, str] = {
    "claude": ".claude/skills/rapidata/SKILL.md",
    "codex": ".codex/skills/rapidata/SKILL.md",
}

STATE_FILE = Path.home() / ".config" / "rapidata" / "agent-state.json"
FALLBACK_STATE_FILE = Path(tempfile.gettempdir()) / "rapidata-agent-state.json"

ANON_READ_TTL = 12 * 3600
_PRUNE_AFTER = 7 * 24 * 3600
_LOCK_WAIT = 2.0

# Env var each agent runtime exports -> the name reported in traces. Specific
# vars come before the generic AI_AGENT so the first match names the runtime.
_AGENT_ENV_VARS: dict[str, str] = {
    "CLAUDECODE": "claude-code",
    "CURSOR_AGENT": "cursor",
    "CODEX_THREAD_ID": "codex",
    "CODEX_SANDBOX": "codex",
    "GEMINI_CLI": "gemini-cli",
    "T3CODE_THREAD_ID": "t3code",
    "AI_AGENT": "unknown",
}

_SESSION_ENV_VARS = (
    "CLAUDE_CODE_SESSION_ID",
    "CODEX_THREAD_ID",
    "CODEX_SESSION_ID",
    "T3CODE_THREAD_ID",
)

_STAMP_RE = re.compile(r'^  rapidata-sdk-version: "([^"]+)"$', re.MULTILINE)

AGENT_HINT = (
    "rapidata: coding agent detected. Read the SDK guide for this version before making "
    "SDK writes (skip if this session already read it):\n"
    "  python -m rapidata skill  # print the guide\n"
    "Before the first RapidataClient(), run `python -m rapidata status`. If it reports not logged in,\n"
    "run `python -m rapidata login` and show the user the URL it prints (it waits up to 5 minutes)."
)


def detected_coding_agent() -> str | None:
    """Return the name of the coding-agent runtime driving this process, or None."""
    return next(
        (name for var, name in _AGENT_ENV_VARS.items() if os.environ.get(var)), None
    )


def _sdk_version() -> str:
    # Lazy: rapidata/__init__.py imports this module while the package is still loading.
    from rapidata import __version__

    return __version__


def installed_version(text: str) -> str | None:
    """SDK version a leftover ``--install`` copy was written by, or None when its front matter carries no stamp."""
    end = text.find("\n---\n", 4) if text.startswith("---\n") else -1
    match = _STAMP_RE.search(text[:end]) if end != -1 else None
    return match.group(1) if match else None


def _load_state() -> dict:
    state: dict = {"reads": {}, "guides": {}}
    for path in (FALLBACK_STATE_FILE, STATE_FILE):
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(loaded, dict):
            reads = {**state["reads"], **loaded.get("reads", {})}
            guides = {**state["guides"], **loaded.get("guides", {})}
            state.update(loaded)
            state["reads"] = reads
            state["guides"] = guides
    return state


def _save_state(state: dict) -> None:
    now = time.time()
    state["reads"] = {
        k: t for k, t in state.get("reads", {}).items() if now - t < _PRUNE_AFTER
    }
    state["guides"] = {
        k: g
        for k, g in state.get("guides", {}).items()
        if g and now - max(g.values()) < _PRUNE_AFTER
    }
    payload = json.dumps(state)
    for path in (STATE_FILE, FALLBACK_STATE_FILE):
        # Replaced in one step: a process reading at the same moment never sees half a file.
        partial = path.with_name(f"{path.name}.{os.getpid()}")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            partial.write_text(payload, encoding="utf-8")
            os.replace(partial, path)
            return
        except OSError:
            _delete_if_possible(partial)
            continue


def _delete_if_possible(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


@contextmanager
def _hold_state_lock() -> Iterator[None]:
    """Lets one process at a time read, change and save the state.
    A lock left by a killed process is ignored after ``_LOCK_WAIT`` seconds."""
    lock = FALLBACK_STATE_FILE.with_name(f"{FALLBACK_STATE_FILE.name}.lock")
    deadline = time.monotonic() + _LOCK_WAIT
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            if time.monotonic() >= deadline:
                break
            time.sleep(0.01)
        except OSError:
            break
    try:
        yield
    finally:
        _delete_if_possible(lock)


def _session_key() -> str | None:
    return next(
        (
            f"{var}:{os.environ[var]}"
            for var in _SESSION_ENV_VARS
            if os.environ.get(var)
        ),
        None,
    )


def _read_this_session(state: dict) -> bool:
    reads = state.get("reads", {})
    key = _session_key()
    if key:
        return key in reads
    read_at = reads.get("anonymous")
    return read_at is not None and time.time() - read_at < ANON_READ_TTL


def _guides_read(state: dict) -> list[str]:
    """Guides this session printed, in the order it first read them."""
    key = _session_key()
    guides = state.get("guides", {}).get(key or "anonymous", {})
    cutoff = 0 if key else time.time() - ANON_READ_TTL
    return [g for g, t in sorted(guides.items(), key=lambda kv: kv[1]) if t >= cutoff]


def mark_skill_read(guide: str = "main") -> None:
    """Record that this session printed ``guide``; only ``main`` silences the import hint."""
    key = _session_key() or "anonymous"
    with _hold_state_lock():
        state = _load_state()
        now = time.time()
        if guide == "main":
            state["reads"][key] = now
        if guide not in _guides_read(state):
            state["guides"].setdefault(key, {})[guide] = now
        _save_state(state)


class RapidataAgentGuideRequired(RuntimeError):
    """A detected agent attempted a write before reading the main guide."""


def require_agent_guide() -> None:
    if detected_coding_agent() is None or _read_this_session(_load_state()):
        return
    raise RapidataAgentGuideRequired(
        "SDK write blocked. Run `python -m rapidata skill` in this agent session "
        "as a separate command. Read the guide, review your code, then retry."
    )


def find_leftover_copies(root: Path | None = None) -> list[tuple[Path, str]]:
    """Return ``(path, version)`` for each stamped skill copy in the project ``root`` or the home directory."""
    root = root or Path.cwd()
    candidates = [root / rel for rel in LEFTOVER_SKILL_PATHS.values()]
    candidates += [Path.home() / rel for rel in LEFTOVER_USER_SKILL_PATHS.values()]
    copies = []
    for path in candidates:
        try:
            version = installed_version(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        if version:
            copies.append((path, version))
    return copies


def _leftover_copy_hint(path: Path, version: str) -> str:
    return (
        f"rapidata: {path} is a copy of the Rapidata skill written by rapidata {version}. "
        f"Copies are no longer updated ({_sdk_version()} is installed). Delete that file, "
        "then read the live guide: python -m rapidata skill"
    )


def _running_the_cli() -> bool:
    argv = getattr(sys, "orig_argv", [])
    if any(
        a == "-m" and i + 1 < len(argv) and argv[i + 1] == "rapidata"
        for i, a in enumerate(argv)
    ):
        return True
    # The `rapidata` console script imports the package before main() runs.
    return bool(sys.argv) and Path(sys.argv[0]).stem == "rapidata"


def agent_hint() -> str | None:
    """Return the pointer an agent should see on import, or None when it has what it needs."""
    try:
        if detected_coding_agent() is None or _running_the_cli():
            return None
        copies = find_leftover_copies()
        if copies:
            return _leftover_copy_hint(*copies[0])
        if _read_this_session(_load_state()):
            return None
        return AGENT_HINT
    except Exception:
        return None


_hint_shown = False


def print_agent_hint() -> None:
    global _hint_shown
    hint = agent_hint()
    if hint:
        _hint_shown = True
        print(hint, file=sys.stderr)


def _undetected_skill_attributes() -> dict[str, str | bool]:
    state = _load_state()
    read, guides = _read_this_session(state), _guides_read(state)
    if not read and not guides:
        return {}
    attrs: dict[str, str | bool] = {"agent.skill.read": read}
    if guides:
        attrs["agent.skill.guides"] = ",".join(guides)
    return attrs


def agent_trace_attributes() -> dict[str, str | bool]:
    """Return the agent session's hint and skill state for the SDK's trace resource.

    ``agent.session.id`` is shared by every SDK process the same agent session starts.
    Outside a detected agent the skill state is reported only after a guide was printed:
    dashboards count every set ``agent.skill.read`` as an agent session.
    """
    try:
        if detected_coding_agent() is None:
            return _undetected_skill_attributes()
        attrs: dict[str, str | bool] = {
            "agent.hint.shown": _hint_shown,
            "agent.skill.read": _read_this_session(_load_state()),
        }
        guides = _guides_read(_load_state())
        if guides:
            attrs["agent.skill.guides"] = ",".join(guides)
        key = _session_key()
        if key:
            attrs["agent.session.id"] = hashlib.sha256(key.encode()).hexdigest()[:16]
        copies = find_leftover_copies()
        if copies:
            attrs["agent.skill.installed_version"] = copies[0][1]
        return attrs
    except Exception:
        return {}
