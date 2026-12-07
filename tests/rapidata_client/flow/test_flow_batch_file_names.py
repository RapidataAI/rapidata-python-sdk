"""Tests for the file-name check that runs before a flow batch is uploaded.

Flow results are a dict keyed by source URL or, for local files, by file name.
Two different local files with the same name end up under one key, so one
datapoint's result silently replaces the other's.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata import RapidataClassifyFlow, RapidataRankingFlow
from rapidata.rapidata_client.datapoints._datapoint import Datapoint
from rapidata.rapidata_client.flow.rapidata_flow import RapidataFlow


def _media(*assets: str) -> list[Datapoint]:
    return [Datapoint(asset=asset, data_type="media") for asset in assets]


def test_different_files_with_one_name_are_rejected() -> None:
    with pytest.raises(ValueError) as error:
        RapidataFlow._reject_shared_file_names(
            _media("model_a/7.png", "model_b/7.png", "model_a/8.png")
        )

    message = str(error.value)
    assert "'7.png'" in message
    assert "model_a" in message and "model_b" in message
    assert "8.png" not in message


def test_distinct_file_names_pass() -> None:
    RapidataFlow._reject_shared_file_names(_media("model_a/7.png", "model_b/8.png"))


def test_the_same_file_twice_is_not_a_shared_name() -> None:
    RapidataFlow._reject_shared_file_names(_media("model_a/7.png", "./model_a/7.png"))


def test_urls_are_keyed_by_url_and_pass() -> None:
    RapidataFlow._reject_shared_file_names(
        _media("https://a.example.com/7.png", "https://b.example.com/7.png")
    )


def test_text_datapoints_pass() -> None:
    RapidataFlow._reject_shared_file_names(
        [
            Datapoint(asset="a/7.png", data_type="text"),
            Datapoint(asset="b/7.png", data_type="text"),
        ]
    )


@pytest.mark.parametrize("flow_class", [RapidataRankingFlow, RapidataClassifyFlow])
def test_a_batch_with_a_shared_file_name_uploads_nothing(flow_class) -> None:
    svc = MagicMock()
    flow = flow_class(id="flw_1", name="flow", openapi_service=svc)

    with pytest.raises(ValueError, match="share a name"):
        flow.create_new_flow_batch(datapoints=["model_a/7.png", "model_b/7.png"])

    svc.dataset.dataset_api.dataset_post.assert_not_called()
