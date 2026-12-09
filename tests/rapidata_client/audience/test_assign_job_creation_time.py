"""A job returned by assign_job carries an aware creation time, like the jobs the API lists."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock

from rapidata.rapidata_client.audience._audience_base import RapidataAudienceBase


def test_a_new_job_can_be_compared_with_a_listed_one():
    openapi_service = MagicMock()
    openapi_service.environment = "rapidata.ai"
    response = MagicMock(job_id="job-1", cost_warning=None)
    response.content_check_skip_denied = None
    openapi_service.order.job_api.job_post.return_value = response
    audience = RapidataAudienceBase(
        id="aud-1", name="Aud", filters=[], openapi_service=openapi_service
    )
    listed_at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    job = audience.assign_job(
        MagicMock(id="def-1", name="My Job", revision=1, has_unsaved_changes=False)
    )

    assert job.created_at.tzinfo is not None
    assert sorted([job.created_at, listed_at]) == [listed_at, job.created_at]
