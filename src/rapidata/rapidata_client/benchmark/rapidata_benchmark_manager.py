from __future__ import annotations

from dataclasses import replace
from typing import Optional, Sequence, TYPE_CHECKING
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark
from rapidata.rapidata_client.benchmark.benchmark_view import (
    WeightedBenchmark,
    WeightedLeaderboard,
    ParticipantGroup,
    BenchmarkViewResult,
    build_benchmark_view_input,
    build_benchmark_view_url,
    convert_benchmark_view_output,
)
from rapidata.rapidata_client.benchmark._vote_filters import (
    demographic_filters,
    tags_filter,
    include_deprecated_filter,
)
from rapidata.rapidata_client.benchmark.prompt_metadata import Origin, Tag
from rapidata.api_client.models.create_benchmark_endpoint_input import (
    CreateBenchmarkEndpointInput,
)
from rapidata.api_client.models.audience_audience_id_jobs_get_job_id_parameter import (
    AudienceAudienceIdJobsGetJobIdParameter,
)
from rapidata.service.openapi_service import OpenAPIService
from rapidata.rapidata_client.config import logger, tracer

if TYPE_CHECKING:
    from rapidata.rapidata_client.filter.models.gender import Gender
    from rapidata.rapidata_client.filter.models.age_group import AgeGroup


