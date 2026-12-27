"""A leaderboard reads back whichever vote aggregation the API stores for it."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.api_client.models.vote_aggregation import (
    VoteAggregation as VoteAggregationModel,
)
from rapidata.rapidata_client.benchmark.leaderboard.rapidata_leaderboard import (
    RapidataLeaderboard,
)
from rapidata.rapidata_client.benchmark.leaderboard.vote_aggregation import (
    VoteAggregation,
)
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark


def _list_leaderboard(stored: VoteAggregationModel) -> RapidataLeaderboard:
    service = MagicMock()
    service.environment = "rapidata.ai"
    service.leaderboard.leaderboard_api.leaderboard_leaderboard_id_get.return_value.vote_aggregation = (
        stored
    )
    return RapidataLeaderboard(
        "lb", "Which is better?", False, False, False, 2000, 5, "bm-1", "lb-1", service
    )


@pytest.mark.parametrize("stored", list(VoteAggregationModel))
def test_every_aggregation_the_api_knows_can_be_read(stored: VoteAggregationModel):
    assert _list_leaderboard(stored).vote_aggregation.value is stored


def test_an_expected_majority_leaderboard_reads_as_expected_majority():
    leaderboard = _list_leaderboard(VoteAggregationModel.EXPECTEDMAJORITY)

    assert leaderboard.vote_aggregation is VoteAggregation.EXPECTED_MAJORITY


def test_expected_majority_is_sent_on_create_and_update():
    service = MagicMock()
    service.environment = "rapidata.ai"
    created = service.leaderboard.leaderboard_api.leaderboard_post
    created.return_value.benchmark_id = "bm-1"
    created.return_value.id = "lb-1"
    created.return_value.response_budget = 2000
    created.return_value.min_responses = 5
    created.return_value.vote_aggregation = VoteAggregationModel.EXPECTEDMAJORITY

    leaderboard = RapidataBenchmark("bm", "bm-1", service).create_leaderboard(
        name="lb",
        instruction="Which is better?",
        vote_aggregation=VoteAggregation.EXPECTED_MAJORITY,
    )
    leaderboard.update(vote_aggregation=VoteAggregation.EXPECTED_MAJORITY)

    sent = created.call_args.kwargs["create_leaderboard_endpoint_input"]
    patched = service.leaderboard.leaderboard_api.leaderboard_leaderboard_id_patch
    assert sent.vote_aggregation == VoteAggregationModel.EXPECTEDMAJORITY
    assert (
        patched.call_args.kwargs["update_leaderboard_endpoint_input"].vote_aggregation
        == VoteAggregationModel.EXPECTEDMAJORITY
    )
    assert leaderboard.vote_aggregation is VoteAggregation.EXPECTED_MAJORITY
