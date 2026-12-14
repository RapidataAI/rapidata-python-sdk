from __future__ import annotations

import logging
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import ANY, MagicMock

import pytest
from opentelemetry.sdk.trace.export import SimpleSpanProcessor

try:
    from opentelemetry.sdk.logs.export import SimpleLogRecordProcessor
except ImportError:
    from opentelemetry.sdk._logs.export import SimpleLogRecordProcessor

from rapidata import RapidataClient, __main__ as cli, rapidata_config
from rapidata.rapidata_client.config import logging_config
from rapidata.rapidata_client.config.logger import RapidataLogger
from rapidata.rapidata_client.config.tracer import RapidataTracer
from rapidata.service import credential_manager

client_module = sys.modules["rapidata.rapidata_client.rapidata_client"]
logger_module = sys.modules["rapidata.rapidata_client.config.logger"]
tracer_module = sys.modules["rapidata.rapidata_client.config.tracer"]


@pytest.fixture
def capture_exports(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[MagicMock, MagicMock]]:
    logs, spans = MagicMock(), MagicMock()
    monkeypatch.setattr(logger_module, "OTLPLogExporter", logs)
    monkeypatch.setattr(tracer_module, "OTLPSpanExporter", spans)
    # Synchronous processors make each export observable before the next client starts.
    monkeypatch.setattr(
        logger_module,
        "BatchLogRecordProcessor",
        lambda exporter, **kwargs: SimpleLogRecordProcessor(exporter),
    )
    monkeypatch.setattr(tracer_module, "BatchSpanProcessor", SimpleSpanProcessor)

    monkeypatch.setattr(logging_config, "_config_handlers", [])
    logger = RapidataLogger("rapidata.test_environment")
    for module in (client_module, tracer_module, credential_manager):
        monkeypatch.setattr(module, "logger", logger)
    monkeypatch.setattr(client_module, "tracer", RapidataTracer())
    monkeypatch.delenv("RAPIDATA_DISABLE_OTLP", raising=False)
    config = logging_config.LoggingConfig(environment="rapidata.ai", enable_otlp=True)
    monkeypatch.setattr(rapidata_config, "logging", config)
    monkeypatch.setattr(client_module, "OpenAPIService", MagicMock())
    monkeypatch.setattr(RapidataClient, "_check_version", lambda self: None)
    monkeypatch.setattr(RapidataClient, "_check_beta_features", lambda self: None)
    yield logs, spans
    for handler in logger._logger.handlers[:]:
        logger._logger.removeHandler(handler)
        handler.close()


def test_client_uses_its_environment_for_the_first_log(capture_exports):
    logs, _ = capture_exports
    RapidataClient(environment="rabbitdata.ch", token={"access_token": "t"})

    logs.assert_called_once_with(
        endpoint="https://otlp-sdk.rabbitdata.ch/v1/logs", timeout=ANY
    )
    assert logs.return_value.export.called


@pytest.mark.parametrize(
    "first,second", [("rabbitdata.ch", "rapidata.ai"), ("rapidata.ai", "rabbitdata.ch")]
)
def test_export_stops_permanently_when_clients_mix_environments(
    capture_exports, first, second
):
    logs, spans = capture_exports
    for _ in range(2):
        RapidataClient(environment=first, token={"access_token": "t"})
        for exporter in (logs, spans):
            assert exporter.return_value.export.called
            exporter.return_value.export.reset_mock()

    for environment in (second, first):
        RapidataClient(environment=environment, token={"access_token": "t"})
        client_module.tracer.set_user_info("user", "user@example.invalid")
        client_module.tracer.start_span("after switching").end()
        assert (
            logs.return_value.export.call_count,
            spans.return_value.export.call_count,
        ) == (0, 0)
        assert rapidata_config.logging.enable_otlp
        assert "RAPIDATA_DISABLE_OTLP" not in os.environ
    logs.assert_called_once()
    spans.assert_called_once()


def test_early_logger_access_cannot_send_test_logs_to_production(capture_exports):
    logs, spans = capture_exports
    client_module.logger.isEnabledFor(logging.INFO)
    RapidataClient(environment="rabbitdata.ch", token={"access_token": "t"})

    logs.return_value.export.assert_not_called()
    spans.assert_called_once_with(
        endpoint="https://otlp-sdk.rabbitdata.ch/v1/traces", timeout=ANY
    )


def test_switching_the_config_back_cannot_reactivate_exporters(capture_exports):
    logs, spans = capture_exports
    RapidataClient(environment="rabbitdata.ch", token={"access_token": "t"})
    rapidata_config.logging.environment = "rapidata.ai"
    rapidata_config.logging.environment = "rabbitdata.ch"
    for exporter in (logs, spans):
        exporter.return_value.export.reset_mock()

    client_module.logger.info("after switching back")
    client_module.tracer.start_span("after switching back").end()

    logs.return_value.export.assert_not_called()
    spans.return_value.export.assert_not_called()


def test_mixed_clients_cannot_start_exporting_later(capture_exports):
    logs, spans = capture_exports
    rapidata_config.logging.enable_otlp = False
    RapidataClient(environment="rabbitdata.ch", token={"access_token": "t"})
    RapidataClient(environment="rapidata.ai", token={"access_token": "t"})

    rapidata_config.logging.enable_otlp = True
    client_module.logger.info("after enabling export")
    client_module.tracer.start_span("after enabling export").end()

    logs.assert_not_called()
    spans.assert_not_called()


@pytest.mark.parametrize("environment", ["rabbitdata.ch", "local.invalid"])
def test_status_sets_the_environment_before_reading_credentials(
    capture_exports, environment, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    logs, _ = capture_exports
    for name in ("RAPIDATA_TOKEN_FILE", "RAPIDATA_CLIENT_ID", "RAPIDATA_CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    assert cli.main(["status", "--environment", environment]) == 1

    if environment == "rabbitdata.ch":
        logs.assert_called_once_with(
            endpoint="https://otlp-sdk.rabbitdata.ch/v1/logs", timeout=ANY
        )
    else:
        logs.assert_not_called()
