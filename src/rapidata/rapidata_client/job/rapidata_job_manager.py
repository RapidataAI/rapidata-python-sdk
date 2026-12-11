from __future__ import annotations

from rapidata.service.openapi_service import OpenAPIService
from rapidata.rapidata_client.config import logger, tracer, rapidata_config
from rapidata.rapidata_client.datapoints._datapoint import (
    Datapoint,
    coerce_datapoint_media_context,
)
from rapidata.rapidata_client.datapoints.assets.uploaded_asset import UploadedAsset
from rapidata.rapidata_client.workflow import Workflow
from rapidata.rapidata_client.settings import RapidataSetting
from rapidata.rapidata_client.job.rapidata_job_definition import RapidataJobDefinition
from rapidata.rapidata_client.job._job_creation_state_machine import (
    JobDefinitionCreationMachine,
)
from typing import Sequence, Literal, TYPE_CHECKING, cast
from rapidata.rapidata_client.datapoints._datapoints_validator import (
    DatapointsValidator,
)
from rapidata.rapidata_client.context.context_manager import ContextManager
from rapidata.rapidata_client.job.rapidata_template_manager import (
    RapidataTemplateManager,
)
from rapidata.rapidata_client.job.adaptive_stopping import AdaptiveStopping
from rapidata.rapidata_client.job.quorum_stopping import QuorumStopping
import warnings

if TYPE_CHECKING:
    from rapidata.rapidata_client.job.rapidata_job import RapidataJob
    from rapidata.rapidata_client.referee import Referee
    from rapidata.rapidata_client.job.open_inputs import OpenInput
    from rapidata.rapidata_client.job.rapidata_job_revision import RapidataJobRevision

_DEFAULT_COMPARE_STOPPING = AdaptiveStopping()
_COMPARE_THRESHOLD_CAP = 15


