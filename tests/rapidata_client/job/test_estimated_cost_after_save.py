"""estimated_cost is read again once the job definition has moved to another revision.

The first estimate used to be kept for the life of the object, so after an edit was
saved the object still reported what the old revision would have cost.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from rapidata.api_client.models.create_job_revision_endpoint_output import (
    CreateJobRevisionEndpointOutput,
)
from rapidata.api_client.models.get_job_revision_endpoint_output import (
    GetJobRevisionEndpointOutput,
)
from rapidata.rapidata_client.job.rapidata_job_definition import (
    RapidataJobDefinition,
)


def _revision(number: int, responses: int) -> GetJobRevisionEndpointOutput:
    model = GetJobRevisionEndpointOutput.from_dict(
        {
            "definitionId": "jd-1",
            "revisionNumber": number,
            "state": "Completed",
            "pipelineId": "pip-1",
            "datasetId": "ds-1",
            "aggregatorType": None,
            "workflow": {
                "_t": "SimpleWorkflow",
                "rapid": {
                    "_t": "Compare",
                    "asset": {"segment": "asset"},
                    "criteria": {"literal": "Which is sharper?"},
                },
                "featureFlags": [],
            },
            "referee": {"_t": "NaiveReferee", "totalVotes": responses},
            "featureFlags": [],
            "campaignFeatureFlags": [],
            "validationSetId": None,
            "baseRevisionNumber": None,
            "createdAt": "2026-10-23T12:00:00Z",
            "createdById": "00000000-0000-0000-0000-000000000001",
            "createdByMail": "a@rapidata.ai",
        }
    )
    assert model is not None
    return model


def _estimate(cost: float, responses: int) -> MagicMock:
    return MagicMock(
        estimated_cost=cost, datapoint_count=1, required_responses=responses
    )


def _definition() -> tuple[RapidataJobDefinition, MagicMock]:
    """A definition at revision 1 with 20 responses; the API prices 20, then 60."""
    service = MagicMock()
    service.environment = "rapidata.ai"
    job_api = service.order.job_api
    job_api.job_definition_definition_id_revision_get.return_value = _revision(1, 20)
    job_api.job_definition_definition_id_revision_revision_number_get.side_effect = (
        lambda definition_id, revision_number: _revision(
            revision_number, 20 if revision_number == 1 else 60
        )
    )
    job_api.job_definition_definition_id_revision_post.return_value = (
        CreateJobRevisionEndpointOutput(revisionNumber=2, pipelineId="pip-2")
    )
    job_api.job_definition_definition_id_cost_estimate_get.side_effect = [
        _estimate(0.08, 20),
        _estimate(0.24, 60),
    ]
    return RapidataJobDefinition("jd-1", "Job", service).reload(), job_api


def test_the_estimate_follows_a_saved_edit():
    definition, _ = _definition()
    assert definition.estimated_cost.required_responses == 20

    definition.responses_per_datapoint = 60
    definition.save()

    assert definition.estimated_cost.required_responses == 60
    assert definition.estimated_cost.estimated_cost == 0.24


def test_the_estimate_is_read_again_after_a_reload():
    definition, _ = _definition()
    assert definition.estimated_cost.required_responses == 20

    definition.reload()

    assert definition.estimated_cost.required_responses == 60


def test_the_estimate_is_fetched_once_per_revision():
    definition, job_api = _definition()

    for _ in range(3):
        assert definition.estimated_cost.estimated_cost == 0.08

    assert job_api.job_definition_definition_id_cost_estimate_get.call_count == 1
