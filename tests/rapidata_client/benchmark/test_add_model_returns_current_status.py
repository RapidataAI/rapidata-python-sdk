"""The participant `add_model` returns carries the status the server holds and stays the object the benchmark lists."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from rapidata.api_client.models.participant_status import ParticipantStatus
from rapidata.rapidata_client.benchmark.participant.participant import (
    BenchmarkParticipant,
)
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark

SUBMITTABLE, SUBMITTED = ParticipantStatus.SUBMITTABLE, ParticipantStatus.SUBMITTED


def _make_benchmark() -> RapidataBenchmark:
    svc = MagicMock()
    svc.environment = "rapidata.ai"
    svc.leaderboard.benchmark_api.benchmark_benchmark_id_participants_post.return_value.participant_id = (
        "p-new"
    )
    svc.leaderboard.participant_api.participants_submit_post.return_value.min_assets_per_prompt_warning = (
        None
    )
    # The server moves a participant to Submittable once it holds samples.
    svc.leaderboard.benchmark_api.benchmark_benchmark_id_participants_get.return_value = SimpleNamespace(
        total_pages=1,
        items=[
            SimpleNamespace(
                id=participant_id,
                name=f"model-{participant_id}",
                status=status,
                cost=None,
                cost_unit=None,
            )
            for participant_id, status in (("p-old", SUBMITTED), ("p-new", SUBMITTABLE))
        ],
    )
    benchmark = RapidataBenchmark("bm", "bm-1", svc)
    setattr(benchmark, "_RapidataBenchmark__identifiers", ["scene_1"])
    return benchmark


def _add_model(benchmark: RapidataBenchmark) -> BenchmarkParticipant:
    with patch.object(
        BenchmarkParticipant, "upload_media", return_value=(["scene_1"], [])
    ):
        return benchmark.add_model(
            name="model-new",
            media=["https://example.com/a.png"],
            identifiers=["scene_1"],
        )


def test_returned_participant_has_the_status_the_server_holds() -> None:
    participant = _add_model(_make_benchmark())

    assert participant.status == SUBMITTABLE


def test_returned_participant_is_the_one_the_benchmark_lists() -> None:
    benchmark = _make_benchmark()

    participant = _add_model(benchmark)

    assert [listed.id for listed in benchmark.participants] == ["p-old", "p-new"]
    assert benchmark.participants[1] is participant


def test_run_updates_the_returned_participant() -> None:
    benchmark = _make_benchmark()
    participant = _add_model(benchmark)

    benchmark.run()

    submit = benchmark._openapi_service.leaderboard.participant_api.participants_submit_post
    assert submit.call_args.kwargs[
        "submit_participants_endpoint_input"
    ].participant_ids == ["p-new"]
    assert participant.status == SUBMITTED
