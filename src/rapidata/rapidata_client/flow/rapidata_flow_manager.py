from __future__ import annotations

from typing import TYPE_CHECKING, Sequence

from rapidata.rapidata_client.config import logger, tracer
from rapidata.rapidata_client.flow._flow_type import flow_type_from_api
from rapidata.rapidata_client.flow.rapidata_ranking_flow import RapidataRankingFlow
from rapidata.rapidata_client.flow.rapidata_classify_flow import RapidataClassifyFlow
from rapidata.rapidata_client.flow.rapidata_open_flow import RapidataOpenFlow
from rapidata.service.openapi_service import OpenAPIService
from rapidata.rapidata_client.settings._rapidata_setting import RapidataSetting

if TYPE_CHECKING:
    from rapidata.api_client.models.i_flow_rapid_blueprint import IFlowRapidBlueprint
    from rapidata.rapidata_client.flow.open_inputs import OpenInput, OpenPick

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
        instruction: str | None = None,
        max_response_threshold: int = 100,
        min_response_threshold: int | None = None,
        validation_set_id: str | None = None,
        settings: Sequence[RapidataSetting] | None = None,
        drain_duration: int | None = None,
        serve_timeout: int | None = None,
        open_bundle: str | None = None,
        open_inputs: dict[str, OpenInput] | None = None,
        pick: OpenPick | None = None,
    ) -> RapidataRankingFlow:
        """Create a new ranking flow.

        With ``open_bundle`` (path to the bundle's HTML file), annotators see each pair in that
        Open bundle, fed ``open_inputs``, and ``pick`` reads the vote from their answer; the
        ``instruction`` is then optional. Bundle segments: ``"pair"``, ``"a"``, ``"b"``,
        ``"context"`` and ``"context_asset"``.
        """
        if min_response_threshold is None:
            min_response_threshold = max_response_threshold
        if instruction is None and open_bundle is None:
            raise ValueError("A ranking flow needs an instruction or an open_bundle.")
        if (open_bundle is None) != (pick is None):
            raise ValueError("open_bundle and pick must be given together.")
        if open_inputs is not None and open_bundle is None:
            raise ValueError("open_inputs needs an open_bundle.")

        with tracer.start_as_current_span("RapidataFlowManager.create_ranking_flow"):
            from rapidata.api_client.models.create_flow_endpoint_input import (
                CreateFlowEndpointInput,
            )

            logger.debug("Creating ranking flow: %s", name)

            open_rapid = None
            if open_bundle is not None and pick is not None:
                from rapidata.api_client.models.open_outcome_rule import (
                    OpenOutcomeRule,
                )
                from rapidata.api_client.models.open_ranking_rapid import (
                    OpenRankingRapid,
                )
                from rapidata.rapidata_client.datapoints._asset_uploader import (
                    AssetUploader,
                )
                from rapidata.rapidata_client.flow.open_inputs import map_open_inputs

                open_rapid = OpenRankingRapid(
                    bundleFileName=AssetUploader(self._openapi_service).upload_asset(
                        open_bundle
                    ),
                    inputs=map_open_inputs(open_inputs or {}),
                    outcome=OpenOutcomeRule(path=pick.path, a=pick.a, b=pick.b),
                )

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
                    openRapid=open_rapid,
                ),
            )

            logger.debug("Flow created with id: %s", response.flow_id)

            return RapidataRankingFlow(
                id=response.flow_id,
                name=name,
                openapi_service=self._openapi_service,
                open_segments=(
                    frozenset(
                        segment
                        for value in (open_inputs or {}).values()
                        if (segment := getattr(value, "segment", None)) is not None
                    )
                    if open_bundle is not None
                    else frozenset()
                ),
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
        """Create a new classify flow."""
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

        with tracer.start_as_current_span("RapidataFlowManager.create_classify_flow"):
            from rapidata.api_client.models.classify_blueprint_category import (
                ClassifyBlueprintCategory,
            )
            from rapidata.api_client.models.i_flow_rapid_blueprint import (
                IFlowRapidBlueprint,
            )
            from rapidata.api_client.models.i_flow_rapid_blueprint_classify_blueprint import (
                IFlowRapidBlueprintClassifyBlueprint,
            )

            logger.debug("Creating classify flow: %s", name)

            flow_id = self._post_simple_flow(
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
                max_responses_per_datapoint=max_responses_per_datapoint,
                min_responses_per_datapoint=min_responses_per_datapoint,
                validation_set_id=validation_set_id,
                settings=settings,
                drain_duration=drain_duration,
                serve_timeout=serve_timeout,
            )
            return RapidataClassifyFlow(
                id=flow_id, name=name, openapi_service=self._openapi_service
            )

    def create_open_flow(
        self,
        name: str,
        bundle: str,
        inputs: dict[str, OpenInput],
        max_responses_per_datapoint: int = 15,
        min_responses_per_datapoint: int = 10,
        validation_set_id: str | None = None,
        settings: Sequence[RapidataSetting] | None = None,
        drain_duration: int | None = None,
        serve_timeout: int | None = None,
    ) -> RapidataOpenFlow:
        """Create a flow that shows each datapoint in an Open bundle.

        Args:
            bundle: Path to the bundle's HTML file.
            inputs: One input per input the bundle's manifest declares, keyed by its name.
                Datapoint segments are ``"asset"``, ``"context"`` and ``"context_asset"``.
        """
        with tracer.start_as_current_span("RapidataFlowManager.create_open_flow"):
            from rapidata.api_client.models.i_flow_rapid_blueprint import (
                IFlowRapidBlueprint,
            )
            from rapidata.api_client.models.i_flow_rapid_blueprint_open_blueprint import (
                IFlowRapidBlueprintOpenBlueprint,
            )
            from rapidata.rapidata_client.datapoints._asset_uploader import (
                AssetUploader,
            )
            from rapidata.rapidata_client.flow.open_inputs import map_open_inputs

            logger.debug("Creating open flow: %s", name)

            flow_id = self._post_simple_flow(
                name=name,
                blueprint=IFlowRapidBlueprint(
                    IFlowRapidBlueprintOpenBlueprint(
                        _t="OpenBlueprint",
                        bundleFileName=AssetUploader(
                            self._openapi_service
                        ).upload_asset(bundle),
                        inputs=map_open_inputs(inputs),
                    )
                ),
                max_responses_per_datapoint=max_responses_per_datapoint,
                min_responses_per_datapoint=min_responses_per_datapoint,
                validation_set_id=validation_set_id,
                settings=settings,
                drain_duration=drain_duration,
                serve_timeout=serve_timeout,
            )
            return RapidataOpenFlow(
                id=flow_id, name=name, openapi_service=self._openapi_service
            )

    def _post_simple_flow(
        self,
        name: str,
        blueprint: IFlowRapidBlueprint,
        max_responses_per_datapoint: int,
        min_responses_per_datapoint: int,
        validation_set_id: str | None,
        settings: Sequence[RapidataSetting] | None,
        drain_duration: int | None,
        serve_timeout: int | None,
    ) -> str:
        from rapidata.api_client.models.create_simple_flow_endpoint_input import (
            CreateSimpleFlowEndpointInput,
        )

        if min_responses_per_datapoint < 1:
            raise ValueError("Min responses per datapoint must be at least 1.")
        if max_responses_per_datapoint < min_responses_per_datapoint:
            raise ValueError(
                "Max responses per datapoint must be at least min responses per datapoint."
            )

        response = self._openapi_service.flow.simple_flow_api.flow_simple_post(
            create_simple_flow_endpoint_input=CreateSimpleFlowEndpointInput(
                name=name,
                blueprint=blueprint,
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
        return response.flow_id

    def get_flow_by_id(
        self, flow_id: str
    ) -> RapidataRankingFlow | RapidataClassifyFlow | RapidataOpenFlow:
        """Get a flow by its ID."""
        with tracer.start_as_current_span("RapidataFlowManager.get_flow_by_id"):
            logger.debug("Getting flow by id: %s", flow_id)

            response = self._openapi_service.flow.flow_api.flow_flow_id_get(
                flow_id=flow_id,
            )

            flow = response.to_dict()
            if not isinstance(flow, dict):
                raise ValueError(f"Flow '{flow_id}' returned no flow details.")

            if flow_type_from_api(flow["_t"]) == "ranking":
                open_rapid = flow.get("openRapid")
                return RapidataRankingFlow(
                    id=flow["id"],
                    name=flow["name"],
                    openapi_service=self._openapi_service,
                    open_segments=frozenset(
                        binding["segment"]
                        for binding in (open_rapid or {}).get("inputs", {}).values()
                        if binding.get("segment")
                    ),
                )

            flow_class: type[RapidataClassifyFlow | RapidataOpenFlow] = (
                RapidataClassifyFlow
            )
            if (flow.get("blueprint") or {}).get("_t") == "OpenBlueprint":
                flow_class = RapidataOpenFlow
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
