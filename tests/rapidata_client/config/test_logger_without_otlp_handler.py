"""The SDK must import and log when opentelemetry-sdk ships no ``LoggingHandler`` (1.46 removed it)."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.config.logger import RapidataLogger
from rapidata.rapidata_client.config.logging_config import unregister_config_handler

# `rapidata.rapidata_client.config.logger` as an attribute is the logger instance, not the module.
logger_module = sys.modules["rapidata.rapidata_client.config.logger"]


@pytest.fixture
def otlp_logger() -> Iterator[RapidataLogger]:
    rapidata_logger = RapidataLogger("rapidata.test_otlp_handler")
    rapidata_logger._otlp_enabled = True
    yield rapidata_logger
    unregister_config_handler(rapidata_logger._handle_config_update)
    for handler in rapidata_logger._logger.handlers[:]:
        rapidata_logger._logger.removeHandler(handler)


def test_import_survives_an_sdk_without_the_logging_handler():
    code = (
        "from unittest.mock import patch\n"
        "import opentelemetry.sdk._logs as sdk_logs\n"
        "sdk_logs.__dict__.pop('LoggingHandler', None)\n"
        "import rapidata\n"
        "from rapidata.rapidata_client.config import logger\n"
        "with patch('rapidata.rapidata_client.config.logger.OTLPLogExporter'):\n"
        "    logger.warning('still logs')\n"
    )
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_CURRENT_TEST"}
    env["RAPIDATA_DISABLE_OTLP"] = "0"

    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env
    )

    assert result.returncode == 0, result.stderr
    assert "still logs" in result.stderr
    assert "Traceback" not in result.stderr


def test_logs_locally_without_the_logging_handler(
    otlp_logger: RapidataLogger,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    monkeypatch.setattr(logger_module, "_resolve_logging_handler", lambda: None)
    provider = MagicMock()
    monkeypatch.setattr(logger_module, "LoggerProvider", provider)

    otlp_logger.warning("no export")

    assert otlp_logger._otlp_handler is None
    assert otlp_logger._logger.handlers == []
    provider.assert_not_called()
    assert "Traceback" not in capsys.readouterr().err


def test_attaches_the_logging_handler_when_resolved(
    otlp_logger: RapidataLogger, monkeypatch: pytest.MonkeyPatch
):
    class RecordingHandler(logging.NullHandler):
        def __init__(self, logger_provider: object):
            super().__init__()
            self.logger_provider = logger_provider

    monkeypatch.setattr(
        logger_module,
        "_resolve_logging_handler",
        lambda: RecordingHandler,
    )
    provider = MagicMock()
    monkeypatch.setattr(logger_module, "LoggerProvider", provider)
    for name in ("OTLPLogExporter", "BatchLogRecordProcessor"):
        monkeypatch.setattr(logger_module, name, MagicMock())

    otlp_logger.warning("exported")

    handler = otlp_logger._otlp_handler
    assert isinstance(handler, RecordingHandler)
    assert handler.logger_provider is provider.return_value
    assert handler in otlp_logger._logger.handlers


def test_resolves_real_otlp_logging_handler():
    handler_class = logger_module._resolve_logging_handler()
    assert handler_class is not None
    assert issubclass(handler_class, logging.Handler)
