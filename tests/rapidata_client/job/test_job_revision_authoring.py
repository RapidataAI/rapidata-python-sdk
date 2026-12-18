"""revise() authors from the newest revision with a rapid; wait() and errors read the server's answer."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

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
from rapidata.rapidata_client.job.open_inputs import (
    AssetInput,
    OptionsInput,
    TextInput,
)
from rapidata.rapidata_client.job.rapidata_job_manager import RapidataJobManager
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


@pytest.mark.parametrize(
    "inputs, wire, required_context",
    [
        (
            {"image": AssetInput(), "q": TextInput(literal="Same?")},
            {
                "image": {"_t": "Asset", "segment": "asset"},
                "q": {"_t": "Text", "literal": "Same?"},
            },
            False,
        ),
        (
            {
                "caption": TextInput(segment="context", language="English"),
                "pick": OptionsInput(literal=["Yes", "No"]),
            },
            {
                "caption": {"_t": "Text", "segment": "context", "language": "English"},
                "pick": {
                    "_t": "Options",
                    "literal": [
                        {"label": "Yes", "value": "Yes"},
                        {"label": "No", "value": "No"},
                    ],
                },
            },
            True,
        ),
    ],
)
def test_create_open_job_definition_sends_instruction_and_bindings(
    inputs, wire, required_context
):
    service = MagicMock()
    service.environment = "rabbitdata.ch"
    service.dataset.dataset_api.dataset_post.return_value = MagicMock(dataset_id="ds-1")
    service.order.job_api.job_definition_post.return_value = MagicMock(
        definition_id="jd-9"
    )
    manager = RapidataJobManager(service)

    with patch(
        "rapidata.rapidata_client.dataset._rapidata_dataset.RapidataDataset.add_datapoints",
        return_value=([object()], []),
    ):
        revision = manager.create_open_job_definition(
            name="caption check",
            instruction="Ask whether the caption fits the image",
            inputs=inputs,
            datapoints=["https://example.com/a.png"],
            contexts=["a cat"],
        )

    body = service.order.job_api.job_definition_post.call_args.kwargs[
        "create_job_definition_endpoint_input"
    ].to_dict()
    rapid = body["workflow"]["rapid"]
    assert rapid["instruction"] == "Ask whether the caption fits the image"
    assert "bundleFileName" not in rapid
    assert {
        k: {f: v for f, v in b.items() if v is not None}
        for k, b in rapid["inputs"].items()
    } == wire
    schema = service.dataset.dataset_api.dataset_post.call_args.kwargs[
        "create_dataset_endpoint_input"
    ].var_schema
    context = next((s for s in schema or [] if s.key == "context"), None)
    assert (context is not None and context.required) == required_context
    assert (revision.definition_id, revision.revision) == ("jd-9", 1)


@pytest.mark.parametrize(
    "make",
    [
        lambda: TextInput(),
        lambda: TextInput(segment="context", literal="both"),
        lambda: TextInput(segment="asset"),
        lambda: AssetInput("context"),
        lambda: OptionsInput(literal=["a", "a"]),
    ],
)
def test_open_inputs_reject_bad_bindings(make):
    with pytest.raises(ValueError):
        make()
