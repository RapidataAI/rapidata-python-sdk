"""Client credentials the caller passed and the server rejects must raise, leaving the saved login alone."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from authlib.integrations.httpx_client import OAuthError

from rapidata.api_client.rest import RESTClientObject
from rapidata.service.credential_manager import ClientCredential, CredentialManager
from rapidata.service.openapi_service import OpenAPIService

ENDPOINT = "https://auth.rapidata.ai"


@pytest.fixture
def saved_login(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    credential = ClientCredential(
        display_name="laptop",
        client_id="saved-client",
        client_secret="saved-secret",
        endpoint=ENDPOINT,
        created_at=datetime.now(timezone.utc),
        last_used=datetime.now(timezone.utc),
    )
    CredentialManager(endpoint=ENDPOINT)._store_credential(credential)
    return tmp_path / ".config" / "rapidata" / "credentials.json"


@pytest.fixture
def logins(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every client id the server is asked about is rejected; browser logins are counted."""
    started: list[str] = []

    def reject(self: RESTClientObject, client_id: str, **_: object) -> None:
        raise OAuthError(error="invalid_client", description=f"'{client_id}' is invalid")

    def no_browser(self: CredentialManager) -> None:
        started.append("browser login")
        return None

    monkeypatch.setattr(RESTClientObject, "setup_oauth_client_credentials", reject)
    monkeypatch.setattr(CredentialManager, "_create_new_credentials", no_browser)
    return started


def saved_client_ids(path: Path) -> list[str]:
    return [c["client_id"] for c in json.loads(path.read_text()).get(ENDPOINT, [])]


def test_rejected_credentials_of_the_caller_raise_and_keep_the_saved_login(
    saved_login: Path, logins: list[str]
):
    with pytest.raises(OAuthError, match="'ci-client' is invalid"):
        OpenAPIService(
            client_id="ci-client",
            client_secret="mistyped",
            environment="rapidata.ai",
            oauth_scope="openid email api",
        )

    assert logins == []
    assert saved_client_ids(saved_login) == ["saved-client"]


def test_rejected_saved_credentials_are_reset_and_a_new_login_starts(
    saved_login: Path, logins: list[str]
):
    with pytest.raises(ValueError, match="after reset"):
        OpenAPIService(
            client_id=None,
            client_secret=None,
            environment="rapidata.ai",
            oauth_scope="openid email api",
        )

    assert logins == ["browser login"]
    assert saved_client_ids(saved_login) == []
