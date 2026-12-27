"""Tests for the request body of RapidataBenchmark.update().

The API reads an explicit null as "clear the stored minimum", so an argument
the caller leaves out must be absent from the body, not null.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark


def _benchmark() -> RapidataBenchmark:
    service = MagicMock()
    service.environment = "rapidata.ai"
    return RapidataBenchmark("bm", "bm-1", service)


def _sent_body(benchmark: RapidataBenchmark) -> dict[str, Any]:
    patch = (
        benchmark._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_patch
    )
    patch.assert_called_once()
    return patch.call_args.kwargs["update_benchmark_endpoint_input"].to_dict()


def test_update_without_the_minimum_sends_no_null_for_it() -> None:
    benchmark = _benchmark()

    benchmark.update()

    assert _sent_body(benchmark) == {}


def test_update_sends_the_given_minimum() -> None:
    benchmark = _benchmark()

    benchmark.update(min_assets_per_prompt=4)

    assert _sent_body(benchmark) == {"minAssetsPerPrompt": 4}