class RapidataJobManager:
    """
    A rapidata manager for job definitions.
    Used to create and retrieve job definitions.

    Attributes:
        template (RapidataTemplateManager): Runs a Rapidata template on your own pairs in one call.
    """

    def __init__(self, openapi_service: OpenAPIService):
        self._openapi_service = openapi_service
        self.__context_manager = ContextManager(openapi_service)
        self.template = RapidataTemplateManager(openapi_service=openapi_service)

        self.__priority: int | None = None
        logger.debug("JobManager initialized")

    @staticmethod
    def _warn_unsupported_settings(
        workflow: Workflow, settings: Sequence[RapidataSetting]
    ) -> None:
        """Warn (never raise) about settings the job's task type does not honor.

        Task-type-agnostic settings (``supported_rapid_types == "all"``, incl.
        CustomSetting) are skipped. Ranking is compare-based, so it honors
        Compare-scoped settings. The flag is still sent regardless.
        """
        if workflow.task_type is None:
            return

        effective_task_type = (
            "Compare" if workflow.task_type == "Ranking" else workflow.task_type
        )
        for setting in settings:
            supported = setting.supported_rapid_types
            if supported == "all" or effective_task_type in supported:
                continue
            logger.warning(
                "%s is not supported for %s tasks (supported task types: %s). "
                "The setting will still be sent but may have no effect.",
                type(setting).__name__,
                workflow.task_type,
                ", ".join(supported),
            )

    @staticmethod
    def _resolve_referee(
        workflow: Workflow,
        responses_per_datapoint: int | AdaptiveStopping | QuorumStopping,
        confidence_threshold: float | None,
        quorum_threshold: int | None,
    ) -> Referee:
        from rapidata.rapidata_client.referee import (
            EarlyStoppingReferee,
            NaiveReferee,
            QuorumReferee,
        )

        task_type = workflow.task_type or type(workflow).__name__

        if confidence_threshold is not None and quorum_threshold is not None:
            raise ValueError(
                "Cannot set both confidence_threshold and quorum_threshold. Choose one stopping strategy."
            )

        if confidence_threshold is not None or quorum_threshold is not None:
            if responses_per_datapoint is _DEFAULT_COMPARE_STOPPING:
                responses_per_datapoint = _COMPARE_THRESHOLD_CAP
            elif isinstance(
                responses_per_datapoint, (AdaptiveStopping, QuorumStopping)
            ):
                raise ValueError(
                    "confidence_threshold and quorum_threshold cannot be combined with "
                    f"responses_per_datapoint={type(responses_per_datapoint).__name__}(...). "
                    "Choose one stopping strategy."
                )

        if isinstance(responses_per_datapoint, AdaptiveStopping):
            if workflow.task_type != "Compare":
                raise ValueError(
                    f"AdaptiveStopping only supports compare job definitions, not {task_type}."
                )
            return responses_per_datapoint._to_referee()

        if isinstance(responses_per_datapoint, QuorumStopping):
            if workflow.task_type not in ("Compare", "Classification"):
                raise ValueError(
                    "QuorumStopping only supports classification and compare job "
                    f"definitions, not {task_type}."
                )
            return responses_per_datapoint._to_referee()

        if quorum_threshold is not None:
            warnings.warn(
                "quorum_threshold is deprecated; use responses_per_datapoint="
                f"QuorumStopping(threshold={quorum_threshold}, "
                f"max_responses={responses_per_datapoint}) instead.",
                DeprecationWarning,
                stacklevel=4,
            )
            return QuorumReferee(
                threshold=quorum_threshold, max_votes=responses_per_datapoint
            )

        if confidence_threshold is not None:
            replacement = (
                "responses_per_datapoint=AdaptiveStopping()"
                if workflow.task_type == "Compare"
                else "responses_per_datapoint=QuorumStopping(...) or a fixed count"
            )
            warnings.warn(
                f"confidence_threshold is deprecated; use {replacement} instead.",
                DeprecationWarning,
                stacklevel=4,
            )
            return EarlyStoppingReferee(
                threshold=confidence_threshold, max_responses=responses_per_datapoint
            )

        return NaiveReferee(responses=responses_per_datapoint)

    def _create_general_job_definition(
        self,
        name: str,
        workflow: Workflow,
        datapoints: list[Datapoint],
        responses_per_datapoint: int | AdaptiveStopping | QuorumStopping = 10,
        confidence_threshold: float | None = None,
        quorum_threshold: int | None = None,
        settings: Sequence[RapidataSetting] | None = None,
        failure_tolerance: float | None = None,
    ) -> RapidataJobDefinition:
        if settings is None:
            settings = []

        if failure_tolerance is not None and not 0.0 <= failure_tolerance <= 1.0:
            raise ValueError("failure_tolerance must be between 0.0 and 1.0")

        self._warn_unsupported_settings(workflow, settings)

        referee = self._resolve_referee(
            workflow, responses_per_datapoint, confidence_threshold, quorum_threshold
        )

        self.__context_manager._apply_context_shortening(
            datapoints=datapoints,
            question=workflow._get_instruction(),
        )

        logger.debug(
            "Creating job with parameters: name %s, workflow %s, datapoints %s, referee %s, settings %s",
            name,
            workflow,
            datapoints,
            referee,
            settings,
        )
        rapid_feature_flags = (
            [s._to_feature_flag() for s in settings if s.target == "rapids"]
            if settings
            else None
        )
        campaign_feature_flags = (
            [s._to_feature_flag() for s in settings if s.target == "campaign"]
            if settings
            else None
        )

        tolerance = (
            failure_tolerance
            if failure_tolerance is not None
            else rapidata_config.upload.failureTolerance
        )

        machine = JobDefinitionCreationMachine(
            openapi_service=self._openapi_service,
            name=name,
            workflow=workflow,
            datapoints=datapoints,
            referee=referee,
            failure_tolerance=tolerance,
            rapid_feature_flags=rapid_feature_flags,
            campaign_feature_flags=campaign_feature_flags,
        )
        return machine.run()

    def create_classification_job_definition(
        self,
        name: str,
        instruction: str,
        answer_options: list[str] | list[list[str]],
        datapoints: list[str] | list[UploadedAsset] | list[str | UploadedAsset],
        data_type: Literal["media", "text"] = "media",
        responses_per_datapoint: int | QuorumStopping = 10,
        contexts: list[str] | None = None,
        media_contexts: (
            list[list[str]]
            | list[list[UploadedAsset]]
            | list[list[str | UploadedAsset]]
            | None
        ) = None,
        confidence_threshold: float | None = None,
        quorum_threshold: int | None = None,
        settings: Sequence[RapidataSetting] | None = None,
        failure_tolerance: float | None = None,
        private_metadata: list[dict[str, str]] | None = None,
    ) -> RapidataJobDefinition:
        """Create a classification job definition.

        With this job you can have a datapoint (image, text, video, audio) be classified into one of the answer options.
        Each response will be exactly one of the answer options.

        Args:
            name (str): The name of the job. (Will not be shown to the labeler)
            instruction (str): The instruction for how the data should be classified.
            answer_options (list[str] | list[list[str]]): The options for the classification.\n
                Pass one list to show the same options for every datapoint, or one list per datapoint
                (same length as datapoints, matched by index) to show different options per datapoint.
                Each datapoint needs between 2 and 8 unique options.
            datapoints (list[str | UploadedAsset]): The list of datapoints for the classification - each datapoint will be labeled.
            data_type (str, optional): The data type of the datapoints. Defaults to "media" (any form of image, video or audio). \n
                Other option: "text".
            responses_per_datapoint (int | QuorumStopping, optional): How many responses to collect per datapoint. Defaults to 10.\n
                An int collects exactly that many. ``QuorumStopping(threshold, max_responses)`` stops once ``threshold`` responses agree.
            contexts (list[str], optional): The list of contexts for the classification. Defaults to None.\n
                If provided has to be the same length as datapoints and will be shown in addition to the instruction and options. (Therefore will be different for each datapoint)
                Will be match up with the datapoints using the list index.
            media_contexts (list[list[str | UploadedAsset]], optional): The list of image URLs / paths / UploadedAsset references shown for the classification (each inner list is the images shown for that datapoint). Defaults to None.\n
                If provided has to be the same length as datapoints and will be shown in addition to the instruction and options. (Therefore will be different for each datapoint)
                Use a single-element inner list for one image per datapoint, or multiple entries to display several images.
            confidence_threshold (float, optional): Deprecated, use ``responses_per_datapoint=QuorumStopping(...)`` or a fixed count. Defaults to None.\n
                If provided, the classification datapoint will stop after the threshold is reached or at the number of responses, whatever happens first.
            quorum_threshold (int, optional): Deprecated, use ``responses_per_datapoint=QuorumStopping(threshold, max_responses)``. Defaults to None.\n
                The number of matching responses required to reach quorum, with an int ``responses_per_datapoint`` as the cap.
            settings (Sequence[RapidataSetting], optional): The list of settings for the classification. Defaults to []. Decides how the tasks should be shown.
            failure_tolerance (float, optional): The fraction of datapoints allowed to fail while still creating the job definition (0.0-1.0). Defaults to None, which uses rapidata_config.upload.failureTolerance (default 0.0 = strict).\n                0.0 means any failed upload aborts creation so no incomplete definition is left behind; the failed datapoints can then be retried into the same dataset via the raised FailedUploadException.retry(). 1.0 creates the definition regardless of failures, as long as at least one datapoint uploads successfully.
            private_metadata (list[dict[str, str]], optional): Key-value string pairs for each datapoint. Defaults to None.
                If provided has to be the same length as datapoints.\n
                This will NOT be shown to the labelers but will be included in the result purely for your own reference.
        """
        with tracer.start_as_current_span("JobManager.create_classification_job"):
            if not isinstance(datapoints, list) or not all(
                isinstance(datapoint, (str, UploadedAsset)) for datapoint in datapoints
            ):
                raise ValueError(
                    "Datapoints must be a list of strings or UploadedAsset"
                )

            from rapidata.rapidata_client.workflow import ClassifyWorkflow

            per_datapoint = any(isinstance(option, list) for option in answer_options)
            if per_datapoint and not all(
                isinstance(option, list) for option in answer_options
            ):
                raise ValueError(
                    "answer_options must be either a list of strings or a list of lists of strings"
                )

            datapoints_instances = DatapointsValidator.map_datapoints(
                datapoints=datapoints,
                contexts=contexts,
                media_contexts=media_contexts,
                private_metadata=private_metadata,
                data_type=data_type,
                answer_options=(
                    cast(list[list[str]], answer_options)
                    if per_datapoint
                    else [list(cast(list[str], answer_options))] * len(datapoints)
                ),
            )
            return self._create_general_job_definition(
                name=name,
                workflow=ClassifyWorkflow(instruction=instruction),
                datapoints=datapoints_instances,
                responses_per_datapoint=responses_per_datapoint,
                confidence_threshold=confidence_threshold,
                quorum_threshold=quorum_threshold,
                settings=settings,
                failure_tolerance=failure_tolerance,
            )

    def create_compare_job_definition(
        self,
        name: str,
        instruction: str,
        datapoints: (
            list[list[str]]
            | list[list[UploadedAsset]]
            | list[list[str | UploadedAsset]]
        ),
        data_type: Literal["media", "text"] = "media",
        responses_per_datapoint: (
            int | AdaptiveStopping | QuorumStopping
        ) = _DEFAULT_COMPARE_STOPPING,
        contexts: list[str] | None = None,
        media_contexts: (
            list[list[str]]
            | list[list[UploadedAsset]]
            | list[list[str | UploadedAsset]]
            | None
        ) = None,
        a_b_names: list[str] | None = None,
        confidence_threshold: float | None = None,
        quorum_threshold: int | None = None,
        settings: Sequence[RapidataSetting] | None = None,
        failure_tolerance: float | None = None,
        private_metadata: list[dict[str, str]] | None = None,
    ) -> RapidataJobDefinition:
        """Create a compare job definition.

        With this job you compare two datapoints (image, text, video, audio) and the annotators will choose one of the two based on the instruction.

        Args:
            name (str): The name of the job. (Will not be shown to the labeler)
            instruction (str): The instruction for the comparison. Will be shown along side each datapoint.
            datapoints (list[list[str | UploadedAsset]]): Outher list is the datapoints, inner list is the options for the comparison - each datapoint will be labeled.
            data_type (str, optional): The data type of the datapoints. Defaults to "media" (any form of image, video or audio). \n
                Other option: "text".
            responses_per_datapoint (int | AdaptiveStopping | QuorumStopping, optional): How many responses to collect per pair.
                Defaults to ``AdaptiveStopping()``, which stops each pair once one option clearly wins or the pair is clearly a tie.\n
                An int collects exactly that many responses; pass ``10`` for the previous default.
                ``QuorumStopping(threshold, max_responses)`` stops once ``threshold`` responses agree.
            contexts (list[str], optional): The list of contexts for the comparison. Defaults to None.\n
                If provided has to be the same length as datapoints and will be shown in addition to the instruction. (Therefore will be different for each datapoint)
                Will be matched up with the datapoints using the list index.
            media_contexts (list[list[str | UploadedAsset]], optional): The list of image URLs / paths / UploadedAsset references shown for the comparison (each inner list is the images shown for that datapoint). Defaults to None.\n
                If provided has to be the same length as datapoints and will be shown in addition to the instruction. (Therefore will be different for each datapoint)
                Will be matched up with the datapoints using the list index.
                Use a single-element inner list for one image per datapoint, or multiple entries to display several images.
            a_b_names (list[str], optional): Custom naming for the two opposing models defined by the index in the datapoints list. Defaults to None.\n
                If provided has to be a list of exactly two strings.
                example:
                ```python
                datapoints = [["path_to_image_A", "path_to_image_B"], ["path_to_text_A", "path_to_text_B"]]
                a_b_naming = ["Model A", "Model B"]
                ```
                The results will then correctly show "Model A" and "Model B".
                If not provided, the results will be shown as "A" and "B".
            confidence_threshold (float, optional): Deprecated, use ``responses_per_datapoint=AdaptiveStopping()``. Defaults to None.\n
                The probability threshold for the comparison. Takes an int ``responses_per_datapoint`` as the cap (15 when omitted).
            quorum_threshold (int, optional): Deprecated, use ``responses_per_datapoint=QuorumStopping(threshold, max_responses)``. Defaults to None.\n
                The number of matching responses required to reach quorum. Takes an int ``responses_per_datapoint`` as the cap (15 when omitted).
            settings (Sequence[RapidataSetting], optional): The list of settings for the comparison. Defaults to []. Decides how the tasks should be shown.
            failure_tolerance (float, optional): The fraction of datapoints allowed to fail while still creating the job definition (0.0-1.0). Defaults to None, which uses rapidata_config.upload.failureTolerance (default 0.0 = strict).\n                0.0 means any failed upload aborts creation so no incomplete definition is left behind; the failed datapoints can then be retried into the same dataset via the raised FailedUploadException.retry(). 1.0 creates the definition regardless of failures, as long as at least one datapoint uploads successfully.
            private_metadata (list[dict[str, str]], optional): Key-value string pairs for each datapoint. Defaults to None.\n
                If provided has to be the same length as datapoints.\n
                This will NOT be shown to the labelers but will be included in the result purely for your own reference.
        """
        with tracer.start_as_current_span("JobManager.create_compare_job"):
            if any(
                not isinstance(datapoint, (list, tuple)) for datapoint in datapoints
            ):
                raise ValueError("Each datapoint must be a list of 2 paths/texts")

            if any(len(set(datapoint)) != 2 for datapoint in datapoints):
                raise ValueError(
                    "Each datapoint must contain exactly two unique options"
                )

            if a_b_names is not None and len(a_b_names) != 2:
                raise ValueError(
                    "A_B_naming must be a list of exactly two strings or None"
                )

            from rapidata.rapidata_client.workflow import CompareWorkflow

            datapoints_instances = DatapointsValidator.map_datapoints(
                datapoints=datapoints,
                contexts=contexts,
                media_contexts=media_contexts,
                private_metadata=private_metadata,
                data_type=data_type,
                multi_asset=True,
            )
            return self._create_general_job_definition(
                name=name,
                workflow=CompareWorkflow(instruction=instruction, a_b_names=a_b_names),
                datapoints=datapoints_instances,
                responses_per_datapoint=responses_per_datapoint,
                confidence_threshold=confidence_threshold,
                quorum_threshold=quorum_threshold,
                settings=settings,
                failure_tolerance=failure_tolerance,
            )

    def create_ranking_job_definition(
        self,
        name: str,
        instruction: str,
        datapoints: (
            list[list[str]]
            | list[list[UploadedAsset]]
            | list[list[str | UploadedAsset]]
        ),
        comparison_budget_per_ranking: int,
        responses_per_comparison: int = 1,
        data_type: Literal["media", "text"] = "media",
        random_comparisons_ratio: float = 0.5,
        contexts: list[str] | None = None,
        media_contexts: (
            list[list[str]]
            | list[list[UploadedAsset]]
            | list[list[str | UploadedAsset]]
            | None
        ) = None,
        settings: Sequence[RapidataSetting] | None = None,
        failure_tolerance: float | None = None,
    ) -> RapidataJobDefinition:
        """
        Create a ranking job definition.

        With this job you can have a multiple lists of datapoints (image, text, video, audio) be ranked based on the instruction.
        Each list will be ranked independently, based on comparison matchups.

        Args:
            name (str): The name of the job.
            instruction (str): The instruction for the ranking. Will be shown with each matchup.
            datapoints (list[list[str | UploadedAsset]]): The outer list is determines the independent rankings, the inner list is the datapoints for each ranking.
            comparison_budget_per_ranking (int): The number of comparisons that will be collected per ranking (outer list of datapoints).\n
                Rankings with more than 10 datapoints are matched adaptively (Elo-style) within this budget.
                Rankings with 10 or fewer datapoints compare every unique pair, spreading the budget evenly across the pairs —
                the total is rounded down to a multiple of the number of pairs, and is at least one comparison per pair.
            responses_per_comparison (int, optional): The number of responses that will be collected per comparison. Defaults to 1.
            data_type (str, optional): The data type of the datapoints. Defaults to "media" (any form of image, video or audio). \n
                Other option: "text".
            random_comparisons_ratio (float, optional): The ratio of random comparisons to the total number of comparisons. Defaults to 0.5.\n
                Only applies to rankings with more than 10 datapoints; smaller rankings compare every unique pair.
            contexts (list[str], optional): The list of contexts for the ranking. Defaults to None.\n
                If provided has to be the same length as the outer list of datapoints and will be shown in addition to the instruction. (Therefore will be different for each ranking)
                Will be matched up with the datapoints using the list index.
            media_contexts (list[list[str | UploadedAsset]], optional): The list of image URLs / paths / UploadedAsset references shown for the ranking (each inner list is the images shown for that ranking). Defaults to None.\n
                If provided has to be the same length as the outer list of datapoints and will be shown in addition to the instruction. (Therefore will be different for each ranking)
                Will be matched up with the datapoints using the list index.
                Use a single-element inner list for one image per ranking, or multiple entries to display several images.
            settings (Sequence[RapidataSetting], optional): The list of settings for the ranking. Defaults to []. Decides how the tasks should be shown.
            failure_tolerance (float, optional): The fraction of datapoints allowed to fail while still creating the job definition (0.0-1.0). Defaults to None, which uses rapidata_config.upload.failureTolerance (default 0.0 = strict).\n                0.0 means any failed upload aborts creation so no incomplete definition is left behind; the failed datapoints can then be retried into the same dataset via the raised FailedUploadException.retry(). 1.0 creates the definition regardless of failures, as long as at least one datapoint uploads successfully.
        """
        with tracer.start_as_current_span("JobManager.create_ranking_job"):
            if contexts and len(contexts) != len(datapoints):
                raise ValueError(
                    "Number of contexts must match the number of sets that will be ranked"
                )
            if media_contexts and len(media_contexts) != len(datapoints):
                raise ValueError(
                    "Number of media contexts must match the number of sets that will be ranked"
                )
            if not isinstance(datapoints, list) or not all(
                isinstance(dp, list) for dp in datapoints
            ):
                raise ValueError(
                    "Datapoints must be a list of lists. Outer list is the independent rankings, inner list is the datapoints for each ranking."
                )
            if not datapoints:
                raise ValueError("Datapoints cannot be empty")
            if not all(len(set(dp)) == len(dp) for dp in datapoints):
                raise ValueError("Each inner list must contain unique datapoints.")

            if not all(len(inner_list) >= 2 for inner_list in datapoints):
                raise ValueError(
                    "Each ranking must contain at least two unique datapoints."
                )

            from rapidata.rapidata_client.workflow import MultiRankingWorkflow

            datapoints_instances = []
            for i, datapoint in enumerate(datapoints):
                for d in datapoint:
                    datapoints_instances.append(
                        Datapoint(
                            asset=d,
                            data_type=data_type,
                            context=contexts[i] if contexts else None,
                            media_context=(
                                coerce_datapoint_media_context(media_contexts[i])
                                if media_contexts
                                else None
                            ),
                            group=str(i),
                        )
                    )

            workflow = MultiRankingWorkflow(
                instruction=instruction,
                comparison_budget_per_ranking=comparison_budget_per_ranking,
                random_comparisons_ratio=random_comparisons_ratio,
                max_group_size=max(len(group) for group in datapoints),
                responses_per_comparison=responses_per_comparison,
            )

            return self._create_general_job_definition(
                name=name,
                workflow=workflow,
                datapoints=datapoints_instances,
                responses_per_datapoint=workflow.responses_per_datapoint,
                settings=settings,
                failure_tolerance=failure_tolerance,
            )

    def create_free_text_job_definition(
        self,
        name: str,
        instruction: str,
        datapoints: list[str] | list[UploadedAsset] | list[str | UploadedAsset],
        data_type: Literal["media", "text"] = "media",
        responses_per_datapoint: int = 10,
        contexts: list[str] | None = None,
        media_contexts: (
            list[list[str]]
            | list[list[UploadedAsset]]
            | list[list[str | UploadedAsset]]
            | None
        ) = None,
        settings: Sequence[RapidataSetting] | None = None,
        failure_tolerance: float | None = None,
        private_metadata: list[dict[str, str]] | None = None,
    ) -> RapidataJobDefinition:
        """Create a free text job definition.

        With this job you can have a datapoint (image, text, video, audio) be labeled with free text.
        The annotators will be shown a datapoint and will be asked to answer a question with free text.

        Args:
            name (str): The name of the job.
            instruction (str): The instruction to answer with free text. Will be shown along side each datapoint.
            datapoints (list[str | UploadedAsset]): The list of datapoints for the free text - each datapoint will be labeled.
            data_type (str, optional): The data type of the datapoints. Defaults to "media" (any form of image, video or audio). \n
                Other option: "text".
            responses_per_datapoint (int, optional): The number of responses that will be collected per datapoint. Defaults to 10.
            contexts (list[str], optional): The list of contexts for the free text. Defaults to None.\n
                If provided has to be the same length as datapoints and will be shown in addition to the instruction. (Therefore will be different for each datapoint)
                Will be matched up with the datapoints using the list index.
            media_contexts (list[list[str | UploadedAsset]], optional): The list of image URLs / paths / UploadedAsset references shown for the free text (each inner list is the images shown for that datapoint). Defaults to None.\n
                If provided has to be the same length as datapoints and will be shown in addition to the instruction. (Therefore will be different for each datapoint)
                Will be matched up with the datapoints using the list index.
                Use a single-element inner list for one image per datapoint, or multiple entries to display several images.
            settings (Sequence[RapidataSetting], optional): The list of settings for the free text. Defaults to []. Decides how the tasks should be shown.
            failure_tolerance (float, optional): The fraction of datapoints allowed to fail while still creating the job definition (0.0-1.0). Defaults to None, which uses rapidata_config.upload.failureTolerance (default 0.0 = strict).\n                0.0 means any failed upload aborts creation so no incomplete definition is left behind; the failed datapoints can then be retried into the same dataset via the raised FailedUploadException.retry(). 1.0 creates the definition regardless of failures, as long as at least one datapoint uploads successfully.
            private_metadata (list[dict[str, str]], optional): Key-value string pairs for each datapoint. Defaults to None.\n
                If provided has to be the same length as datapoints.\n
                This will NOT be shown to the labelers but will be included in the result purely for your own reference.
        """
        with tracer.start_as_current_span("JobManager.create_free_text_job"):
            from rapidata.rapidata_client.workflow import FreeTextWorkflow

            datapoints_instances = DatapointsValidator.map_datapoints(
                datapoints=datapoints,
                contexts=contexts,
                media_contexts=media_contexts,
                private_metadata=private_metadata,
                data_type=data_type,
            )
            return self._create_general_job_definition(
                name=name,
                workflow=FreeTextWorkflow(instruction=instruction),
                datapoints=datapoints_instances,
                responses_per_datapoint=responses_per_datapoint,
                settings=settings,
                failure_tolerance=failure_tolerance,
            )

    def create_open_job_definition(
        self,
        name: str,
        instruction: str,
        inputs: dict[str, OpenInput],
        datapoints: (
            list[str]
            | list[UploadedAsset]
            | list[str | UploadedAsset]
            | list[list[str]]
            | list[list[UploadedAsset]]
            | list[list[str | UploadedAsset]]
        ),
        data_type: Literal["media", "text"] = "media",
        responses_per_datapoint: int = 10,
        contexts: list[str] | None = None,
        media_contexts: (
            list[list[str]]
            | list[list[UploadedAsset]]
            | list[list[str | UploadedAsset]]
            | None
        ) = None,
        answer_options: list[list[str]] | None = None,
        settings: Sequence[RapidataSetting] | None = None,
        failure_tolerance: float | None = None,
        private_metadata: list[dict[str, str]] | None = None,
    ) -> RapidataJobRevision:
        """Create an Open job definition whose rapid an authoring agent writes from ``instruction``.

        The agent builds a custom labeling UI that shows the ``inputs`` and does what the
        instruction asks. It keeps your segment inputs as they are and may add, change or
        remove literal ones. Revision 1 starts in ``Authoring``: ``wait()`` on the returned
        revision until it is ``Completed`` (about 5 to 15 minutes), then assign the
        definition like any other. Authoring is billed once the revision completes.

        Args:
            name (str): The name of the job definition.
            instruction (str): What the rapid should show and ask, in plain words (at most 4000 characters).
            inputs (dict[str, AssetInput | TextInput | OptionsInput]): What the rapid reads, by input name:
                ``AssetInput()`` for each datapoint, ``AssetInput("context_asset")`` for its media context,
                ``TextInput(segment="context")`` for its context, ``TextInput(literal=...)`` for fixed text,
                ``OptionsInput(literal=[...])`` for fixed options or ``OptionsInput(segment="answer_options")``
                for ``answer_options``.
            datapoints (list[str | UploadedAsset] | list[list[str | UploadedAsset]]): The datapoints to label;
                an inner list shows several media per datapoint.
            data_type (str, optional): "media" (default) or "text".
            responses_per_datapoint (int, optional): Responses collected per datapoint. Defaults to 10.
            contexts (list[str], optional): One text context per datapoint.
            media_contexts (list[list[str | UploadedAsset]], optional): Media shown alongside each datapoint.
            answer_options (list[list[str]], optional): Options per datapoint, read by ``OptionsInput(segment="answer_options")``.
            settings (Sequence[RapidataSetting], optional): Settings for the rapids and the campaign.
            failure_tolerance (float, optional): Fraction of datapoints allowed to fail uploading (0.0-1.0).
                Defaults to rapidata_config.upload.failureTolerance.
            private_metadata (list[dict[str, str]], optional): Metadata per datapoint, not shown to labelers.

        Returns:
            RapidataJobRevision: Revision 1, being authored.

        Raises:
            SpendLimitError: The organization's spend limit does not cover an authoring run.
            PermissionError: Authoring is not enabled for your organization.
        """
        with tracer.start_as_current_span("JobManager.create_open_job_definition"):
            from rapidata.rapidata_client.exceptions.authoring_errors import (
                authoring_refusal,
            )
            from rapidata.rapidata_client.exceptions.rapidata_error import (
                RapidataError,
            )
            from rapidata.rapidata_client.job.rapidata_job_revision import (
                RapidataJobRevision,
            )
            from rapidata.rapidata_client.workflow import OpenWorkflow

            workflow = OpenWorkflow(instruction=instruction, inputs=inputs)
            datapoints_instances = DatapointsValidator.map_datapoints(
                datapoints=datapoints,
                contexts=contexts,
                media_contexts=media_contexts,
                private_metadata=private_metadata,
                data_type=data_type,
                answer_options=answer_options,
            )
            try:
                definition = self._create_general_job_definition(
                    name=name,
                    workflow=workflow,
                    datapoints=datapoints_instances,
                    responses_per_datapoint=responses_per_datapoint,
                    settings=settings,
                    failure_tolerance=failure_tolerance,
                )
            except RapidataError as e:
                if refusal := authoring_refusal(e, None):
                    raise refusal from None
                raise
            return RapidataJobRevision(definition.id, 1, self._openapi_service)

    def create_select_words_job_definition(
        self,
        name: str,
        instruction: str,
        datapoints: list[str] | list[UploadedAsset] | list[str | UploadedAsset],
        sentences: list[str],
        responses_per_datapoint: int = 10,
        settings: Sequence[RapidataSetting] | None = None,
        failure_tolerance: float | None = None,
        private_metadata: list[dict[str, str]] | None = None,
    ) -> RapidataJobDefinition:
        """Create a select words job definition.

        With this job you can have a datapoint (image, text, video, audio) be labeled with a list of words.
        The annotators will be shown a datapoint as well as a list of sentences split up by spaces.
        They will then select specific words based on the instruction.

        Args:
            name (str): The name of the job.
            instruction (str): The instruction for how the words should be selected. Will be shown along side each datapoint.
            datapoints (list[str | UploadedAsset]): The list of datapoints for the select words - each datapoint will be labeled.
            sentences (list[str]): The list of sentences for the select words - Will be split up by spaces and shown along side each datapoint.\n
                Must be the same length as datapoints.
            responses_per_datapoint (int, optional): The number of responses that will be collected per datapoint. Defaults to 10.
            settings (Sequence[RapidataSetting], optional): The list of settings for the select words. Defaults to []. Decides how the tasks should be shown.
            failure_tolerance (float, optional): The fraction of datapoints allowed to fail while still creating the job definition (0.0-1.0). Defaults to None, which uses rapidata_config.upload.failureTolerance (default 0.0 = strict).\n                0.0 means any failed upload aborts creation so no incomplete definition is left behind; the failed datapoints can then be retried into the same dataset via the raised FailedUploadException.retry(). 1.0 creates the definition regardless of failures, as long as at least one datapoint uploads successfully.
            private_metadata (list[dict[str, str]], optional): Key-value string pairs for each datapoint. Defaults to None.\n
                If provided has to be the same length as datapoints.\n
                This will NOT be shown to the labelers but will be included in the result purely for your own reference.
        """
        with tracer.start_as_current_span("JobManager.create_select_words_job"):
            from rapidata.rapidata_client.workflow import SelectWordsWorkflow

            datapoints_instances = DatapointsValidator.map_datapoints(
                datapoints=datapoints,
                sentences=sentences,
                private_metadata=private_metadata,
            )
            return self._create_general_job_definition(
                name=name,
                workflow=SelectWordsWorkflow(
                    instruction=instruction,
                ),
                datapoints=datapoints_instances,
                responses_per_datapoint=responses_per_datapoint,
                settings=settings,
                failure_tolerance=failure_tolerance,
            )

    def create_locate_job_definition(
        self,
        name: str,
        instruction: str,
        datapoints: list[str] | list[UploadedAsset] | list[str | UploadedAsset],
        responses_per_datapoint: int = 10,
        contexts: list[str] | None = None,
        media_contexts: (
            list[list[str]]
            | list[list[UploadedAsset]]
            | list[list[str | UploadedAsset]]
            | None
        ) = None,
        settings: Sequence[RapidataSetting] | None = None,
        failure_tolerance: float | None = None,
        private_metadata: list[dict[str, str]] | None = None,
    ) -> RapidataJobDefinition:
        """Create a locate job definition.

        With this job you can have people locate specific objects in a datapoint (image, text, video, audio).
        The annotators will be shown a datapoint and will be asked to select locations based on the instruction.

        Args:
            name (str): The name of the job. (Will not be shown to the labeler)
            instruction (str): The instruction what should be located. Will be shown along side each datapoint.
            datapoints (list[str | UploadedAsset]): The list of datapoints for the locate - each datapoint will be labeled.
            responses_per_datapoint (int, optional): The number of responses that will be collected per datapoint. Defaults to 10.
            contexts (list[str], optional): The list of contexts for the locate. Defaults to None.\n
                If provided has to be the same length as datapoints and will be shown in addition to the instruction. (Therefore will be different for each datapoint)
                Will be match up with the datapoints using the list index.
            media_contexts (list[list[str | UploadedAsset]], optional): The list of image URLs / paths / UploadedAsset references shown for the locate (each inner list is the images shown for that datapoint). Defaults to None.\n
                If provided has to be the same length as datapoints and will be shown in addition to the instruction. (Therefore will be different for each datapoint)
                Use a single-element inner list for one image per datapoint, or multiple entries to display several images.
            settings (Sequence[RapidataSetting], optional): The list of settings for the locate. Defaults to []. Decides how the tasks should be shown.
            failure_tolerance (float, optional): The fraction of datapoints allowed to fail while still creating the job definition (0.0-1.0). Defaults to None, which uses rapidata_config.upload.failureTolerance (default 0.0 = strict).\n                0.0 means any failed upload aborts creation so no incomplete definition is left behind; the failed datapoints can then be retried into the same dataset via the raised FailedUploadException.retry(). 1.0 creates the definition regardless of failures, as long as at least one datapoint uploads successfully.
            private_metadata (list[dict[str, str]], optional): Key-value string pairs for each datapoint. Defaults to None.\n
                If provided has to be the same length as datapoints.\n
                This will NOT be shown to the labelers but will be included in the result purely for your own reference.
        """
        with tracer.start_as_current_span("JobManager.create_locate_job"):
            from rapidata.rapidata_client.workflow import LocateWorkflow

            datapoints_instances = DatapointsValidator.map_datapoints(
                datapoints=datapoints,
                contexts=contexts,
                media_contexts=media_contexts,
                private_metadata=private_metadata,
            )
            return self._create_general_job_definition(
                name=name,
                workflow=LocateWorkflow(target=instruction),
                datapoints=datapoints_instances,
                responses_per_datapoint=responses_per_datapoint,
                settings=settings,
                failure_tolerance=failure_tolerance,
            )

    def create_draw_job_definition(
        self,
        name: str,
        instruction: str,
        datapoints: list[str] | list[UploadedAsset] | list[str | UploadedAsset],
        responses_per_datapoint: int = 10,
        contexts: list[str] | None = None,
        media_contexts: (
            list[list[str]]
            | list[list[UploadedAsset]]
            | list[list[str | UploadedAsset]]
            | None
        ) = None,
        settings: Sequence[RapidataSetting] | None = None,
        failure_tolerance: float | None = None,
        private_metadata: list[dict[str, str]] | None = None,
    ) -> RapidataJobDefinition:
        """Create a draw job definition.

        With this job you can have people draw lines on a datapoint (image, text, video, audio).
        The annotators will be shown a datapoint and will be asked to draw lines based on the instruction.

        Args:
            name (str): The name of the job. (Will not be shown to the labeler)
            instruction (str): The instruction for how the lines should be drawn. Will be shown along side each datapoint.
            datapoints (list[str | UploadedAsset]): The list of datapoints for the draw lines - each datapoint will be labeled.
            responses_per_datapoint (int, optional): The number of responses that will be collected per datapoint. Defaults to 10.
            contexts (list[str], optional): The list of contexts for the comparison. Defaults to None.\n
                If provided has to be the same length as datapoints and will be shown in addition to the instruction. (Therefore will be different for each datapoint)
                Will be match up with the datapoints using the list index.
            media_contexts (list[list[str | UploadedAsset]], optional): The list of image URLs / paths / UploadedAsset references shown for the draw lines (each inner list is the images shown for that datapoint). Defaults to None.\n
                If provided has to be the same length as datapoints and will be shown in addition to the instruction. (Therefore will be different for each datapoint)
                Use a single-element inner list for one image per datapoint, or multiple entries to display several images.
            settings (Sequence[RapidataSetting], optional): The list of settings for the draw lines. Defaults to []. Decides how the tasks should be shown.
            failure_tolerance (float, optional): The fraction of datapoints allowed to fail while still creating the job definition (0.0-1.0). Defaults to None, which uses rapidata_config.upload.failureTolerance (default 0.0 = strict).\n                0.0 means any failed upload aborts creation so no incomplete definition is left behind; the failed datapoints can then be retried into the same dataset via the raised FailedUploadException.retry(). 1.0 creates the definition regardless of failures, as long as at least one datapoint uploads successfully.
            private_metadata (list[dict[str, str]], optional): Key-value string pairs for each datapoint. Defaults to None.\n
                If provided has to be the same length as datapoints.\n
                This will NOT be shown to the labelers but will be included in the result purely for your own reference.
        """
        with tracer.start_as_current_span("JobManager.create_draw_job"):
            from rapidata.rapidata_client.workflow import DrawWorkflow

            datapoints_instances = DatapointsValidator.map_datapoints(
                datapoints=datapoints,
                contexts=contexts,
                media_contexts=media_contexts,
                private_metadata=private_metadata,
            )
            return self._create_general_job_definition(
                name=name,
                workflow=DrawWorkflow(target=instruction),
                datapoints=datapoints_instances,
                responses_per_datapoint=responses_per_datapoint,
                settings=settings,
                failure_tolerance=failure_tolerance,
            )

    def _create_timestamp_job_definition(
        self,
        name: str,
        instruction: str,
        datapoints: list[str] | list[UploadedAsset] | list[str | UploadedAsset],
        responses_per_datapoint: int = 10,
        contexts: list[str] | None = None,
        media_contexts: (
            list[list[str]]
            | list[list[UploadedAsset]]
            | list[list[str | UploadedAsset]]
            | None
        ) = None,
        settings: Sequence[RapidataSetting] | None = None,
        failure_tolerance: float | None = None,
        private_metadata: list[dict[str, str]] | None = None,
    ) -> RapidataJobDefinition:
        """Create a timestamp job definition.

        Warning:
            This job is currently not fully supported and may give unexpected results.

        With this job you can have people mark specific timestamps in a datapoint (video, audio).
        The annotators will be shown a datapoint and will be asked to select a timestamp based on the instruction.

        Args:
            name (str): The name of the job. (Will not be shown to the labeler)
            instruction (str): The instruction for the timestamp task. Will be shown along side each datapoint.
            datapoints (list[str | UploadedAsset]): The list of datapoints for the timestamp - each datapoint will be labeled.
            responses_per_datapoint (int, optional): The number of responses that will be collected per datapoint. Defaults to 10.
            contexts (list[str], optional): The list of contexts for the comparison. Defaults to None.\n
                If provided has to be the same length as datapoints and will be shown in addition to the instruction. (Therefore will be different for each datapoint)
                Will be match up with the datapoints using the list index.
            media_contexts (list[list[str | UploadedAsset]], optional): The list of image URLs / paths / UploadedAsset references shown for the timestamp (each inner list is the images shown for that datapoint). Defaults to None.\n
                If provided has to be the same length as datapoints and will be shown in addition to the instruction. (Therefore will be different for each datapoint)
                Use a single-element inner list for one image per datapoint, or multiple entries to display several images.
            settings (Sequence[RapidataSetting], optional): The list of settings for the timestamp. Defaults to []. Decides how the tasks should be shown.
            failure_tolerance (float, optional): The fraction of datapoints allowed to fail while still creating the job definition (0.0-1.0). Defaults to None, which uses rapidata_config.upload.failureTolerance (default 0.0 = strict).\n                0.0 means any failed upload aborts creation so no incomplete definition is left behind; the failed datapoints can then be retried into the same dataset via the raised FailedUploadException.retry(). 1.0 creates the definition regardless of failures, as long as at least one datapoint uploads successfully.
            private_metadata (list[dict[str, str]], optional): Key-value string pairs for each datapoint. Defaults to None.\n
                If provided has to be the same length as datapoints.\n
                This will NOT be shown to the labelers but will be included in the result purely for your own reference.
        """
        with tracer.start_as_current_span("JobManager.create_timestamp_job"):
            from rapidata.rapidata_client.workflow import TimestampWorkflow

            datapoints_instances = DatapointsValidator.map_datapoints(
                datapoints=datapoints,
                contexts=contexts,
                media_contexts=media_contexts,
                private_metadata=private_metadata,
            )
            return self._create_general_job_definition(
                name=name,
                workflow=TimestampWorkflow(instruction=instruction),
                datapoints=datapoints_instances,
                responses_per_datapoint=responses_per_datapoint,
                settings=settings,
                failure_tolerance=failure_tolerance,
            )

    def get_job_definition_by_id(
        self, job_definition_id: str, revision: int | None = None
    ) -> RapidataJobDefinition:
        """Get a job definition by ID, loaded at one revision.

        Args:
            job_definition_id (str): The ID of the job definition.
            revision (int, optional): The revision to load. Defaults to None, the latest.

        Returns:
            JobDefinition: The JobDefinition instance.
        """
        with tracer.start_as_current_span("JobManager.get_job_definition_by_id"):

            job_definition = (
                self._openapi_service.order.job_api.job_definition_definition_id_get(
                    definition_id=job_definition_id,
                )
            )

            definition = RapidataJobDefinition(
                id=job_definition.definition_id,
                name=job_definition.name,
                openapi_service=self._openapi_service,
            )
            definition.reload(revision)
            return definition

    def find_job_definitions(
        self, name: str = "", amount: int = 10, page: int = 1
    ) -> list[RapidataJobDefinition]:
        """Find your recent jobs given criteria. If nothing is provided, it will return the most recent job definitions.

        Args:
            name (str, optional): The name of the job definition - matching job definition will contain the name. Defaults to "" for any job definition.
            amount (int, optional): The amount of job definitions to return. Defaults to 10.
            page (int, optional): The page of job definitions to return. Defaults to 1.

        Returns:
            list[JobDefinition]: A list of JobDefinition instances.
        """
        with tracer.start_as_current_span("JobManager.find_job_definitions"):
            from rapidata.api_client.models.audience_audience_id_jobs_get_job_id_parameter import (
                AudienceAudienceIdJobsGetJobIdParameter,
            )

            job_definition_page_result = (
                self._openapi_service.order.job_api.job_definitions_get(
                    page=page,
                    page_size=amount,
                    name=AudienceAudienceIdJobsGetJobIdParameter(contains=name),
                    sort=["-created_at"],
                )
            )

            jobs = [
                RapidataJobDefinition(
                    id=job_def.definition_id,
                    name=job_def.name,
                    openapi_service=self._openapi_service,
                )
                for job_def in job_definition_page_result.items
            ]
            return jobs

    def get_job_by_id(self, job_id: str) -> RapidataJob:
        """Get a job by ID.

        Args:
            job_id (str): The ID of the job.

        Returns:
            RapidataJob: The Job instance.
        """
        with tracer.start_as_current_span("JobManager.get_job_by_id"):
            from rapidata.rapidata_client.job.rapidata_job import RapidataJob

            job_response = self._openapi_service.order.job_api.job_job_id_get(
                job_id=job_id,
            )
            return RapidataJob(
                job_id=job_response.job_id,
                name=job_response.name,
                audience_id=job_response.audience_id,
                created_at=job_response.created_at,
                definition_id=job_response.definition_id,
                openapi_service=self._openapi_service,
                pipeline_id=job_response.pipeline_id,
            )

    def find_jobs(
        self, name: str = "", amount: int = 10, page: int = 1
    ) -> list[RapidataJob]:
        """Find your recent jobs given criteria. If nothing is provided, it will return the most recent jobs.

        Args:
            name (str, optional): The name of the job - matching job will contain the name. Defaults to "" for any job.
            amount (int, optional): The amount of jobs to return. Defaults to 10.
            page (int, optional): The page of jobs to return. Defaults to 1.

        Returns:
            list[RapidataJob]: A list of RapidataJob instances.
        """
        with tracer.start_as_current_span("JobManager.find_jobs"):
            from rapidata.api_client.models.audience_audience_id_jobs_get_job_id_parameter import (
                AudienceAudienceIdJobsGetJobIdParameter,
            )
            from rapidata.rapidata_client.job.rapidata_job import RapidataJob

            response = self._openapi_service.order.job_api.jobs_get(
                page=page,
                page_size=amount,
                name=AudienceAudienceIdJobsGetJobIdParameter(contains=name),
                sort=["-created_at"],
            )
            jobs = [
                RapidataJob(
                    job_id=job.job_id,
                    name=job.name,
                    audience_id=job.audience_id,
                    created_at=job.created_at,
                    definition_id=job.job_definition_id,
                    openapi_service=self._openapi_service,
                    pipeline_id=job.pipeline_id,
                )
                for job in response.items
            ]
            return jobs

    def __str__(self) -> str:
        return "JobManager"

    def __repr__(self) -> str:
        return self.__str__()
