from __future__ import annotations
import os.path
import re
import urllib.parse
import webbrowser
from colorama import Fore
from typing import Literal, Optional, Sequence, TYPE_CHECKING, cast
from rapidata.rapidata_client.config import logger, managed_print, tracer
from rapidata.rapidata_client.benchmark._detail_mapper import LevelOfDetail
from rapidata.rapidata_client.benchmark._prompt_uploader import (
    BenchmarkPrompt,
    BenchmarkPromptUploader,
)
from rapidata.api_client.models.benchmark_demographic_dimension import (
    BenchmarkDemographicDimension,
)
from rapidata.rapidata_client.benchmark._vote_filters import (
    demographic_filters,
    in_filter,
    tags_filter,
    include_deprecated_filter,
)
from rapidata.rapidata_client.benchmark.leaderboard.vote_aggregation import (
    VoteAggregation,
)
from rapidata.rapidata_client.benchmark.leaderboard._rapid_spec import (
    flags_from_rapid_spec,
    rapid_spec_from_flags,
)
from rapidata.rapidata_client.benchmark.participant._pricing import to_price_unit
from rapidata.rapidata_client.benchmark.prompt_metadata import (
    DEFAULT_ASSET_SEGMENT_KEY,
    BenchmarkPromptInfo,
    Origin,
    Tag,
    coerce_origin,
    coerce_prompt_asset,
    coerce_tags,
    is_tag_list,
)

if TYPE_CHECKING:
    import pandas as pd
    from rapidata.rapidata_client.audience._audience_base import RapidataAudienceBase
    from rapidata.rapidata_client.benchmark.leaderboard.rapidata_leaderboard import (
        RapidataLeaderboard,
    )
    from rapidata.rapidata_client.benchmark.participant.participant import (
        BenchmarkParticipant,
    )
    from rapidata.rapidata_client.filter.models.gender import Gender
    from rapidata.rapidata_client.filter.models.age_group import AgeGroup
    from rapidata.api_client.models.get_prompts_by_benchmark_endpoint_output import (
        GetPromptsByBenchmarkEndpointOutput,
    )
    from rapidata.api_client.models.query_participants_by_benchmark_endpoint_output import (
        QueryParticipantsByBenchmarkEndpointOutput,
    )
    from rapidata.api_client.models.i_asset import IAsset
    from rapidata.api_client.models.i_asset_file_asset import IAssetFileAsset
    from rapidata.rapidata_client.settings import RapidataSetting
    from rapidata.service.openapi_service import OpenAPIService


# A batch-wide failure would otherwise print one full error block per sample.
_MAX_REPORTED_FAILURES = 5

# The submit endpoint accepts at most 100 participant ids per request and
# rejects anything larger outright, so submissions are chunked to this size.
_SUBMIT_BATCH_SIZE = 100


