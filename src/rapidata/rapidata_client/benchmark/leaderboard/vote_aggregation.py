from enum import Enum

from rapidata.api_client.models.vote_aggregation import (
    VoteAggregation as VoteAggregationModel,
)


class VoteAggregation(Enum):
    """VoteAggregation Enum

    How the individual annotator responses on a single matchup (one comparison of
    two models on one prompt) are aggregated into that matchup's result.

    Attributes:
        MAJORITY_VOTE (VoteAggregation): Collapses each matchup to a single win for
            the side the majority of responses picked, splitting ties 0.5/0.5.
        ALL_VOTES (VoteAggregation): Counts every individual response as its own
            matchup.
        EXPECTED_MAJORITY (VoteAggregation): Pools the responses a matchup collected
            across runs into matches of 5 responses by default, each won by the
            expected majority.
    """

    MAJORITY_VOTE = VoteAggregationModel.MAJORITYVOTE
    ALL_VOTES = VoteAggregationModel.ALLVOTES
    EXPECTED_MAJORITY = VoteAggregationModel.EXPECTEDMAJORITY

    def _to_backend_model(self) -> VoteAggregationModel:
        return VoteAggregationModel(self.value)

    @classmethod
    def _from_backend_model(cls, model: VoteAggregationModel) -> "VoteAggregation":
        return cls(model)
