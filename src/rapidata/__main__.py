"""``python -m rapidata`` — utilities that do not need an authenticated client.

``python -m rapidata skill`` (or ``rapidata skill``) prints the agent skill
bundled with this SDK version; ``rapidata/_skill/`` is built from
``rapidata/_skill_src/``, edited only in this repository. A guide with
capability blocks is printed for the organization that is logged in, which is
the only time the command touches the network.

``python -m rapidata status`` reports whether this machine can authenticate
without starting a login; ``python -m rapidata login`` runs the browser login
and saves the credentials that ``RapidataClient()`` reuses.
"""

from __future__ import annotations

import argparse
import os
import sys
from importlib import resources
from pathlib import Path

from rapidata import __version__, rapidata_config
from rapidata._agent_hint import AGENT_DOCS_URL, mark_skill_read
from rapidata._skill_capabilities import (
    fetch_granted_capabilities,
    has_capability_blocks,
    render_capability_blocks,
)

# `python -m rapidata skill <guide>` -> file in rapidata/_skill/.
SKILL_GUIDES: dict[str, str] = {
    "main": "SKILL.md",
    "comparison": "comparison.md",
    "classification": "classification.md",
    "ranking": "ranking.md",
    "locate": "locate.md",
    "draw": "draw.md",
    "select_words": "select_words.md",
    "free_text": "free_text.md",
    # The four guides above were one guide under this name; it now points to them.
    "annotation": "annotation.md",
    "benchmarks": "benchmarks.md",
    "benchmark-participants": "benchmark-participants.md",
    "benchmark-results": "benchmark-results.md",
    "audiences": "audiences.md",
    "filters": "filters.md",
    "flows": "flows.md",
    "flows-for-preference-data": "flows-for-preference-data.md",
    "signals": "signals.md",
    "billing": "billing.md",
    "capabilities": "capabilities.md",
    "settings": "settings.md",
    "reference": "reference.md",
    "errors": "errors.md",
    # Printed by SDK versions before the split; leftover installed copies may still use it.
    "examples": "reference.md",
}


def bundled_skill(guide: str = "main") -> str:
    return (
        resources.files("rapidata")
        .joinpath(f"_skill/{SKILL_GUIDES[guide]}")
        .read_text(encoding="utf-8")
    )


def _environment(arg: str | None) -> str:
    return arg or os.environ.get("RAPIDATA_ENVIRONMENT") or "rapidata.ai"


def _credential_manager(environment: str, organization: str | None = None):
    from rapidata.service.credential_manager import CredentialManager
    from rapidata.service.openapi_service import _get_local_certificate

    cert_path = _get_local_certificate() if environment == "rapidata.dev" else None
    return CredentialManager(
        endpoint=f"https://auth.{environment}",
        cert_path=cert_path,
        organization_id=organization,
    )


def _auth_source(environment: str, organization: str | None = None) -> str | None:
    rapidata_config.logging.set_client_environment(environment)
    if os.environ.get("RAPIDATA_TOKEN_FILE"):
        return f"the token file in RAPIDATA_TOKEN_FILE ({os.environ['RAPIDATA_TOKEN_FILE']})"
    if os.environ.get("RAPIDATA_CLIENT_ID") and os.environ.get(
        "RAPIDATA_CLIENT_SECRET"
    ):
        return "RAPIDATA_CLIENT_ID / RAPIDATA_CLIENT_SECRET"
    credential = _credential_manager(environment, organization).stored_credential()
    if credential:
        return f"saved credentials ({credential.get_display_string()})"
    return None


def render_guide_for_organization(content: str) -> str:
    if not has_capability_blocks(content):
        return content
    environment = _environment(None)
    logged_in = _auth_source(environment) is not None
    granted = (
        fetch_granted_capabilities(environment, _credential_manager(environment))
        if logged_in
        else None
    )
    return render_capability_blocks(content, granted, logged_in)


def status(environment: str, organization: str | None = None) -> int:
    source = _auth_source(environment, organization)
    if source:
        print(f"Authenticated for {environment} via {source}.")
        return 0
    print(
        f"Not logged in to {environment}. Run `python -m rapidata login` to log in "
        "in the browser, or set RAPIDATA_CLIENT_ID and RAPIDATA_CLIENT_SECRET."
    )
    return 1


def login(environment: str, organization: str | None = None) -> int:
    source = _auth_source(environment, organization)
    if source:
        print(f"Already authenticated for {environment} via {source}.")
        return 0
    credential = _credential_manager(environment, organization).get_client_credentials()
    if not credential:
        print(
            "Login did not complete. Run `python -m rapidata login` again.",
            file=sys.stderr,
        )
        return 1
    print(f"Logged in to {environment}. RapidataClient() now reuses these credentials.")
    return 0


def _stdout_for(content: str) -> None:
    """Switches stdout to UTF-8 when its own encoding cannot hold ``content``.

    Windows on Python < 3.15 writes piped or redirected output in the ANSI code page
    (cp1252 and the like), which has none of the arrows, comparison signs or check
    marks in the guides, so a coding agent running ``rapidata skill`` got a
    ``UnicodeEncodeError`` and no guide at all.
    """
    encoding = getattr(sys.stdout, "encoding", None)
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if not encoding or reconfigure is None:
        return
    try:
        content.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        reconfigure(encoding="utf-8")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rapidata",
        description=f"Rapidata SDK {__version__}. Agent guide: {AGENT_DOCS_URL}",
    )
    sub = parser.add_subparsers(dest="command")
    skill = sub.add_parser(
        "skill",
        help="print the agent skill for this SDK",
    )
    skill.add_argument(
        "guide",
        nargs="?",
        choices=list(SKILL_GUIDES),
        default="main",
        help="which guide to print (default: main, which links the others)",
    )
    for name, help_text in (
        (
            "login",
            "log in through the browser and save credentials for RapidataClient()",
        ),
        ("status", "report whether this machine can authenticate, without logging in"),
    ):
        auth = sub.add_parser(name, help=help_text)
        auth.add_argument(
            "--environment",
            help="Rapidata environment (default: RAPIDATA_ENVIRONMENT, else rapidata.ai)",
        )
        auth.add_argument(
            "--organization",
            help="organization id (org_...) the saved credentials act in, as RapidataClient(organization_id=...)",
        )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "login":
        return login(_environment(args.environment), args.organization)
    if args.command == "status":
        return status(_environment(args.environment), args.organization)
    if args.command != "skill":
        parser.print_help()
        return 0

    content = render_guide_for_organization(bundled_skill(args.guide))
    mark_skill_read(
        "main" if args.guide == "main" else Path(SKILL_GUIDES[args.guide]).stem
    )
    _stdout_for(content)
    try:
        print(content)
        sys.stdout.flush()
    except BrokenPipeError:
        # `rapidata skill | head` closes the pipe early; the flush at exit would raise again.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    return 0


if __name__ == "__main__":
    sys.exit(main())
