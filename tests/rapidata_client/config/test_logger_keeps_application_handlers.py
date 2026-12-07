"""A logging configuration change replaces the SDK's own handlers and nobody else's."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest

from rapidata.rapidata_client.config.logger import RapidataLogger
from rapidata.rapidata_client.config.logging_config import (
    LoggingConfig,
    unregister_config_handler,
)


@pytest.fixture
def sdk_logger() -> Iterator[RapidataLogger]:
    rapidata_logger = RapidataLogger("rapidata.test_application_handlers")
    yield rapidata_logger
    unregister_config_handler(rapidata_logger._handle_config_update)
    for handler in rapidata_logger._logger.handlers[:]:
        rapidata_logger._logger.removeHandler(handler)
        handler.close()


def _config(enable_otlp: bool = False, **kwargs) -> LoggingConfig:
    # model_construct skips __init__, which would reconfigure every registered logger.
    return LoggingConfig.model_construct(enable_otlp=enable_otlp, **kwargs)


def test_a_handler_attached_before_the_first_configuration_stays(
    sdk_logger: RapidataLogger,
):
    application_handler = logging.NullHandler()
    sdk_logger._logger.addHandler(application_handler)

    sdk_logger._update_logger(_config())

    assert application_handler in sdk_logger._logger.handlers


def test_a_configuration_change_keeps_the_applications_handler(
    sdk_logger: RapidataLogger,
):
    sdk_logger._update_logger(_config())
    application_handler = logging.NullHandler()
    sdk_logger._logger.addHandler(application_handler)

    sdk_logger._update_logger(_config(level="DEBUG"))
    sdk_logger._update_logger(_config(level="ERROR"))

    assert application_handler in sdk_logger._logger.handlers


def test_the_sdk_handlers_are_replaced_not_stacked(sdk_logger: RapidataLogger, tmp_path):
    sdk_logger._update_logger(_config(log_file=str(tmp_path / "first.log")))
    first_file = next(
        h for h in sdk_logger._logger.handlers if isinstance(h, logging.FileHandler)
    )

    sdk_logger._update_logger(_config(level="INFO", log_file=str(tmp_path / "second.log")))

    handlers = sdk_logger._logger.handlers
    files = [h for h in handlers if isinstance(h, logging.FileHandler)]
    consoles = [h for h in handlers if type(h) is logging.StreamHandler]
    assert [h.baseFilename for h in files] == [str(tmp_path / "second.log")]
    assert first_file.stream is None  # closed, so the first file is released
    assert [h.level for h in consoles] == [logging.INFO]


def test_turning_export_off_detaches_the_export_handler(sdk_logger: RapidataLogger):
    export_handler = logging.NullHandler()
    sdk_logger._otlp_handler = export_handler
    sdk_logger._otlp_initialized = True
    sdk_logger._update_logger(_config(enable_otlp=True))
    sdk_logger.warning("attaches the export handler")
    assert export_handler in sdk_logger._logger.handlers

    sdk_logger._update_logger(_config())
    sdk_logger.warning("stays detached")

    assert export_handler not in sdk_logger._logger.handlers
