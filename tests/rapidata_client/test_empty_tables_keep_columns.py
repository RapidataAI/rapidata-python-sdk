"""An empty result is a table with its columns, so code that selects a column works without a special case."""

from __future__ import annotations

from unittest.mock import MagicMock

from rapidata.rapidata_client.audience.rapidata_audience import RapidataAudience
from rapidata.rapidata_client.benchmark.leaderboard.rapidata_leaderboard import (
    RapidataLeaderboard,
)
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark

STANDINGS_COLUMNS = ["name", "wins", "total_matches", "score"]


def test_benchmark_standings_without_participants():
    service = MagicMock()
    service.leaderboard.benchmark_api.benchmark_benchmark_id_standings_query_get.return_value.items = (
        []
    )

    standings = RapidataBenchmark("bm", "bm-1", service).get_overall_standings()

    assert standings.empty
    assert list(standings.columns) == STANDINGS_COLUMNS
    assert list(standings["name"]) == []


def test_leaderboard_standings_without_participants():
    service = MagicMock()
    service.leaderboard.leaderboard_api.leaderboard_leaderboard_id_standings_query_get.return_value.items = (
        []
    )
    leaderboard = RapidataLeaderboard(
        "lb", "Which is better?", False, False, False, 2000, 3, "bm-1", "lb-1", service
    )

    standings = leaderboard.get_standings()

    assert standings.empty
    assert list(standings.columns) == STANDINGS_COLUMNS


def test_audience_examples_without_examples():
    service = MagicMock()
    service.environment = "rapidata.ai"
    service.audience.examples_api.audience_audience_id_examples_get.return_value.items = (
        []
    )
    audience = RapidataAudience(
        id="aud-1", name="Aud", filters=[], openapi_service=service
    )

    examples = audience.get_examples()

    assert examples.empty
    assert list(examples.columns) == ["id", "asset", "truth", "context", "contextAsset"]