class RapidataBenchmark:
    """
    An instance of a Rapidata benchmark.

    Used to interact with a specific benchmark in the Rapidata system, such as retrieving prompts and evaluating models.

    Args:
        name: The name that will be used to identify the benchmark on the overview.
        id: The id of the benchmark.
        openapi_service: The OpenAPI service to use to interact with the Rapidata API.
    """

    def __init__(self, name: str, id: str, openapi_service: OpenAPIService):
        self.name = name
        self.id = id
        self._openapi_service = openapi_service
        self.__prompts: list[str | None] = []
        self.__english_prompts: list[str | None] = []
        self.__prompt_assets: list[list[str] | None] = []
        self.__leaderboards: list["RapidataLeaderboard"] = []
        self.__identifiers: list[str] = []
        self.__tags: list[list[str]] = []
        self.__structured_tags: list[list[Tag]] = []
        self.__origins: list[Origin | None] = []
        self.__sort_indices: list[int | None] = []
        self.__prompt_ids: dict[str, str] = {}
        self.__participants: list[BenchmarkParticipant] = []
        self.__benchmark_page: str = (
            f"https://app.{self._openapi_service.environment}/mri/benchmarks/{self.id}"
        )
        self._prompt_uploader = BenchmarkPromptUploader(id, openapi_service)

    @staticmethod
    def __extract_file_asset_reference(file_asset: IAssetFileAsset) -> str | None:
        """Reconstruct a single file asset's reference from its metadata.

        Remote assets come back as their `sourceUrl`; locally-uploaded ones as
        the bare `originalFilename`.
        """
        from rapidata.api_client.models.i_metadata_source_url_metadata import (
            IMetadataSourceUrlMetadata,
        )
        from rapidata.api_client.models.i_metadata_original_filename_metadata import (
            IMetadataOriginalFilenameMetadata,
        )

        source_url = file_asset.metadata.get("sourceUrl")
        if source_url is not None:
            instance = source_url.actual_instance
            if isinstance(instance, IMetadataSourceUrlMetadata):
                return instance.url
        original_filename = file_asset.metadata.get("originalFilename")
        if original_filename is not None:
            instance = original_filename.actual_instance
            if isinstance(instance, IMetadataOriginalFilenameMetadata):
                return instance.original_filename
        return None

    @classmethod
    def __extract_asset_reference(cls, asset: IAsset) -> list[str] | None:
        """Resolve any asset the read API can return into its list of references.

        A single file asset is a one-element list and a multi-asset the list of
        its parts: the same list-per-prompt shape `add_prompts` accepts, so what
        is read back can be fed straight into it. Text and null assets carry no
        file to point at.
        """
        from rapidata.api_client.models.i_asset_file_asset import IAssetFileAsset
        from rapidata.api_client.models.i_asset_multi_asset import IAssetMultiAsset

        instance = asset.actual_instance
        if isinstance(instance, IAssetFileAsset):
            reference = cls.__extract_file_asset_reference(instance)
            return [reference] if reference is not None else None

        if isinstance(instance, IAssetMultiAsset):
            references = [
                reference
                for part in instance.assets
                for reference in (cls.__extract_asset_reference(part) or [])
            ]
            return references or None

        return None

    @classmethod
    def __extract_asset_url(
        cls, prompt: GetPromptsByBenchmarkEndpointOutput
    ) -> list[str] | None:
        """Reconstruct a prompt's asset reference from the server metadata.

        Reads the default asset segment: the flat `prompt_assets` surface is a
        view over that one key, not over whatever else the benchmark's prompt
        structure defines.
        """
        segment = next(
            (
                segment
                for segment in prompt.segments
                if segment.key == DEFAULT_ASSET_SEGMENT_KEY
            ),
            None,
        )
        if segment is None or segment.asset is None:
            return None

        return cls.__extract_asset_reference(segment.asset)

    @classmethod
    def __to_prompt_info(
        cls, prompt: GetPromptsByBenchmarkEndpointOutput
    ) -> BenchmarkPromptInfo:
        """Map a generated prompt output model to the user-facing info object."""
        return BenchmarkPromptInfo(
            identifier=prompt.identifier,
            prompt=prompt.original_prompt,
            english_prompt=prompt.english_prompt,
            prompt_asset=cls.__extract_asset_url(prompt),
            tags=[Tag(value=tag.value, category=tag.category) for tag in prompt.tags],
            origin=(
                Origin(source=prompt.origin.source)
                if prompt.origin is not None
                else None
            ),
        )

    def __instantiate_prompts(self) -> None:
        from rapidata.rapidata_client.config import tracer

        with tracer.start_as_current_span("RapidataBenchmark.__instantiate_prompts"):
            self.__prompts = []
            self.__english_prompts = []
            self.__identifiers = []
            self.__prompt_assets = []
            self.__tags = []
            self.__structured_tags = []
            self.__origins = []
            self.__sort_indices = []
            self.__prompt_ids = {}

            current_page = 1
            total_pages = None

            while True:
                prompts_result = self._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_prompts_get(
                    benchmark_id=self.id,
                    page=current_page,
                    page_size=100,
                )

                if prompts_result.total_pages is None:
                    raise ValueError(
                        "An error occurred while fetching prompts: total_pages is None"
                    )

                total_pages = prompts_result.total_pages

                for prompt in prompts_result.items:
                    info = self.__to_prompt_info(prompt)
                    self.__prompts.append(info.prompt)
                    self.__english_prompts.append(info.english_prompt)
                    self.__identifiers.append(info.identifier)
                    self.__prompt_assets.append(info.prompt_asset)
                    self.__structured_tags.append(info.tags)
                    self.__tags.append([tag.value for tag in info.tags])
                    self.__origins.append(info.origin)
                    raw_sort_index = getattr(prompt, "sort_index", None)
                    self.__sort_indices.append(
                        raw_sort_index
                        if isinstance(raw_sort_index, int)
                        and not isinstance(raw_sort_index, bool)
                        else None
                    )
                    self.__prompt_ids[prompt.identifier] = prompt.id
                if current_page >= total_pages:
                    break

                current_page += 1

    # http / https in any case — same detection the asset uploader uses to tell
    # a remote URL from a local path.
    __URL_SCHEME_RE = re.compile(r"^https?://", re.IGNORECASE)

    @classmethod
    def __normalize_cached_asset(cls, asset: list[str] | None) -> list[str] | None:
        """Mirror the representation a re-fetch would reconstruct for an asset.

        `__instantiate_prompts` rebuilds assets from server metadata: remote
        URLs come back verbatim (`sourceUrl`), but local files come back as just
        their base filename (`originalFilename`). Normalizing the freshly
        uploaded value here keeps `prompt_assets` identical before and after any
        re-fetch, so it stays idempotent as input to downstream calls.
        """
        if asset is None:
            return None

        return [
            part if cls.__URL_SCHEME_RE.match(part) else os.path.basename(part)
            for part in asset
        ]

    @property
    def identifiers(self) -> list[str]:
        if not self.__identifiers:
            self.__instantiate_prompts()

        return self.__identifiers

    @property
    def prompts(self) -> list[str | None]:
        """
        Returns the prompts as originally provided, in the order they were registered.
        """
        if not self.__prompts:
            self.__instantiate_prompts()

        return self.__prompts

    @property
    def english_prompts(self) -> list[str | None]:
        """
        Returns the prompts translated to English, aligned by index with `prompts`.

        The translations are produced server-side, so accessing this after
        `add_prompts` triggers a one-off re-fetch of the prompt set.
        """
        if not self.__english_prompts:
            self.__instantiate_prompts()

        return self.__english_prompts

    @property
    def prompt_assets(self) -> list[list[str] | None]:
        """
        Returns the prompt assets registered for the benchmark, aligned by index with `prompts`.

        Each entry is the list of assets shown with that prompt (one element for
        a single asset, several for a multi-asset), or None if the prompt has no
        asset. This is the same shape `add_prompts` takes.
        """
        if not self.__prompt_assets:
            self.__instantiate_prompts()

        return self.__prompt_assets

    @property
    def tags(self) -> list[list[str]]:
        """
        Returns the tag values registered for the benchmark, aligned by index with `prompts`.

        This is the flat, values-only view of the tags. It is kept for
        backwards compatibility — prefer `structured_tags` for the
        (value + category) representation.
        """
        if not self.__tags:
            self.__instantiate_prompts()

        return self.__tags

    @property
    def structured_tags(self) -> list[list[Tag]]:
        """
        Returns the structured tags registered for the benchmark, aligned by index with `prompts`.

        Each :class:`Tag` carries a ``value`` and an optional ``category``. Tags
        are used to filter and organize leaderboard results and are NOT shown to
        the annotators.
        """
        if not self.__structured_tags:
            self.__instantiate_prompts()

        return self.__structured_tags

    @property
    def origins(self) -> list[Origin | None]:
        """
        Returns the origin of each prompt, aligned by index with `prompts`.

        A prompt without an origin is represented as ``None``.
        """
        if not self.__origins:
            self.__instantiate_prompts()

        return self.__origins

    @property
    def leaderboards(self) -> list[RapidataLeaderboard]:
        """
        Returns the leaderboards that are registered for the benchmark.
        """
        from rapidata.rapidata_client.benchmark.leaderboard.rapidata_leaderboard import (
            RapidataLeaderboard,
        )

        with tracer.start_as_current_span("RapidataBenchmark.leaderboards"):
            if not self.__leaderboards:
                current_page = 1
                total_pages = None

                while True:
                    leaderboards_result = self._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_leaderboards_get(
                        benchmark_id=self.id,
                        page=current_page,
                        page_size=100,
                    )

                    if leaderboards_result.total_pages is None:
                        raise ValueError(
                            "An error occurred while fetching leaderboards: total_pages is None"
                        )

                    total_pages = leaderboards_result.total_pages

                    self.__leaderboards.extend(
                        [
                            RapidataLeaderboard(
                                leaderboard.name,
                                leaderboard.instruction,
                                *flags_from_rapid_spec(leaderboard.rapid_spec),
                                leaderboard.is_inversed,
                                leaderboard.response_budget,
                                leaderboard.min_responses,
                                self.id,
                                leaderboard.id,
                                self._openapi_service,
                                leaderboard.included_tags,
                                leaderboard.excluded_tags,
                            )
                            for leaderboard in leaderboards_result.items
                        ]
                    )

                    if current_page >= total_pages:
                        break

                    current_page += 1

            return self.__leaderboards

    @property
    def participants(self) -> list[BenchmarkParticipant]:
        """Returns the participants that are registered for the benchmark."""
        return self.__participants or self._refresh_participants()

    def _refresh_participants(self) -> list[BenchmarkParticipant]:
        from rapidata.rapidata_client.benchmark.participant.participant import (
            BenchmarkParticipant,
        )

        with tracer.start_as_current_span("RapidataBenchmark.participants"):
            items: list[QueryParticipantsByBenchmarkEndpointOutput] = []
            current_page = 1
            while True:
                result = self._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_participants_get(
                    benchmark_id=self.id,
                    page=current_page,
                    page_size=100,
                    sort=["id"],
                )
                if result.total_pages is None:
                    raise ValueError(
                        "An error occurred while fetching participants: total_pages is None"
                    )
                items.extend(result.items)
                if current_page >= result.total_pages:
                    break
                current_page += 1

            # Callers can hold these objects across a failed batch and a retry.
            cached = {p.id: p for p in self.__participants}
            participants: list[BenchmarkParticipant] = []
            for item in items:
                participant = cached.get(item.id)
                if participant is None:
                    participant = BenchmarkParticipant(
                        name=item.name,
                        id=item.id,
                        openapi_service=self._openapi_service,
                        benchmark_id=self.id,
                    )
                else:
                    participant.name = item.name
                participant._status = item.status
                participant.price = item.cost
                participant.price_unit = to_price_unit(item.cost_unit)
                participants.append(participant)

            self.__participants = participants
            return participants

    @staticmethod
    def _validate_and_pair_prompts(
        identifiers: Optional[list[str]] = None,
        prompts: Optional[list[str | None] | list[str]] = None,
        prompt_assets: Optional[list[list[str] | None] | list[list[str]]] = None,
        tags: Optional[Sequence[Sequence[str | Tag] | None]] = None,
        origins: Optional[Sequence[Origin | str | None]] = None,
    ) -> list[BenchmarkPrompt]:
        """Check the arguments of add_prompts and pair them up by index. Sends nothing."""
        if prompts and (
            not isinstance(prompts, list)
            or not all(isinstance(prompt, str) or prompt is None for prompt in prompts)
        ):
            raise ValueError("Prompts must be a list of strings or None.")

        if prompt_assets:
            if not isinstance(prompt_assets, list):
                raise ValueError(
                    "Prompt assets must be a list with one entry per prompt, each a list of strings or None."
                )
            if any(isinstance(asset, str) for asset in prompt_assets):
                logger.warning(
                    "Passing a string as a prompt asset is deprecated; pass a list of strings per prompt instead. "
                    "Wrapping each string in a single-element list."
                )
            prompt_assets = [coerce_prompt_asset(asset) for asset in prompt_assets]

        if identifiers and (
            not isinstance(identifiers, list)
            or not all(isinstance(identifier, str) for identifier in identifiers)
        ):
            raise ValueError("Identifiers must be a list of strings.")

        if identifiers and len(set(identifiers)) != len(identifiers):
            raise ValueError("Identifiers must be unique.")

        if tags is not None:
            if not is_tag_list(tags):
                raise ValueError("Tags must be a list of lists of str/Tag or None.")

            for tag in tags:
                if tag is not None and (
                    not is_tag_list(tag)
                    or not all(isinstance(item, (str, Tag)) for item in tag)
                ):
                    raise ValueError("Tags must be a list of lists of str/Tag or None.")

        if origins is not None:
            if not is_tag_list(origins) or not all(
                origin is None or isinstance(origin, (Origin, str))
                for origin in origins
            ):
                raise ValueError("Origins must be a list of Origin/str or None.")

        if not identifiers and not prompts:
            raise ValueError("At least one of identifiers or prompts must be provided.")

        if not prompts and not prompt_assets:
            raise ValueError(
                "At least one of prompts or media assets must be provided."
            )

        if not identifiers:
            assert prompts is not None
            if len(set(prompts)) != len(prompts):
                raise ValueError("Prompts must be unique. Otherwise use identifiers.")
            if any(prompt is None for prompt in prompts):
                raise ValueError("Prompts must not be None. Otherwise use identifiers.")

            identifiers = cast(list[str], prompts)

        assert identifiers is not None

        expected_length = len(identifiers)

        if not prompts:
            prompts = cast(list[str | None], [None] * expected_length)

        if not prompt_assets:
            prompt_assets = cast(list[list[str] | None], [None] * expected_length)

        if not tags:
            tags = cast(Sequence[Sequence[str | Tag] | None], [None] * expected_length)

        if not origins:
            origins = cast(Sequence[Origin | str | None], [None] * expected_length)

        if not (
            expected_length
            == len(prompts)
            == len(prompt_assets)
            == len(tags)
            == len(origins)
        ):
            raise ValueError(
                "Identifiers, prompts, media assets, tags, and origins must have the same length or set to None."
            )

        return [
            BenchmarkPrompt(
                identifier,
                prompt,
                asset,
                coerce_tags(tag),
                coerce_origin(origin),
            )
            for identifier, prompt, asset, tag, origin in zip(
                identifiers, prompts, prompt_assets, tags, origins
            )
        ]

    def add_prompts(
        self,
        identifiers: Optional[list[str]] = None,
        prompts: Optional[list[str | None] | list[str]] = None,
        prompt_assets: Optional[list[list[str] | None] | list[list[str]]] = None,
        tags: Optional[Sequence[Sequence[str | Tag] | None]] = None,
        origins: Optional[Sequence[Origin | str | None]] = None,
    ) -> None:
        """
        Adds one or more prompts to the benchmark. Everything is matched up by the
        indexes of the lists.

        prompts or identifiers must be provided, as well as prompts or prompt_assets.

        Any prompt assets are uploaded first (URLs in batches, local files in
        parallel), and the prompts are then registered in bulk in input order. A
        failed asset upload or batch does not abort the rest: failures are logged,
        and only the prompts that succeeded are registered.

        Args:
            identifiers: The identifiers of the prompts/assets/tags that will be used to match up the media. If not provided, it will use the prompts as the identifiers.
            prompts: The prompts that will be registered for the benchmark.
            prompt_assets: The assets per prompt, matching the `media_contexts` shape of the job definitions. Each entry is a list of image / video / audio URLs or file paths shown alongside that prompt (several entries are registered as one multi-asset), or None for no asset.
            tags: The tags per prompt, used to filter and organize the leaderboard results. They are NOT shown to the users. Each entry is a list of plain strings, a list of :class:`Tag` (a `value` plus an optional `category`), or a mix of both — strings are converted to `Tag(value, category=None)` internally. None means no tags for that prompt.
            origins: The origin of each prompt (e.g. a source dataset). Each entry is a plain string (converted to `Origin(source)`), an :class:`Origin`, or None.

        Example:
            ```python
            # Plain strings are all you need when you don't want categories.
            benchmark.add_prompts(
                identifiers=["id1", "id2"],
                prompts=["prompt 1", "prompt 2"],
                prompt_assets=[
                    ["https://assets.rapidata.ai/mountain_sunset1.png"],
                    # Several assets for one prompt, e.g. a reference clip plus a still.
                    ["https://assets.rapidata.ai/0074_sora_1.mp4", "https://assets.rapidata.ai/futuristic_city.png"],
                ],
                tags=[["landscape", "outdoor"], ["portrait"]],
                origins=["coco", "coco"],
            )

            # Reach for Tag only where you want to group tags by category.
            from rapidata import Tag

            benchmark.add_prompts(
                identifiers=["id3"],
                prompts=["prompt 3"],
                tags=[[Tag("landscape", category="scene"), "outdoor"]],
            )
            ```
        """
        with tracer.start_as_current_span("RapidataBenchmark.add_prompts"):
            self._register_prompts(
                self._validate_and_pair_prompts(
                    identifiers, prompts, prompt_assets, tags, origins
                )
            )

    def _register_prompts(self, to_upload: list[BenchmarkPrompt]) -> None:
        """Upload prompts that _validate_and_pair_prompts has checked."""
        # Snapshot once: `self.identifiers` is a property whose getter re-fetches
        # over HTTP while the cache is empty, so testing it inside the comprehension
        # fired one request per identifier (a full re-fetch each time on a fresh,
        # empty benchmark). One lookup into a set instead.
        existing_identifiers = set(self.identifiers)
        already_registered = [
            prompt.identifier
            for prompt in to_upload
            if prompt.identifier in existing_identifiers
        ]
        if already_registered:
            raise ValueError(
                f"Identifiers already exist in the benchmark: {already_registered}"
            )

        existing_sort_indices = [idx for idx in self.__sort_indices if idx is not None]
        next_sort_index = (
            max(existing_sort_indices) + 1
            if existing_sort_indices
            else len(existing_identifiers)
        )
        for offset, prompt in enumerate(to_upload):
            prompt.sort_index = next_sort_index + offset

        for uploaded in self._prompt_uploader.upload_many(to_upload):
            self.__identifiers.append(uploaded.identifier)
            self.__prompts.append(uploaded.prompt)
            self.__prompt_assets.append(
                self.__normalize_cached_asset(uploaded.prompt_asset)
            )
            self.__structured_tags.append(uploaded.tags)
            self.__tags.append([tag.value for tag in uploaded.tags])
            self.__origins.append(uploaded.origin)
            self.__sort_indices.append(uploaded.sort_index)

        # The English translation is produced server-side and is unknown for
        # the just-added prompts. Clear it so the next access lazily re-fetches
        # the prompt set, while the rest of the cache stays intact.
        self.__english_prompts = []

    def update_prompt(
        self,
        identifier: str,
        tags: Optional[Sequence[str | Tag]] = None,
        origin: Origin | str | None = None,
    ) -> None:
        """Updates the tags and/or origin of an existing prompt.

        Only the provided fields are changed: pass ``tags`` to replace the
        prompt's tags, ``origin`` to set its origin, or both. A field left as
        ``None`` is not sent and the server leaves it unchanged.

        Args:
            identifier: The identifier of the prompt to update. Must already be registered on the benchmark.
            tags: The new tags for the prompt — plain strings, :class:`Tag` objects, or a mix; strings are converted to `Tag(value, category=None)`. Replaces the existing tags.
            origin: The new origin (an :class:`Origin` or a plain string mapped to `Origin(source)`).
        """
        from rapidata.api_client.models.update_prompt_tags_endpoint_input import (
            UpdatePromptTagsEndpointInput,
        )
        from rapidata.api_client.models.tag import Tag as ApiTag
        from rapidata.api_client.models.origin import Origin as ApiOrigin

        with tracer.start_as_current_span("RapidataBenchmark.update_prompt"):
            if tags is None and origin is None:
                raise ValueError("Provide tags and/or origin to update.")

            if tags is not None and (
                not is_tag_list(tags)
                or not all(isinstance(item, (str, Tag)) for item in tags)
            ):
                raise ValueError("Tags must be a list of str/Tag.")

            if origin is not None and not isinstance(origin, (Origin, str)):
                raise ValueError("Origin must be an Origin or str.")

            if identifier not in self.__prompt_ids:
                self.__instantiate_prompts()
            if identifier not in self.__prompt_ids:
                raise ValueError(
                    f"Identifier does not exist in the benchmark: {identifier}"
                )
            prompt_id = self.__prompt_ids[identifier]

            structured_tags = coerce_tags(tags) if tags is not None else None
            resolved_origin = coerce_origin(origin)

            self._openapi_service.leaderboard.prompt_api.benchmark_prompt_prompt_id_tags_put(
                prompt_id=prompt_id,
                update_prompt_tags_endpoint_input=UpdatePromptTagsEndpointInput(
                    tags=(
                        [
                            ApiTag(value=tag.value, category=tag.category)
                            for tag in structured_tags
                        ]
                        if structured_tags is not None
                        else None
                    ),
                    origin=(
                        ApiOrigin(source=resolved_origin.source)
                        if resolved_origin is not None
                        else None
                    ),
                ),
            )

            # Reflect the change in the caches so a subsequent read is consistent
            # without a re-fetch.
            if identifier in self.__identifiers:
                index = self.__identifiers.index(identifier)
                if structured_tags is not None:
                    self.__structured_tags[index] = structured_tags
                    self.__tags[index] = [tag.value for tag in structured_tags]
                if resolved_origin is not None:
                    self.__origins[index] = resolved_origin

    def _warn_long_shown_prompts(self) -> None:
        from rapidata.rapidata_client.context.context_manager import (
            RECOMMENDED_CONTEXT_LENGTH,
        )

        try:
            prompts = [p for p in self.prompts if p]
        except Exception as e:
            logger.debug("Skipped the shown-prompt length check: %s", e)
            return
        too_long = [p for p in prompts if len(p) > RECOMMENDED_CONTEXT_LENGTH]
        if not too_long:
            return
        logger.warning(
            "%d of %d benchmark prompt(s) are longer than %d characters (longest: %d). "
            "With show_prompt=True labelers read the prompt next to the media, so shorter "
            "prompts (under %d characters) give better results; see 'Prompts shown to "
            "labelers' in `python -m rapidata skill benchmarks`.",
            len(too_long),
            len(prompts),
            RECOMMENDED_CONTEXT_LENGTH,
            max(len(p) for p in too_long),
            RECOMMENDED_CONTEXT_LENGTH,
        )

    def create_leaderboard(
        self,
        name: str,
        instruction: str,
        show_prompt: bool = False,
        show_prompt_asset: bool = False,
        inverse_ranking: bool = False,
        level_of_detail: LevelOfDetail | int | None = None,
        min_responses_per_matchup: int = 5,
        audience_id: str | RapidataAudienceBase | None = None,
        settings: Sequence["RapidataSetting"] | None = None,
        included_tags: list[str] | None = None,
        excluded_tags: list[str] | None = None,
        vote_aggregation: VoteAggregation = VoteAggregation.MAJORITY_VOTE,
        skip_initial_run: bool = False,
    ) -> RapidataLeaderboard:
        """
        Creates a new leaderboard for the benchmark.

        Args:
            name: The name of the leaderboard. (not shown to the users)
            instruction: The instruction decides how the models will be evaluated.
            show_prompt: Whether to show the prompt to the users. (default: False)
            show_prompt_asset: Whether to show the prompt asset to the users. (only works if the prompt asset is a URL) (default: False)
            inverse_ranking: Whether to inverse the ranking of the leaderboard. (if the question is inversed, e.g. "Which video is worse?")
            level_of_detail: Sets the leaderboard's response budget — the total number of comparison responses collected per model evaluation. A larger budget buys more matchups and therefore more precise standings, at the cost of a slower, more expensive evaluation. Either one of the named levels — 'debug' (20 responses), 'low' (2,000), 'medium' (4,000), 'high' (8,000), 'very high' (16,000) — or a positive integer for a custom budget. (default: None, server decides)
            min_responses_per_matchup: The minimum number of responses collected per matchup. Must be at least 3; below 5, one labeler who misreads the question can decide a matchup. (default: 5)
            audience_id: The audience that should answer the leaderboard. Pass either the audience id, a :class:`RapidataAudience` (dimension audience), or a :class:`RapidataFilteredAudience` (derived via :py:meth:`RapidataAudience.filter`). Defaults to the global audience when not specified.
            settings: The settings that should be applied to the leaderboard. Will determine the behavior of the tasks on the leaderboard. (default: [])
            included_tags: Restricts **which of the benchmark's prompts this leaderboard collects matchups for**: only prompts carrying at least one of these tag values are used. When empty or not specified (the default) every prompt is eligible. Note that a non-empty list drops untagged prompts. (default: None)
            excluded_tags: Prompt tag values to skip when collecting matchups. Always wins over ``included_tags`` — a prompt carrying both an included and an excluded tag is skipped. (default: None)
            vote_aggregation: How the responses on a single matchup are aggregated into that matchup's result. :attr:`VoteAggregation.MAJORITY_VOTE` (the default) collapses each matchup to one win for the majority side, ties split 0.5/0.5, so every matchup weighs the same no matter how many responses it collected. :attr:`VoteAggregation.ALL_VOTES` counts every individual response as its own matchup, which lets heavily-answered matchups dominate the standings. Changeable afterwards via :attr:`RapidataLeaderboard.vote_aggregation`.
            skip_initial_run: Leave this False unless you explicitly want to skip it. The initial run is the evaluation of the models already in the benchmark, so skipping it leaves them uncompared and the leaderboard without standings. Skipping also marks those models as submitted, so a later :py:meth:`run` has nothing to submit and evaluates nothing. Models added afterwards still compare against the whole existing field. (default: False)

        Do not confuse either tag argument with the ``tags`` argument of
        :meth:`RapidataLeaderboard.get_standings`: that filters the standings you read
        back out, whereas these decide which prompts get matchups collected in the first
        place.

        Both match on the tag **value**; a tag's category is irrelevant. They are
        resolved when a run starts rather than snapshotted at creation, so re-tagging a
        prompt changes which future runs pick it up. They are read back via the
        read-only :attr:`RapidataLeaderboard.included_tags` /
        :attr:`RapidataLeaderboard.excluded_tags` and cannot be changed afterwards — to
        re-scope, create a new leaderboard.
        """
        from rapidata.api_client.models.create_leaderboard_endpoint_input import (
            CreateLeaderboardEndpointInput,
        )
        from rapidata.rapidata_client.audience._audience_base import (
            RapidataAudienceBase,
        )
        from rapidata.rapidata_client.benchmark._detail_mapper import DetailMapper
        from rapidata.rapidata_client.benchmark.leaderboard.rapidata_leaderboard import (
            RapidataLeaderboard,
        )
        from rapidata.rapidata_client.workflow._base_workflow import (
            warn_long_instruction,
        )

        with tracer.start_as_current_span("RapidataBenchmark.create_leaderboard"):
            response_budget = (
                DetailMapper.resolve_budget(level_of_detail)
                if level_of_detail is not None
                else None
            )

            if (
                isinstance(min_responses_per_matchup, bool)
                or not isinstance(min_responses_per_matchup, int)
                or min_responses_per_matchup < 3
            ):
                raise ValueError(
                    "Min responses per matchup must be an integer and at least 3"
                )

            resolved_audience_id = (
                audience_id.id
                if isinstance(audience_id, RapidataAudienceBase)
                else audience_id
            )

            warn_long_instruction(instruction)
            if show_prompt:
                self._warn_long_shown_prompts()

            logger.info(
                "Creating leaderboard %s with instruction %s, show_prompt %s, show_prompt_asset %s, inverse_ranking %s, level_of_detail %s, min_responses_per_matchup %s, audience_id %s, settings %s, included_tags %s, excluded_tags %s, vote_aggregation %s, skip_initial_run %s",
                name,
                instruction,
                show_prompt,
                show_prompt_asset,
                inverse_ranking,
                level_of_detail,
                min_responses_per_matchup,
                resolved_audience_id,
                settings,
                included_tags,
                excluded_tags,
                vote_aggregation.name,
                skip_initial_run,
            )

            leaderboard_result = (
                self._openapi_service.leaderboard.leaderboard_api.leaderboard_post(
                    create_leaderboard_endpoint_input=CreateLeaderboardEndpointInput(
                        benchmarkId=self.id,
                        name=name,
                        instruction=instruction,
                        rapidSpec=rapid_spec_from_flags(show_prompt, show_prompt_asset),
                        isInversed=inverse_ranking,
                        minResponses=min_responses_per_matchup,
                        responseBudget=response_budget,
                        audienceId=resolved_audience_id,
                        includedTags=included_tags,
                        excludedTags=excluded_tags,
                        voteAggregation=vote_aggregation._to_backend_model(),
                        skipInitialRun=skip_initial_run,
                        featureFlags=(
                            [setting._to_feature_flag() for setting in settings]
                            if settings
                            else None
                        ),
                    )
                )
            )

            assert (
                leaderboard_result.benchmark_id == self.id
            ), "The leaderboard was not created for the correct benchmark."

            logger.info("Leaderboard created with id %s", leaderboard_result.id)

            return RapidataLeaderboard(
                name,
                instruction,
                show_prompt,
                show_prompt_asset,
                inverse_ranking,
                leaderboard_result.response_budget,
                leaderboard_result.min_responses,
                self.id,
                leaderboard_result.id,
                self._openapi_service,
                included_tags,
                excluded_tags,
                VoteAggregation._from_backend_model(
                    leaderboard_result.vote_aggregation
                ),
            )

    def evaluate_model(
        self,
        name: str,
        media: list[str],
        identifiers: list[str] | None = None,
        prompts: list[str] | None = None,
        data_type: Literal["media", "text"] = "media",
    ) -> None:
        """
        Evaluates a model on the benchmark across all leaderboards.

        prompts or identifiers must be provided to match the media.

        Args:
            name: The name of the model.
            media: The generated media or text that will be used to evaluate the model.
            identifiers: The identifiers that correspond to the media. The order of the identifiers must match the order of the media.\n
                The identifiers that are used must be registered for the benchmark. To see the registered identifiers, use the identifiers property.
            prompts: The prompts that correspond to the media. The order of the prompts must match the order of the media.
            data_type: The type of data being provided. Use "media" for images/videos/audio (default) or "text" for text content.
        """
        with tracer.start_as_current_span("RapidataBenchmark.evaluate_model"):
            participant = self.add_model(
                name=name,
                media=media,
                identifiers=identifiers,
                prompts=prompts,
                data_type=data_type,
            )
            participant.run()

    def add_model(
        self,
        name: str,
        media: list[str],
        identifiers: list[str] | None = None,
        prompts: list[str] | None = None,
        data_type: Literal["media", "text"] = "media",
        is_public: bool = True,
        is_candidate: bool = False,
    ) -> BenchmarkParticipant:
        """Adds a model to the benchmark without immediately submitting it for evaluation.

        This method creates a participant, uploads media, but does NOT submit the participant.
        Use `participant.run()` or `benchmark.run()` to submit afterwards.

        If any sample fails to upload, a recovery sweep runs automatically: the
        intended samples are diffed against what the server actually holds and
        only the difference is re-uploaded. Anything still missing afterwards is
        logged with its reason; `participant.missing_counts(identifiers)` reports
        how many samples each identifier is still short.

        Args:
            name: The name of the model.
            media: The generated media or text that will be used to evaluate the model.
            identifiers: The identifiers that correspond to the media. The order of the identifiers must match the order of the media.\n
                The identifiers that are used must be registered for the benchmark. To see the registered identifiers, use the identifiers property.
            prompts: The prompts that correspond to the media. The order of the prompts must match the order of the media.
            data_type: The type of data being provided. Use "media" for images/videos/audio (default) or "text" for text content.
            is_public: If False, only members of the benchmark's organization and staff see the model. It affects only visibility: the model plays and is played like any other, and changing it starts no matchups. (default: True)
            is_candidate: If True, the model plays the whole field in its own run, but models submitted later don't play it until you call :meth:`BenchmarkParticipant.promote`. (default: False)

        Returns:
            The created BenchmarkParticipant instance.
        """
        from rapidata.api_client.models.create_benchmark_participant_endpoint_input import (
            CreateBenchmarkParticipantEndpointInput,
        )
        from rapidata.rapidata_client.benchmark.participant.participant import (
            BenchmarkParticipant,
        )

        with tracer.start_as_current_span("RapidataBenchmark.add_model"):
            if not media:
                raise ValueError("Media must be a non-empty list of strings")

            if not identifiers and not prompts:
                raise ValueError("Identifiers or prompts must be provided.")

            if identifiers and prompts:
                raise ValueError(
                    "Identifiers and prompts cannot be provided at the same time. Use one or the other."
                )

            if not identifiers:
                assert prompts is not None
                identifiers = prompts

            if len(media) != len(identifiers):
                raise ValueError(
                    "Media and identifiers/prompts must have the same length"
                )

            if not all(identifier in self.identifiers for identifier in identifiers):
                raise ValueError(
                    "All identifiers/prompts must be in the registered identifiers/prompts list. To see the registered identifiers/prompts, use the identifiers/prompts property."
                )

            participant_result = self._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_participants_post(
                benchmark_id=self.id,
                create_benchmark_participant_endpoint_input=CreateBenchmarkParticipantEndpointInput(
                    name=name,
                    isPublic=is_public,
                    isCandidate=is_candidate,
                ),
            )

            logger.info(f"Participant created: {participant_result.participant_id}")

            participant = BenchmarkParticipant(
                name,
                participant_result.participant_id,
                self._openapi_service,
                self.id,
            )

            with tracer.start_as_current_span("upload_media_for_participant"):
                logger.info(
                    f"Uploading {len(media)} media assets to participant {participant.id}"
                )

                successful_uploads, failed_uploads = participant.upload_media(
                    media,
                    identifiers,
                    data_type=data_type,
                )

                if failed_uploads:
                    # On a flaky link failures cluster in time, so the three
                    # immediate attempts all land in the same bad window. A
                    # sweep at the end of the batch is far enough removed to
                    # recover most of them, and diffing against the server first
                    # keeps it from duplicating a sample whose write outlived
                    # its timeout.
                    logger.warning(
                        "%s sample(s) failed; sweeping against server state before giving up",
                        len(failed_uploads),
                    )
                    recovered, failed_uploads = participant.retry_missing(
                        media,
                        identifiers,
                        data_type=data_type,
                    )
                    successful_uploads.extend(recovered)

                total_uploads = len(media)
                success_rate = (
                    (len(successful_uploads) / total_uploads * 100)
                    if total_uploads > 0
                    else 0
                )
                logger.info(
                    f"Upload complete: {len(successful_uploads)} successful, {len(failed_uploads)} failed ({success_rate:.1f}% success rate)"
                )

                if failed_uploads:
                    for failure in failed_uploads[:_MAX_REPORTED_FAILURES]:
                        logger.error(failure.format_error_details())
                    if len(failed_uploads) > _MAX_REPORTED_FAILURES:
                        logger.error(
                            "... and %s more failed upload(s). Enable INFO logging to see each one.",
                            len(failed_uploads) - _MAX_REPORTED_FAILURES,
                        )
                    if successful_uploads:
                        logger.warning(
                            "Some uploads failed. The model evaluation may be incomplete. "
                            "Call `participant.retry_missing(media, identifiers)` to try "
                            "again, or `participant.missing_counts(identifiers)` to see "
                            "which identifiers are still short."
                        )

                if len(successful_uploads) == 0:
                    raise RuntimeError(
                        "No uploads were successful. The model evaluation will not be completed. "
                        f"{self._discard_participant_without_samples(participant)} Reasons: "
                        + "; ".join(
                            f"{failure.item}: {failure.error_message}"
                            for failure in failed_uploads[:_MAX_REPORTED_FAILURES]
                        )
                    )

            # Clear cache so next access re-fetches
            self.__participants = []

            return participant

    @staticmethod
    def _discard_participant_without_samples(participant: BenchmarkParticipant) -> str:
        """Delete a participant the server holds no sample for, and say what became of it."""
        try:
            if participant._uploaded_identifier_counts():
                return f"Participant '{participant.name}' ({participant.id}) holds samples and was kept."
            participant.delete()
        except Exception:
            logger.warning(
                "Could not delete the empty participant %s",
                participant.id,
                exc_info=True,
            )
            return f"The empty participant '{participant.name}' ({participant.id}) still exists."
        return "Nothing was created: the empty participant was deleted."

    def update(self, min_assets_per_prompt: int | None = None) -> None:
        """Updates the benchmark's configuration.

        Only the arguments you pass are changed; anything omitted keeps its
        stored value.

        Args:
            min_assets_per_prompt: The minimum number of samples a participant
                must provide for a prompt, if it provides any at all. When set,
                submitting a participant warns for every prompt it filled with
                between 1 and this many samples. Must be at least 2.
        """
        from rapidata.api_client.models.update_benchmark_endpoint_input import (
            UpdateBenchmarkEndpointInput,
        )

        with tracer.start_as_current_span("RapidataBenchmark.update"):
            if min_assets_per_prompt is not None:
                # bool is an int subclass — reject it so `True` isn't read as 1.
                if isinstance(min_assets_per_prompt, bool) or not isinstance(
                    min_assets_per_prompt, int
                ):
                    raise ValueError("min_assets_per_prompt must be an integer")
                if min_assets_per_prompt < 2:
                    raise ValueError("min_assets_per_prompt must be at least 2")

            logger.info(
                "Updating benchmark %s with min_assets_per_prompt %s",
                self.id,
                min_assets_per_prompt,
            )

            update_input = UpdateBenchmarkEndpointInput()
            # The field is nullable, so passing None would clear the stored minimum.
            if min_assets_per_prompt is not None:
                update_input.min_assets_per_prompt = min_assets_per_prompt

            self._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_patch(
                benchmark_id=self.id,
                update_benchmark_endpoint_input=update_input,
            )

    def run(self) -> None:
        """Submits `SUBMITTABLE` participants in batches of up to 100.

        Participants without samples (`CREATED`) are left out and named in a warning.

        Unlike submitting each participant individually, a batch is evaluated
        symmetrically as one run: every participant is compared against every
        other and against the benchmark's already-submitted field.
        """
        from rapidata.api_client.models.participant_status import ParticipantStatus
        from rapidata.api_client.models.submit_participants_endpoint_input import (
            SubmitParticipantsEndpointInput,
        )

        with tracer.start_as_current_span("RapidataBenchmark.run"):
            participants = self._refresh_participants()

            without_samples = [
                p for p in participants if p.status == ParticipantStatus.CREATED
            ]
            if without_samples:
                logger.warning(
                    "%d participant(s) hold no samples and were not submitted: %s. "
                    "Upload their media with `participant.retry_missing(media, identifiers)` "
                    "or remove them with `participant.delete()`.",
                    len(without_samples),
                    ", ".join(f"'{p.name}'" for p in without_samples),
                )

            submittable = [
                p for p in participants if p.status == ParticipantStatus.SUBMITTABLE
            ]
            logger.info(f"Submitting {len(submittable)} participants")

            name_by_id = {p.id: p.name for p in submittable}
            min_assets_per_prompt: int | None = None
            underfilled: list[tuple[str, list]] = []

            for start in range(0, len(submittable), _SUBMIT_BATCH_SIZE):
                batch = submittable[start : start + _SUBMIT_BATCH_SIZE]
                result = self._openapi_service.leaderboard.participant_api.participants_submit_post(
                    submit_participants_endpoint_input=SubmitParticipantsEndpointInput(
                        participantIds=[p.id for p in batch]
                    )
                )
                for participant in batch:
                    participant._status = ParticipantStatus.SUBMITTED

                warning = result.min_assets_per_prompt_warning
                if warning is not None:
                    min_assets_per_prompt = warning.min_assets_per_prompt
                    for participant_warning in warning.underfilled_participants:
                        underfilled.append(
                            (
                                participant_warning.participant_id,
                                participant_warning.underfilled_prompts,
                            )
                        )

            if underfilled and min_assets_per_prompt is not None:
                lines = "; ".join(
                    f"{name_by_id.get(participant_id, participant_id)}: "
                    + ", ".join(
                        f"'{prompt.identifier}' ({prompt.asset_count}/{min_assets_per_prompt})"
                        for prompt in prompts
                    )
                    for participant_id, prompts in underfilled
                )
                logger.warning(
                    "%d participant(s) submitted with prompts below the benchmark's required "
                    "%d samples per prompt: %s. Add more versions or remove these prompts to "
                    "avoid skewed comparisons.",
                    len(underfilled),
                    min_assets_per_prompt,
                    lines,
                )

    def view(self) -> None:
        """
        Views the benchmark.
        """

        logger.info("Opening benchmark page in browser...")
        could_open_browser = webbrowser.open(self.__benchmark_page)
        if not could_open_browser:
            encoded_url = urllib.parse.quote(
                self.__benchmark_page, safe="%/:=&?~#+!$,;'@()*[]"
            )
            managed_print(
                Fore.RED
                + f"Please open this URL in your browser: '{encoded_url}'"
                + Fore.RESET
            )

    def get_tag_counts(self) -> pd.DataFrame:
        """
        Returns every tag used in the benchmark with the number of prompts carrying it.

        Fetched in one request, so it stays cheap on benchmarks where loading every
        prompt through `structured_tags` is slow. The ``value`` column holds what the
        ``tags`` filters of the standings methods expect.

        Returns:
            pd.DataFrame: One row per tag, with columns ``value``, ``category`` and ``prompt_count``.
        """
        import pandas as pd

        with tracer.start_as_current_span("RapidataBenchmark.get_tag_counts"):
            result = self._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_tags_get(
                benchmark_id=self.id
            )
            tags = result.tags
            return pd.DataFrame(
                {
                    "value": [tag.value for tag in tags],
                    # object dtype keeps a missing category as None; pandas 3 would infer str and store NaN.
                    "category": pd.Series([tag.category for tag in tags], dtype=object),
                    "prompt_count": [tag.prompt_count for tag in tags],
                }
            )

    def get_overall_standings(
        self,
        tags: Optional[list[str]] = None,
        leaderboard_ids: Optional[list[str]] = None,
        country: Optional[list[str]] = None,
        language: Optional[list[str]] = None,
        gender: Optional[list[Gender]] = None,
        age_bucket: Optional[list[AgeGroup]] = None,
        occupation: Optional[list[str]] = None,
        run_id: Optional[str] = None,
        include_deprecated: bool = False,
    ) -> pd.DataFrame:
        """
        Returns an aggregated elo table of all leaderboards in the benchmark.

        The demographic filters compute the standings from only the votes cast by
        matching voters — e.g. the standings among women, or among US voters.
        ``gender`` and ``age_bucket`` are estimated (inferred); ``country`` and
        ``language`` are observed.

        Args:
            tags: Filter standings by these tags. If None, all tags are considered; if an empty list, no matchups are.
            leaderboard_ids: Filter to only include matchups from these leaderboards. If None, all leaderboards are considered.
            country: Only count votes from these countries (ISO-2 codes).
            language: Only count votes from these languages.
            gender: Only count votes from voters of these (estimated) genders.
            age_bucket: Only count votes from voters in these (estimated) age buckets.
            occupation: Only count votes from voters of these (estimated) occupations.
            run_id: Only count votes from this evaluation run.
            include_deprecated: Also list deprecated models and count their votes, which shifts every score. (default: False)
        """
        import pandas as pd

        with tracer.start_as_current_span("get_overall_standings"):
            votes = demographic_filters(
                country, language, gender, age_bucket, occupation, run_id
            )
            participants = self._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_standings_query_get(
                benchmark_id=self.id,
                tags=tags_filter(tags),
                leaderboard_id=in_filter(leaderboard_ids),
                **votes,
                include_deprecated_participants=include_deprecated_filter(
                    include_deprecated
                ),
            )

            return pd.DataFrame(
                {
                    "name": [participant.name for participant in participants.items],
                    "wins": [participant.wins for participant in participants.items],
                    "total_matches": [
                        participant.total_matches for participant in participants.items
                    ],
                    "score": [
                        (
                            round(participant.score, 2)
                            if participant.score is not None
                            else None
                        )
                        for participant in participants.items
                    ],
                }
            )

    def get_win_loss_matrix(
        self,
        tags: Optional[list[str]] = None,
        participant_ids: Optional[list[str]] = None,
        leaderboard_ids: Optional[list[str]] = None,
        use_weighted_scoring: Optional[bool] = None,
        country: Optional[list[str]] = None,
        language: Optional[list[str]] = None,
        gender: Optional[list[Gender]] = None,
        age_bucket: Optional[list[AgeGroup]] = None,
        occupation: Optional[list[str]] = None,
        run_id: Optional[str] = None,
        include_deprecated: bool = False,
    ) -> pd.DataFrame:
        """
        Returns the pairwise win/loss matrix aggregated across the benchmark's leaderboards.

        The returned DataFrame is square, with participant names on both the index
        (rows) and columns. Cell ``[i, j]`` is how often participant ``i`` (row) beat
        participant ``j`` (column) in their direct matchups, summed over every
        leaderboard in scope. Read a row to see how a model did against every
        opponent; the diagonal (a model against itself) is always 0. This is the
        head-to-head breakdown behind :meth:`get_overall_standings`, which collapses
        the same matchups into a single Elo score per model.

        The demographic filters restrict the matrix to matchups decided by matching
        voters. ``gender`` and ``age_bucket`` are estimated (inferred); ``country``
        and ``language`` are observed.

        Args:
            tags: Only count matchups carrying one of these prompt tags. If None,
                every matchup is included; if an empty list, none are.
            participant_ids: Restrict the matrix to these participants. If None, all
                participants are included.
            leaderboard_ids: Only aggregate matchups from these leaderboards. If None,
                all leaderboards in the benchmark are included.
            use_weighted_scoring: If True, each matchup is weighted by the responding
                annotators' reliability (``userScore``) instead of being counted as a
                plain win, so cells hold weighted sums (floats) rather than raw counts.
                If False, cells are raw win counts. When None (default), the server
                applies its configured default.
            country: Only count votes from these countries (ISO-2 codes).
            language: Only count votes from these languages.
            gender: Only count votes from voters of these (estimated) genders.
            age_bucket: Only count votes from voters in these (estimated) age buckets.
            occupation: Only count votes from voters of these (estimated) occupations.
            run_id: Only count votes from this evaluation run.
            include_deprecated: Also include deprecated models and their matchups. (default: False)

        Returns:
            A pandas DataFrame indexed by participant name on both axes, where cell
            ``[i, j]`` holds the (optionally weighted) number of wins of the row
            participant over the column participant.
        """
        import pandas as pd

        with tracer.start_as_current_span("get_win_loss_matrix"):
            votes = demographic_filters(
                country, language, gender, age_bucket, occupation, run_id
            )
            result = self._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_matrix_query_get(
                benchmark_id=self.id,
                tags=tags_filter(tags),
                participant_id=in_filter(participant_ids),
                leaderboard_id=in_filter(leaderboard_ids),
                use_weighted_scoring=use_weighted_scoring,
                **votes,
                include_deprecated_participants=include_deprecated_filter(
                    include_deprecated
                ),
            )

            return pd.DataFrame(
                data=result.data,
                index=pd.Index(result.index),
                columns=pd.Index(result.columns),
            )

    def get_demographics(
        self,
        tags: Optional[list[str]] = None,
        leaderboard_ids: Optional[list[str]] = None,
        country: Optional[list[str]] = None,
        language: Optional[list[str]] = None,
        gender: Optional[list[Gender]] = None,
        age_bucket: Optional[list[AgeGroup]] = None,
        occupation: Optional[list[str]] = None,
        run_id: Optional[str] = None,
    ) -> pd.DataFrame:
        """
        Returns the demographic composition of the voters for this benchmark.

        One row per (dimension, bucket): the ``votes`` cast by that bucket and
        its ``share`` of the dimension's votes (a dimension's shares sum to 1).
        Every dimension (``AgeBucket``, ``Gender``, ``Occupation``, ``Country``,
        ``Language``) includes an ``"unknown"`` bucket for votes whose attribute
        could not be determined.

        ``AgeBucket``, ``Gender`` and ``Occupation`` are estimated (inferred from
        behaviour), not self-declared; ``Country`` and ``Language`` are observed.
        The demographic filters restrict the composition to matching voters.

        Args:
            tags: Only count votes on matchups with these tags. If None, all matchups are considered; if an empty list, none are.
            leaderboard_ids: Only count votes from these leaderboards. If None, all leaderboards are considered.
            country: Only count votes from these countries (ISO-2 codes).
            language: Only count votes from these languages.
            gender: Only count votes from voters of these (estimated) genders.
            age_bucket: Only count votes from voters in these (estimated) age buckets.
            occupation: Only count votes from voters of these (estimated) occupations.
            run_id: Only count votes from this evaluation run. If None, all runs are considered.

        Returns:
            A pandas DataFrame with columns ``dimension``, ``value``, ``votes``, ``share``.
        """
        import pandas as pd

        with tracer.start_as_current_span("RapidataBenchmark.get_demographics"):
            votes = demographic_filters(
                country, language, gender, age_bucket, occupation, run_id
            )
            result = self._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_demographics_get(
                benchmark_id=self.id,
                tags=tags_filter(tags),
                leaderboard_id=in_filter(leaderboard_ids),
                **votes,
            )

            dimensions = result.dimensions
            dimension_buckets = {
                BenchmarkDemographicDimension.AGEBUCKET: dimensions.age_bucket,
                BenchmarkDemographicDimension.GENDER: dimensions.gender,
                BenchmarkDemographicDimension.OCCUPATION: dimensions.occupation,
                BenchmarkDemographicDimension.COUNTRY: dimensions.country,
                BenchmarkDemographicDimension.LANGUAGE: dimensions.language,
            }
            rows = [
                {
                    "dimension": dimension.value,
                    "value": bucket.value,
                    "votes": bucket.votes,
                    "share": bucket.share,
                }
                for dimension, buckets in dimension_buckets.items()
                for bucket in buckets
            ]

            return pd.DataFrame(
                rows, columns=pd.Index(["dimension", "value", "votes", "share"])
            )

    def get_standings_breakdown(
        self,
        dimension: BenchmarkDemographicDimension,
        tags: Optional[list[str]] = None,
        leaderboard_ids: Optional[list[str]] = None,
        country: Optional[list[str]] = None,
        language: Optional[list[str]] = None,
        gender: Optional[list[Gender]] = None,
        age_bucket: Optional[list[AgeGroup]] = None,
        occupation: Optional[list[str]] = None,
        run_id: Optional[str] = None,
    ) -> pd.DataFrame:
        """
        Returns the standings split by a demographic dimension of the voters.

        One row per (segment, model): how each demographic segment of voters
        ranks the models, alongside that segment's vote count. The segments
        include an ``"unknown"`` bucket. Scores are raw vote counts. For the
        overall standings across all voters, use :py:meth:`get_overall_standings`.

        ``AgeBucket``, ``Gender`` and ``Occupation`` are estimated (inferred), not
        self-declared; ``Country`` and ``Language`` are observed. The demographic
        filters narrow the voters before the split (e.g. break down by age within
        US voters only).

        Args:
            dimension: The :class:`BenchmarkDemographicDimension` to split by (``AgeBucket``, ``Gender``, ``Occupation``, ``Country`` or ``Language``).
            tags: Only count votes on matchups with these tags. If None, all matchups are considered; if an empty list, none are.
            leaderboard_ids: Only count votes from these leaderboards. If None, all leaderboards are considered.
            country: Only count votes from these countries (ISO-2 codes).
            language: Only count votes from these languages.
            gender: Only count votes from voters of these (estimated) genders.
            age_bucket: Only count votes from voters in these (estimated) age buckets.
            occupation: Only count votes from voters of these (estimated) occupations.
            run_id: Only count votes from this evaluation run. If None, all runs are considered.

        Returns:
            A pandas DataFrame with columns ``segment``, ``segment_votes``, ``name``, ``wins``, ``total_matches``, ``score``.
        """
        import pandas as pd

        with tracer.start_as_current_span("RapidataBenchmark.get_standings_breakdown"):
            votes = demographic_filters(
                country, language, gender, age_bucket, occupation, run_id
            )
            result = self._openapi_service.leaderboard.benchmark_api.benchmark_benchmark_id_standings_breakdown_get(
                benchmark_id=self.id,
                dimension=BenchmarkDemographicDimension(dimension),
                tags=tags_filter(tags),
                leaderboard_id=in_filter(leaderboard_ids),
                **votes,
            )

            rows = []
            for segment in result.segments:
                for item in segment.items:
                    rows.append(
                        {
                            "segment": segment.value,
                            "segment_votes": segment.votes,
                            "name": item.name,
                            "wins": item.wins,
                            "total_matches": item.total_matches,
                            "score": (
                                round(item.score, 2) if item.score is not None else None
                            ),
                        }
                    )

            return pd.DataFrame(
                rows,
                columns=pd.Index(
                    [
                        "segment",
                        "segment_votes",
                        "name",
                        "wins",
                        "total_matches",
                        "score",
                    ]
                ),
            )

    def __str__(self) -> str:
        return f"RapidataBenchmark(name={self.name}, id={self.id})"

    def __repr__(self) -> str:
        return self.__str__()
