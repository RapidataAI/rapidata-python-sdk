"""Tests for ``RapidataBenchmark.run`` submitting participants in batches.

``run`` sends every ``SUBMITTABLE`` participant to the batch submit endpoint in one
request (chunked to the endpoint's 100-id cap) rather than one request per
participant, so the batch is evaluated symmetrically as a single run.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from rapidata.api_client.models.participant_status import ParticipantStatus
from rapidata.rapidata_client.benchmark.participant.participant import (
    BenchmarkParticipant,
)
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark


def _make_benchmark(
    statuses: list[ParticipantStatus],
) -> tuple[RapidataBenchmark, list[BenchmarkParticipant]]:
    svc = MagicMock()
    svc.environment = "rapidata.ai"
    # A real submit response carries no min-assets warning unless the gate fires;
    # default the mock to that so `run` doesn't iterate a bare MagicMock.
    svc.leaderboard.participant_api.participants_submit_post.return_value.min_assets_per_prompt_warning = (
        None
    )
    benchmark = RapidataBenchmark("bm", "bm-1", svc)

    participants = [
        BenchmarkParticipant(
            name=f"model-{i}",
            id=f"p-{i}",
            openapi_service=svc,
            benchmark_id="bm-1",
            status=status,
        )
        for i, status in enumerate(statuses)
    ]
    # `run` reads the list again; the cache holds the objects a caller got before.
    page = svc.leaderboard.benchmark_api.benchmark_benchmark_id_participants_get.return_value
    page.total_pages = 1
    page.items = []
    for participant in participants:
        item = MagicMock(id=participant.id, status=participant.status, cost=None)
        item.name = participant.name
        item.cost_unit = None
        page.items.append(item)
    setattr(benchmark, "_RapidataBenchmark__participants", participants)
    return benchmark, participants


def _submit_calls(benchmark: RapidataBenchmark):
    return (
        benchmark._openapi_service.leaderboard.participant_api.participants_submit_post.call_args_list
    )


def test_run_submits_submittable_participants_in_a_single_batch() -> None:
    benchmark, participants = _make_benchmark([ParticipantStatus.SUBMITTABLE] * 3)

    benchmark.run()

    calls = _submit_calls(benchmark)
    assert len(calls) == 1
    payload = calls[0].kwargs["submit_participants_endpoint_input"]
    assert payload.participant_ids == ["p-0", "p-1", "p-2"]
    assert all(p.status == ParticipantStatus.SUBMITTED for p in participants)


def test_run_only_submits_submittable_participants() -> None:
    benchmark, participants = _make_benchmark(
        [
            ParticipantStatus.SUBMITTABLE,
            ParticipantStatus.SUBMITTED,
            ParticipantStatus.SUBMITTABLE,
        ]
    )

    benchmark.run()

    calls = _submit_calls(benchmark)
    assert len(calls) == 1
    payload = calls[0].kwargs["submit_participants_endpoint_input"]
    assert payload.participant_ids == ["p-0", "p-2"]


def test_run_chunks_at_the_hundred_id_cap() -> None:
    benchmark, _ = _make_benchmark([ParticipantStatus.SUBMITTABLE] * 150)

    benchmark.run()

    calls = _submit_calls(benchmark)
    assert len(calls) == 2
    first = calls[0].kwargs["submit_participants_endpoint_input"].participant_ids
    second = calls[1].kwargs["submit_participants_endpoint_input"].participant_ids
    assert len(first) == 100
    assert len(second) == 50


def test_run_with_no_submittable_participants_sends_nothing() -> None:
    benchmark, _ = _make_benchmark([ParticipantStatus.SUBMITTED])

    benchmark.run()

    assert _submit_calls(benchmark) == []


def test_run_logs_warning_for_underfilled_prompts() -> None:
    from unittest.mock import patch

    from rapidata.api_client.models.submit_participants_endpoint_batch_min_assets_per_prompt_warning import (
        SubmitParticipantsEndpointBatchMinAssetsPerPromptWarning,
    )
    from rapidata.api_client.models.submit_participants_endpoint_participant_underfilled_prompts import (
        SubmitParticipantsEndpointParticipantUnderfilledPrompts,
    )
    from rapidata.api_client.models.submit_participants_endpoint_underfilled_prompt import (
        SubmitParticipantsEndpointUnderfilledPrompt,
    )

    benchmark, _ = _make_benchmark([ParticipantStatus.SUBMITTABLE] * 2)
    benchmark._openapi_service.leaderboard.participant_api.participants_submit_post.return_value.min_assets_per_prompt_warning = SubmitParticipantsEndpointBatchMinAssetsPerPromptWarning(
        minAssetsPerPrompt=4,
        underfilledParticipants=[
            SubmitParticipantsEndpointParticipantUnderfilledPrompts(
                participantId="p-0",
                underfilledPrompts=[
                    SubmitParticipantsEndpointUnderfilledPrompt(
                        identifier="cat", assetCount=2
                    )
                ],
            )
        ],
    )

    with patch(
        "rapidata.rapidata_client.benchmark.rapidata_benchmark.logger"
    ) as mock_logger:
        benchmark.run()

    mock_logger.warning.assert_called_once()
    # The participant's display name and the shortfall detail must reach the message.
    formatted = (
        mock_logger.warning.call_args.args[0] % mock_logger.warning.call_args.args[1:]
    )
    assert "model-0" in formatted
    assert "'cat' (2/4)" in formatted
