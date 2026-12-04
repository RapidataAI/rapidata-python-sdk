"""Tests for combining several benchmarks into one view."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.api_client.models.query_benchmark_view_endpoint_output import (
    QueryBenchmarkViewEndpointOutput,
)
from rapidata.rapidata_client.benchmark.participant.participant import (
    BenchmarkParticipant,
)
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark
from rapidata.rapidata_client.benchmark.rapidata_benchmark_manager import (
    RapidataBenchmarkManager,
)

_OUTPUT = {
    "standings": [
        {
            "name": "Seedance",
            "participantIds": ["p1", "p2"],
            "status": "Completed",
            "score": 1012.345,
            "wins": 30.5,
            "totalMatches": 50.0,
            "responseCount": 120,
            "isDeprecated": False,
            "isPublic": True,
            "isCandidate": False,
            "benchmarks": [
                {"benchmarkId": "bmk_a", "wins": 20, "totalMatches": 30},
                {"benchmarkId": "bmk_b", "wins": 10.5, "totalMatches": 20},
            ],
        }
    ],
    "matrix": {"index": ["Seedance"], "columns": ["Seedance"], "data": [[0.0]]},
    "models": [{"name": "Seedance", "participantIds": ["p1", "p2"]}],
    "unmappedParticipants": [
        {"participantId": "p9", "benchmarkId": "bmk_b", "name": "seedance-v2"}
    ],
    "totalResponses": 120,
}


def _participant(id: str) -> BenchmarkParticipant:
    return BenchmarkParticipant("x", id, MagicMock(), "bmk_a")


@pytest.mark.parametrize(
    "benchmarks, models, expected_body",
    [
        (
            ["bmk_a", RapidataBenchmark("b", "bmk_b", MagicMock())],
            None,
            {
                "benchmarks": [
                    {"benchmarkId": "bmk_a", "weight": 1.0},
                    {"benchmarkId": "bmk_b", "weight": 1.0},
                ],
                "models": None,
                "useWeightedScoring": False,
            },
        ),
        (
            {"bmk_a": 2, "bmk_b": 0.5},
            {"Seedance": ["p1", _participant("p2")]},
            {
                "benchmarks": [
                    {"benchmarkId": "bmk_a", "weight": 2.0},
                    {"benchmarkId": "bmk_b", "weight": 0.5},
                ],
                "models": [{"name": "Seedance", "participantIds": ["p1", "p2"]}],
                "useWeightedScoring": True,
            },
        ),
    ],
)
def test_query_benchmark_view_sends_the_view_and_reads_the_result(
    benchmarks, models, expected_body
):
    svc = MagicMock()
    post = svc.leaderboard.benchmark_view_api.benchmark_view_query_post
    post.return_value = QueryBenchmarkViewEndpointOutput.from_dict(_OUTPUT)

    view = RapidataBenchmarkManager(svc).query_benchmark_view(
        benchmarks,
        models=models,
        use_weighted_scoring=expected_body["useWeightedScoring"],
        country=["US"],
    )

    call = post.call_args.kwargs
    assert call["query_benchmark_view_endpoint_input"].to_dict() == expected_body
    assert call["country"].var_in == ["US"]
    assert call["include_deprecated_participants"] is None
    assert view.standings.to_dict("records") == [
        {
            "name": "Seedance",
            "participant_ids": ["p1", "p2"],
            "wins": 30.5,
            "total_matches": 50.0,
            "score": 1012.35,
            "benchmarks": {
                "bmk_a": {"wins": 20, "total_matches": 30},
                "bmk_b": {"wins": 10.5, "total_matches": 20},
            },
        }
    ]
    assert view.matrix.loc["Seedance", "Seedance"] == 0.0
    assert view.models == {"Seedance": ["p1", "p2"]}
    assert view.unmapped_participants.to_dict("records") == [
        {"participant_id": "p9", "benchmark_id": "bmk_b", "name": "seedance-v2"}
    ]
    assert view.total_responses == 120
