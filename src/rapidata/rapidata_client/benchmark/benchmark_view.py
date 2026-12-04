from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence, TYPE_CHECKING, Union

from rapidata.api_client.models.query_benchmark_view_endpoint_input import (
    QueryBenchmarkViewEndpointInput,
)
from rapidata.api_client.models.query_benchmark_view_endpoint_input_benchmark import (
    QueryBenchmarkViewEndpointInputBenchmark,
)
from rapidata.api_client.models.query_benchmark_view_endpoint_input_model_group import (
    QueryBenchmarkViewEndpointInputModelGroup,
)

if TYPE_CHECKING:
    import pandas as pd
    from rapidata.api_client.models.query_benchmark_view_endpoint_output import (
        QueryBenchmarkViewEndpointOutput,
    )
    from rapidata.rapidata_client.benchmark.participant.participant import (
        BenchmarkParticipant,
    )
    from rapidata.rapidata_client.benchmark.rapidata_benchmark import (
        RapidataBenchmark,
    )

    BenchmarkRef = Union[RapidataBenchmark, str]
    ParticipantRef = Union[BenchmarkParticipant, str]


@dataclass(frozen=True)
class BenchmarkViewResult:
    """The standings of several benchmarks combined into one view.

    Attributes:
        standings: One row per model, strongest first: ``name``, ``participant_ids``,
            ``wins``, ``total_matches``, ``score``, and ``benchmarks``, which maps each
            benchmark id to the model's ``{"wins", "total_matches"}`` inside that
            benchmark's own overall standings.
        matrix: Square DataFrame indexed by model name on both axes; cell ``[i, j]``
            holds the weighted wins of model ``i`` over model ``j``.
        models: The mapping used, model name to participant ids. When the query
            passed no ``models``, this is the server's name-based suggestion.
        unmapped_participants: Participants of the listed benchmarks that belong to no
            model and were left out of every score: ``participant_id``,
            ``benchmark_id``, ``name``.
        total_responses: The number of votes behind the view.
    """

    standings: pd.DataFrame
    matrix: pd.DataFrame
    models: dict[str, list[str]]
    unmapped_participants: pd.DataFrame
    total_responses: int


def build_benchmark_view_input(
    benchmarks: Mapping[BenchmarkRef, float] | Sequence[BenchmarkRef],
    models: Mapping[str, Sequence[ParticipantRef]] | None,
    use_weighted_scoring: bool,
) -> QueryBenchmarkViewEndpointInput:
    weights = (
        dict(benchmarks)
        if isinstance(benchmarks, Mapping)
        else {benchmark: 1.0 for benchmark in benchmarks}
    )
    return QueryBenchmarkViewEndpointInput(
        benchmarks=[
            QueryBenchmarkViewEndpointInputBenchmark(
                benchmarkId=_resolve_id(benchmark), weight=float(weight)
            )
            for benchmark, weight in weights.items()
        ],
        models=(
            None
            if models is None
            else [
                QueryBenchmarkViewEndpointInputModelGroup(
                    name=name, participantIds=[_resolve_id(p) for p in participants]
                )
                for name, participants in models.items()
            ]
        ),
        useWeightedScoring=use_weighted_scoring,
    )


def convert_benchmark_view_output(
    output: QueryBenchmarkViewEndpointOutput,
) -> BenchmarkViewResult:
    import pandas as pd

    standings = pd.DataFrame(
        [
            {
                "name": standing.name,
                "participant_ids": list(standing.participant_ids),
                "wins": standing.wins,
                "total_matches": standing.total_matches,
                "score": (
                    round(standing.score, 2) if standing.score is not None else None
                ),
                "benchmarks": {
                    record.benchmark_id: {
                        "wins": record.wins,
                        "total_matches": record.total_matches,
                    }
                    for record in standing.benchmarks
                },
            }
            for standing in output.standings
        ],
        columns=pd.Index(
            [
                "name",
                "participant_ids",
                "wins",
                "total_matches",
                "score",
                "benchmarks",
            ]
        ),
    )
    matrix = pd.DataFrame(
        data=output.matrix.data,
        index=pd.Index(output.matrix.index),
        columns=pd.Index(output.matrix.columns),
    )
    unmapped = pd.DataFrame(
        [
            {
                "participant_id": participant.participant_id,
                "benchmark_id": participant.benchmark_id,
                "name": participant.name,
            }
            for participant in output.unmapped_participants
        ],
        columns=pd.Index(["participant_id", "benchmark_id", "name"]),
    )
    return BenchmarkViewResult(
        standings=standings,
        matrix=matrix,
        models={model.name: list(model.participant_ids) for model in output.models},
        unmapped_participants=unmapped,
        total_responses=output.total_responses,
    )


def _resolve_id(ref: RapidataBenchmark | BenchmarkParticipant | str) -> str:
    return ref if isinstance(ref, str) else ref.id
