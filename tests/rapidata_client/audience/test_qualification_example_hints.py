"""The hints about an audience without annotators name the number of examples the API asks for.

They said "at least 3", but start_recruiting() needs as many examples as the
audience's min_tasks, which is 10 unless it was set.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import rapidata.rapidata_client.audience.rapidata_audience as audience_module
from rapidata.api_client.models.audience_job_state import AudienceJobState
from rapidata.api_client.models.audience_status import AudienceStatus
from rapidata.rapidata_client.audience.rapidata_audience import RapidataAudience
from rapidata.rapidata_client.job.rapidata_job import RapidataJob

EXPECTED = "as its min_tasks (10 by default, never fewer than 3)"


def test_the_assign_job_warning_names_min_tasks(monkeypatch):
    audience = RapidataAudience(
        id="aud-1", name="Aud", filters=[], openapi_service=MagicMock()
    )
    monkeypatch.setattr(
        audience, "get_recruiting_metrics", lambda: MagicMock(graduated=0, distilling=0)
    )
    warning = MagicMock()
    monkeypatch.setattr(audience_module.logger, "warning", warning)

    audience._warn_if_no_graduated_annotators(MagicMock())

    message = warning.call_args.args[0]
    assert EXPECTED in message
    assert "at least 3" not in message


def test_the_stuck_job_error_names_min_tasks():
    service = MagicMock()
    service.environment = "rapidata.ai"
    job_get = MagicMock(state=AudienceJobState("Running"), failure_message=None)
    service.order.job_api.job_job_id_get.return_value = job_get
    service.audience.audience_api.audience_audience_id_get.return_value.status = (
        AudienceStatus.CREATED
    )
    service.audience.audience_api.audience_audience_id_user_metrics_get.return_value.users_per_state = (
        {}
    )
    job = RapidataJob(
        job_id="job-1",
        name="My Job",
        audience_id="aud-1",
        created_at=MagicMock(),
        definition_id="def-1",
        openapi_service=service,
    )

    with pytest.raises(Exception) as raised:
        job.get_results()

    assert EXPECTED in str(raised.value)
    assert "at least 3" not in str(raised.value)
