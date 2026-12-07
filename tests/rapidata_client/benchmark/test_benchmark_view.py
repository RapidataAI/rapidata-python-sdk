"""Tests for scoring several benchmarks as one virtual benchmark."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.api_client.models.query_benchmark_view_endpoint_output import (
    QueryBenchmarkViewEndpointOutput,
)
from rapidata.rapidata_client.benchmark.benchmark_view import (
    BenchmarkViewBenchmark,
    BenchmarkViewLeaderboard,
    BenchmarkViewModel,
)
from rapidata.rapidata_client.benchmark.leaderboard.rapidata_leaderboard import (
    RapidataLeaderboard,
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
            "leaderboards": [
                {"name": "Realism", "score": 1003.456, "wins": 12, "totalMatches": 20},
                {"name": "score", "score": 990.0, "wins": 3, "totalMatches": 10},
            ],
            "benchmarks": [
                {"benchmarkId": "bmk_a", "wins": 20, "totalMatches": 30},
                {"benchmarkId": "bmk_b", "wins": 10.5, "totalMatches": 20},
            ],
        }
    ],
    "matrix": {"index": ["Seedance"], "columns": ["Seedance"], "data": [[0.0]]},
    "benchmarks": [
        {"benchmarkId": "bmk_a", "weight": 2.0, "totalResponses": 120},
        {"benchmarkId": "bmk_b", "weight": 0.5, "totalResponses": 0},
    ],
    "leaderboards": [
        {"name": "Realism", "weight": 1.0, "leaderboardIds": ["lb_a", "lb_b"]},
        {"name": "score", "weight": 1.0, "leaderboardIds": ["lb_s"]},
    ],
    "models": [{"name": "Seedance", "participantIds": ["p1", "p2"]}],
    "unmappedLeaderboards": [
        {"leaderboardId": "lb_x", "benchmarkId": "bmk_b", "name": "Motion"}
    ],
    "unmappedParticipants": [
        {"participantId": "p9", "benchmarkId": "bmk_b", "name": "seedance-v2"}
    ],
    "totalResponses": 120,
}


@pytest.mark.parametrize(
    "call, expected_body",
    [
        (
            {"benchmarks": "bmk_a"},
            {
                "benchmarks": [{"benchmarkId": "bmk_a", "weight": 1.0}],
                "leaderboards": None,
                "models": None,
                "useWeightedScoring": False,
            },
        ),
        (
            {
                "benchmarks": ["bmk_a", RapidataBenchmark("b", "bmk_b", MagicMock())],
                "leaderboards": [],
                "models": [],
            },
            {
                "benchmarks": [
                    {"benchmarkId": "bmk_a", "weight": 1.0},
                    {"benchmarkId": "bmk_b", "weight": 1.0},
                ],
                "leaderboards": None,
                "models": None,
                "useWeightedScoring": False,
            },
        ),
        (
            {
                "benchmarks": [
                    BenchmarkViewBenchmark("bmk_a", weight=2),
                    BenchmarkViewBenchmark(
                        RapidataBenchmark("b", "bmk_b", MagicMock()), weight=0.5
                    ),
                ],
                "leaderboards": [
                    BenchmarkViewLeaderboard(
                        name="Realism",
                        leaderboard_ids=[
                            "lb_a",
                            RapidataLeaderboard(
                                "r",
                                "i",
                                True,
                                False,
                                False,
                                10,
                                3,
                                "bmk_b",
                                "lb_b",
                                MagicMock(),
                            ),
                        ],
                    ),
                    BenchmarkViewLeaderboard(
                        name="Motion", leaderboard_ids="lb_x", weight=0.5
                    ),
                ],
                "models": [
                    BenchmarkViewModel(
                        name="Seedance",
                        participant_ids=[
                            "p1",
                            BenchmarkParticipant("x", "p2", MagicMock(), "bmk_a"),
                        ],
                    ),
                    BenchmarkViewModel(name="Solo", participant_ids="p3"),
                ],
                "use_weighted_scoring": True,
            },
            {
                "benchmarks": [
                    {"benchmarkId": "bmk_a", "weight": 2.0},
                    {"benchmarkId": "bmk_b", "weight": 0.5},
                ],
                "leaderboards": [
                    {
                        "name": "Realism",
                        "weight": 1.0,
                        "leaderboardIds": ["lb_a", "lb_b"],
                    },
                    {"name": "Motion", "weight": 0.5, "leaderboardIds": ["lb_x"]},
                ],
                "models": [
                    {"name": "Seedance", "participantIds": ["p1", "p2"]},
                    {"name": "Solo", "participantIds": ["p3"]},
                ],
                "useWeightedScoring": True,
            },
        ),
    ],
)
def test_query_benchmark_view_sends_the_view_and_reads_the_result(call, expected_body):
    svc = MagicMock()
    post = svc.leaderboard.benchmark_view_api.benchmark_view_query_post
    post.return_value = QueryBenchmarkViewEndpointOutput.from_dict(_OUTPUT)

    view = RapidataBenchmarkManager(svc).query_benchmark_view(
        **call, tags=["t1"], country=["US"]
    )

    sent = post.call_args.kwargs
    assert sent["query_benchmark_view_endpoint_input"].to_dict() == expected_body
    assert sent["tags"].var_in == ["t1"]
    assert sent["country"].var_in == ["US"]
    assert sent["include_deprecated_participants"] is None
    assert view.standings.to_dict("records") == [
        {
            "name": "Seedance",
            "participant_ids": ["p1", "p2"],
            "wins": 30.5,
            "total_matches": 50.0,
            "score": 1012.35,
            "Realism": 1003.46,
            "leaderboard: score": 990.0,
            "benchmarks": {
                "bmk_a": {"wins": 20, "total_matches": 30},
                "bmk_b": {"wins": 10.5, "total_matches": 20},
            },
        }
    ]
    assert view.benchmarks.to_dict("records") == [
        {"benchmark_id": "bmk_a", "weight": 2.0, "total_responses": 120},
        {"benchmark_id": "bmk_b", "weight": 0.5, "total_responses": 0},
    ]
    assert view.leaderboards == [
        BenchmarkViewLeaderboard(
            name="Realism", leaderboard_ids=["lb_a", "lb_b"], weight=1.0
        ),
        BenchmarkViewLeaderboard(name="score", leaderboard_ids=["lb_s"], weight=1.0),
    ]
    assert view.models == [
        BenchmarkViewModel(name="Seedance", participant_ids=["p1", "p2"])
    ]
    assert view.unmapped_leaderboards.to_dict("records") == [
        {"leaderboard_id": "lb_x", "benchmark_id": "bmk_b", "name": "Motion"}
    ]
    assert view.unmapped_participants.to_dict("records") == [
        {"participant_id": "p9", "benchmark_id": "bmk_b", "name": "seedance-v2"}
    ]
    assert view.matrix.loc["Seedance", "Seedance"] == 0.0
    assert view.total_responses == 120
