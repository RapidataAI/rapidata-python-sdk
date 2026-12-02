"""Render the capability blocks of a skill guide for the organization that is logged in.

A guide marks a feature that Rapidata enables per organization like this::

    <!-- capability: BringYourOwnAudience -->
    ## Heading
    What the capability does.
    <!-- when enabled -->
    How to use it.
    <!-- end capability -->

``python -m rapidata skill <guide>`` prints the description and a status line for
every block, and the how-to only when the organization holds the capability.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rapidata.service.credential_manager import CredentialManager

_BLOCK_RE = re.compile(
    r"<!-- capability: (\w+) -->\n(.*?)<!-- when enabled -->\n(.*?)<!-- end capability -->\n",
    re.DOTALL,
)

# The skill is printed inside an agent's command timeout; a slow lookup must not eat it.
_HTTP_TIMEOUT = 5.0

ENABLED = "**Status: enabled for your organization.**"
NOT_ENABLED = (
    "**Status: not enabled for your organization.** To enable it, contact Rapidata "
    "(info@rapidata.ai). Do not write code that relies on it until then."
)
NOT_LOGGED_IN = (
    "**Status: unknown, not logged in.** Run `python -m rapidata login`, then print this "
    "guide again to see whether your organization has it."
)
LOOKUP_FAILED = (
    "**Status: unknown, the lookup failed.** Print this guide again to see whether your "
    "organization has it."
)


def has_capability_blocks(text: str) -> bool:
    return _BLOCK_RE.search(text) is not None


def render_capability_blocks(
    text: str, granted: frozenset[str] | None, logged_in: bool
) -> str:
    """Replace each capability block with its description, its status and, when granted, its how-to."""

    def render_block(match: re.Match[str]) -> str:
        capability, description, how_to = match.groups()
        if granted is None:
            return (
                f"{description}{NOT_LOGGED_IN if not logged_in else LOOKUP_FAILED}\n\n"
            )
        if capability not in granted:
            return f"{description}{NOT_ENABLED}\n\n"
        return f"{description}{ENABLED}\n\n{how_to}"

    return _BLOCK_RE.sub(render_block, text)


def fetch_granted_capabilities(
    environment: str, credential_manager: CredentialManager
) -> frozenset[str] | None:
    """Return the capabilities of the organization the saved credentials act in, or None when they cannot be read.

    Never starts a login: without a token file, env credentials or saved credentials it returns None.
    """
    import requests

    try:
        access_token = _fetch_access_token(credential_manager)
        if not access_token:
            return None
        organization = credential_manager._token_organization(access_token)
        if not organization:
            return None
        response = requests.get(
            f"https://api.{environment}/organizations/{organization}/capabilities",
            headers={"Authorization": f"Bearer {access_token}"},
            verify=credential_manager.cert_path,
            timeout=_HTTP_TIMEOUT,
        )
        response.raise_for_status()
        return frozenset(response.json()["capabilities"])
    except (requests.RequestException, OSError, ValueError, KeyError, TypeError):
        return None


def _fetch_access_token(credential_manager: CredentialManager) -> str | None:
    import requests

    token_file = os.environ.get("RAPIDATA_TOKEN_FILE")
    if token_file:
        return json.loads(Path(token_file).read_text(encoding="utf-8"))["access_token"]

    client_id = os.environ.get("RAPIDATA_CLIENT_ID")
    client_secret = os.environ.get("RAPIDATA_CLIENT_SECRET")
    if not (client_id and client_secret):
        credential = credential_manager.stored_credential()
        if not credential:
            return None
        client_id, client_secret = credential.client_id, credential.client_secret

    response = requests.post(
        f"{credential_manager.endpoint}/connect/token",
        data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
            "scope": "openid email api",
        },
        verify=credential_manager.cert_path,
        timeout=_HTTP_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()["access_token"]
