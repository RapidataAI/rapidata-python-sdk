"""A response count the API refuses is refused before the upload.

The API accepts fewer than 10 responses per datapoint only from organizations that hold
the LowResponseCount capability. Creation used to upload every datapoint first and then
fail on the last request, leaving the dataset behind.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from rapidata import AdaptiveStopping, QuorumStopping
from rapidata.api_client.models.capability import Capability
from rapidata.rapidata_client.job._response_minimum import LOW_RESPONSE_COUNT_MESSAGE
from rapidata.rapidata_client.job.rapidata_job_manager import RapidataJobManager

MACHINE = "rapidata.rapidata_client.job._job_creation_state_machine"
ORGANIZATION = (
    "rapidata.service.credential_manager.CredentialManager._token_organization"
)
PAIR = ["https://host/a.png", "https://host/b.png"]

LOW_COUNTS = {
    "classification_fixed": lambda manager: manager.create_classification_job_definition(
        name="n",
        instruction="What is it?",
        answer_options=["a", "b"],
        datapoints=["https://host/a.png"],
        responses_per_datapoint=3,
    ),
    "classification_quorum": lambda manager: manager.create_classification_job_definition(
        name="n",
        instruction="What is it?",
        answer_options=["a", "b"],
        datapoints=["https://host/a.png"],
        responses_per_datapoint=QuorumStopping(threshold=3, max_responses=5),
    ),
    "compare_fixed": lambda manager: manager.create_compare_job_definition(
        name="n",
        instruction="Which is sharper?",
        datapoints=[PAIR],
        responses_per_datapoint=9,
    ),
    "compare_adaptive": lambda manager: manager.create_compare_job_definition(
        name="n",
        instruction="Which is sharper?",
        datapoints=[PAIR],
        responses_per_datapoint=AdaptiveStopping(max_responses=5),
    ),
    "free_text": lambda manager: manager.create_free_text_job_definition(
        name="n",
        instruction="Describe it",
        datapoints=["https://host/a.png"],
        responses_per_datapoint=2,
    ),
}


def _service(capabilities: list[Capability] | Exception) -> MagicMock:
    service = MagicMock()
    service.environment = "rapidata.ai"
    service.dataset.dataset_api.dataset_post.return_value = MagicMock(dataset_id="ds-1")
    service.order.job_api.job_definition_post.return_value = MagicMock(
        definition_id="def-1", pipeline_id="pip-1"
    )
    lookup = (
        service.organization.capabilities_api.organizations_organization_id_capabilities_get
    )
    if isinstance(capabilities, Exception):
        lookup.side_effect = capabilities
    else:
        lookup.return_value = MagicMock(capabilities=capabilities)
    return service


def _create(service: MagicMock, task: str) -> None:
    dataset = MagicMock()
    dataset.id = "ds-1"
    dataset.add_datapoints.side_effect = lambda datapoints: (datapoints, [])
    with (
        patch(ORGANIZATION, return_value="org_1"),
        patch(f"{MACHINE}.RapidataDataset", return_value=dataset),
        patch(f"{MACHINE}.print_job_definition_preview_link"),
    ):
        LOW_COUNTS[task](RapidataJobManager(service))


@pytest.mark.parametrize("task", LOW_COUNTS)
def test_a_low_count_is_refused_before_anything_is_created(task: str):
    service = _service([Capability.SKIPCONTENTCHECK])

    with pytest.raises(ValueError) as error:
        _create(service, task)

    assert str(error.value) == LOW_RESPONSE_COUNT_MESSAGE
    service.dataset.dataset_api.dataset_post.assert_not_called()
    service.order.job_api.job_definition_post.assert_not_called()


@pytest.mark.parametrize("task", LOW_COUNTS)
def test_an_organization_with_the_capability_keeps_its_low_count(task: str):
    service = _service([Capability.LOWRESPONSECOUNT])

    _create(service, task)

    service.order.job_api.job_definition_post.assert_called_once()


def test_a_failed_capability_lookup_leaves_the_decision_to_the_api():
    service = _service(RuntimeError("no answer"))

    _create(service, "classification_fixed")

    service.order.job_api.job_definition_post.assert_called_once()


@pytest.mark.parametrize(
    "responses", [10, AdaptiveStopping(), QuorumStopping(threshold=7, max_responses=10)]
)
def test_ten_or_more_responses_never_ask_for_capabilities(responses):
    service = _service([])
    dataset = MagicMock()
    dataset.id = "ds-1"
    dataset.add_datapoints.side_effect = lambda datapoints: (datapoints, [])

    with (
        patch(f"{MACHINE}.RapidataDataset", return_value=dataset),
        patch(f"{MACHINE}.print_job_definition_preview_link"),
    ):
        RapidataJobManager(service).create_compare_job_definition(
            name="n",
            instruction="Which is sharper?",
            datapoints=[PAIR],
            responses_per_datapoint=responses,
        )

    service.organization.capabilities_api.organizations_organization_id_capabilities_get.assert_not_called()
    service.order.job_api.job_definition_post.assert_called_once()


def test_a_ranking_is_not_held_to_the_minimum():
    service = _service([])
    dataset = MagicMock()
    dataset.id = "ds-1"
    dataset.add_datapoints.side_effect = lambda datapoints: (datapoints, [])

    with (
        patch(f"{MACHINE}.RapidataDataset", return_value=dataset),
        patch(f"{MACHINE}.print_job_definition_preview_link"),
    ):
        RapidataJobManager(service).create_ranking_job_definition(
            name="n",
            instruction="Which is sharper?",
            datapoints=[
                ["https://host/a.png", "https://host/b.png", "https://host/c.png"]
            ],
            comparison_budget_per_ranking=3,
        )

    service.organization.capabilities_api.organizations_organization_id_capabilities_get.assert_not_called()
    service.order.job_api.job_definition_post.assert_called_once()
