from __future__ import annotations

from typing import TYPE_CHECKING, Any
from time import sleep
from rapidata.rapidata_client.config import logger, tracer
from rapidata.rapidata_client.flow.classify_flow_item_result import (
    ClassifyDatapointResult,
    ClassifyFlowItemResult,
)
from rapidata.rapidata_client.flow.flow_item_result import FlowItemResult
from rapidata.rapidata_client.flow.open_flow_item_result import (
    OpenResponse,
    OpenResultRow,
    RapidataRawResults,
)
from rapidata.service.openapi_service import OpenAPIService


if TYPE_CHECKING:
    from rapidata.api_client.models.flow_item_state import FlowItemState
    from rapidata.api_client.models.get_flow_item_by_id_endpoint_output import (
        GetFlowItemByIdEndpointOutput,
    )
    from rapidata.rapidata_client.flow._flow_type import FlowType
    import pandas as pd


_RAW_RESULTS_PAGE_SIZE = 100


class RapidataFlowItem:
    def __init__(
        self,
        id: str,
        flow_id: str,
        openapi_service: OpenAPIService,
        flow_type: FlowType = "ranking",
    ):
        self.id = id
        self.flow_id = flow_id
        self._openapi_service = openapi_service
        self._flow_type: FlowType = flow_type
        self._response_count: float | int | None = None

    def get_response_count(self) -> float | int:
        """Get the total number of responses for this flow item.

        For ranking flow items the count is derived from the win/loss matrix by
        summing all entries, which triggers :meth:`get_win_loss_matrix`. For
        classify flow items it is read from the results via :meth:`get_results`.
        Either way this waits for the flow item to finish.

        Returns:
            float | int: The total number of responses collected.
        """
        with tracer.start_as_current_span("RapidataFlowItem.get_response_count"):
            if self._response_count is None:
                if self._flow_type == "ranking":
                    self.get_win_loss_matrix()
                else:
                    self.get_results()
            assert self._response_count is not None
            return self._response_count

    def get_status(self) -> FlowItemState:
        """Get the current state of this flow item.

        Returns:
            FlowItemState: The current state (Pending, Running, Completed, Failed, Stopping, Stopped, or Incomplete).
        """
        with tracer.start_as_current_span("RapidataFlowItem.get_status"):
            logger.debug("Getting status for flow item '%s'", self.id)
            details = self._get_details()
            return details.state

    def get_results(self) -> FlowItemResult | ClassifyFlowItemResult:
        """Get the results of this flow item from the API.

        Waits until the flow item has reached a terminal state.

        Returns:
            FlowItemResult: For ranking flow items, a mapping of asset identifier to elo score
                and the total number of votes.
            ClassifyFlowItemResult: For classify flow items, the majority category, response
                distribution and response count per asset identifier, and the total number of responses.
        """
        with tracer.start_as_current_span("RapidataFlowItem.get_results"):
            from rapidata.api_client.models.flow_item_state import FlowItemState

            logger.debug("Getting results for flow item '%s'", self.id)
            self._wait_for_state(
                target_states=[
                    FlowItemState.COMPLETED,
                    FlowItemState.FAILED,
                    FlowItemState.STOPPED,
                    FlowItemState.INCOMPLETE,
                ],
                check_interval=1,
                status_message="Flow item '%s' is in state %s, waiting for completion...",
            )

            if self._flow_type == "ranking":
                return self._get_ranking_results()
            return self._get_classify_results()

    def get_raw_results(self) -> RapidataRawResults:
        """Get every response of this flow item, one row per rapid, with each answer as submitted.

        Waits until the flow item has reached a terminal state. Works for classify, Open and
        ranking flow items. Each answer is the stored result JSON: for an Open rapid, what the
        bundle submitted.

        Returns:
            RapidataRawResults: One row per rapid with its inputs and every response;
                export with ``to_pandas()``, ``to_json()`` or ``to_csv()``.
        """
        with tracer.start_as_current_span("RapidataFlowItem.get_raw_results"):
            from rapidata.api_client.models.flow_item_state import FlowItemState

            logger.debug("Getting raw results for flow item '%s'", self.id)
            self._wait_for_state(
                target_states=[
                    FlowItemState.COMPLETED,
                    FlowItemState.FAILED,
                    FlowItemState.STOPPED,
                    FlowItemState.INCOMPLETE,
                ],
                check_interval=1,
                status_message="Flow item '%s' is in state %s, waiting for completion...",
            )

            rows = RapidataRawResults()
            page = 1
            while True:
                result = self._openapi_service.flow.flow_item_api.flow_item_flow_item_id_raw_results_get(
                    flow_item_id=self.id,
                    page=page,
                    page_size=_RAW_RESULTS_PAGE_SIZE,
                )
                rows.extend(
                    OpenResultRow(
                        identifier=(
                            row.identifier
                            if isinstance(row.identifier, list)
                            else str(row.identifier)
                        ),
                        private_metadata=row.private_metadata,
                        inputs=row.inputs,
                        responses=[
                            OpenResponse(
                                user_id=response.user_id,
                                user_score=response.user_score,
                                answer=response.answer,
                            )
                            for response in row.responses
                        ],
                    )
                    for row in result.items
                )
                if result.total_pages is None or page >= result.total_pages:
                    return rows
                page += 1

    def _get_ranking_results(self) -> FlowItemResult:
        results = self._openapi_service.flow.ranking_flow_item_api.flow_ranking_item_flow_item_id_results_get(
            flow_item_id=self.id,
        )

        datapoints = {
            self._extract_asset_key(dp): dp.get("elo", 0)
            for dp in (datapoint.to_dict() for datapoint in results.datapoints)
        }

        return FlowItemResult(
            datapoints=datapoints,
            total_votes=results.total_votes,
        )

    def _get_classify_results(self) -> ClassifyFlowItemResult:
        from rapidata.api_client.models.i_flow_rapid_blueprint_classify_blueprint import (
            IFlowRapidBlueprintClassifyBlueprint,
        )
        from rapidata.api_client.models.i_flow_rapid_blueprint_open_blueprint import (
            IFlowRapidBlueprintOpenBlueprint,
        )
        from rapidata.api_client.models.i_flow_simple_flow import IFlowSimpleFlow

        # The backend's distribution omits categories nobody chose; fill them
        # in client-side until it returns the full blueprint itself.
        flow_response = self._openapi_service.flow.flow_api.flow_flow_id_get(
            flow_id=self.flow_id,
        )
        blueprint = (
            flow_response.blueprint.actual_instance
            if isinstance(flow_response, IFlowSimpleFlow)
            else None
        )
        if isinstance(blueprint, IFlowRapidBlueprintOpenBlueprint):
            raise ValueError(
                "Open flow items have no aggregated results; use get_raw_results()."
            )
        category_values = (
            [category.value for category in blueprint.categories]
            if isinstance(blueprint, IFlowRapidBlueprintClassifyBlueprint)
            else []
        )

        results = self._openapi_service.flow.simple_flow_item_api.flow_simple_item_flow_item_id_results_get(
            flow_item_id=self.id,
        )

        datapoints = {}
        for dp in (datapoint.to_dict() for datapoint in results.datapoints):
            counts = {
                entry["value"]: entry["count"] for entry in dp.get("distribution", [])
            }
            distribution = {value: counts.pop(value, 0) for value in category_values}
            distribution.update(counts)
            datapoints[self._extract_asset_key(dp)] = ClassifyDatapointResult(
                majority_value=dp.get("majorityValue"),
                distribution=distribution,
                response_count=dp.get("responseCount", 0),
            )
        self._response_count = results.total_responses

        return ClassifyFlowItemResult(
            datapoints=datapoints,
            total_responses=results.total_responses,
        )

    def get_win_loss_matrix(self) -> pd.DataFrame:
        """Get the win/loss matrix of this ranking flow item from the API.

        The win/loss matrix shows pairwise comparison counts where ``data[i][j]`` is
        the number of times row ``i`` was preferred over column ``j``.

        Returns:
            pd.DataFrame: A DataFrame where rows and columns are asset identifiers,
                and values are win/loss counts.

        Raises:
            ValueError: If this is a classify flow item.
        """
        with tracer.start_as_current_span("RapidataFlowItem.get_win_loss_matrix"):
            import pandas as pd
            from rapidata.api_client.models.flow_item_state import FlowItemState

            if self._flow_type != "ranking":
                raise ValueError(
                    "The win/loss matrix is only available for ranking flow items."
                )

            logger.debug("Getting win/loss matrix for flow item '%s'", self.id)
            self._wait_for_state(
                target_states=[
                    FlowItemState.COMPLETED,
                    FlowItemState.FAILED,
                    FlowItemState.STOPPED,
                    FlowItemState.INCOMPLETE,
                ],
                check_interval=1,
                status_message="Flow item '%s' is in state %s, waiting for completion...",
            )

            result = self._openapi_service.flow.ranking_flow_item_api.flow_ranking_item_flow_item_id_vote_matrix_get(
                flow_item_id=self.id,
            )
            self._response_count = sum(sum(row) for row in result.data)

            return pd.DataFrame(
                data=result.data,
                index=pd.Index(result.index),
                columns=pd.Index(result.columns),
            )

    @staticmethod
    def _extract_asset_key(datapoint: dict[str, Any]) -> str:
        """Extract a human-readable key from a datapoint dict.

        Uses the source URL if available, otherwise the original filename,
        falling back to the asset identifier or datapoint id.
        """
        asset = datapoint.get("asset", {})
        metadata = asset.get("metadata", {})

        source_url = metadata.get("sourceUrl", {}).get("url")
        original_filename = metadata.get("originalFilename", {}).get("originalFilename")

        return (
            source_url
            or original_filename
            or asset.get(
                "identifier",
                datapoint.get("id", datapoint.get("datapointId", "unknown")),
            )
        )

    def _wait_for_state(
        self,
        target_states: list[FlowItemState],
        check_interval: float = 1,
        status_message: str | None = None,
    ) -> str:
        """
        Wait until the flow item reaches one of the target states.

        Args:
            target_states: List of states to wait for
            check_interval: How often to check the state in seconds
            status_message: Optional message to display while waiting

        Returns:
            The final state reached
        """
        while (current_state := self.get_status()) not in target_states:
            if status_message:
                logger.debug(status_message, self, current_state)
            sleep(check_interval)

        return current_state

    def _get_details(self) -> GetFlowItemByIdEndpointOutput:
        """Fetch the full details of this flow item from the API."""
        return self._openapi_service.flow.ranking_flow_item_api.flow_ranking_item_flow_item_id_get(
            flow_item_id=self.id,
        )

    def __str__(self) -> str:
        return f"FlowItem(id={self.id})"

    def __repr__(self) -> str:
        return self.__str__()
