"""revise() authors from the newest revision with a rapid; wait() and errors read the server's answer."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.api_client.models.create_job_revision_endpoint_output import (
    CreateJobRevisionEndpointOutput,
)
from rapidata.rapidata_client.exceptions import (
    AuthoringInProgressError,
    RapidataError,
    RevisionConflictError,
    SpendLimitError,
)
from rapidata.rapidata_client.job.rapidata_job_definition import (
    RapidataJobDefinition,
)
from rapidata.rapidata_client.job.rapidata_job_revision import RapidataJobRevision

from .test_job_definition_revisions import _revision


def _authored(number: int, state: str, **authoring):
    return _revision(
        number,
        state=state,
        workflow=None,
        referee=None,
        pipelineId=None,
        campaignId=authoring.pop("campaignId", None),
        failureMessage=authoring.pop("failureMessage", None),
        authoring={
            "instruction": "Bigger buttons",
            "attempt": 1,
            "screenshotFileNames": ["a.png"],
            **authoring,
        },
    )


def _service(latest, by_number) -> MagicMock:
    service = MagicMock()
    service.environment = "rabbitdata.ch"
    job_api = service.order.job_api
    job_api.job_definition_definition_id_revision_get.return_value = latest
    job_api.job_definition_definition_id_revision_revision_number_get.side_effect = (
        lambda definition_id, revision_number: by_number[revision_number]
    )
    return service


def test_revise_bases_on_the_newest_revision_with_a_rapid():
    failed = _authored(4, "Failed", failureCategory="Timeout")
    service = _service(failed, {3: _revision(3)})
    post = service.order.job_api.job_definition_definition_id_revision_post
    post.return_value = CreateJobRevisionEndpointOutput(revisionNumber=5)

    revision = RapidataJobDefinition("jd-1", "Job", service).revise("Bigger buttons")

    body = post.call_args.kwargs["create_job_revision_endpoint_input"].to_dict()
    assert body == {
        "instruction": "Bigger buttons",
        "baseRevisionNumber": 3,
        "requireLatest": True,
    }
    assert (revision.definition_id, revision.revision) == ("jd-1", 5)


@pytest.mark.parametrize(
    "status, details, expected",
    [
        (402, {"title": "Payment Required"}, SpendLimitError),
        (409, {"latestRevisionNumber": 6}, RevisionConflictError),
        (
            409,
            {"title": "Revision 4 is still being authored"},
            AuthoringInProgressError,
        ),
        (
            403,
            {"title": "Your organization has not been granted access"},
            PermissionError,
        ),
        (500, {"title": "boom"}, RapidataError),
    ],
)
def test_revise_maps_server_refusals(status, details, expected):
    service = _service(_revision(3), {})
    service.order.job_api.job_definition_definition_id_revision_post.side_effect = (
        RapidataError(status_code=status, details=details)
    )

    with pytest.raises(expected):
        RapidataJobDefinition("jd-1", "Job", service).revise("Bigger buttons")


@pytest.mark.parametrize(
    "states, raises",
    [
        (["Authoring", "Pending", "Completed"], None),
        (["Authoring", "Failed"], RuntimeError),
    ],
)
def test_wait_polls_until_completed_or_failed(states, raises):
    snapshots = [
        _authored(
            5,
            s,
            summary="Buttons are larger" if s == "Completed" else None,
            failureCategory="VerifyFailed" if s == "Failed" else None,
            failureMessage="did not render" if s == "Failed" else None,
            campaignId="cmp-1" if s == "Completed" else None,
        )
        for s in states
    ]
    service = MagicMock()
    service.environment = "rabbitdata.ch"
    service.order.job_api.job_definition_definition_id_revision_revision_number_get.side_effect = snapshots + [
        snapshots[-1]
    ]
    revision = RapidataJobRevision("jd-1", 5, service)

    if raises:
        with pytest.raises(raises, match="VerifyFailed.*did not render"):
            revision.wait(poll_interval=0)
        with pytest.raises(RuntimeError, match="Failed and has no preview campaign"):
            revision.preview_url()
        return
    revision.wait(poll_interval=0)
    assert revision.summary == "Buttons are larger"
    assert revision.screenshots == ["https://assets.rabbitdata.ch/a.png"]
    assert revision.preview_url() == (
        "https://rapids.rabbitdata.ch/preview/campaign"
        "?id=cmp-1&isBulkLabelingPreview=true&language=en"
    )
