from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from tqdm.auto import tqdm

from rapidata.rapidata_client.benchmark.prompt_metadata import (
    DEFAULT_ASSET_SEGMENT_KEY,
    DEFAULT_TEXT_SEGMENT_KEY,
    Origin,
    Tag,
)
from rapidata.rapidata_client.config import logger, rapidata_config, tracer
from rapidata.rapidata_client.datapoints._asset_upload_orchestrator import (
    AssetUploadOrchestrator,
)
from rapidata.rapidata_client.datapoints._asset_uploader import AssetUploader

if TYPE_CHECKING:
    from rapidata.api_client.models.create_prompts_for_benchmark_endpoint_prompt import (
        CreatePromptsForBenchmarkEndpointPrompt,
    )
    from rapidata.api_client.models.prompt_segment_input import PromptSegmentInput
    from rapidata.rapidata_client.exceptions.failed_upload import FailedUpload
    from rapidata.service.openapi_service import OpenAPIService


# The bulk prompt endpoint accepts at most 5,000 prompts per request.
_BULK_PROMPT_BATCH_SIZE = 5000


@dataclass
class BenchmarkPrompt:
    """A single prompt to register on a benchmark.

    ``tags`` are always structured :class:`Tag` objects here; the high-level
    API wraps any bare strings into ``Tag(value, category=None)`` before
    constructing a ``BenchmarkPrompt``.
    """

    identifier: str
    prompt: str | None = None
    prompt_asset: list[str] | None = None
    tags: list[Tag] = field(default_factory=list)
    origin: Origin | None = None
    sort_index: int | None = None


