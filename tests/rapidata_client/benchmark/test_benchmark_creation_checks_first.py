"""create_new_benchmark checks its prompt arguments before the benchmark exists.

Checked afterwards, a rejected argument left an empty benchmark behind that the
caller had no handle on.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from rapidata.rapidata_client.benchmark._prompt_uploader import BenchmarkPromptUploader
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark
from rapidata.rapidata_client.benchmark.rapidata_benchmark_manager import (
    RapidataBenchmarkManager,
)


def _manager() -> tuple[RapidataBenchmarkManager, MagicMock]:
    service = MagicMock()
    service.environment = "rapidata.ai"
    service.leaderboard.benchmark_api.benchmark_post.return_value.id = "bm-1"
    return RapidataBenchmarkManager(service), service.leaderboard.benchmark_api.benchmark_post


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"identifiers": ["a", "a"], "prompts": ["p1", "p2"]}, "Identifiers must be unique"),
        ({"prompts": ["same", "same"]}, "Prompts must be unique"),
        ({"identifiers": ["a", "b"], "prompts": ["only one"]}, "must have the same length"),
        ({}, "At least one of identifiers or prompts"),
    ],
)
def test_a_rejected_argument_creates_no_benchmark(arguments, message):
    manager, create = _manager()

    with pytest.raises(ValueError, match=message):
        manager.create_new_benchmark(name="Benchmark", **arguments)

    create.assert_not_called()


def test_accepted_arguments_create_the_benchmark_and_register_the_prompts():
    manager, create = _manager()

    with (
        patch.object(RapidataBenchmark, "identifiers", property(lambda self: [])),
        patch.object(
            BenchmarkPromptUploader, "upload_many", side_effect=lambda prompts: prompts
        ) as upload_many,
    ):
        benchmark = manager.create_new_benchmark(
            name="Benchmark", identifiers=["a", "b"], prompts=["p1", "p2"]
        )

    create.assert_called_once()
    assert benchmark.id == "bm-1"
    assert [p.identifier for p in upload_many.call_args.args[0]] == ["a", "b"]
