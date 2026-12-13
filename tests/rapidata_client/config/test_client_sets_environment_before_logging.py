"""The client must tell the logging config its environment before it logs: the first line fixes the collector host."""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.config import rapidata_config
from rapidata.rapidata_client.rapidata_client import RapidataClient

client_module = sys.modules["rapidata.rapidata_client.rapidata_client"]


class EnvironmentAtEachRecord(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.environments: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.environments.append(rapidata_config.logging.environment)


@pytest.fixture
def records(monkeypatch: pytest.MonkeyPatch) -> Iterator[EnvironmentAtEachRecord]:
    monkeypatch.setattr(client_module, "OpenAPIService", MagicMock())
    monkeypatch.setattr(RapidataClient, "_check_version", lambda self: None)
    monkeypatch.setattr(RapidataClient, "_check_beta_features", lambda self: None)
    environment = rapidata_config.logging.environment
    enable_otlp = rapidata_config.logging.enable_otlp
    handler = EnvironmentAtEachRecord()
    logging.getLogger("rapidata").addHandler(handler)
    yield handler
    logging.getLogger("rapidata").removeHandler(handler)
    rapidata_config.logging.environment = environment
    rapidata_config.logging.enable_otlp = enable_otlp


def test_no_line_is_logged_before_the_environment_is_known(
    records: EnvironmentAtEachRecord,
):
    RapidataClient(environment="rabbitdata.ch", token={"access_token": "t"})

    assert records.environments
    assert set(records.environments) == {"rabbitdata.ch"}
