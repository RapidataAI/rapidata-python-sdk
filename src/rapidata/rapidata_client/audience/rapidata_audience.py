from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Sequence
from rapidata.rapidata_client.config import (
    logger,
    managed_print,
    rapidata_config,
    tracer,
)
from rapidata.rapidata_client.audience._audience_base import RapidataAudienceBase
from rapidata.rapidata_client.audience.audience_example_handler import (
    AudienceExampleHandler,
)
from rapidata.rapidata_client.datapoints._datapoint import coerce_media_context

if TYPE_CHECKING:
    from rapidata.service.openapi_service import OpenAPIService
    from rapidata.rapidata_client.audience.rapidata_filtered_audience import (
        RapidataFilteredAudience,
    )
    from rapidata.rapidata_client.filter import RapidataFilter
    from rapidata.rapidata_client.audience.recruiting import RecruitingMetrics
    from rapidata.rapidata_client.validation.rapids.rapids import Rapid
    from rapidata.rapidata_client.validation.rapids.box import Box
    from rapidata.rapidata_client.settings._rapidata_setting import RapidataSetting
    from rapidata.rapidata_client.job.rapidata_job import RapidataJob
    import pandas as pd


class RapidataAudience(RapidataAudienceBase):
    """A Rapidata dimension audience.

    A dimension audience is a group of annotators recruited via qualification examples
    and (optionally) recruitment filters. Use :py:meth:`filter` to derive a
    :class:`RapidataFilteredAudience` — a lightweight slice that reuses the same pool
    without new recruiting.
    """

    def __init__(
        self,
        id: str,
        name: str,
        filters: list[RapidataFilter],
        openapi_service: OpenAPIService,
    ):
        super().__init__(
            id=id, name=name, filters=filters, openapi_service=openapi_service
        )
        self._example_handler = AudienceExampleHandler(openapi_service, id)
        self._recruiting_started = False

    def delete(self) -> None:
        """Deletes the audience."""
        with tracer.start_as_current_span("RapidataAudience.delete"):
            logger.info("Deleting audience '%s'", self)
            self._openapi_service.audience.audience_api.audience_audience_id_delete(
                self.id
            )
            logger.debug("Audience '%s' has been deleted.", self)
            managed_print(f"Audience '{self}' has been deleted.")

    def get_recruiting_metrics(self) -> RecruitingMetrics:
        """Gets a snapshot of this audience's recruiting funnel.

        Reports how the audience's annotators are distributed across the recruiting
        funnel — graduated, distilling, dropped, and inactive — so you can tell a
        healthy pool from one that is still filling up or has stalled. The counts are
        all zero for audiences that have not recruited anyone yet.

        Returns:
            RecruitingMetrics: The current recruiting funnel of the audience.
        """
        with tracer.start_as_current_span("RapidataAudience.get_recruiting_metrics"):
            from rapidata.rapidata_client.audience.recruiting import RecruitingMetrics

            metrics = self._openapi_service.audience.audience_api.audience_audience_id_user_metrics_get(
                self.id
            )
            return RecruitingMetrics._from_users_per_state(
                metrics.users_per_state or {}
            )

    def filter(self, filters: list[RapidataFilter]) -> RapidataFilteredAudience:
        """Derive a filtered audience from this audience.

        Applies the given filters on top of this audience's graduated annotators and returns
        a lightweight, filtered audience. The filtered audience reuses this audience's pool of
        qualified annotators — no new recruiting or onboarding takes place. The returned id can
        be passed to job and leaderboard creation in place of a regular audience id.

        Supported filter types: ``CountryFilter``, ``LanguageFilter``, ``AgeFilter``,
        ``GenderFilter``, ``DeviceFilter``, and the combinators ``AndFilter`` / ``OrFilter`` /
        ``NotFilter`` (also via the ``&`` / ``|`` / ``~`` operators).

        Args:
            filters (list[RapidataFilter]): One or more filters to apply. Multiple filters are
                combined with a logical AND. Pass a single ``AndFilter`` / ``OrFilter`` /
                ``NotFilter`` if you need a different combinator at the top level.

        Returns:
            RapidataFilteredAudience: A slim audience handle representing the filtered view.
            Only exposes operations that make sense for a filtered audience
            (``assign_job``, ``find_jobs``); methods like
            ``add_classification_example`` are intentionally absent because the filtered
            audience reuses the base's qualified pool.

        Example:
            ```python
            from rapidata import CountryFilter, AgeFilter, AgeGroup

            base = client.audience.get_audience_by_id("aud_...")
            us_under_30 = base.filter(
                [CountryFilter(["US"]), AgeFilter([AgeGroup.BETWEEN_18_29])]
            )
            benchmark.create_leaderboard(
                name="my-leaderboard",
                instruction="Pick the better image",
                audience_id=us_under_30.id,
            )
            ```
        """
        with tracer.start_as_current_span("RapidataAudience.filter"):
            from rapidata.api_client.models.create_filtered_audience_endpoint_input import (
                CreateFilteredAudienceEndpointInput,
            )
            from rapidata.rapidata_client.audience.rapidata_filtered_audience import (
                RapidataFilteredAudience,
            )
            from rapidata.rapidata_client.filter.and_filter import AndFilter

            if not filters:
                raise ValueError("At least one filter must be provided.")

            top_level = filters[0] if len(filters) == 1 else AndFilter(filters)

            logger.debug(
                f"Creating filtered audience from {self.id} with filters: {filters}"
            )
            response = self._openapi_service.audience.audience_api.audience_base_audience_id_filter_post(
                base_audience_id=self.id,
                create_filtered_audience_endpoint_input=CreateFilteredAudienceEndpointInput(
                    filter=top_level._to_audience_model(),
                ),
            )
            logger.info(
                f"Created filtered audience {response.audience_id} from base {self.id}"
            )
            return RapidataFilteredAudience(
                id=response.audience_id,
                name=self._name,
                filters=list(filters),
                openapi_service=self._openapi_service,
            )

    def update_filters(self, filters: list[RapidataFilter]) -> RapidataAudience:
        """Update the filters for this audience.

        Args:
            filters (list[RapidataFilter]): The new list of filters to apply to the audience.

        Raises ``ValueError`` before changing anything when the new filters have no
        ``LanguageFilter`` while an active job on this audience uses
        ``OriginalLanguageOnlySetting``, or has text assets without
        ``TranslateTextAssetsSetting``: those labelers would see untranslated text.
        Set ``rapidata_config.skipLanguageFilterCheck = True`` to override.

        Returns:
            RapidataAudience: The updated audience instance (self) for method chaining.
        """
        with tracer.start_as_current_span("RapidataAudience.update_filters"):
            from rapidata.api_client.models.update_audience_endpoint_input import (
                UpdateAudienceEndpointInput,
            )

            self._check_language_filter_kept(filters)

            logger.debug(f"Updating filters for audience: {self.id} to {filters}")
            self._openapi_service.audience.audience_api.audience_audience_id_patch(
                audience_id=self.id,
                update_audience_endpoint_input=UpdateAudienceEndpointInput(
                    filters=[filter._to_audience_model() for filter in filters],
                ),
            )
            self._filters = filters
            return self

    def _check_language_filter_kept(self, filters: list[RapidataFilter]) -> None:
        """A failed job lookup lets the update through rather than blocking on a read error."""
        from rapidata.rapidata_client.audience._language_filter_check import (
            SKIP_HINT,
            active_jobs_needing_language,
            filters_require_language,
        )

        if rapidata_config.skipLanguageFilterCheck or filters_require_language(filters):
            return
        try:
            jobs = active_jobs_needing_language(self._openapi_service, self.id)
        except Exception:
            logger.debug(
                "Could not list active jobs of audience '%s'", self.id, exc_info=True
            )
            return
        if not jobs:
            return
        reasons = []
        if jobs.original_language:
            reasons.append(
                f"job(s) {', '.join(jobs.original_language)} use OriginalLanguageOnlySetting"
            )
        if jobs.text_assets:
            reasons.append(
                f"job(s) {', '.join(jobs.text_assets)} have text assets without "
                "TranslateTextAssetsSetting"
            )
        raise ValueError(
            f"The new filters of audience '{self._name}' ({self.id}) have no LanguageFilter, "
            f"but active {' and '.join(reasons)}, so labelers who don't read the text's "
            "language would see it untranslated. Keep a LanguageFilter in the filters, or "
            "change those job definitions (remove OriginalLanguageOnlySetting, add "
            f"TranslateTextAssetsSetting). {SKIP_HINT}"
        )

    def update_name(self, name: str) -> RapidataAudience:
        """Update the name of this audience.

        Args:
            name (str): The new name for the audience.

        Returns:
            RapidataAudience: The updated audience instance (self) for method chaining.
        """
        with tracer.start_as_current_span("RapidataAudience.update_name"):
            from rapidata.api_client.models.update_audience_endpoint_input import (
                UpdateAudienceEndpointInput,
            )

            logger.debug(f"Updating name for audience: {self.id} to {name}")
            self._openapi_service.audience.audience_api.audience_audience_id_patch(
                audience_id=self.id,
                update_audience_endpoint_input=UpdateAudienceEndpointInput(name=name),
            )
            self._name = name
            return self

    def add_classification_example(
        self,
        instruction: str,
        answer_options: list[str],
        datapoint: str,
        truth: list[str],
        data_type: Literal["media", "text"] = "media",
        context: str | None = None,
        media_context: list[str] | None = None,
        explanation: str | None = None,
        settings: Sequence[RapidataSetting] | None = None,
    ) -> RapidataAudience:
        """Add a classification training example to this audience.

        Training examples help annotators understand the task by showing them
        a sample datapoint with the correct answer before they start labeling.

        Args:
            instruction (str): The instruction for how the data should be classified.
            answer_options (list[str]): The list of possible answer options for the classification.
            datapoint (str): The datapoint (URL or path) to use as the training example.
            truth (list[str]): The correct answer(s) for this training example.
            data_type (Literal["media", "text"], optional): The data type of the datapoint. Defaults to "media".
            context (str, optional): Additional text context to display with the example. Defaults to None.
            media_context (list[str], optional): Additional image URLs / paths to display with the example. Pass a single-element list for one image, or multiple to display several images. Defaults to None.
            explanation (str, optional): An explanation of why the truth is correct. Defaults to None.
            settings (Sequence[RapidataSetting], optional): Settings applied as feature flags on this example. Use the same ``RapidataSetting`` subclasses available on jobs (e.g. ``NoShuffleSetting``, ``MarkdownSetting``) so the qualification example matches how the actual task will be rendered. Defaults to None.

        Returns:
            RapidataAudience: The audience instance (self) for method chaining.
        """
        media_context = coerce_media_context(media_context)
        with tracer.start_as_current_span(
            "RapidataAudience.add_classification_example"
        ):
            logger.debug(
                f"Adding classification example to audience: {self.id} with instruction: {instruction}, answer_options: {answer_options}, datapoint: {datapoint}, truths: {truth}, data_type: {data_type}, context: {context}, media_context: {media_context}, explanation: {explanation}, settings: {settings}"
            )
            self._example_handler.add_classification_example(
                instruction,
                answer_options,
                datapoint,
                truth,
                data_type,
                context,
                media_context,
                explanation,
                settings,
            )
            return self

    def add_compare_example(
        self,
        instruction: str,
        truth: str,
        datapoint: list[str],
        data_type: Literal["media", "text"] = "media",
        context: str | None = None,
        media_context: list[str] | None = None,
        explanation: str | None = None,
        settings: Sequence[RapidataSetting] | None = None,
    ) -> RapidataAudience:
        """Add a comparison training example to this audience.

        Training examples help annotators understand the task by showing them
        a sample comparison with the correct answer before they start labeling.

        Args:
            instruction (str): The instruction for the comparison task.
            truth (str): The correct answer for this training example (which option should be selected).
            datapoint (list[str]): A list of exactly two datapoints (URLs or paths) to compare.
            data_type (Literal["media", "text"], optional): The data type of the datapoints. Defaults to "media".
            context (str, optional): Additional text context to display with the example. Defaults to None.
            media_context (list[str], optional): Additional image URLs / paths to display with the example. Pass a single-element list for one image, or multiple to display several images. Defaults to None.
            explanation (str, optional): An explanation of why the truth is correct. Defaults to None.
            settings (Sequence[RapidataSetting], optional): Settings applied as feature flags on this example. Use the same ``RapidataSetting`` subclasses available on jobs (e.g. ``AllowNeitherBothSetting``, ``ComparePanoramaSetting``) so the qualification example matches how the actual task will be rendered. Defaults to None.

        Returns:
            RapidataAudience: The audience instance (self) for method chaining.
        """
        media_context = coerce_media_context(media_context)
        with tracer.start_as_current_span("RapidataAudience.add_compare_example"):
            logger.debug(
                f"Adding compare example to audience: {self.id} with instruction: {instruction}, truth: {truth}, datapoint: {datapoint}, data_type: {data_type}, context: {context}, media_context: {media_context}, explanation: {explanation}, settings: {settings}"
            )
            self._example_handler.add_compare_example(
                instruction,
                truth,
                datapoint,
                data_type,
                context,
                media_context,
                explanation,
                settings,
            )
            return self

    def add_locate_example(
        self,
        instruction: str,
        datapoint: str,
        truths: list[Box],
        context: str | None = None,
        media_context: list[str] | None = None,
        explanation: str | None = None,
        settings: Sequence[RapidataSetting] | None = None,
    ) -> RapidataAudience:
        """Add a locate training example to this audience.

        Training examples help annotators understand the task by showing them
        a sample datapoint with the correct regions before they start labeling.

        Args:
            instruction (str): The instruction telling annotators what to locate.
            datapoint (str): The media datapoint (URL or path) to use as the training example.
            truths (list[Box]): The bounding boxes covering the correct regions to tap, as :class:`Box` objects with coordinates in image ratios (0.0 to 1.0).
            context (str, optional): Additional text context to display with the example. Defaults to None.
            media_context (list[str], optional): Additional image URLs / paths to display with the example. Pass a single-element list for one image, or multiple to display several images. Defaults to None.
            explanation (str, optional): An explanation of why the truth is correct. Defaults to None.
            settings (Sequence[RapidataSetting], optional): Settings applied as feature flags on this example so the qualification example matches how the actual task will be rendered. Defaults to None.

        Returns:
            RapidataAudience: The audience instance (self) for method chaining.
        """
        media_context = coerce_media_context(media_context)
        with tracer.start_as_current_span("RapidataAudience.add_locate_example"):
            logger.debug(
                f"Adding locate example to audience: {self.id} with instruction: {instruction}, datapoint: {datapoint}, truths: {truths}, context: {context}, media_context: {media_context}, explanation: {explanation}, settings: {settings}"
            )
            self._example_handler.add_locate_example(
                instruction,
                datapoint,
                truths,
                context=context,
                media_context=media_context,
                explanation=explanation,
                settings=settings,
            )
            return self

    def add_draw_example(
        self,
        instruction: str,
        datapoint: str,
        truths: list[Box],
        context: str | None = None,
        media_context: list[str] | None = None,
        explanation: str | None = None,
        settings: Sequence[RapidataSetting] | None = None,
    ) -> RapidataAudience:
        """Add a draw training example to this audience.

        Training examples help annotators understand the task by showing them
        a sample datapoint with the correct regions before they start labeling.

        Args:
            instruction (str): The instruction telling annotators what to draw.
            datapoint (str): The media datapoint (URL or path) to use as the training example.
            truths (list[Box]): The bounding boxes covering the correct regions — annotators are graded on whether their drawn lines fall within any of these boxes. :class:`Box` coordinates are image ratios (0.0 to 1.0).
            context (str, optional): Additional text context to display with the example. Defaults to None.
            media_context (list[str], optional): Additional image URLs / paths to display with the example. Pass a single-element list for one image, or multiple to display several images. Defaults to None.
            explanation (str, optional): An explanation of why the truth is correct. Defaults to None.
            settings (Sequence[RapidataSetting], optional): Settings applied as feature flags on this example so the qualification example matches how the actual task will be rendered. Defaults to None.

        Returns:
            RapidataAudience: The audience instance (self) for method chaining.
        """
        media_context = coerce_media_context(media_context)
        with tracer.start_as_current_span("RapidataAudience.add_draw_example"):
            logger.debug(
                f"Adding draw example to audience: {self.id} with instruction: {instruction}, datapoint: {datapoint}, truths: {truths}, context: {context}, media_context: {media_context}, explanation: {explanation}, settings: {settings}"
            )
            self._example_handler.add_draw_example(
                instruction,
                datapoint,
                truths,
                context=context,
                media_context=media_context,
                explanation=explanation,
                settings=settings,
            )
            return self

    def add_select_words_example(
        self,
        instruction: str,
        datapoint: str,
        sentence: str,
        truths: list[int],
        required_precision: float = 1,
        required_completeness: float = 1,
        explanation: str | None = None,
        settings: Sequence[RapidataSetting] | None = None,
    ) -> RapidataAudience:
        """Add a select words training example to this audience.

        Training examples help annotators understand the task by showing them
        a sample datapoint with the correct words before they start labeling.

        Args:
            instruction (str): The instruction telling annotators which words to select.
            datapoint (str): The media datapoint (URL or path) to use as the training example.
            sentence (str): The sentence the annotators will be selecting words from. (split up by spaces)
            truths (list[int]): The indices of the words that are the correct answers.
            required_precision (float): The required precision for the annotator to get the example correct (minimum ratio of the words selected that need to be correct). Defaults to 1. (no wrong words can be selected)
            required_completeness (float): The required completeness for the annotator to get the example correct (minimum ratio of total correct words selected). Defaults to 1. (all correct words need to be selected)
            explanation (str, optional): An explanation of why the truth is correct. Defaults to None.
            settings (Sequence[RapidataSetting], optional): Settings applied as feature flags on this example so the qualification example matches how the actual task will be rendered. Defaults to None.

        Returns:
            RapidataAudience: The audience instance (self) for method chaining.
        """
        with tracer.start_as_current_span("RapidataAudience.add_select_words_example"):
            logger.debug(
                f"Adding select words example to audience: {self.id} with instruction: {instruction}, datapoint: {datapoint}, sentence: {sentence}, truths: {truths}, explanation: {explanation}, settings: {settings}"
            )
            self._example_handler.add_select_words_example(
                instruction,
                datapoint,
                sentence,
                truths,
                required_precision,
                required_completeness,
                explanation,
                settings,
            )
            return self

    def get_examples(
        self,
        amount: int = 10,
        page: int = 1,
    ) -> pd.DataFrame:
        """Get the examples for this audience as a DataFrame.

        Returns a DataFrame with columns: id, asset, truth, context, contextAsset.
        Asset URLs are fully qualified with the environment's asset host. ``truth`` is
        text: the correct categories, the winning asset, the boxes of a locate or draw
        example, or the ``(index, word)`` pairs of a select-words example. Pass an
        ``id`` to :py:meth:`delete_example` to remove that example.

        Args:
            amount: Number of examples per page.
            page: Page number.

        Returns:
            A DataFrame containing the examples.
        """
        with tracer.start_as_current_span("RapidataAudience.get_examples"):
            import pandas as pd

            from rapidata.rapidata_client.audience.example_formatter import (
                ExampleFormatter,
            )

            response = self._openapi_service.audience.examples_api.audience_audience_id_examples_get(
                audience_id=self.id,
                page=page,
                page_size=amount,
            )
            asset_url_prefix = f"https://assets.{self._openapi_service.environment}/"
            return pd.DataFrame(
                ExampleFormatter.format_to_columns(response.items, asset_url_prefix)
            )

    def delete_example(self, example_id: str) -> RapidataAudience:
        """Delete a qualification example from this audience.

        Use it to remove an example with a wrong or ambiguous truth. Annotators'
        qualification progress is re-evaluated when removing the example can change it.

        Args:
            example_id (str): The id of the example, from the ``id`` column of :py:meth:`get_examples`.

        Returns:
            RapidataAudience: The audience instance (self) for method chaining.
        """
        with tracer.start_as_current_span("RapidataAudience.delete_example"):
            logger.debug(f"Deleting example {example_id} from audience: {self.id}")
            self._openapi_service.audience.examples_api.audience_example_example_id_delete(
                example_id=example_id
            )
            return self

    def _add_rapid_example(self, rapid: Rapid) -> RapidataAudience:
        """Add a rapid example to this audience (private method).

        Args:
            rapid (Rapid): The rapid object created via RapidsManager to add as an example.

        Returns:
            RapidataAudience: The audience instance (self) for method chaining.
        """
        with tracer.start_as_current_span("RapidataAudience._add_rapid_example"):
            logger.debug(f"Adding rapid example to audience: {self.id}")
            self._example_handler._add_rapid_example(rapid)
            return self

    def start_recruiting(self) -> RapidataAudience:
        """Start recruiting annotators for this audience.

        This begins the distilling/onboarding campaign that qualifies annotators
        against the examples added to this audience. Call it once — after all
        qualification examples have been added and reviewed. Until it is called,
        the audience stays in its ``Created`` status and recruits nobody, so adding
        examples never implicitly starts recruiting.

        Calling this more than once on the same instance is a no-op. A genuine
        backend failure is raised so the caller knows recruiting did not start.

        Returns:
            RapidataAudience: The audience instance (self) for method chaining.
        """
        if self._recruiting_started:
            logger.debug(f"Recruiting already started for audience: {self.id}")
            return self

        with tracer.start_as_current_span("RapidataAudience.start_recruiting"):
            logger.debug(f"Sending request to start recruiting for audience: {self.id}")
            self._openapi_service.audience.audience_api.audience_audience_id_recruit_post(
                audience_id=self.id,
            )
            logger.info(f"Started recruiting for audience: {self.id}")
            self._recruiting_started = True
            return self

    def _warn_if_no_graduated_annotators(self, job: RapidataJob) -> None:
        """Warn when no annotator has graduated into this audience yet.

        A job only draws responses from graduated annotators, and annotators only
        graduate once the audience has enough qualification examples and recruiting
        has started. Until one does, the job receives nothing, so surface it.
        Advisory only — the job is created regardless — so a failure to read the
        recruiting funnel must not break assignment.
        """
        try:
            metrics = self.get_recruiting_metrics()
        except Exception:
            logger.debug(
                "Could not read recruiting metrics for audience '%s'",
                self.id,
                exc_info=True,
            )
            return

        if metrics.graduated > 0:
            return

        logger.warning(
            "Audience '%s' (%s) has no graduated annotators yet (%d still distilling), "
            "so job '%s' will receive 0 responses until annotators graduate into it. "
            "Annotators only graduate once the audience has as many qualification "
            "examples as its min_tasks (10 by default, never fewer than 3) and "
            "recruiting has started: if recruiting is already underway "
            "this may just need time, otherwise add examples and call "
            "start_recruiting(). For a task that needs no special qualification, assign "
            'the job to the ready-to-go "global" audience instead.',
            self._name,
            self.id,
            metrics.distilling,
            job.name,
        )
