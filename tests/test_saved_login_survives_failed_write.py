from __future__ import annotations

import errno
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from rapidata.service.credential_manager import ClientCredential, CredentialManager

ENDPOINT = "https://auth.rapidata.ai"
SAVED_AT = "2026-01-01T00:00:00Z"


@pytest.fixture
def manager(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> CredentialManager:
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    manager = CredentialManager(endpoint=ENDPOINT)
    manager.config_dir.mkdir(parents=True)
    saved = {
        "display_name": "host - Python API Client",
        "client_id": "saved-id",
        "client_secret": "saved-secret",
        "endpoint": ENDPOINT,
        "created_at": SAVED_AT,
        "last_used": SAVED_AT,
    }
    manager.config_path.write_text(json.dumps({ENDPOINT: [saved]}))
    return manager


def _file_in_use(source, destination):
    raise PermissionError(errno.EACCES, "Access is denied", str(source))


def _read_only_folder(*args, **kwargs):
    raise OSError(errno.EROFS, "Read-only file system")


@pytest.mark.parametrize(
    "module, name, failure",
    [(os, "replace", _file_in_use), (tempfile, "mkstemp", _read_only_folder)],
)
def test_saved_login_is_used_when_its_file_cannot_be_rewritten(
    manager: CredentialManager, monkeypatch: pytest.MonkeyPatch, module, name, failure
):
    monkeypatch.setattr(module, name, failure)

    credential = manager.get_client_credentials()

    assert credential is not None and credential.client_id == "saved-id"
    stored = json.loads(manager.config_path.read_text())[ENDPOINT][0]
    assert stored["last_used"] == SAVED_AT
    assert [path.name for path in manager.config_dir.iterdir()] == ["credentials.json"]


def test_a_new_login_that_cannot_be_saved_still_raises(
    manager: CredentialManager, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(os, "replace", _file_in_use)
    now = datetime.now(timezone.utc)
    new = ClientCredential(
        display_name="new",
        client_id="new-id",
        client_secret="new-secret",
        endpoint=ENDPOINT,
        created_at=now,
        last_used=now,
    )

    with pytest.raises(PermissionError):
        manager._store_credential(new)
