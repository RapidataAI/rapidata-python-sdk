from __future__ import annotations

import base64
import json
import webbrowser
from pathlib import Path

import pytest
import requests

from rapidata import _agent_hint
from rapidata.service.credential_manager import CredentialManager

GRANTED = "openid email api client:write profile"
NOT_GRANTED = "openid email api profile"


def _jwt(claims: dict) -> str:
    def part(data: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

    return f"{part({'alg': 'none'})}.{part(claims)}.sig"


class _Response:
    ok = True

    def __init__(self, body: dict, status_code: int = 200):
        self._body = body
        self.status_code = status_code

    def json(self) -> dict:
        return self._body

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error", response=self)  # type: ignore[arg-type]


class FakeIdentity:
    """Bridge-token login whose token carries `claims`; POST /Client answers `client_status`."""

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, claims: dict, client_status: int = 200
    ):
        self.claims = claims
        self.client_status = client_status
        monkeypatch.setattr(webbrowser, "open", lambda url: True)
        monkeypatch.setattr(requests, "post", self._post)
        monkeypatch.setattr(requests, "get", self._get)

    def _post(self, url: str, **kwargs):
        if "/identity/bridge-token" in url:
            return _Response({"readKey": "read", "writeKey": "write"})
        return _Response(
            {"clientId": "client-1", "clientSecret": "s", "organizationId": "org_a"},
            self.client_status,
        )

    def _get(self, url: str, **kwargs):
        return _Response({"accessToken": _jwt(self.claims)})


@pytest.fixture
def manager(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> CredentialManager:
    for var in _agent_hint._AGENT_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    return CredentialManager(endpoint="https://auth.rapidata.ai")


@pytest.mark.parametrize(
    "claims", [{"scope": NOT_GRANTED}, {"scope": NOT_GRANTED.split()}, {}]
)
def test_refused_login_without_client_write_says_what_to_tick(
    manager: CredentialManager, monkeypatch: pytest.MonkeyPatch, claims: dict
):
    FakeIdentity(monkeypatch, claims, client_status=403)

    with pytest.raises(ValueError, match='tick "Change" for "API clients"') as raised:
        manager.get_client_credentials()

    assert isinstance(raised.value.__cause__, requests.HTTPError)
    assert manager.stored_credential() is None


def test_refusal_of_a_login_with_client_write_keeps_its_message(
    manager: CredentialManager, monkeypatch: pytest.MonkeyPatch
):
    FakeIdentity(monkeypatch, {"scope": GRANTED}, client_status=403)

    with pytest.raises(ValueError, match="^Failed to create client$"):
        manager.get_client_credentials()


def test_login_with_client_write_saves_the_credential(
    manager: CredentialManager, monkeypatch: pytest.MonkeyPatch
):
    FakeIdentity(monkeypatch, {"scope": GRANTED})

    credential = manager.get_client_credentials()

    assert credential is not None and credential.client_id == "client-1"
    assert manager.stored_credential() is not None


def test_other_failures_of_client_creation_keep_their_message(
    manager: CredentialManager, monkeypatch: pytest.MonkeyPatch
):
    FakeIdentity(monkeypatch, {"scope": GRANTED}, client_status=500)

    with pytest.raises(ValueError, match="^Failed to create client$"):
        manager.get_client_credentials()


def test_login_prompt_names_the_consent_box(
    manager: CredentialManager, capsys: pytest.CaptureFixture[str]
):
    manager._print_login_prompt("https://auth.rapidata.ai/login", True)

    assert '"Change" is ticked for "API clients"' in capsys.readouterr().err