class RapidataBenchmarkManager:
    """
    A manager for benchmarks.

    Used to create and retrieve benchmarks.

    A benchmark is a collection of leaderboards.
    """

    def __init__(self, openapi_service: OpenAPIService):
        self.__openapi_service = openapi_service

    def create_new_benchmark(
        self,
        name: str,
        identifiers: Optional[list[str]] = None,
        prompts: Optional[list[str | None] | list[str]] = None,
        prompt_assets: Optional[list[list[str] | None] | list[list[str]]] = None,
        tags: Optional[Sequence[Sequence[str | Tag] | None]] = None,
        origins: Optional[Sequence[Origin | str | None]] = None,
    ) -> RapidataBenchmark:
        """
        Creates a new benchmark with the given name, identifiers, prompts, and media assets.
        Everything is matched up by the indexes of the lists.

        prompts or identifiers must be provided, as well as prompts or prompt_assets.

        Args:
            name: The name of the benchmark.
            identifiers: The identifiers of the prompts/assets/tags that will be used to match up the media. If not provided, it will use the prompts as the identifiers.
            prompts: The prompts that will be registered for the benchmark.
            prompt_assets: The assets per prompt, matching the `media_contexts` shape of the job definitions. Each entry is a list of image / video / audio URLs or file paths shown alongside that prompt (several entries are registered as one multi-asset), or None for no asset.
            tags: The tags per prompt, used to filter and organize the leaderboard results. They are NOT shown to the users. Each entry is a list of plain strings, a list of :class:`Tag` (a `value` plus an optional `category`), or a mix of both — strings are converted to `Tag(value, category=None)` internally. None means no tags for that prompt.
            origins: The origin of each prompt (e.g. a source dataset). Each entry is a plain string (converted to `Origin(source)`), an :class:`Origin`, or None.

        Example:
            ```python
            name = "Example Benchmark"
            identifiers = ["id1", "id2", "id3"]
            prompts = ["prompt 1", "prompt 2", "prompt 3"]
            prompt_assets = [["https://assets.rapidata.ai/mountain_sunset1.png"], ["https://assets.rapidata.ai/mountain_sunset2.png"], ["https://assets.rapidata.ai/futuristic_city.png"]]
            tags = [["tag1", "tag2"], ["tag2"], ["tag2", "tag3"]]

            benchmark = create_new_benchmark(name=name, identifiers=identifiers, prompts=prompts, prompt_assets=prompt_assets, tags=tags)

            # Add categories, and record where each prompt came from, when you need them.
            from rapidata import Tag

            benchmark = create_new_benchmark(
                name=name,
                identifiers=identifiers,
                prompts=prompts,
                tags=[[Tag("tag1", category="group"), "tag2"], ["tag2"], ["tag3"]],
                origins=["coco", "coco", "coco"],
            )
            ```
        """
        with tracer.start_as_current_span(
            "RapidataBenchmarkManager.create_new_benchmark"
        ):
            if not isinstance(name, str):
                raise ValueError("Name must be a string.")

            # Before the benchmark exists: a rejected argument must not leave an empty one behind.
            to_upload = RapidataBenchmark._validate_and_pair_prompts(
                identifiers, prompts, prompt_assets, tags, origins
            )

            logger.info("Creating new benchmark %s", name)

            benchmark_result = (
                self.__openapi_service.leaderboard.benchmark_api.benchmark_post(
                    create_benchmark_endpoint_input=CreateBenchmarkEndpointInput(
                        name=name,
                    )
                )
            )

            logger.info("Benchmark created with id %s", benchmark_result.id)

            benchmark = RapidataBenchmark(
                name, benchmark_result.id, self.__openapi_service
            )

            benchmark._register_prompts(to_upload)

            return benchmark

    def get_benchmark_by_id(self, id: str) -> RapidataBenchmark:
        """
        Returns a benchmark by its ID.
        """
        with tracer.start_as_current_span(
            "RapidataBenchmarkManager.get_benchmark_by_id"
        ):
            benchmark_result = self.__openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_get(
                benchmark_id=id
            )
            return RapidataBenchmark(
                benchmark_result.name, benchmark_result.id, self.__openapi_service
            )

    def find_benchmarks(
        self, name: str = "", amount: int = 10, page: int = 1
    ) -> list[RapidataBenchmark]:
        """
        Returns a list of benchmarks by their name.

        Args:
            name (str, optional): The name of the benchmark - matching benchmark will contain the name. Defaults to "" for any benchmark.
            amount (int, optional): The amount of benchmarks to return. Defaults to 10.
            page (int, optional): The page of benchmarks to return. Defaults to 1.

        Returns:
            list[RapidataBenchmark]: A list of RapidataBenchmark instances.
        """
        with tracer.start_as_current_span("RapidataBenchmarkManager.find_benchmarks"):
            benchmark_result = (
                self.__openapi_service.leaderboard.benchmark_api.benchmarks_get(
                    page=page,
                    page_size=amount,
                    name=AudienceAudienceIdJobsGetJobIdParameter(contains=name),
                    sort=["-created_at"],
                )
            )
            return [
                RapidataBenchmark(benchmark.name, benchmark.id, self.__openapi_service)
                for benchmark in benchmark_result.items
            ]

    def query_benchmark_view(
        self,
        benchmarks: (
            Sequence[WeightedBenchmark | RapidataBenchmark | str]
            | WeightedBenchmark
            | RapidataBenchmark
            | str
        ),
        leaderboards: Optional[Sequence[WeightedLeaderboard]] = None,
        models: Optional[Sequence[ParticipantGroup]] = None,
        use_weighted_scoring: bool = False,
        tags: Optional[list[str]] = None,
        country: Optional[list[str]] = None,
        language: Optional[list[str]] = None,
        gender: Optional[list[Gender]] = None,
        age_bucket: Optional[list[AgeGroup]] = None,
        occupation: Optional[list[str]] = None,
        include_deprecated: bool = False,
    ) -> BenchmarkViewResult:
        """
        Scores several benchmarks as one virtual benchmark.

        A view leaderboard groups one leaderboard per benchmark, e.g. every benchmark's
        "Realism" board. Each benchmark's board weighs
        ``benchmark weight x view leaderboard weight``; all boards are blended with equal
        match-up mass and fitted like a benchmark's overall standings. Every
        view leaderboard is also scored on its own across the benchmarks.

        Args:
            benchmarks: Benchmarks to include as :class:`WeightedBenchmark` entries
                (with optional ``weight``, default 1.0) or plain benchmarks / benchmark ids
                (each weighted 1.0). Weights must be 0 to 1,000,000 with at least one above 0.
            leaderboards: View leaderboards as :class:`WeightedLeaderboard` entries
                (at most one leaderboard per benchmark). If None or empty, the benchmarks'
                leaderboards whose names match (trimmed, case ignored) form one
                view leaderboard. The result's ``leaderboards`` has the same shape.
            models: Unified models as :class:`ParticipantGroup` entries across the
                benchmarks. If None or empty, participants whose names match form one model.
                The result's ``models`` has the same shape.
            use_weighted_scoring: Weight each vote by the voter's reliability. (default: False)
            tags: Only count match-ups on prompts carrying one of these tags. If None, all
                match-ups count; if an empty list, none do.
            country: Only count votes from these countries (ISO-2 codes).
            language: Only count votes from these languages.
            gender: Only count votes from voters of these (estimated) genders.
            age_bucket: Only count votes from voters in these (estimated) age buckets.
            occupation: Only count votes from voters of these (estimated) occupations.
            include_deprecated: Also count deprecated models and their votes. (default: False)

        Returns:
            A :class:`BenchmarkViewResult`. Check ``benchmarks`` (0 responses = did not
            count), ``unmapped_leaderboards`` and ``unmapped_participants`` before
            trusting the scores.

        Example:
            ```python
            from rapidata import WeightedBenchmark

            view = client.mri.query_benchmark_view([
                WeightedBenchmark("bmk_a", weight=1.0),
                WeightedBenchmark("bmk_b", weight=0.5),
            ])
            print(view.standings)
            print(view.unmapped_leaderboards, view.unmapped_participants)
            ```
        """
        with tracer.start_as_current_span(
            "RapidataBenchmarkManager.query_benchmark_view"
        ):
            view_input = build_benchmark_view_input(
                benchmarks, leaderboards, models, use_weighted_scoring
            )
            output = self.__openapi_service.leaderboard.benchmark_view_api.benchmark_view_query_post(
                query_benchmark_view_endpoint_input=view_input,
                tags=tags_filter(tags),
                **demographic_filters(
                    country, language, gender, age_bucket, occupation
                ),
                include_deprecated_participants=include_deprecated_filter(
                    include_deprecated
                ),
            )
            view = convert_benchmark_view_output(output)
            filters = {
                "tags": tags,
                "demoCountry": country,
                "demoLanguage": language,
                "demoGender": (
                    [g._to_backend_model().value for g in gender] if gender else None
                ),
                "demoAge": (
                    [a._to_backend_model().value for a in age_bucket]
                    if age_bucket
                    else None
                ),
                "demoOccupation": occupation,
                "weighted": use_weighted_scoring,
                "deprecated": include_deprecated,
            }

            def link_to_dashboard() -> str:
                suggestion = None
                if view_input.leaderboards or view_input.models:
                    suggestion = convert_benchmark_view_output(
                        self.__openapi_service.leaderboard.benchmark_view_api.benchmark_view_query_post(
                            query_benchmark_view_endpoint_input=build_benchmark_view_input(
                                benchmarks, None, None, False
                            )
                        )
                    )
                return build_benchmark_view_url(
                    self.__openapi_service.environment, view, suggestion, filters
                )

            return replace(view, _dashboard_link=link_to_dashboard)
