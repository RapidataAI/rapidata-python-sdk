from urllib.parse import urlsplit
from rapidata._agent_hint import require_agent_guide
from typing import Optional, Any
from rapidata.api_client.api_client import (
    ApiClient,
    rest,
    ApiResponse,
    ApiResponseT,
)
from rapidata.api_client.exceptions import ApiException
import json
import threading
import weakref
from contextlib import contextmanager
from rapidata.rapidata_client.config import logger, tracer
from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError
from opentelemetry import trace
from opentelemetry.trace import format_trace_id, format_span_id, Link, SpanContext
from opentelemetry.sdk.trace.id_generator import RandomIdGenerator


# Thread-local storage for controlling error logging
_thread_local = threading.local()

# Header the backend echoes the trace id on. Responses generated before a
# handler runs — a Kestrel request-timeout 408, an LB-generated error — have
# no problem+json body, so this header is the only place the id survives.
_TRACE_ID_HEADER = "x-trace-id"


def _trace_id_from_headers(headers: Any) -> Optional[str]:
    """Read the trace id from response headers, case-insensitively."""
    if not headers:
        return None
    try:
        items = headers.items()
    except AttributeError:
        return None

    for name, value in items:
        if isinstance(name, str) and name.lower() == _TRACE_ID_HEADER:
            return value if isinstance(value, str) and value else None
    return None


# Module-level state recording whether the installed SDK is outdated.
# Populated by RapidataClient._check_version and read when formatting
# API errors so the user sees the outdated-version hint even if they
# missed the startup notice.
_sdk_outdated_info: Optional[dict[str, str]] = None


def mark_sdk_outdated(current_version: str, latest_version: str) -> None:
    """Record that the installed SDK is behind the latest release."""
    global _sdk_outdated_info
    _sdk_outdated_info = {
        "current": current_version,
        "latest": latest_version,
    }


def format_outdated_sdk_note() -> Optional[str]:
    """Build the human-readable outdated-SDK note, or None if not outdated.

    Used by RapidataError and LazyValidatedModel to append the same hint to
    their error messages when the installed SDK is behind the latest release.
    """
    info = _sdk_outdated_info
    if not info:
        return None
    current = info.get("current")
    latest = info.get("latest")
    return (
        f"Note: Your Rapidata SDK is outdated (installed: {current}, "
        f"latest: {latest}). This error may be caused by the SDK being "
        f"out of sync with the API - please upgrade and try again."
    )


@contextmanager
def suppress_rapidata_error_logging():
    """Context manager to suppress error logging for RapidataApiClient calls."""
    old_value = getattr(_thread_local, "suppress_error_logging", False)
    _thread_local.suppress_error_logging = True
    try:
        yield
    finally:
        _thread_local.suppress_error_logging = old_value


def _should_suppress_error_logging() -> bool:
    """Check if error logging should be suppressed for the current thread."""
    return getattr(_thread_local, "suppress_error_logging", False)


@contextmanager
def optional_api_call(description: str):
    """Mark a block as non-critical / best-effort.

    Inside the block:
      - RapidataApiClient errors are logged at DEBUG instead of ERROR
        (via suppress_rapidata_error_logging).
      - Any exception that escapes the block is caught and logged at
        DEBUG as well. The caller never sees it.

    Use for best-effort calls like version checks, telemetry, or
    feature-flag lookups where failure must not impact the user.
    """
    with suppress_rapidata_error_logging():
        try:
            yield
        except Exception as e:
            logger.debug("Optional call '%s' failed: %s", description, e)


def _close_session(rest_client: rest.RESTClientObject) -> None:
    session: Any = rest_client.session
    if session is not None:
        session.close()


