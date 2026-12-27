"""An `add_model` that uploads nothing must not leave an empty participant on the benchmark."""

from __future__ import annotations

from collections import Counter
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from rapidata.rapidata_client.benchmark.participant.participant import (
    BenchmarkParticipant,
)
from rapidata.rapidata_client.benchmark.participant.sample_upload import SampleUpload
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark
from rapidata.rapidata_client.exceptions.failed_upload import FailedUpload

MISSING = FailedUpload(
    item=SampleUpload(media="typo/a.png", identifier="scene_1"),
    error_message="File not found: typo/a.png",
    error_type="FileNotFoundError",
)


def _make_benchmark() -> RapidataBenchmark:
    svc = MagicMock()
    svc.environment = "rapidata.ai"
    svc.leaderboard.benchmark_api.benchmark_benchmark_id_participants_post.return_value.participant_id = (
        "p-new"
    )
    svc.leaderboard.benchmark_api.benchmark_benchmark_id_participants_get.return_value = SimpleNamespace(
        total_pages=1, items=[]
    )
    benchmark = RapidataBenchmark("bm", "bm-1", svc)
    setattr(benchmark, "_RapidataBenchmark__identifiers", ["scene_1"])
    return benchmark


def _add_model(benchmark: RapidataBenchmark, on_server: Counter[str], uploaded=()):
    with (
        patch.object(
            BenchmarkParticipant, "upload_media", return_value=(list(uploaded), [MISSING])
        ),
        patch.object(
            BenchmarkParticipant, "retry_missing", return_value=([], [MISSING])
        ),
        patch.object(
            BenchmarkParticipant, "_uploaded_identifier_counts", return_value=on_server
        ),
    ):
        return benchmark.add_model(
            name="model-x", media=["typo/a.png"], identifiers=["scene_1"]
        )


def _delete(benchmark: RapidataBenchmark) -> MagicMock:
    return (
        benchmark._openapi_service.leaderboard.participant_api.participant_participant_id_delete
    )


def test_participant_without_samples_is_deleted_and_the_error_names_the_reason():
    benchmark = _make_benchmark()

    with pytest.raises(RuntimeError) as error:
        _add_model(benchmark, on_server=Counter())

    _delete(benchmark).assert_called_once_with(participant_id="p-new")
    assert "the empty participant was deleted" in str(error.value)
    assert "scene_1 (typo/a.png): File not found: typo/a.png" in str(error.value)


def test_participant_the_server_holds_samples_for_is_kept():
    benchmark = _make_benchmark()

    with pytest.raises(RuntimeError, match=r"'model-x' \(p-new\) holds samples"):
        _add_model(benchmark, on_server=Counter({"scene_1": 1}))

    _delete(benchmark).assert_not_called()


def test_error_says_so_when_the_participant_cannot_be_deleted():
    benchmark = _make_benchmark()
    _delete(benchmark).side_effect = ConnectionError("down")

    with pytest.raises(RuntimeError, match=r"'model-x' \(p-new\) still exists"):
        _add_model(benchmark, on_server=Counter())


def test_partly_uploaded_participant_is_returned():
    benchmark = _make_benchmark()

    participant = _add_model(benchmark, on_server=Counter(), uploaded=["scene_1"])

    assert participant.id == "p-new"
    _delete(benchmark).assert_not_called()
