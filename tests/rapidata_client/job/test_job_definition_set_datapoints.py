"""set_datapoints takes the datapoint shape of the definition's task: pairs for a compare definition."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.api_client.models.get_job_revision_endpoint_output import (
    GetJobRevisionEndpointOutput,
)
from rapidata.rapidata_client.job.rapidata_job_definition import (
    RapidataJobDefinition,
)

COMPARE = {
    "_t": "Compare",
    "asset": {"segment": "asset"},
    "criteria": {"literal": "Which is better?"},
}
CLASSIFY = {
    "_t": "Classify",
    "asset": {"segment": "asset"},
    "title": {"literal": "Which is sharper?"},
    "categories": {
        "literal": [{"label": "a", "value": "a"}, {"label": "b", "value": "b"}]
    },
}
PAIRS = [["a1.png", "b1.png"], ["a2.png", "b2.png"]]


def _definition(rapid: dict, monkeypatch) -> tuple[RapidataJobDefinition, MagicMock]:
    revision = GetJobRevisionEndpointOutput.from_dict(
        {
            "definitionId": "jd-1",
            "revisionNumber": 3,
            "state": "Completed",
            "pipelineId": "pip-1",
            "datasetId": "ds-1",
            "workflow": {"_t": "SimpleWorkflow", "rapid": rapid},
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


def test_a_compare_definition_takes_pairs(monkeypatch):
    definition, dataset = _definition(COMPARE, monkeypatch)

    definition.set_datapoints(PAIRS, contexts=["first", "second"])

    uploaded = dataset.add_datapoints.call_args.args[0]
    assert [datapoint.asset for datapoint in uploaded] == PAIRS
    assert [datapoint.context for datapoint in uploaded] == ["first", "second"]
    assert definition.has_unsaved_changes


def test_a_compare_definition_rejects_single_assets(monkeypatch):
    definition, dataset = _definition(COMPARE, monkeypatch)

    with pytest.raises(ValueError, match="list of lists"):
        definition.set_datapoints(["a1.png", "a2.png"])

    dataset.add_datapoints.assert_not_called()
    assert not definition.has_unsaved_changes


def test_other_definitions_still_take_single_assets(monkeypatch):
    definition, dataset = _definition(CLASSIFY, monkeypatch)

    definition.set_datapoints(["a1.png", "a2.png"])

    uploaded = dataset.add_datapoints.call_args.args[0]
    assert [datapoint.asset for datapoint in uploaded] == ["a1.png", "a2.png"]


def test_other_definitions_still_reject_pairs(monkeypatch):
    definition, dataset = _definition(CLASSIFY, monkeypatch)

    with pytest.raises(ValueError, match="list of strings"):
        definition.set_datapoints(PAIRS)

    dataset.add_datapoints.assert_not_called()
