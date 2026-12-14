"""A collector that does not answer must not hold a finished script for long: both exporters get a short timeout."""

from __future__ import annotations

import sys
from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.config.logger import RapidataLogger
from rapidata.rapidata_client.config.logging_config import unregister_config_handler
from rapidata.rapidata_client.config.tracer import RapidataTracer

# `rapidata.rapidata_client.config.logger` and `.tracer` as attributes are the instances, not the modules.
logger_module = sys.modules["rapidata.rapidata_client.config.logger"]
tracer_module = sys.modules["rapidata.rapidata_client.config.tracer"]

LONGEST_WAIT_PER_SIGNAL = 5


def test_log_exporter_gives_up_after_a_few_seconds(monkeypatch: pytest.MonkeyPatch):
    for name in ("OTLPLogExporter", "BatchLogRecordProcessor", "set_logger_provider"):
        monkeypatch.setattr(logger_module, name, MagicMock(), raising=False)
    rapidata_logger = RapidataLogger("rapidata.test_export_timeout")
    rapidata_logger._otlp_enabled = True

    rapidata_logger.warning("exported")

    unregister_config_handler(rapidata_logger._handle_config_update)
    for handler in rapidata_logger._logger.handlers[:]:
        rapidata_logger._logger.removeHandler(handler)
    timeout = logger_module.OTLPLogExporter.call_args.kwargs["timeout"]
    assert 0 < timeout <= LONGEST_WAIT_PER_SIGNAL


def test_trace_exporter_gives_up_after_a_few_seconds(monkeypatch: pytest.MonkeyPatch):
    for name in ("OTLPSpanExporter", "BatchSpanProcessor"):
        monkeypatch.setattr(tracer_module, name, MagicMock())
    rapidata_tracer = RapidataTracer("rapidata.test_export_timeout")
    rapidata_tracer._enabled = True

    rapidata_tracer.start_span("exported").end()

    unregister_config_handler(rapidata_tracer._handle_config_update)
    timeout = tracer_module.OTLPSpanExporter.call_args.kwargs["timeout"]
    assert 0 < timeout <= LONGEST_WAIT_PER_SIGNAL
