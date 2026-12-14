from typing import Protocol, runtime_checkable, Any
import threading
import platform
import sys
import os
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.resources import Resource
from rapidata import __version__
from rapidata._agent_hint import agent_trace_attributes, detected_coding_agent
from .logging_config import LoggingConfig, register_config_handler
from ._telemetry import OTEL_SERVICE_NAME, OTLP_EXPORT_TIMEOUT_SECONDS
from rapidata.rapidata_client.config import logger
from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError


def get_system_attributes() -> dict[str, str | int | bool | None]:
    """Gather system telemetry for traces."""
    try:
        attrs: dict[str, str | int | bool | None] = {
            "system.os": platform.system(),
            "system.os.version": platform.release(),
            "system.arch": platform.machine(),
            "python.version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            "process.cpu_count": os.cpu_count(),
        }
        agent = detected_coding_agent()
        attrs["agent.detected"] = agent is not None
        if agent:
            attrs["agent.name"] = agent
            attrs.update(agent_trace_attributes())
        logger.debug(f"System attributes: {attrs}")
        return attrs
    except Exception:
        logger.debug("Failed to get system attributes, returning empty dict")
        return {}


@runtime_checkable
class TracerProtocol(Protocol):
    """Protocol that defines the tracer interface for type checking."""

    def start_span(self, name: str, *args, **kwargs) -> Any: ...
    def start_as_current_span(self, name: str, *args, **kwargs) -> Any: ...
    def set_session_id(self, session_id: str) -> None: ...
    def set_user_info(self, client_id: str, email: str) -> None: ...
    def fail_current_span(self, message: str | None = None) -> None: ...


class NoOpSpan:
    """A no-op span that does nothing when tracing is disabled."""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def set_attribute(self, *args, **kwargs):
        pass

    def set_status(self, *args, **kwargs):
        pass

    def add_event(self, *args, **kwargs):
        pass

    def end(self, *args, **kwargs):
        pass

    def __getattr__(self, name: str) -> Any:
        """Return self for any method call to maintain chainability."""
        return lambda *args, **kwargs: self


class NoOpTracer:
    """A no-op tracer that returns no-op spans when tracing is disabled."""

    def start_span(self, name: str, *args, **kwargs) -> NoOpSpan:
        return NoOpSpan()

    def start_as_current_span(self, name: str, *args, **kwargs) -> NoOpSpan:
        return NoOpSpan()

    def set_session_id(self, session_id: str) -> None:
        pass

    def set_user_info(self, client_id: str, email: str) -> None:
        pass

    def fail_current_span(self, message: str | None = None) -> None:
        pass

    def __getattr__(self, name: str) -> Any:
        """Delegate to no-op behavior."""
        return lambda *args, **kwargs: NoOpSpan()


class SpanContextManagerWrapper:
    """Wrapper for span context managers to add session_id on enter."""

    def __init__(
        self,
        context_manager: Any,
        session_id: str | None,
        client_id: str | None = None,
        email: str | None = None,
    ):
        self._context_manager = context_manager
        self._span: Any = None
        self.session_id = session_id
        self.client_id = client_id
        self.email = email

    def __enter__(self):
        span = self._context_manager.__enter__()
        self._span = span
        if hasattr(span, "set_attribute"):
            if self.session_id:
                span.set_attribute("SDK.session.id", self.session_id)
            if self.client_id:
                span.set_attribute("identity", self.client_id)
            if self.email:
                span.set_attribute("email", self.email)
        return span

    def __exit__(self, exc_type, exc_val, exc_tb):
        if isinstance(exc_val, RapidataError) and exc_val.is_auth_error:
            if (
                self._span is not None
                and hasattr(self._span, "set_attribute")
                and exc_val.status_code is not None
            ):
                self._span.set_attribute(
                    "http.response.status_code", exc_val.status_code
                )
                self._span.set_attribute("rapidata.error.disposition", "acceptable")
                self._span.set_attribute(
                    "rapidata.error.mute_reason",
                    f"acceptable:http_{exc_val.status_code}",
                )
            return self._context_manager.__exit__(None, None, None)
        return self._context_manager.__exit__(exc_type, exc_val, exc_tb)


