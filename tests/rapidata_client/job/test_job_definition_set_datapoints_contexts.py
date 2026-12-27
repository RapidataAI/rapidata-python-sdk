"""set_datapoints shortens contexts the way job-definition creation does.

A context over the backend's 400 characters is always shortened against the
instruction, and ``contextShortening`` shortens every context. Without that the
upload ran first and the backend then refused the datapoint.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.api_client.models.get_job_revision_endpoint_output import (
    GetJobRevisionEndpointOutput,
)
from rapidata.rapidata_client.config import rapidata_config
from rapidata.rapidata_client.context.context_manager import ContextManager
from rapidata.rapidata_client.job.rapidata_job_definition import (
    RapidataJobDefinition,
)

PAIRS = [["a1.png", "b1.png"], ["a2.png", "b2.png"]]
TOO_LONG = "A red square on a white background. " * 12


@pytest.fixture
def shortened(monkeypatch) -> list[list[tuple[str, str]]]:
    """Every (context, question) batch handed to the shortening endpoint."""
    calls: list[list[tuple[str, str]]] = []

    def shorten_contexts(self, pairs):
        calls.append(list(pairs))
        return [f"short {index}" for index, _ in enumerate(pairs)]

    monkeypatch.setattr(ContextManager, "shorten_contexts", shorten_contexts)
    return calls


def _definition(monkeypatch) -> tuple[RapidataJobDefinition, MagicMock]:
    revision = GetJobRevisionEndpointOutput.from_dict(
        {
            "definitionId": "jd-1",
            "revisionNumber": 3,
            "state": "Completed",
            "pipelineId": "pip-1",
            "datasetId": "ds-1",
            "workflow": {
                "_t": "SimpleWorkflow",
                "rapid": {
                    "_t": "Compare",
                    "asset": {"segment": "asset"},
                    "criteria": {"literal": "Which is better?"},
                },
            },
            "referee": {"_t": "NaiveReferee", "totalVotes": 10},
            "featureFlags": [],
            "campaignFeatureFlags": [],
            "baseRevisionNumber": 2,
            "createdAt": "2026-10-23T12:00:00Z",
            "createdById": "00000000-0000-0000-0000-000000000001",
            "createdByMail": "a@rapidata.ai",
        }
    )
    service = MagicMock()
    service.environment = "rapidata.ai"
    service.order.job_api.job_definition_definition_id_revision_get.return_value = (
        revision
    )
    service.dataset.dataset_api.dataset_post.return_value = MagicMock(
        dataset_id="ds-new"
    )
    dataset = MagicMock(id="ds-new")
    dataset.add_datapoints.return_value = ([], [])
    monkeypatch.setattr(
        "rapidata.rapidata_client.dataset._rapidata_dataset.RapidataDataset",
        MagicMock(return_value=dataset),
    )
    return RapidataJobDefinition("jd-1", "Job", service).reload(), dataset


def _uploaded_contexts(dataset: MagicMock) -> list[str | None]:
    return [datapoint.context for datapoint in dataset.add_datapoints.call_args.args[0]]


def test_a_context_over_the_limit_is_shortened_before_the_upload(
    monkeypatch, shortened
):
    definition, dataset = _definition(monkeypatch)
    assert len(TOO_LONG) > 400

    definition.set_datapoints(PAIRS, contexts=[TOO_LONG, "fits"])

    assert shortened == [[(TOO_LONG, "Which is better?")]]
    assert _uploaded_contexts(dataset) == ["short 0", "fits"]


def test_the_context_shortening_setting_shortens_every_context(
    monkeypatch, shortened
):
    monkeypatch.setattr(rapidata_config.upload, "contextShortening", True)
    definition, dataset = _definition(monkeypatch)

    definition.set_datapoints(PAIRS, contexts=["first", "second"])

    assert shortened == [
        [("first", "Which is better?"), ("second", "Which is better?")]
    ]
    assert _uploaded_contexts(dataset) == ["short 0", "short 1"]


def test_contexts_within_the_limit_go_up_as_given(monkeypatch, shortened):
    definition, dataset = _definition(monkeypatch)

    definition.set_datapoints(PAIRS, contexts=["first", "second"])

    assert shortened == []
    assert _uploaded_contexts(dataset) == ["first", "second"]


def test_an_instruction_staged_before_is_the_question(monkeypatch, shortened):
    definition, _ = _definition(monkeypatch)
    definition.instruction = "Which is sharper?"

    definition.set_datapoints(PAIRS, contexts=[TOO_LONG, "fits"])

    assert shortened == [[(TOO_LONG, "Which is sharper?")]]
