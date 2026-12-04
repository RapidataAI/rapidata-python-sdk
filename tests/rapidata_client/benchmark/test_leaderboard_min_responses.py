"""Tests for the leaderboard's minimum responses per matchup on creation."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.api_client.models.vote_aggregation import (
    VoteAggregation as VoteAggregationModel,
)
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark


def _make_benchmark() -> RapidataBenchmark:
    svc = MagicMock()
    svc.environment = "rapidata.ai"
    create = svc.leaderboard.leaderboard_api.leaderboard_post
    create.return_value.benchmark_id = "bm-1"
    create.return_value.id = "lb-1"
    create.return_value.response_budget = 2000
    create.return_value.min_responses = 5
    create.return_value.vote_aggregation = VoteAggregationModel.MAJORITYVOTE
    return RapidataBenchmark("bm", "bm-1", svc)


def _sent_min_responses(benchmark: RapidataBenchmark) -> int | None:
    create = benchmark._openapi_service.leaderboard.leaderboard_api.leaderboard_post
    return create.call_args.kwargs["create_leaderboard_endpoint_input"].min_responses


def test_create_leaderboard_sends_five_by_default():
    benchmark = _make_benchmark()

    benchmark.create_leaderboard("lb", "Which is better?")

    assert _sent_min_responses(benchmark) == 5


def test_create_leaderboard_sends_an_explicit_value():
    benchmark = _make_benchmark()

    benchmark.create_leaderboard("lb", "Which is better?", min_responses_per_matchup=8)

    assert _sent_min_responses(benchmark) == 8


@pytest.mark.parametrize("value", [2, True, 5.0, None])
def test_create_leaderboard_rejects_invalid_values(value):
    benchmark = _make_benchmark()

    with pytest.raises(ValueError):
        benchmark.create_leaderboard(
            "lb", "Which is better?", min_responses_per_matchup=value
        )
