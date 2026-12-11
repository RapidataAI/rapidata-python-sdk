"""Tests for two-stage bulk benchmark prompt uploads.

``BenchmarkPromptUploader.upload_many`` uploads any unique ``prompt_asset``
entries in Stage 1 via ``AssetUploadOrchestrator`` (skipped for text-only
prompts) and registers the ready prompts sequentially in chunks of <= 5,000
in Stage 2 via ``POST /benchmark/{benchmarkId}/prompts/bulk`` so input order
is preserved.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from rapidata.api_client.models.get_prompts_by_benchmark_endpoint_output import (
    GetPromptsByBenchmarkEndpointOutput,
)
from rapidata.api_client.models.i_asset_input_existing_asset_input import (
    IAssetInputExistingAssetInput,
)
from rapidata.api_client.models.i_asset_input_multi_asset_input import (
    IAssetInputMultiAssetInput,
)
from rapidata.api_client.models.prompt_segment_kind import PromptSegmentKind
from rapidata.rapidata_client.benchmark._prompt_uploader import (
    _BULK_PROMPT_BATCH_SIZE,
    BenchmarkPrompt,
    BenchmarkPromptUploader,
)
from rapidata.rapidata_client.benchmark.prompt_metadata import (
    DEFAULT_ASSET_SEGMENT_KEY,
    DEFAULT_TEXT_SEGMENT_KEY,
    Origin,
    Tag,
)
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark
from rapidata.rapidata_client.exceptions.failed_upload import FailedUpload


def _make_uploader() -> tuple[BenchmarkPromptUploader, MagicMock, MagicMock, MagicMock]:
    svc = MagicMock()
    uploader = BenchmarkPromptUploader("bm-1", svc)
    orchestrator = MagicMock()
    orchestrator.upload_all_assets.return_value = []
    uploader._asset_orchestrator = orchestrator
    uploader._asset_uploader.upload_asset = MagicMock(side_effect=lambda a: f"up:{a}")  # type: ignore[method-assign]

    bulk_post = svc.leaderboard.benchmark_api.benchmark_benchmark_id_prompts_bulk_post
    single_post = svc.leaderboard.benchmark_api.benchmark_benchmark_id_prompt_post
    return uploader, bulk_post, single_post, orchestrator


def _sent_batches(bulk_post: MagicMock) -> list[list]:
    return [
        call.kwargs["create_prompts_for_benchmark_endpoint_input"].prompts
        for call in bulk_post.call_args_list
    ]


def test_empty_prompts_is_a_noop() -> None:
    uploader, bulk_post, single_post, orchestrator = _make_uploader()

    result = uploader.upload_many([])

    assert result == []
    orchestrator.upload_all_assets.assert_not_called()
    bulk_post.assert_not_called()
    single_post.assert_not_called()


def test_text_only_prompts_skip_media_upload_and_preserve_order() -> None:
    uploader, bulk_post, single_post, orchestrator = _make_uploader()
    prompts = [
        BenchmarkPrompt(
            identifier=f"id-{i}",
            prompt=f"prompt {i}",
            tags=[Tag("scene", "cat")] if i == 0 else [],
            origin=Origin("coco") if i == 1 else None,
        )
        for i in range(5)
    ]

    result = uploader.upload_many(prompts)

    assert result == prompts
    orchestrator.upload_all_assets.assert_not_called()
    single_post.assert_not_called()
    bulk_post.assert_called_once()
    assert bulk_post.call_args.kwargs["benchmark_id"] == "bm-1"

    sent = _sent_batches(bulk_post)[0]
    assert [p.identifier for p in sent] == [f"id-{i}" for i in range(5)]
    assert [p.sort_index for p in sent] == list(range(5))
    assert sent[0].to_dict()["sortIndex"] == 0
    assert [(s.key, s.kind, s.text) for s in sent[0].segments] == [
        (DEFAULT_TEXT_SEGMENT_KEY, PromptSegmentKind.TEXT, "prompt 0")
    ]
    assert [(t.value, t.category) for t in sent[0].tags or []] == [("scene", "cat")]
    assert sent[1].origin is not None and sent[1].origin.source == "coco"


def test_mixed_media_and_text_uploads_unique_assets_and_preserves_order() -> None:
    uploader, bulk_post, single_post, orchestrator = _make_uploader()
    prompts = [
        BenchmarkPrompt(identifier="text-0", prompt="just text"),
        BenchmarkPrompt(
            identifier="single-1",
            prompt="with url",
            prompt_asset=["https://assets.rapidata.ai/a.jpg"],
        ),
        BenchmarkPrompt(
            identifier="multi-2",
            prompt=None,
            prompt_asset=["/tmp/local.png", "https://assets.rapidata.ai/a.jpg"],
        ),
        BenchmarkPrompt(identifier="text-3", prompt="trailing text"),
    ]

    result = uploader.upload_many(prompts)

    assert result == prompts
    orchestrator.upload_all_assets.assert_called_once_with(
        {"https://assets.rapidata.ai/a.jpg", "/tmp/local.png"}
    )
    single_post.assert_not_called()
    bulk_post.assert_called_once()

    sent = _sent_batches(bulk_post)[0]
    assert [p.identifier for p in sent] == [
        "text-0",
        "single-1",
        "multi-2",
        "text-3",
    ]

    assert [s.key for s in sent[0].segments] == [DEFAULT_TEXT_SEGMENT_KEY]

    assert [s.key for s in sent[1].segments] == [
        DEFAULT_TEXT_SEGMENT_KEY,
        DEFAULT_ASSET_SEGMENT_KEY,
    ]
    single_asset = sent[1].segments[1].asset.actual_instance
    assert isinstance(single_asset, IAssetInputExistingAssetInput)
    assert single_asset.name == "up:https://assets.rapidata.ai/a.jpg"

    assert [s.key for s in sent[2].segments] == [DEFAULT_ASSET_SEGMENT_KEY]
    multi_asset = sent[2].segments[0].asset.actual_instance
    assert isinstance(multi_asset, IAssetInputMultiAssetInput)
    assert [part.actual_instance.name for part in multi_asset.assets] == [
        "up:/tmp/local.png",
        "up:https://assets.rapidata.ai/a.jpg",
    ]


def test_chunks_prompts_at_5000_sequentially_in_order() -> None:
    uploader, bulk_post, _, orchestrator = _make_uploader()
    total = _BULK_PROMPT_BATCH_SIZE * 2 + 3
    prompts = [
        BenchmarkPrompt(identifier=f"id-{i:05d}", prompt=f"p-{i}") for i in range(total)
    ]

    result = uploader.upload_many(prompts)

    assert result == prompts
    orchestrator.upload_all_assets.assert_not_called()
    batches = _sent_batches(bulk_post)
    assert [len(b) for b in batches] == [
        _BULK_PROMPT_BATCH_SIZE,
        _BULK_PROMPT_BATCH_SIZE,
        3,
    ]
    flattened = [p.identifier for batch in batches for p in batch]
    assert flattened == [p.identifier for p in prompts]
    flattened_indices = [p.sort_index for batch in batches for p in batch]
    assert flattened_indices == list(range(total))


def test_exact_batch_limit_sends_single_request() -> None:
    uploader, bulk_post, _, _ = _make_uploader()
    prompts = [
        BenchmarkPrompt(identifier=f"id-{i}", prompt=f"p-{i}")
        for i in range(_BULK_PROMPT_BATCH_SIZE)
    ]

    result = uploader.upload_many(prompts)

    assert len(result) == _BULK_PROMPT_BATCH_SIZE
    assert bulk_post.call_count == 1
    assert len(_sent_batches(bulk_post)[0]) == _BULK_PROMPT_BATCH_SIZE


def test_partial_asset_failure_skips_affected_prompts_and_keeps_order(caplog) -> None:
    uploader, bulk_post, _, orchestrator = _make_uploader()
    orchestrator.upload_all_assets.return_value = [
        FailedUpload(
            item="https://assets.rapidata.ai/bad.jpg",
            error_type="AssetError",
            error_message="404 Not Found",
        )
    ]
    prompts = [
        BenchmarkPrompt(identifier="ok-0", prompt="text"),
        BenchmarkPrompt(
            identifier="bad-single",
            prompt="p1",
            prompt_asset=["https://assets.rapidata.ai/bad.jpg"],
        ),
        BenchmarkPrompt(
            identifier="ok-media",
            prompt="p2",
            prompt_asset=["https://assets.rapidata.ai/good.jpg"],
        ),
        BenchmarkPrompt(
            identifier="bad-multi",
            prompt="p3",
            prompt_asset=[
                "https://assets.rapidata.ai/good.jpg",
                "https://assets.rapidata.ai/bad.jpg",
            ],
        ),
    ]

    with caplog.at_level(logging.WARNING, logger="rapidata"):
        result = uploader.upload_many(prompts)

    assert [p.identifier for p in result] == ["ok-0", "ok-media"]
    bulk_post.assert_called_once()
    sent = _sent_batches(bulk_post)[0]
    assert [p.identifier for p in sent] == ["ok-0", "ok-media"]
    assert [p.sort_index for p in sent] == [0, 2]
    assert sent[0].sort_index < sent[1].sort_index
    assert any(
        "2 of 4 prompts failed" in r.getMessage()
        and "bad-single" in r.getMessage()
        and "bad-multi" in r.getMessage()
        for r in caplog.records
    )


def test_all_assets_failing_skips_bulk_post_and_raises_runtime_error() -> None:
    uploader, bulk_post, _, orchestrator = _make_uploader()
    orchestrator.upload_all_assets.return_value = [
        FailedUpload(
            item="bad.jpg",
            error_type="FileNotFoundError",
            error_message="File not found: bad.jpg",
        )
    ]
    prompts = [BenchmarkPrompt(identifier="p0", prompt="x", prompt_asset=["bad.jpg"])]

    with pytest.raises(RuntimeError, match="Failed to upload any prompts"):
        uploader.upload_many(prompts)

    bulk_post.assert_not_called()


def test_partial_bulk_chunk_failure_returns_succeeded_chunks(caplog) -> None:
    uploader, bulk_post, _, _ = _make_uploader()
    bulk_post.side_effect = [None, RuntimeError("503 Service Unavailable")]
    prompts = [
        BenchmarkPrompt(identifier=f"id-{i}", prompt=f"p-{i}")
        for i in range(_BULK_PROMPT_BATCH_SIZE + 2)
    ]

    with caplog.at_level(logging.WARNING, logger="rapidata"):
        result = uploader.upload_many(prompts)

    assert bulk_post.call_count == 2
    assert len(result) == _BULK_PROMPT_BATCH_SIZE
    assert [p.identifier for p in result] == [
        f"id-{i}" for i in range(_BULK_PROMPT_BATCH_SIZE)
    ]
    assert any("2 of 5002 prompts failed" in r.getMessage() for r in caplog.records)


def test_all_bulk_chunks_failing_raises_runtime_error() -> None:
    uploader, bulk_post, _, _ = _make_uploader()
    bulk_post.side_effect = RuntimeError("500 Internal Server Error")
    prompts = [BenchmarkPrompt(identifier="id-0", prompt="p-0")]

    with pytest.raises(RuntimeError, match="Failed to upload any prompts") as exc_info:
        uploader.upload_many(prompts)

    assert isinstance(exc_info.value.__cause__, RuntimeError)


def test_prepare_failure_skips_only_failing_prompt() -> None:
    uploader, bulk_post, _, _ = _make_uploader()

    def upload_asset(asset: str) -> str:
        if asset == "boom.jpg":
            raise OSError("disk read error")
        return f"up:{asset}"

    uploader._asset_uploader.upload_asset = MagicMock(side_effect=upload_asset)  # type: ignore[method-assign]
    prompts = [
        BenchmarkPrompt(identifier="ok-0", prompt="p0", prompt_asset=["good.jpg"]),
        BenchmarkPrompt(identifier="bad-1", prompt="p1", prompt_asset=["boom.jpg"]),
        BenchmarkPrompt(identifier="ok-2", prompt="p2"),
    ]

    result = uploader.upload_many(prompts)

    assert [p.identifier for p in result] == ["ok-0", "ok-2"]
    sent = _sent_batches(bulk_post)[0]
    assert [p.identifier for p in sent] == ["ok-0", "ok-2"]
    assert [p.sort_index for p in sent] == [0, 2]


def test_single_upload_forwards_sort_index() -> None:
    uploader, _, single_post, _ = _make_uploader()

    uploader.upload(BenchmarkPrompt(identifier="id-0", prompt="p0", sort_index=7))

    payload = single_post.call_args.kwargs["create_prompt_for_benchmark_endpoint_input"]
    assert payload.sort_index == 7
    assert payload.to_dict()["sortIndex"] == 7


def _make_benchmark_with_existing_prompts(
    existing: list[tuple[str, int | None]],
) -> tuple[RapidataBenchmark, MagicMock]:
    svc = MagicMock()
    svc.environment = "rapidata.ai"
    items = [
        SimpleNamespace(
            id=f"pid-{i}",
            identifier=ident,
            original_prompt=f"existing-{i}",
            english_prompt=f"existing-{i}",
            segments=[],
            tags=[],
            origin=None,
            sort_index=sort_index,
        )
        for i, (ident, sort_index) in enumerate(existing)
    ]
    svc.leaderboard.benchmark_api.benchmark_benchmark_id_prompts_get.return_value = (
        SimpleNamespace(total_pages=1, items=items)
    )

    benchmark = RapidataBenchmark("bm", "bm-1", svc)
    benchmark._prompt_uploader._asset_orchestrator = MagicMock()
    benchmark._prompt_uploader._asset_orchestrator.upload_all_assets.return_value = []
    bulk_post = svc.leaderboard.benchmark_api.benchmark_benchmark_id_prompts_bulk_post
    return benchmark, bulk_post


def test_add_prompts_fresh_benchmark_and_subsequent_append_continue_sort_index() -> (
    None
):
    benchmark, bulk_post = _make_benchmark_with_existing_prompts([])

    benchmark.add_prompts(identifiers=["a", "b"], prompts=["pa", "pb"])
    benchmark.add_prompts(identifiers=["c", "d"], prompts=["pc", "pd"])

    batches = _sent_batches(bulk_post)
    assert len(batches) == 2
    assert [(p.identifier, p.sort_index) for p in batches[0]] == [("a", 0), ("b", 1)]
    assert [(p.identifier, p.sort_index) for p in batches[1]] == [("c", 2), ("d", 3)]


def test_add_prompts_appending_after_existing_sort_indices_starts_at_max_plus_one() -> (
    None
):
    benchmark, bulk_post = _make_benchmark_with_existing_prompts(
        [("old-0", 0), ("old-1", 1), ("old-2", 5)]
    )

    benchmark.add_prompts(identifiers=["new-0", "new-1"], prompts=["p0", "p1"])

    sent = _sent_batches(bulk_post)[0]
    assert [(p.identifier, p.sort_index) for p in sent] == [("new-0", 6), ("new-1", 7)]


def test_add_prompts_appending_after_legacy_null_sort_indices_starts_at_len() -> None:
    benchmark, bulk_post = _make_benchmark_with_existing_prompts(
        [("legacy-0", None), ("legacy-1", None), ("legacy-2", None)]
    )

    benchmark.add_prompts(identifiers=["new-0", "new-1"], prompts=["p0", "p1"])

    sent = _sent_batches(bulk_post)[0]
    assert [(p.identifier, p.sort_index) for p in sent] == [("new-0", 3), ("new-1", 4)]


def test_add_prompts_appending_after_mixed_legacy_and_sorted_prompts() -> None:
    benchmark, bulk_post = _make_benchmark_with_existing_prompts(
        [("legacy-0", None), ("sorted-1", 2), ("sorted-2", 4)]
    )

    benchmark.add_prompts(identifiers=["new-0"], prompts=["p0"])

    sent = _sent_batches(bulk_post)[0]
    assert [(p.identifier, p.sort_index) for p in sent] == [("new-0", 5)]


def test_get_prompts_output_deserializes_sort_index_alias() -> None:
    model = GetPromptsByBenchmarkEndpointOutput.from_dict(
        {
            "id": "p-1",
            "identifier": "id-1",
            "segments": [],
            "createdAt": "2026-12-11T00:00:00Z",
            "tags": [],
            "processingStatus": "Ready",
            "sortIndex": 42,
        }
    )

    assert model is not None
    assert model.sort_index == 42
    assert model.to_dict()["sortIndex"] == 42
