"""job.estimated_cost on a job that has not started.

A job is priced from its rapids, which exist once it starts. Until then the
endpoint answers "not ready" (an empty body or a 409), for hours when the job
waits for a reviewer or for the job before it, so the property must raise at
once instead of polling for five minutes.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import rapidata.rapidata_client.job.cost as cost_module
from rapidata.api_client.models.audience_job_state import AudienceJobState
from rapidata.api_client.models.review_reason_model import ReviewReasonModel
from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError
from rapidata.rapidata_client.job.cost import CostEstimate
from rapidata.rapidata_client.job.rapidata_job import RapidataJob

ESTIMATE = MagicMock(estimated_cost=0.48, datapoint_count=12, required_responses=120)
NOT_READY = RapidataError(status_code=409, message="The estimate is not ready")


@pytest.fixture
def sleeps(monkeypatch) -> list[float]:
    slept: list[float] = []
    monkeypatch.setattr(cost_module, "sleep", slept.append)
    return slept


def _job(state: str, estimates: list, review_reason=None) -> RapidataJob:
    service = MagicMock()
    service.environment = "rapidata.ai"
    service.order.job_api.job_job_id_get.return_value = MagicMock(
        state=AudienceJobState(state), review_reason=review_reason
    )
    service.order.job_api.job_job_id_cost_estimate_get.side_effect = estimates
    return RapidataJob(
        job_id="job-1",
        name="My Job",
        audience_id="aud-1",
        created_at=MagicMock(),
        definition_id="def-1",
        openapi_service=service,
    )


@pytest.mark.parametrize("not_ready", [None, NOT_READY])
def test_a_queued_job_raises_at_once_and_names_the_definition(not_ready, sleeps):
    job = _job("Queued", [not_ready])

    with pytest.raises(Exception) as raised:
        job.estimated_cost

    assert "is queued behind another job" in str(raised.value)
    assert "get_job_definition_by_id('def-1').estimated_cost" in str(raised.value)
    assert sleeps == []


def test_a_job_in_review_raises_at_once_with_the_review_reason(sleeps):
    job = _job("ManualApproval", [None], ReviewReasonModel.CONTENTFLAGGED)

    with pytest.raises(Exception) as raised:
        job.estimated_cost

    assert "is being reviewed (ContentFlagged)" in str(raised.value)
    assert sleeps == []


def test_a_started_job_still_waits_for_its_estimate(sleeps):
    job = _job("Running", [None, NOT_READY, ESTIMATE])

    assert job.estimated_cost == CostEstimate(
        estimated_cost=0.48, datapoint_count=12, required_responses=120
    )
    assert len(sleeps) == 2


def test_a_priced_job_is_not_asked_for_its_state(sleeps):
    job = _job("Running", [ESTIMATE])

    job.estimated_cost

    job._openapi_service.order.job_api.job_job_id_get.assert_not_called()
