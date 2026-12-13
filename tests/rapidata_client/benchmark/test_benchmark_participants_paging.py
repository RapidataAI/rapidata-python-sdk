"""Tests for ``RapidataBenchmark.participants`` reading every page of the list endpoint.

The endpoint returns 50 participants per page by default, oldest first, so a
single unpaged request drops the newest participants of a larger benchmark:
the ones ``run`` is meant to submit.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from rapidata.api_client.models.participant_status import ParticipantStatus
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark


def _make_page(
    indices: range, status: ParticipantStatus, total_pages: int
) -> MagicMock:
    page = MagicMock()
    page.total_pages = total_pages
    page.items = []
    for index in indices:
        item = MagicMock()
        item.name, item.id, item.status = f"model-{index}", f"p-{index}", status
        item.cost, item.cost_unit = None, None
        page.items.append(item)
    return page


def _make_benchmark(pages: list[MagicMock]) -> RapidataBenchmark:
    svc = MagicMock()
    svc.environment = "rapidata.ai"
    svc.leaderboard.benchmark_api.benchmark_benchmark_id_participants_get.side_effect = (
        pages
    )
    svc.leaderboard.participant_api.participants_submit_post.return_value.min_assets_per_prompt_warning = (
        None
    )
    return RapidataBenchmark("bm", "bm-1", svc)


def _list_calls(benchmark: RapidataBenchmark):
    return (
        benchmark._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_participants_get.call_args_list
    )


def test_participants_reads_every_page() -> None:
    benchmark = _make_benchmark(
        [
            _make_page(range(100), ParticipantStatus.SUBMITTED, total_pages=2),
            _make_page(range(100, 105), ParticipantStatus.CREATED, total_pages=2),
        ]
    )

    participants = benchmark.participants

    assert [p.id for p in participants] == [f"p-{i}" for i in range(105)]
    assert [call.kwargs["page"] for call in _list_calls(benchmark)] == [1, 2]
    assert {call.kwargs["page_size"] for call in _list_calls(benchmark)} == {100}


def test_participants_pages_in_a_fixed_order() -> None:
    benchmark = _make_benchmark(
        [_make_page(range(3), ParticipantStatus.CREATED, total_pages=1)]
    )

    _ = benchmark.participants

    assert _list_calls(benchmark)[0].kwargs["sort"] == ["id"]


def test_participants_stops_after_a_single_page() -> None:
    benchmark = _make_benchmark(
        [_make_page(range(3), ParticipantStatus.CREATED, total_pages=1)]
    )

    assert [p.name for p in benchmark.participants] == ["model-0", "model-1", "model-2"]
    assert len(_list_calls(benchmark)) == 1


def test_participants_of_an_empty_benchmark() -> None:
    benchmark = _make_benchmark(
        [_make_page(range(0), ParticipantStatus.CREATED, total_pages=0)]
    )

    assert benchmark.participants == []


def test_run_submits_submittable_participants_from_a_later_page() -> None:
    benchmark = _make_benchmark(
        [
            _make_page(range(100), ParticipantStatus.SUBMITTED, total_pages=2),
            _make_page(range(100, 105), ParticipantStatus.SUBMITTABLE, total_pages=2),
        ]
    )

    benchmark.run()

    submit = (
        benchmark._openapi_service.leaderboard.participant_api.participants_submit_post
    )
    payload = submit.call_args.kwargs["submit_participants_endpoint_input"]
    assert payload.participant_ids == [f"p-{i}" for i in range(100, 105)]