class RapidataApiClient(ApiClient):
    """Custom API client that wraps errors in RapidataError."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.id_generator = RandomIdGenerator()
        # A socket left to the garbage collector raises ResourceWarning, an error under -W error.
        weakref.finalize(self, _close_session, self.rest_client)

    def call_api(
        self,
        method,
        url,
        header_params=None,
        body=None,
        post_params=None,
        _request_timeout=None,
    ) -> rest.RESTResponse:
        if method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
            # Benchmark listing sends its filters in a POST body.
            if not (
                method.upper() == "POST"
                and urlsplit(url).path == "/benchmark-view/query"
            ):
                require_agent_guide()

        current_span = trace.get_current_span()

        # Initialize header_params if it's None
        if header_params is None:
            header_params = {}

        # Add tracing headers if we have a valid span
        if not current_span.is_recording():
            return super().call_api(
                method,
                url,
                header_params,
                body,
                post_params,
                _request_timeout,
            )

        current_span_context = current_span.get_span_context()

        # Generate a new trace ID for backend communication
        # This separates the backend trace from the SDK trace
        backend_trace_id = self.id_generator.generate_trace_id()
        backend_span_id = self.id_generator.generate_span_id()

        # Create a new span context for the backend trace
        backend_span_context = SpanContext(
            trace_id=backend_trace_id,
            span_id=backend_span_id,
            is_remote=True,
            trace_flags=current_span_context.trace_flags,
        )

        # Create a link from current SDK span to the backend trace
        link_to_backend = Link(backend_span_context)

        # Create a link from backend trace back to the original SDK span
        link_back_to_sdk = Link(current_span_context)

        # Create a span in the current SDK trace that links to the backend
        with tracer.start_span(
            f"{str(method).upper()} {url}",
            links=[link_to_backend],
        ) as sdk_request_span:
            # Set attributes on the SDK span
            sdk_request_span.set_attribute("http.method", method)
            sdk_request_span.set_attribute("http.target", url)
            sdk_request_span.set_attribute(
                "rapidata.backend_trace_id", format_trace_id(backend_trace_id)
            )
            sdk_request_span.set_attribute(
                "rapidata.original_trace_id",
                format_trace_id(current_span_context.trace_id),
            )

            # Now create the initial span for the backend trace that will be sent
            # This span will be the starting point for the backend trace
            with tracer.start_span(
                f"{str(method).upper()} {url}",
                context=trace.set_span_in_context(
                    trace.NonRecordingSpan(backend_span_context)
                ),
                links=[link_back_to_sdk],
            ) as backend_initial_span:
                # Set attributes on the backend initial span
                backend_initial_span.set_attribute("http.method", method)
                backend_initial_span.set_attribute("http.target", url)
                backend_initial_span.set_attribute(
                    "rapidata.trace_type", "backend_start"
                )
                backend_initial_span.set_attribute(
                    "rapidata.sdk_trace_id",
                    format_trace_id(current_span_context.trace_id),
                )

                # Format the traceparent header with the backend trace ID
                # The backend will receive this and continue the trace
                header_params["traceparent"] = (
                    "00-"
                    + format_trace_id(backend_trace_id)
                    + "-"
                    + format_span_id(backend_initial_span.get_span_context().span_id)
                    + "-"
                    + f"{backend_span_context.trace_flags:02x}"
                )

                response = super().call_api(
                    method,
                    url,
                    header_params,
                    body,
                    post_params,
                    _request_timeout,
                )
                status = getattr(response, "status", None)
                if isinstance(status, int):
                    sdk_request_span.set_attribute("http.response.status_code", status)
                return response

    def response_deserialize(
        self,
        response_data: rest.RESTResponse,
        response_types_map: Optional[dict[str, ApiResponseT]] = None,
    ) -> ApiResponse[ApiResponseT]:
        """Override the response_deserialize method to catch and convert exceptions."""
        try:
            return super().response_deserialize(response_data, response_types_map)
        except ApiException as e:
            status_code = getattr(e, "status", None)
            message = str(e)
            details = None

            # Extract more detailed error message from response body if available
            if hasattr(e, "body") and e.body:
                try:
                    body_json = json.loads(e.body)
                    if isinstance(body_json, dict):
                        if "message" in body_json:
                            message = body_json["message"]
                        elif "error" in body_json:
                            message = body_json["error"]

                        # Store the full error details for debugging
                        details = body_json
                except (json.JSONDecodeError, AttributeError):
                    # If we can't parse the body as JSON, use the original message
                    pass

            error_formatted = RapidataError(
                status_code=status_code,
                message=message,
                original_exception=e,
                details=details,
                trace_id=_trace_id_from_headers(getattr(e, "headers", None)),
            )

            # Auth 401/403 responses stay at WARNING so OTel error dashboards track non-auth faults.
            if _should_suppress_error_logging():
                logger.debug("Suppressed Error: %s", error_formatted)
            elif error_formatted.is_auth_error:
                logger.warning("Error: %s", error_formatted)
            else:
                logger.error("Error: %s", error_formatted)

            raise error_formatted from None
