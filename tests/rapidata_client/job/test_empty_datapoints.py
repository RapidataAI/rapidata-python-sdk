"""An empty datapoints list is refused before a dataset is created.

It used to create the dataset and then raise "0 datapoints failed to upload", or
"max() iterable argument is empty" for a ranking.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.flow.rapidata_classify_flow import RapidataClassifyFlow
from rapidata.rapidata_client.flow.rapidata_ranking_flow import RapidataRankingFlow
from rapidata.rapidata_client.job.rapidata_job_manager import RapidataJobManager

CREATE_CALLS = {
    "classification": lambda manager: manager.create_classification_job_definition(
        name="n", instruction="What is it?", answer_options=["a", "b"], datapoints=[]
    ),
    "compare": lambda manager: manager.create_compare_job_definition(
        name="n", instruction="Which is better?", datapoints=[]
    ),
    "ranking": lambda manager: manager.create_ranking_job_definition(
        name="n",
        instruction="Which is better?",
        datapoints=[],
        comparison_budget_per_ranking=10,
    ),
    "free_text": lambda manager: manager.create_free_text_job_definition(
        name="n", instruction="Describe it", datapoints=[]
    ),
    "select_words": lambda manager: manager.create_select_words_job_definition(
        name="n", instruction="Select the words", datapoints=[], sentences=[]
    ),
    "locate": lambda manager: manager.create_locate_job_definition(
        name="n", instruction="Tap the cat", datapoints=[]
    ),
    "draw": lambda manager: manager.create_draw_job_definition(
        name="n", instruction="Colour the cat", datapoints=[]
    ),
}


@pytest.mark.parametrize("task", CREATE_CALLS)
def test_a_job_definition_without_datapoints_is_refused(task: str):
    service = MagicMock()
    service.environment = "rapidata.ai"

    with pytest.raises(ValueError, match="Datapoints cannot be empty"):
        CREATE_CALLS[task](RapidataJobManager(service))

    service.dataset.dataset_api.dataset_post.assert_not_called()


@pytest.mark.parametrize("flow_class", [RapidataRankingFlow, RapidataClassifyFlow])
def test_a_flow_batch_without_datapoints_is_refused(flow_class):
    service = MagicMock()
    service.environment = "rapidata.ai"

    with pytest.raises(ValueError, match="Datapoints cannot be empty"):
        flow_class("flw-1", "Flow", service).create_new_flow_batch(datapoints=[])

    service.dataset.dataset_api.dataset_post.assert_not_called()