class BenchmarkPromptUploader:
    """Registers prompts on a benchmark — one at a time or in bulk.

    Keeps the upload mechanics (asset upload, the prompt POST, batching,
    progress, failure handling) out of the ``RapidataBenchmark`` entity.
    """

    def __init__(self, benchmark_id: str, openapi_service: OpenAPIService) -> None:
        self._benchmark_id = benchmark_id
        self._openapi_service = openapi_service
        self._asset_uploader = AssetUploader(openapi_service)
        self._asset_orchestrator = AssetUploadOrchestrator(openapi_service)

    def _build_segments(self, prompt: BenchmarkPrompt) -> list[PromptSegmentInput]:
        from rapidata.api_client.models.prompt_segment_input import PromptSegmentInput
        from rapidata.api_client.models.prompt_segment_kind import PromptSegmentKind

        segments: list[PromptSegmentInput] = []
        if prompt.prompt is not None:
            segments.append(
                PromptSegmentInput(
                    key=DEFAULT_TEXT_SEGMENT_KEY,
                    kind=PromptSegmentKind.TEXT,
                    text=prompt.prompt,
                )
            )
        if prompt.prompt_asset is not None:
            segments.append(
                PromptSegmentInput(
                    key=DEFAULT_ASSET_SEGMENT_KEY,
                    kind=PromptSegmentKind.ASSET,
                    asset=self._asset_uploader.upload_and_map_asset(
                        prompt.prompt_asset
                    ),
                )
            )
        return segments

    def _build_bulk_prompt(
        self, prompt: BenchmarkPrompt, sort_index: int | None
    ) -> CreatePromptsForBenchmarkEndpointPrompt:
        from rapidata.api_client.models.create_prompts_for_benchmark_endpoint_prompt import (
            CreatePromptsForBenchmarkEndpointPrompt,
        )

        # Aliased: the generated wire models share their names with the
        # user-facing Tag/Origin imported at module scope.
        from rapidata.api_client.models.origin import Origin as ApiOrigin
        from rapidata.api_client.models.tag import Tag as ApiTag

        return CreatePromptsForBenchmarkEndpointPrompt(
            identifier=prompt.identifier,
            segments=self._build_segments(prompt),
            tags=[
                ApiTag(value=tag.value, category=tag.category) for tag in prompt.tags
            ],
            origin=(
                ApiOrigin(source=prompt.origin.source)
                if prompt.origin is not None
                else None
            ),
            sortIndex=sort_index,
        )

    def upload(self, prompt: BenchmarkPrompt) -> None:
        """Register a single prompt. Performs the network calls only."""
        from rapidata.api_client.models.create_prompt_for_benchmark_endpoint_input import (
            CreatePromptForBenchmarkEndpointInput,
        )

        # Aliased: the generated wire models share their names with the
        # user-facing Tag/Origin imported at module scope.
        from rapidata.api_client.models.origin import Origin as ApiOrigin
        from rapidata.api_client.models.tag import Tag as ApiTag

        self._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_prompt_post(
            benchmark_id=self._benchmark_id,
            create_prompt_for_benchmark_endpoint_input=CreatePromptForBenchmarkEndpointInput(
                identifier=prompt.identifier,
                segments=self._build_segments(prompt),
                tags=[
                    ApiTag(value=tag.value, category=tag.category)
                    for tag in prompt.tags
                ],
                origin=(
                    ApiOrigin(source=prompt.origin.source)
                    if prompt.origin is not None
                    else None
                ),
                sortIndex=prompt.sort_index,
            ),
        )

    def upload_many(
        self, prompts: list[BenchmarkPrompt], start_sort_index: int = 0
    ) -> list[BenchmarkPrompt]:
        """Register prompts in two stages while preserving input order.

        Stage 1 uploads any unique ``prompt_asset`` entries via
        :class:`AssetUploadOrchestrator` (skipped for text-only prompts).
        Stage 2 sends the ready prompts sequentially in chunks of up to 5,000
        to the bulk prompt endpoint.

        Failures are logged and skipped rather than aborting other chunks;
        returns the prompts that succeeded in input order, and raises a
        ``RuntimeError`` only if every prompt failed.
        """
        if not prompts:
            return []

        from rapidata.api_client.models.create_prompts_for_benchmark_endpoint_input import (
            CreatePromptsForBenchmarkEndpointInput,
        )

        failures: dict[str, str] = {}
        last_error: Exception | None = None

        with tracer.start_as_current_span("BenchmarkPromptUploader.upload_many"):
            failed_assets: dict[str, FailedUpload[str]] = {}
            assets_to_upload = {
                asset
                for prompt in prompts
                if prompt.prompt_asset is not None
                for asset in prompt.prompt_asset
            }
            if assets_to_upload:
                asset_failures = self._asset_orchestrator.upload_all_assets(
                    assets_to_upload
                )
                failed_assets = {fu.item: fu for fu in asset_failures}

            ready: list[
                tuple[BenchmarkPrompt, CreatePromptsForBenchmarkEndpointPrompt]
            ] = []
            for offset, prompt in enumerate(prompts):
                sort_index = (
                    prompt.sort_index
                    if prompt.sort_index is not None
                    else start_sort_index + offset
                )
                if prompt.prompt_asset is not None:
                    blocking = [
                        failed_assets[asset]
                        for asset in prompt.prompt_asset
                        if asset in failed_assets
                    ]
                    if blocking:
                        reason = "; ".join(
                            dict.fromkeys(fu.error_message for fu in blocking)
                        )
                        failures[prompt.identifier] = reason
                        logger.info(
                            "Failed to upload assets for prompt %s: %s",
                            prompt.identifier,
                            reason,
                        )
                        continue

                try:
                    ready.append((prompt, self._build_bulk_prompt(prompt, sort_index)))
                except Exception as e:
                    failures[prompt.identifier] = str(e)
                    last_error = e
                    logger.info(
                        "Failed to prepare prompt %s: %s", prompt.identifier, str(e)
                    )

            if ready:
                with tqdm(
                    total=len(ready),
                    desc="Uploading prompts",
                    disable=rapidata_config.logging.silent_mode,
                ) as pbar:
                    for start in range(0, len(ready), _BULK_PROMPT_BATCH_SIZE):
                        chunk = ready[start : start + _BULK_PROMPT_BATCH_SIZE]
                        try:
                            self._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_prompts_bulk_post(
                                benchmark_id=self._benchmark_id,
                                create_prompts_for_benchmark_endpoint_input=CreatePromptsForBenchmarkEndpointInput(
                                    prompts=[api_prompt for _, api_prompt in chunk]
                                ),
                            )
                        except Exception as e:
                            last_error = e
                            for prompt, _ in chunk:
                                failures[prompt.identifier] = str(e)
                            logger.info(
                                "Failed to upload prompt batch (%d prompts, starting at %s): %s",
                                len(chunk),
                                chunk[0][0].identifier,
                                str(e),
                            )
                        finally:
                            pbar.update(len(chunk))

        if failures:
            logger.warning(
                "%d of %d prompts failed to upload and were skipped: %s",
                len(failures),
                len(prompts),
                list(failures.keys()),
            )
            if len(failures) == len(prompts):
                raise RuntimeError(
                    "Failed to upload any prompts to the benchmark. See logs for details."
                ) from last_error

        return [p for p in prompts if p.identifier not in failures]
