"""A compare datapoint is a pair: three items are refused before anything is uploaded."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.job.rapidata_job_manager import RapidataJobManager


@pytest.mark.parametrize(
    "datapoint",
    [
        ["a.png", "b.png", "a.png"],
        ["a.png", "a.png", "b.png"],
        ["a.png", "b.png", "c.png"],
        ["a.png"],
        ["a.png", "a.png"],
    ],
)
def test_a_datapoint_that_is_not_a_pair_is_refused_before_the_upload(datapoint):
    service = MagicMock()

    with pytest.raises(ValueError, match="exactly two unique options"):
        RapidataJobManager(service).create_compare_job_definition(
            name="n", instruction="Which is better?", datapoints=[datapoint]
        )

    service.dataset.dataset_api.dataset_post.assert_not_called()
