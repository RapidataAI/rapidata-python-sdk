from __future__ import annotations

from typing import Sequence

from rapidata.rapidata_client.config import logger, tracer
from rapidata.rapidata_client.flow._flow_type import flow_type_from_api
from rapidata.rapidata_client.flow.rapidata_ranking_flow import RapidataRankingFlow
from rapidata.rapidata_client.flow.rapidata_classify_flow import RapidataClassifyFlow
from rapidata.service.openapi_service import OpenAPIService
from rapidata.rapidata_client.settings._rapidata_setting import RapidataSetting

PREHEAT_NOT_ENABLED = (
    "Preheating is not enabled for your organization. Flows work without it: leave "
    "client.flow.preheat() out, or contact Rapidata (info@rapidata.ai) to enable it."
)


class RapidataFlowManager:
    """Handles everything regarding flows from creation to retrieval."""

    def __init__(self, openapi_service: OpenAPIService):
        self._openapi_service = openapi_service

    def create_ranking_flow(
        self,
        name: str,
        instruction: str,
        max_response_threshold: int = 100,
        min_response_threshold: int | None = None,
        validation_set_id: str | None = None,
        settings: Sequence[RapidataSetting] | None = None,
        drain_duration: int | None = None,
        serve_timeout: int | None = None,
    ) -> RapidataRankingFlow:
        """Create a new ranking flow.

        Args:
            name (str): The name of the flow. (Will not be shown to the labeler)
            instruction (str): The question shown to labelers for each comparison.
            max_response_threshold (int, optional): The target number of responses per batch; a batch stops being served once it has them. Defaults to 100.
            min_response_threshold (int, optional): The fewest responses you accept. A batch whose ``time_to_live`` ends with fewer is ``Incomplete``, otherwise ``Completed``. Defaults to ``max_response_threshold``.
            validation_set_id (str, optional): The id of a validation set whose tasks check labeler quality. Defaults to None.
            settings (Sequence[RapidataSetting], optional): The settings that decide how the tasks are shown. Defaults to None.
            drain_duration (int, optional): Seconds before the end of a batch's ``time_to_live`` at which it stops being served to new labelers. Defaults to None, which follows ``serve_timeout``.
            serve_timeout (int, optional): Seconds a labeler has to submit an answer after loading a task. Defaults to None, which uses the server default.

        Returns:
            RapidataRankingFlow: The created flow.
        """
        if min_response_threshold is None:
            min_response_threshold = max_response_threshold

        with tracer.start_as_current_span("RapidataFlowManager.create_ranking_flow"):
            from rapidata.api_client.models.create_flow_endpoint_input import (
                CreateFlowEndpointInput,
            )

            logger.debug("Creating ranking flow: %s", name)

            response = self._openapi_service.flow.ranking_flow_api.flow_ranking_post(
                create_flow_endpoint_input=CreateFlowEndpointInput(
                    name=name,
                    criteria=instruction,
                    validationSetId=validation_set_id,
                    minResponses=min_response_threshold,
                    maxResponses=max_response_threshold,
                    featureFlags=(
                        [setting._to_feature_flag() for setting in settings]
                        if settings
                        else None
                    ),
                    drainDurationSeconds=drain_duration,
                    serveTimeoutSeconds=serve_timeout,
                ),
            )

            logger.debug("Flow created with id: %s", response.flow_id)

            return RapidataRankingFlow(
                id=response.flow_id,
                name=name,
                openapi_service=self._openapi_service,
            )

    def create_classify_flow(
        self,
        name: str,
        instruction: str,
        categories: list[str] | list[tuple[str, str]],
        max_responses_per_datapoint: int = 15,
        min_responses_per_datapoint: int = 10,
        validation_set_id: str | None = None,
        settings: Sequence[RapidataSetting] | None = None,
        drain_duration: int | None = None,
        serve_timeout: int | None = None,
    ) -> RapidataClassifyFlow:
        """Create a new classify flow.

        Args:
            name (str): The name of the flow. (Will not be shown to the labeler)
            instruction (str): The question shown to labelers for every datapoint.
            categories (list[str] | list[tuple[str, str]]): Between 2 and 8 answer options, shared by every batch of the flow. A string is both the label and the value of an option; a ``(label, value)`` tuple sets them apart.
            max_responses_per_datapoint (int, optional): The number of accepted responses that closes a datapoint. Defaults to 15.
            min_responses_per_datapoint (int, optional): The minimum average responses per datapoint you accept. A batch whose ``time_to_live`` ends below it is ``Incomplete``, otherwise ``Completed``. Defaults to 10.
            validation_set_id (str, optional): The id of a validation set whose tasks check labeler quality. Defaults to None.
            settings (Sequence[RapidataSetting], optional): The settings that decide how the tasks are shown. Defaults to None.
            drain_duration (int, optional): Seconds before the end of a batch's ``time_to_live`` at which it stops being served to new labelers. Defaults to None, which follows ``serve_timeout``.
            serve_timeout (int, optional): Seconds a labeler has to submit an answer after loading a task. Defaults to None, which uses the server default.

        Returns:
            RapidataClassifyFlow: The created flow.

        Raises:
            ValueError: If the categories or the response counts are out of range.
        """
        category_pairs: list[tuple[str, str]] = [
            (
                (category, category)
                if isinstance(category, str)
                else (category[0], category[1])
            )
            for category in categories
        ]
        if not 2 <= len(category_pairs) <= 8:
            raise ValueError("Categories must contain between 2 and 8 entries.")
        values = [value for _, value in category_pairs]
        if len(set(values)) != len(values):
            raise ValueError("Category values must be unique.")
        if min_responses_per_datapoint < 1:
            raise ValueError("Min responses per datapoint must be at least 1.")
        if max_responses_per_datapoint < min_responses_per_datapoint:
            raise ValueError(
                "Max responses per datapoint must be at least min responses per datapoint."
            )

        with tracer.start_as_current_span("RapidataFlowManager.create_classify_flow"):
            from rapidata.api_client.models.classify_blueprint_category import (
                ClassifyBlueprintCategory,
            )
            from rapidata.api_client.models.create_simple_flow_endpoint_input import (
                CreateSimpleFlowEndpointInput,
            )
            from rapidata.api_client.models.i_flow_rapid_blueprint import (
                IFlowRapidBlueprint,
            )
            from rapidata.api_client.models.i_flow_rapid_blueprint_classify_blueprint import (
                IFlowRapidBlueprintClassifyBlueprint,
            )

            logger.debug("Creating classify flow: %s", name)

            response = self._openapi_service.flow.simple_flow_api.flow_simple_post(
                create_simple_flow_endpoint_input=CreateSimpleFlowEndpointInput(
                    name=name,
                    blueprint=IFlowRapidBlueprint(
                        IFlowRapidBlueprintClassifyBlueprint(
                            _t="ClassifyBlueprint",
                            title=instruction,
                            categories=[
                                ClassifyBlueprintCategory(label=label, value=value)
                                for label, value in category_pairs
                            ],
                        )
                    ),
                    maxResponses=max_responses_per_datapoint,
                    minResponses=min_responses_per_datapoint,
                    validationSetId=validation_set_id,
                    featureFlags=(
                        [setting._to_feature_flag() for setting in settings]
                        if settings
                        else None
                    ),
                    drainDurationSeconds=drain_duration,
                    serveTimeoutSeconds=serve_timeout,
                ),
            )

            logger.debug("Flow created with id: %s", response.flow_id)

            return RapidataClassifyFlow(
                id=response.flow_id,
                name=name,
                openapi_service=self._openapi_service,
            )

    def get_flow_by_id(
        self, flow_id: str
    ) -> RapidataRankingFlow | RapidataClassifyFlow:
        """Get a flow by its ID."""
        with tracer.start_as_current_span("RapidataFlowManager.get_flow_by_id"):
            logger.debug("Getting flow by id: %s", flow_id)

            response = self._openapi_service.flow.flow_api.flow_flow_id_get(
                flow_id=flow_id,
            )

            flow = response.to_dict()
            if not isinstance(flow, dict):
                raise ValueError(f"Flow '{flow_id}' returned no flow details.")

            flow_class = (
                RapidataRankingFlow
                if flow_type_from_api(flow["_t"]) == "ranking"
                else RapidataClassifyFlow
            )
            return flow_class(
                id=flow["id"],
                name=flow["name"],
                openapi_service=self._openapi_service,
            )

    def find_flows(
        self, name: str = "", amount: int = 10, page: int = 1
    ) -> list[RapidataRankingFlow | RapidataClassifyFlow]:
        """Find your recent flows."""
        with tracer.start_as_current_span("RapidataFlowManager.find_flows"):
            from rapidata.api_client.models.audience_audience_id_jobs_get_job_id_parameter import (
                AudienceAudienceIdJobsGetJobIdParameter,
            )

            logger.debug("Finding flows, amount: %s", amount)

            response = self._openapi_service.flow.flow_api.flow_get(
                page=page,
                page_size=amount,
                sort=["-created_at"],
                name=AudienceAudienceIdJobsGetJobIdParameter(contains=name),
            )

            return [
                (
                    RapidataRankingFlow
                    if flow_type_from_api(flow.type.value) == "ranking"
                    else RapidataClassifyFlow
                )(
                    id=flow.id,
                    name=flow.name,
                    openapi_service=self._openapi_service,
                )
                for flow in response.items
            ]

    def preheat(self) -> None:
        """Preheat the boost system to reduce latency for upcoming flow items.

        Enabled per organization. Flows work without it.

        Raises:
            RapidataError: With status 403 when preheating is not enabled for your organization.
        """
        with tracer.start_as_current_span("RapidataFlowManager.preheat"):
            from rapidata.rapidata_client.api.rapidata_api_client import (
                suppress_rapidata_error_logging,
            )
            from rapidata.rapidata_client.exceptions.rapidata_error import (
                RapidataError,
            )

            logger.debug("Preheating boost")
            try:
                with suppress_rapidata_error_logging():
                    self._openapi_service.campaign.campaign_api.campaign_boost_preheat_post()
            except RapidataError as e:
                if e.status_code != 403:
                    raise
                raise RapidataError(
                    status_code=403,
                    message=PREHEAT_NOT_ENABLED,
                    original_exception=e,
                    trace_id=e.trace_id,
                ) from e

    def __str__(self) -> str:
        return "RapidataFlowManager"

    def __repr__(self) -> str:
        return self.__str__()