class RapidataTracer:
    """Tracer implementation that updates when the configuration changes."""

    def __init__(self, name: str = __name__):
        self._name = name
        self._otlp_initialized = False
        self._init_lock = threading.Lock()
        self._tracer_provider = None
        self._real_tracer = None
        self._no_op_tracer = NoOpTracer()
        self._enabled = True
        self._environment = "rapidata.ai"
        self._mixed_environments = False
        self.session_id: str | None = None
        self.client_id: str | None = None
        self.email: str | None = None

        register_config_handler(self._handle_config_update)

    def _handle_config_update(self, config: LoggingConfig) -> None:
        """Handle configuration updates."""
        self._update_tracer(config)

    def _update_tracer(self, config: LoggingConfig) -> None:
        """Update the tracer based on the new configuration."""
        with self._init_lock:
            if not self._otlp_initialized:
                self._environment = config.environment
            elif self._environment != config.environment:
                self._mixed_environments = True
            self._enabled = config.should_export_otlp() and not self._mixed_environments

    def _ensure_initialized(self) -> None:
        """Lazily initialize OTLP tracing on first use."""
        if self._otlp_initialized:
            return

        with self._init_lock:
            if self._otlp_initialized:
                return

            try:
                resource_attributes = {
                    "service.name": OTEL_SERVICE_NAME,
                    "service.version": __version__,
                    **get_system_attributes(),
                }

                resource = Resource.create(resource_attributes)

                self._tracer_provider = TracerProvider(resource=resource)

                exporter = OTLPSpanExporter(
                    endpoint=f"https://otlp-sdk.{self._environment}/v1/traces",
                    timeout=OTLP_EXPORT_TIMEOUT_SECONDS,
                )

                span_processor = BatchSpanProcessor(exporter)
                self._tracer_provider.add_span_processor(span_processor)

                self._real_tracer = self._tracer_provider.get_tracer(self._name)
                self._otlp_initialized = True

            except Exception as e:
                logger.warning(f"Failed to initialize tracing: {e}")
                self._enabled = False

    def _add_attributes_to_span(self, span: Any) -> Any:
        """Add session and user attributes to a span."""
        if hasattr(span, "set_attribute"):
            if self.session_id:
                span.set_attribute("SDK.session.id", self.session_id)
            if self.client_id:
                span.set_attribute("identity", self.client_id)
            if self.email:
                span.set_attribute("email", self.email)
        return span

    def start_span(self, name: str, *args, **kwargs) -> Any:
        """Start a span, or return a no-op span if tracing is disabled."""
        if self._enabled:
            self._ensure_initialized()
            if self._real_tracer:
                span = self._real_tracer.start_span(name, *args, **kwargs)
                return self._add_attributes_to_span(span)
        return self._no_op_tracer.start_span(name, *args, **kwargs)

    def start_as_current_span(self, name: str, *args, **kwargs) -> Any:
        """Start a span as current, or return a no-op span if tracing is disabled."""
        if self._enabled:
            self._ensure_initialized()
            if self._real_tracer:
                context_manager = self._real_tracer.start_as_current_span(
                    name, *args, **kwargs
                )
                return SpanContextManagerWrapper(
                    context_manager, self.session_id, self.client_id, self.email
                )
        return self._no_op_tracer.start_as_current_span(name, *args, **kwargs)

    def set_session_id(self, session_id: str) -> None:
        self.session_id = session_id
        logger.debug(f"Session ID set to: {self.session_id}")

    def set_user_info(self, client_id: str, email: str) -> None:
        self.client_id = client_id
        self.email = email
        logger.debug(
            f"User info set - client_id: {self.client_id}, email: {self.email}"
        )

    def fail_current_span(self, message: str | None = None) -> None:
        """Mark the current span as errored."""
        span = trace.get_current_span()
        if span.is_recording():
            span.set_status(Status(StatusCode.ERROR, message))

    def __getattr__(self, name: str) -> Any:
        """Delegate attribute access to the appropriate tracer."""
        if self._enabled:
            self._ensure_initialized()
            if self._real_tracer:
                return getattr(self._real_tracer, name)
        return getattr(self._no_op_tracer, name)


# Create the main tracer instance - type checkers will see it as TracerProtocol
tracer: TracerProtocol = RapidataTracer()  # type: ignore[assignment]
