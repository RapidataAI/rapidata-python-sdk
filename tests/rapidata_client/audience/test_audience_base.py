"""Tests for assign_job — cost warnings, experiment id, and job queueing.

When job creation returns a costWarning (estimate exceeds balance), assign_job
logs an advisory warning. The job is created regardless; behaviour is otherwise
unchanged. `run_after` resolves to the precedingJobId the API expects.
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock

import pytest
from httpx2 import ConnectError, ReadTimeout

import rapidata.rapidata_client.audience._audience_base as base_module
from rapidata.api_client import rest
from rapidata.api_client.exceptions import ApiException
from rapidata.api_client.models.create_job_endpoint_cost_warning_model import (
    CreateJobEndpointCostWarningModel,
)
from rapidata.rapidata_client.audience._audience_base import RapidataAudienceBase
from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError
from rapidata.rapidata_client.job.rapidata_job import RapidataJob


def _make_audience() -> tuple[RapidataAudienceBase, MagicMock]:
    openapi_service = MagicMock()
    openapi_service.environment = "rapidata.ai"
    audience = RapidataAudienceBase(
        id="aud-1", name="Aud", filters=[], openapi_service=openapi_service
    )
    return audience, openapi_service


def test_assign_job_warns_on_cost_warning(monkeypatch):
    audience, openapi_service = _make_audience()
    response = MagicMock()
    response.job_id = "job-1"
    response.cost_warning = CreateJobEndpointCostWarningModel(
        estimatedCost=120.0, availableBalance=50.0, shortfall=70.0
    )
    response.content_check_skip_denied = None
    openapi_service.order.job_api.job_post.return_value = response

    warn = MagicMock()
    monkeypatch.setattr(base_module.logger, "warning", warn)

    audience.assign_job(MagicMock(id="def-1", name="My Job", revision=1, has_unsaved_changes=False))

    warn.assert_called_once()
    args = warn.call_args.args
    assert "estimate" in args[0].lower()
    # Values are passed as lazy %-args, not pre-formatted into the message.
    assert 120.0 in args
    assert 50.0 in args
    assert 70.0 in args


def test_assign_job_no_warning_when_cost_within_balance(monkeypatch):
    audience, openapi_service = _make_audience()
    response = MagicMock()
    response.job_id = "job-1"
    response.cost_warning = None
    response.content_check_skip_denied = None
    openapi_service.order.job_api.job_post.return_value = response

    warn = MagicMock()
    monkeypatch.setattr(base_module.logger, "warning", warn)

    job = audience.assign_job(MagicMock(id="def-1", name="My Job", revision=1, has_unsaved_changes=False))

    warn.assert_not_called()
    assert job.id == "job-1"


def test_assign_job_sends_no_experiment_id():
    audience, openapi_service = _make_audience()
    response = MagicMock()
    response.job_id = "job-1"
    response.experiment_id = None
    response.cost_warning = None
    response.content_check_skip_denied = None
    openapi_service.order.job_api.job_post.return_value = response

    job = audience.assign_job(MagicMock(id="def-1", name="My Job", revision=1, has_unsaved_changes=False))

    posted_input = openapi_service.order.job_api.job_post.call_args.kwargs[
        "create_job_endpoint_input"
    ]
    assert posted_input.experiment_id is None
    assert job._experiment_id is None


def test_create_job_with_experiment_id_sets_job_experiment_id():
    audience, openapi_service = _make_audience()
    response = MagicMock()
    response.job_id = "job-1"
    response.experiment_id = "exp-1"
    response.cost_warning = None
    response.content_check_skip_denied = None
    openapi_service.order.job_api.job_post.return_value = response

    job = audience._create_job(
        MagicMock(id="def-1", name="My Job", revision=1, has_unsaved_changes=False), experiment_id="exp-1"
    )

    posted_input = openapi_service.order.job_api.job_post.call_args.kwargs[
        "create_job_endpoint_input"
    ]
    assert posted_input.experiment_id == "exp-1"
    assert job._experiment_id == "exp-1"


def test_assign_job_queues_behind_a_job():
    audience, openapi_service = _make_audience()
    response = MagicMock()
    response.job_id = "job-2"
    response.experiment_id = None
    response.cost_warning = None
    response.content_check_skip_denied = None
    openapi_service.order.job_api.job_post.return_value = response

    preceding = RapidataJob(
        job_id="job-1",
        name="First",
        audience_id="aud-1",
        created_at=datetime.now(),
        definition_id="def-1",
        openapi_service=openapi_service,
    )
    audience.assign_job(MagicMock(id="def-2", name="Second", revision=1, has_unsaved_changes=False), run_after=preceding)

    posted_input = openapi_service.order.job_api.job_post.call_args.kwargs[
        "create_job_endpoint_input"
    ]
    assert posted_input.preceding_job_id == "job-1"


def test_assign_job_queues_behind_a_job_id():
    audience, openapi_service = _make_audience()
    response = MagicMock()
    response.job_id = "job-2"
    response.experiment_id = None
    response.cost_warning = None
    response.content_check_skip_denied = None
    openapi_service.order.job_api.job_post.return_value = response

    audience.assign_job(MagicMock(id="def-2", name="Second", revision=1, has_unsaved_changes=False), run_after="job-1")

    posted_input = openapi_service.order.job_api.job_post.call_args.kwargs[
        "create_job_endpoint_input"
    ]
    assert posted_input.preceding_job_id == "job-1"


def test_assign_job_sends_no_preceding_job_by_default():
    audience, openapi_service = _make_audience()
    response = MagicMock()
    response.job_id = "job-1"
    response.experiment_id = None
    response.cost_warning = None
    response.content_check_skip_denied = None
    openapi_service.order.job_api.job_post.return_value = response

    audience.assign_job(MagicMock(id="def-1", name="My Job", revision=1, has_unsaved_changes=False))

    posted_input = openapi_service.order.job_api.job_post.call_args.kwargs[
        "create_job_endpoint_input"
    ]
    assert posted_input.preceding_job_id is None


def _definition() -> MagicMock:
    definition = MagicMock(id="def-1", revision=1, has_unsaved_changes=False)
    definition.name = "My Job"
    return definition


def test_assign_job_is_sent_without_unsafe_retries():
    audience, openapi_service = _make_audience()
    response = MagicMock(job_id="job-1", cost_warning=None)
    response.content_check_skip_denied = None
    rule_during_post: list[bool] = []
    post = openapi_service.order.job_api.job_post
    post.side_effect = lambda **kwargs: (
        rule_during_post.append(rest._unsafe_retries.get()) or response
    )

    audience.assign_job(_definition())

    assert rule_during_post == [False]
    assert rest._unsafe_retries.get() is True


@pytest.mark.parametrize("status_code", [502, 503, 504])
def test_assign_job_says_the_job_may_exist_when_the_gateway_gives_no_answer(
    status_code,
):
    audience, openapi_service = _make_audience()
    openapi_service.order.job_api.job_post.side_effect = RapidataError(
        status_code=status_code, message="Bad Gateway", trace_id="trace-1"
    )

    with pytest.raises(RapidataError) as raised:
        audience.assign_job(_definition())

    assert raised.value.status_code == status_code
    assert raised.value.trace_id == "trace-1"
    assert "the job may have been created" in str(raised.value)
    assert "audience.find_jobs('My Job')" in str(raised.value)
    assert openapi_service.order.job_api.job_post.call_count == 1


def test_assign_job_says_the_job_may_exist_when_the_answer_is_lost():
    audience, openapi_service = _make_audience()
    lost = ApiException(status=0, reason="read timed out")
    lost.__context__ = ReadTimeout("read timed out")
    openapi_service.order.job_api.job_post.side_effect = lost

    with pytest.raises(RapidataError) as raised:
        audience.assign_job(_definition())

    assert "the job may have been created" in str(raised.value)
    assert raised.value.original_exception is lost


def test_assign_job_keeps_an_error_raised_before_the_request_was_sent():
    audience, openapi_service = _make_audience()
    refused = ApiException(status=0, reason="connection refused")
    refused.__context__ = ConnectError("connection refused")
    openapi_service.order.job_api.job_post.side_effect = refused

    with pytest.raises(ApiException) as raised:
        audience.assign_job(_definition())

    assert raised.value is refused


def test_assign_job_keeps_a_rejection():
    audience, openapi_service = _make_audience()
    rejected = RapidataError(status_code=400, message="Unknown job definition")
    openapi_service.order.job_api.job_post.side_effect = rejected

    with pytest.raises(RapidataError) as raised:
        audience.assign_job(_definition())

    assert raised.value is rejected
