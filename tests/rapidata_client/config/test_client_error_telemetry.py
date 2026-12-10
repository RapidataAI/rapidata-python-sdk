from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from rapidata.api_client.exceptions import ApiException
from rapidata.rapidata_client.api.rapidata_api_client import (
    RapidataApiClient,
    suppress_rapidata_error_logging,
)
from rapidata.rapidata_client.config.tracer import SpanContextManagerWrapper
from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError


@pytest.mark.parametrize("status_code", [400, 401, 403, 404, 409, 422, 429])
def test_is_client_error_true_for_expected_4xx(status_code: int) -> None:
    assert RapidataError(
        status_code=status_code, message="client error"
    ).is_client_error


@pytest.mark.parametrize("status_code", [None, 0, 200, 408, 500, 502, 503])
def test_is_client_error_false_for_timeouts_5xx_and_network_errors(
    status_code: int | None,
) -> None:
    assert not RapidataError(status_code=status_code, message="fault").is_client_error


@pytest.mark.parametrize("status_code", [401, 403])
def test_is_auth_error_true_for_401_and_403(status_code: int) -> None:
    assert RapidataError(status_code=status_code, message="auth error").is_auth_error


@pytest.mark.parametrize(
    "status_code", [None, 0, 200, 400, 404, 408, 409, 422, 429, 500]
)
def test_is_auth_error_false_for_non_auth_errors(
    status_code: int | None,
) -> None:
    assert not RapidataError(status_code=status_code, message="error").is_auth_error


def _make_in_memory_tracer():
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider.get_tracer("test"), exporter


@pytest.mark.parametrize("status_code", [401, 403])
def test_span_stays_unset_on_auth_error(status_code: int) -> None:
    otel_tracer, exporter = _make_in_memory_tracer()

    with pytest.raises(RapidataError) as exc_info:
        with SpanContextManagerWrapper(
            otel_tracer.start_as_current_span("RapidataLeaderboard.jobs"),
            session_id="sess-1",
        ):
            raise RapidataError(status_code=status_code, message="Forbidden")

    assert exc_info.value.status_code == status_code
    spans = exporter.get_finished_spans()
    assert len(spans) == 1
    assert spans[0].status.status_code == StatusCode.UNSET
    assert spans[0].attributes is not None
    assert spans[0].attributes.get("http.response.status_code") == status_code
    assert spans[0].attributes.get("rapidata.error.disposition") == "acceptable"
    assert (
        spans[0].attributes.get("rapidata.error.mute_reason")
        == f"acceptable:http_{status_code}"
    )
    assert spans[0].events == ()


@pytest.mark.parametrize(
    "exc",
    [
        RapidataError(status_code=400, message="Bad Request"),
        RapidataError(status_code=404, message="Not Found"),
        RapidataError(status_code=408, message="Request Timeout"),
        RapidataError(status_code=422, message="Unprocessable Entity"),
        RapidataError(status_code=500, message="Internal Server Error"),
        RapidataError(status_code=None, message="Connection reset"),
        RuntimeError("unexpected SDK bug"),
    ],
)
def test_span_marked_error_for_non_auth_and_sdk_faults(exc: Exception) -> None:
    otel_tracer, exporter = _make_in_memory_tracer()

    with pytest.raises(type(exc)):
        with SpanContextManagerWrapper(
            otel_tracer.start_as_current_span("RapidataLeaderboard.jobs"),
            session_id="sess-1",
        ):
            raise exc

    spans = exporter.get_finished_spans()
    assert len(spans) == 1
    assert spans[0].status.status_code == StatusCode.ERROR


def test_response_deserialize_logs_warning_for_auth_and_error_for_others() -> None:
    client = RapidataApiClient()
    fake_response = MagicMock()

    with (
        patch(
            "rapidata.rapidata_client.api.rapidata_api_client.ApiClient.response_deserialize",
            side_effect=ApiException(status=403, reason="Forbidden"),
        ),
        patch("rapidata.rapidata_client.api.rapidata_api_client.logger") as mock_logger,
    ):
        with pytest.raises(RapidataError) as exc_info:
            client.response_deserialize(fake_response)
        assert exc_info.value.status_code == 403
        mock_logger.warning.assert_called_once()
        mock_logger.error.assert_not_called()

    with (
        patch(
            "rapidata.rapidata_client.api.rapidata_api_client.ApiClient.response_deserialize",
            side_effect=ApiException(status=400, reason="Bad Request"),
        ),
        patch("rapidata.rapidata_client.api.rapidata_api_client.logger") as mock_logger,
    ):
        with pytest.raises(RapidataError) as exc_info:
            client.response_deserialize(fake_response)
        assert exc_info.value.status_code == 400
        mock_logger.error.assert_called_once()
        mock_logger.warning.assert_not_called()

    with (
        patch(
            "rapidata.rapidata_client.api.rapidata_api_client.ApiClient.response_deserialize",
            side_effect=ApiException(status=500, reason="Server Error"),
        ),
        patch("rapidata.rapidata_client.api.rapidata_api_client.logger") as mock_logger,
    ):
        with pytest.raises(RapidataError) as exc_info:
            client.response_deserialize(fake_response)
        assert exc_info.value.status_code == 500
        mock_logger.error.assert_called_once()
        mock_logger.warning.assert_not_called()


def test_response_deserialize_respects_suppress_logging_for_4xx() -> None:
    client = RapidataApiClient()
    fake_response = MagicMock()

    with (
        patch(
            "rapidata.rapidata_client.api.rapidata_api_client.ApiClient.response_deserialize",
            side_effect=ApiException(status=404, reason="Not Found"),
        ),
        patch("rapidata.rapidata_client.api.rapidata_api_client.logger") as mock_logger,
    ):
        with suppress_rapidata_error_logging():
            with pytest.raises(RapidataError):
                client.response_deserialize(fake_response)
        mock_logger.debug.assert_called_once()
        mock_logger.warning.assert_not_called()
        mock_logger.error.assert_not_called()
