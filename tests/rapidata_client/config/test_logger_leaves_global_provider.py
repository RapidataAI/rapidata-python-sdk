"""The SDK's log export must not become the process-wide OpenTelemetry logger provider."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest

try:
    from opentelemetry.logs import get_logger_provider
except ImportError:
    from opentelemetry._logs import get_logger_provider

from rapidata.rapidata_client.config.logger import RapidataLogger
from rapidata.rapidata_client.config.logging_config import unregister_config_handler

# `rapidata.rapidata_client.config.logger` as an attribute is the logger instance, not the module.
logger_module = sys.modules["rapidata.rapidata_client.config.logger"]


@pytest.fixture
def otlp_logger(monkeypatch: pytest.MonkeyPatch) -> Iterator[RapidataLogger]:
    for name in ("OTLPLogExporter", "BatchLogRecordProcessor"):
        monkeypatch.setattr(logger_module, name, MagicMock())
    rapidata_logger = RapidataLogger("rapidata.test_global_provider")
    rapidata_logger._otlp_enabled = True
    yield rapidata_logger
    unregister_config_handler(rapidata_logger._handle_config_update)
    for handler in rapidata_logger._logger.handlers[:]:
        rapidata_logger._logger.removeHandler(handler)


def test_log_export_leaves_the_global_logger_provider_alone(
    otlp_logger: RapidataLogger,
):
    provider_of_the_application = get_logger_provider()

    otlp_logger.warning("exported")

    assert get_logger_provider() is provider_of_the_application
    assert otlp_logger._otlp_handler in otlp_logger._logger.handlers
    own_processor = logger_module.BatchLogRecordProcessor.return_value
    assert own_processor.on_emit.called or own_processor.emit.called
