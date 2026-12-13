"""`RapidataBenchmark.run` must act on what the server holds now, and only submit what the API accepts."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from rapidata.api_client.models.participant_status import ParticipantStatus
from rapidata.rapidata_client.benchmark.participant.participant import (
    BenchmarkParticipant,
)
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark

CREATED, SUBMITTABLE, SUBMITTED = (
    ParticipantStatus.CREATED,
    ParticipantStatus.SUBMITTABLE,
    ParticipantStatus.SUBMITTED,
)


def _make_benchmark(
    read_earlier: dict[str, ParticipantStatus],
    on_server: dict[str, ParticipantStatus],
) -> tuple[RapidataBenchmark, dict[str, BenchmarkParticipant]]:
    svc = MagicMock()
    svc.environment = "rapidata.ai"
    svc.leaderboard.participant_api.participants_submit_post.return_value.min_assets_per_prompt_warning = (
        None
    )
    page = svc.leaderboard.benchmark_api.benchmark_benchmark_id_participants_get.return_value
    page.total_pages = 1
    page.items = []
    for participant_id, status in on_server.items():
        item = MagicMock(id=participant_id, status=status, cost=None, cost_unit=None)
        item.name = f"model-{participant_id}"
        page.items.append(item)

    benchmark = RapidataBenchmark("bm", "bm-1", svc)
    held = {
        participant_id: BenchmarkParticipant(
            name=f"model-{participant_id}",
            id=participant_id,
            openapi_service=svc,
            benchmark_id="bm-1",
            status=status,
        )
        for participant_id, status in read_earlier.items()
    }
    setattr(benchmark, "_RapidataBenchmark__participants", list(held.values()))
    return benchmark, held


def _submitted_ids(benchmark: RapidataBenchmark) -> list[str]:
    calls = (
        benchmark._openapi_service.leaderboard.participant_api.participants_submit_post.call_args_list
    )
    return [
        participant_id
        for call in calls
        for participant_id in call.kwargs[
            "submit_participants_endpoint_input"
        ].participant_ids
    ]


def test_participant_without_samples_is_left_out_and_named_in_a_warning():
    statuses = {"empty": CREATED, "full": SUBMITTABLE}
    benchmark, _ = _make_benchmark(read_earlier=statuses, on_server=statuses)

    with patch(
        "rapidata.rapidata_client.benchmark.rapidata_benchmark.logger"
    ) as mock_logger:
        benchmark.run()

    assert _submitted_ids(benchmark) == ["full"]
    warning = mock_logger.warning.call_args.args
    assert "'model-empty'" in warning[0] % warning[1:]


def test_participant_deleted_since_the_list_was_read_is_not_submitted():
    benchmark, _ = _make_benchmark(
        read_earlier={"deleted": CREATED, "full": SUBMITTABLE},
        on_server={"full": SUBMITTABLE},
    )

    benchmark.run()

    assert _submitted_ids(benchmark) == ["full"]


def test_participant_filled_since_the_list_was_read_is_submitted():
    benchmark, held = _make_benchmark(
        read_earlier={"filled-later": CREATED},
        on_server={"filled-later": SUBMITTABLE},
    )

    benchmark.run()

    assert _submitted_ids(benchmark) == ["filled-later"]
    assert held["filled-later"].status == SUBMITTED
