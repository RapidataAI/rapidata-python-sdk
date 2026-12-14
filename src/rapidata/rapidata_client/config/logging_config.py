from __future__ import annotations

import os
import sys
from typing import Any, Callable

from pydantic import BaseModel, Field, PrivateAttr, model_validator

from rapidata.rapidata_client.config import logger
from rapidata.rapidata_client.config._env_utils import apply_env_overrides

_OTLP_COLLECTOR_ENVIRONMENTS = frozenset({"rapidata.ai", "rabbitdata.ch"})


def _running_under_pytest() -> bool:
    """Return True when the importing process is a pytest run."""
    return "PYTEST_CURRENT_TEST" in os.environ or "pytest" in sys.modules


def _default_enable_otlp() -> bool:
    """Return the default for enable_otlp, respecting the RAPIDATA_DISABLE_OTLP env var."""
    if os.environ.get("RAPIDATA_DISABLE_OTLP", "0").lower() in ("1", "true", "yes"):
        return False
    # Test suites drive the SDK with mocks; their validation failures are
    # indistinguishable from customer errors once they reach the collector.
    return not _running_under_pytest()


ConfigUpdateHandler = Callable[["LoggingConfig"], None]
_config_handlers: list[ConfigUpdateHandler] = []


def register_config_handler(handler: ConfigUpdateHandler) -> None:
    """Register a handler to be called when the logging configuration updates."""
    _config_handlers.append(handler)


def unregister_config_handler(handler: ConfigUpdateHandler) -> None:
    """Unregister a previously registered handler."""
    if handler in _config_handlers:
        _config_handlers.remove(handler)


class LoggingConfig(BaseModel):
    """
    Holds the configuration for the logging process.

    Attributes:
        level (str): The logging level. Defaults to "WARNING".
        log_file (str | None): The logging file. Defaults to None.
        format (str): The logging format. Defaults to "%(asctime)s - %(name)s - %(levelname)s - %(message)s".
        silent_mode (bool): Whether to disable the prints and progress bars. Does NOT affect the logging. Defaults to False.
        enable_otlp (bool): Allow OpenTelemetry logs and traces. Defaults to True except
            under pytest or with RAPIDATA_DISABLE_OTLP=1. Clients targeting different
            environments stop export for the rest of the process.
        environment (str): The API environment the client targets, used to derive the
            OTLP collector host (``otlp-sdk.<environment>``). Set by RapidataClient.
    """

    @model_validator(mode="before")
    @classmethod
    def _apply_env_vars(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return apply_env_overrides(cls.model_fields, data)
        return data

    level: str = Field(default="WARNING")
    log_file: str | None = Field(default=None)
    format: str = Field(default="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    silent_mode: bool = Field(default=False)
    enable_otlp: bool = Field(default_factory=_default_enable_otlp)
    environment: str = Field(default="rapidata.ai")
    _client_environments: set[str] = PrivateAttr(default_factory=set)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._notify_handlers()

    def set_client_environment(self, environment: str) -> None:
        # Clients can outlive a period with export disabled or start before either exporter exists.
        self._client_environments.add(environment)
        self.environment = environment

    def should_export_otlp(self) -> bool:
        return (
            self.enable_otlp
            and self.environment in _OTLP_COLLECTOR_ENVIRONMENTS
            and self._client_environments.issubset({self.environment})
        )

    def __setattr__(self, name: str, value) -> None:
        super().__setattr__(name, value)
        # Sync enable_otlp to env var so child processes (e.g. Ray workers) inherit it
        if name == "enable_otlp":
            if value:
                os.environ.pop("RAPIDATA_DISABLE_OTLP", None)
            else:
                os.environ["RAPIDATA_DISABLE_OTLP"] = "1"
        self._notify_handlers()

    def _notify_handlers(self) -> None:
        """Notify all registered handlers that the configuration has updated."""
        for handler in _config_handlers:
            try:
                handler(self)
            except Exception as e:
                logger.warning(f"Warning: Config handler failed: {e}")
