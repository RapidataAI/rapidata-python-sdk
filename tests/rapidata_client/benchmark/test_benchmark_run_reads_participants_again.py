"""`RapidataBenchmark.run` must act on what the server holds now, and only submit what the API accepts."""

from __future__ import annotations

from math import ceil
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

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
    svc.environment = "rabbitdata.ch"
    svc.leaderboard.participant_api.participants_submit_post.return_value.min_assets_per_prompt_warning = (
        None
    )

    def list_participants(*, page: int, page_size: int, **kwargs):
        start = (page - 1) * page_size
        return SimpleNamespace(
            total_pages=ceil(len(statuses) / page_size),
            items=[
                SimpleNamespace(
                    id=pid,
                    name=f"model-{pid}",
                    status=status,
                    cost=None,
                    cost_unit=None,
                )
                for pid, status in list(statuses.items())[start : start + page_size]
            ],
        )

    svc.leaderboard.benchmark_api.benchmark_benchmark_id_participants_get.side_effect = (
        list_participants
    )

    benchmark = RapidataBenchmark("bm", "bm-1", svc)
    statuses = read_earlier
    held = {p.id: p for p in benchmark.participants}
    statuses = on_server
    return benchmark, held


def _get_submitted_ids(benchmark: RapidataBenchmark) -> list[str]:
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

    assert _get_submitted_ids(benchmark) == ["full"]
    warning = mock_logger.warning.call_args.args
    assert "'model-empty'" in warning[0] % warning[1:]


def test_participant_deleted_since_the_list_was_read_is_not_submitted():
    benchmark, _ = _make_benchmark(
        read_earlier={"deleted": SUBMITTABLE, "full": SUBMITTABLE},
        on_server={"full": SUBMITTABLE},
    )

    benchmark.run()

    assert _get_submitted_ids(benchmark) == ["full"]
    assert [p.id for p in benchmark.participants] == ["full"]


def test_participant_filled_since_the_list_was_read_is_submitted():
    benchmark, held = _make_benchmark(
        read_earlier={"filled-later": CREATED},
        on_server={"filled-later": SUBMITTABLE},
    )

    benchmark.run()

    assert _get_submitted_ids(benchmark) == ["filled-later"]
    assert held["filled-later"].status == SUBMITTED


def test_run_updates_original_participants_after_a_failed_submit_and_retry() -> None:
    statuses = {"a": SUBMITTABLE, "b": SUBMITTABLE}
    benchmark, held = _make_benchmark(read_earlier=statuses, on_server=statuses)
    submit = (
        benchmark._openapi_service.leaderboard.participant_api.participants_submit_post
    )
    submit.side_effect = [RuntimeError("submit failed"), submit.return_value]

    with pytest.raises(RuntimeError, match="submit failed"):
        benchmark.run()
    assert [p.status for p in held.values()] == [SUBMITTABLE, SUBMITTABLE]

    benchmark.run()

    assert [p.status for p in held.values()] == [SUBMITTED, SUBMITTED]


def test_run_keeps_the_first_batch_submitted_when_the_second_batch_fails() -> None:
    statuses = {f"p-{i:03d}": SUBMITTABLE for i in range(101)}
    benchmark, held = _make_benchmark(read_earlier=statuses, on_server=statuses)
    submit = (
        benchmark._openapi_service.leaderboard.participant_api.participants_submit_post
    )
    submit.side_effect = [submit.return_value, RuntimeError("second batch failed")]

    with pytest.raises(RuntimeError, match="second batch failed"):
        benchmark.run()

    expected = [SUBMITTED] * 100 + [SUBMITTABLE]
    assert [p.status for p in held.values()] == expected
    assert [p.status for p in benchmark.participants] == expected


def test_run_refreshes_cached_fields_and_includes_new_participants() -> None:
    benchmark, held = _make_benchmark(
        read_earlier={"existing": SUBMITTABLE},
        on_server={"existing": SUBMITTED, "new": SUBMITTABLE},
    )
    existing = held["existing"]
    existing.name = "old name"
    existing.price = 0.1
    existing.price_unit = "image"

    benchmark.run()

    assert _get_submitted_ids(benchmark) == ["new"]
    assert existing.status == SUBMITTED
    assert existing.name == "model-existing"
    assert existing.price is None
    assert existing.price_unit is None
    cached, new = benchmark.participants
    assert cached is existing
    assert (new.id, new.status) == ("new", SUBMITTED)
