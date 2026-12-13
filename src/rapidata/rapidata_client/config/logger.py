import logging
import threading
from collections.abc import Callable
from typing import Protocol, runtime_checkable

try:
    from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
    from opentelemetry.logs import set_logger_provider
    from opentelemetry.sdk import logs as otel_sdk_logs
    from opentelemetry.sdk.logs import LoggerProvider
    from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
except ImportError:
    from opentelemetry._logs import set_logger_provider
    from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
    from opentelemetry.sdk import _logs as otel_sdk_logs
    from opentelemetry.sdk._logs import LoggerProvider
    from opentelemetry.sdk._logs.export import BatchLogRecordProcessor

from opentelemetry.sdk.resources import Resource
from rapidata import __version__
from .logging_config import LoggingConfig, register_config_handler
from ._telemetry import OTEL_SERVICE_NAME, OTLP_EXPORT_TIMEOUT_SECONDS


def _resolve_logging_handler() -> Callable[..., logging.Handler] | None:
    try:
        from opentelemetry.instrumentation.logging.handler import LoggingHandler

        return LoggingHandler
    except ImportError:
        return getattr(otel_sdk_logs, "LoggingHandler", None)


@runtime_checkable
class LoggerProtocol(Protocol):
    """Protocol that defines the logger interface for type checking."""

    def debug(self, msg: object, *args, **kwargs) -> None: ...
    def info(self, msg: object, *args, **kwargs) -> None: ...
    def warning(self, msg: object, *args, **kwargs) -> None: ...
    def warn(self, msg: object, *args, **kwargs) -> None: ...
    def error(self, msg: object, *args, **kwargs) -> None: ...
    def exception(self, msg: object, *args, exc_info=True, **kwargs) -> None: ...
    def critical(self, msg: object, *args, **kwargs) -> None: ...
    def fatal(self, msg: object, *args, **kwargs) -> None: ...
    def log(self, level: int, msg: object, *args, **kwargs) -> None: ...
    def isEnabledFor(self, level: int) -> bool: ...
    def getEffectiveLevel(self) -> int: ...
    def setLevel(self, level: int | str) -> None: ...
    def addHandler(self, handler: logging.Handler) -> None: ...
    def removeHandler(self, handler: logging.Handler) -> None: ...
    @property
    def handlers(self) -> list[logging.Handler]: ...
    @property
    def level(self) -> int: ...
    @property
    def name(self) -> str: ...


class RapidataLogger:
    """Logger implementation that updates when the configuration changes."""

    def __init__(self, name: str = "rapidata"):
        self._logger = logging.getLogger(name)
        self._otlp_initialized = False
        self._init_lock = threading.Lock()
        self._otlp_handler = None
        self._otlp_enabled = True  # Default to enabled
        self._otlp_attached = False
        self._environment = "rapidata.ai"
        self._own_handlers: list[logging.Handler] = []

        # Register this logger to receive configuration updates
        register_config_handler(self._handle_config_update)

    def _handle_config_update(self, config: LoggingConfig) -> None:
        """Handle configuration updates."""
        self._update_logger(config)

    def _ensure_otlp_initialized(self) -> None:
        """Lazily initialize OTLP logging on first use."""
        if self._otlp_initialized:
            return

        with self._init_lock:
            if self._otlp_initialized:
                return

            handler_class = _resolve_logging_handler()
            if handler_class is None:
                self._otlp_initialized = True
                return

            try:
                logger_provider = LoggerProvider(
                    resource=Resource.create(
                        {
                            "service.name": OTEL_SERVICE_NAME,
                            "service.version": __version__,
                        }
                    ),
                )
                set_logger_provider(logger_provider)

                exporter = OTLPLogExporter(
                    endpoint=f"https://otlp-sdk.{self._environment}/v1/logs",
                    timeout=OTLP_EXPORT_TIMEOUT_SECONDS,
                )

                processor = BatchLogRecordProcessor(
                    exporter,
                    max_queue_size=2048,
                    export_timeout_millis=OTLP_EXPORT_TIMEOUT_SECONDS * 1000,
                    max_export_batch_size=512,
                )

                logger_provider.add_log_record_processor(processor)

                # OTLP handler - captures DEBUG and above
                self._otlp_handler = handler_class(logger_provider=logger_provider)
                self._otlp_handler.setLevel(logging.DEBUG)  # OTLP gets everything

                self._otlp_initialized = True

            except Exception as e:
                self._logger.warning(f"Failed to initialize OTLP logging: {e}")
                import traceback

                traceback.print_exc()

    def _update_logger(self, config: LoggingConfig) -> None:
        """Update the logger based on the new configuration."""
        self._otlp_enabled = config.enable_otlp
        self._otlp_attached = False
        self._environment = config.environment

        # Console handler with configurable level
        console_handler = logging.StreamHandler()
        console_level = getattr(logging, config.level.upper())
        console_handler.setLevel(console_level)
        console_formatter = logging.Formatter(config.format)
        console_handler.setFormatter(console_formatter)

        # Configure the logger
        self._logger.setLevel(logging.DEBUG)  # Logger must allow DEBUG for OTLP

        # Replace only the handlers this class added: the application's own stay attached.
        for handler in self._own_handlers:
            self._logger.removeHandler(handler)
            handler.close()
        if self._otlp_handler is not None:
            self._logger.removeHandler(self._otlp_handler)

        self._own_handlers = [console_handler]

        # Add file handler if log_file is provided
        if config.log_file:
            file_handler = logging.FileHandler(config.log_file)
            file_handler.setLevel(console_level)  # Use same level as console
            file_formatter = logging.Formatter(config.format)
            file_handler.setFormatter(file_formatter)
            self._own_handlers.append(file_handler)

        for handler in self._own_handlers:
            self._logger.addHandler(handler)

    def _maybe_attach_otlp(self) -> None:
        """Attach OTLP handler to the logger if enabled and not yet attached."""
        if not self._otlp_enabled or self._otlp_attached:
            return

        self._ensure_otlp_initialized()
        if self._otlp_handler and self._otlp_handler not in self._logger.handlers:
            self._logger.addHandler(self._otlp_handler)
        self._otlp_attached = True

    def __getattr__(self, name: str) -> object:
        """Delegate attribute access to the underlying logger."""
        self._maybe_attach_otlp()
        return getattr(self._logger, name)


logger: LoggerProtocol = RapidataLogger()  # type: ignore[assignment]
