from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence, TYPE_CHECKING, TypedDict, Union

from rapidata.api_client.models.query_benchmark_view_endpoint_input import (
    QueryBenchmarkViewEndpointInput,
)
from rapidata.api_client.models.query_benchmark_view_endpoint_input_leaderboard import (
    QueryBenchmarkViewEndpointInputLeaderboard,
)
from rapidata.api_client.models.query_benchmark_view_endpoint_input_model_group import (
    QueryBenchmarkViewEndpointInputModelGroup,
)
from rapidata.api_client.models.query_benchmark_view_endpoint_input_benchmark import (
    QueryBenchmarkViewEndpointInputBenchmark,
)

if TYPE_CHECKING:
    import pandas as pd
    from rapidata.api_client.models.query_benchmark_view_endpoint_output import (
        QueryBenchmarkViewEndpointOutput,
    )
    from rapidata.rapidata_client.benchmark.leaderboard.rapidata_leaderboard import (
        RapidataLeaderboard,
    )
    from rapidata.rapidata_client.benchmark.participant.participant import (
        BenchmarkParticipant,
    )
    from rapidata.rapidata_client.benchmark.rapidata_benchmark import (
        RapidataBenchmark,
    )

    BenchmarkRef = Union[RapidataBenchmark, str]
    ParticipantRef = Union[BenchmarkParticipant, str]


class BenchmarkViewLeaderboard(TypedDict):
    weight: float
    leaderboard_ids: list[str]


@dataclass(frozen=True)
class BenchmarkViewResult:
    """Several benchmarks scored as one virtual benchmark.

    Attributes:
        standings: One row per model, strongest first: ``name``, ``participant_ids``,
            ``wins``, ``total_matches``, ``score``, one score column per leaderboard
            (named after it, or ``leaderboard: <name>`` when that name is one of
            these columns), and ``benchmarks``, which maps each benchmark id to
            the model's ``{"wins", "total_matches"}`` in that benchmark.
        matrix: Square DataFrame indexed by model name on both axes; cell ``[i, j]``
            holds the weighted wins of model ``i`` over model ``j``.
        benchmarks: ``benchmark_id``, ``weight``, ``total_responses``; a benchmark with 0
            responses did not count.
        leaderboards: The view's leaderboards, name to ``{"weight", "leaderboard_ids"}``.
        models: The models used, name to participant ids.
        unmapped_participants: Participants in no model, left out of every score:
            ``participant_id``, ``benchmark_id``, ``name``.
        unmapped_leaderboards: The benchmarks' leaderboards in no view leaderboard, left out of
            every score: ``leaderboard_id``, ``benchmark_id``, ``name``.
        total_responses: The number of votes behind the view.
    """

    standings: pd.DataFrame
    matrix: pd.DataFrame
    benchmarks: pd.DataFrame
    leaderboards: dict[str, BenchmarkViewLeaderboard]
    models: dict[str, list[str]]
    unmapped_participants: pd.DataFrame
    unmapped_leaderboards: pd.DataFrame
    total_responses: int


def build_benchmark_view_input(
    benchmarks: Mapping[BenchmarkRef, float] | Sequence[BenchmarkRef],
    leaderboards: Mapping[str, Mapping[str, Any]] | None,
    models: Mapping[str, Sequence[ParticipantRef]] | None,
    use_weighted_scoring: bool,
) -> QueryBenchmarkViewEndpointInput:
    if isinstance(benchmarks, str):
        benchmarks = [benchmarks]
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
        leaderboards=(
            None
            if not leaderboards
            else [
                QueryBenchmarkViewEndpointInputLeaderboard(
                    name=name,
                    weight=float(spec.get("weight", 1.0)),
                    leaderboardIds=[
                        _resolve_id(lb)
                        for lb in _wrap_single_ref(spec["leaderboard_ids"])
                    ],
                )
                for name, spec in leaderboards.items()
            ]
        ),
        models=(
            None
            if not models
            else [
                QueryBenchmarkViewEndpointInputModelGroup(
                    name=name,
                    participantIds=[
                        _resolve_id(p) for p in _wrap_single_ref(participants)
                    ],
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

    leaderboard_columns = [
        _label_leaderboard_column(board.name) for board in output.leaderboards
    ]
    standings = pd.DataFrame(
        [
            {
                "name": standing.name,
                "participant_ids": list(standing.participant_ids),
                "wins": standing.wins,
                "total_matches": standing.total_matches,
                "score": _round_score(standing.score),
                **{
                    _label_leaderboard_column(board.name): _round_score(board.score)
                    for board in standing.leaderboards
                },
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
            ["name", "participant_ids", "wins", "total_matches", "score"]
            + leaderboard_columns
            + ["benchmarks"]
        ),
    )
    return BenchmarkViewResult(
        standings=standings,
        matrix=pd.DataFrame(
            data=output.matrix.data,
            index=pd.Index(output.matrix.index),
            columns=pd.Index(output.matrix.columns),
        ),
        benchmarks=pd.DataFrame(
            [
                {
                    "benchmark_id": benchmark.benchmark_id,
                    "weight": benchmark.weight,
                    "total_responses": benchmark.total_responses,
                }
                for benchmark in output.benchmarks
            ],
            columns=pd.Index(["benchmark_id", "weight", "total_responses"]),
        ),
        leaderboards={
            board.name: BenchmarkViewLeaderboard(
                weight=board.weight,
                leaderboard_ids=list(board.leaderboard_ids),
            )
            for board in output.leaderboards
        },
        models={model.name: list(model.participant_ids) for model in output.models},
        unmapped_participants=pd.DataFrame(
            [
                {
                    "participant_id": participant.participant_id,
                    "benchmark_id": participant.benchmark_id,
                    "name": participant.name,
                }
                for participant in output.unmapped_participants
            ],
            columns=pd.Index(["participant_id", "benchmark_id", "name"]),
        ),
        unmapped_leaderboards=pd.DataFrame(
            [
                {
                    "leaderboard_id": leaderboard.leaderboard_id,
                    "benchmark_id": leaderboard.benchmark_id,
                    "name": leaderboard.name,
                }
                for leaderboard in output.unmapped_leaderboards
            ],
            columns=pd.Index(["leaderboard_id", "benchmark_id", "name"]),
        ),
        total_responses=output.total_responses,
    )


_FIXED_STANDINGS_COLUMNS = frozenset(
    {"name", "participant_ids", "wins", "total_matches", "score", "benchmarks"}
)


def _label_leaderboard_column(name: str) -> str:
    return f"leaderboard: {name}" if name in _FIXED_STANDINGS_COLUMNS else name


def _round_score(score: float | None) -> float | None:
    return round(score, 2) if score is not None else None


def _wrap_single_ref(refs: Sequence[Any] | Any) -> Sequence[Any]:
    return [refs] if isinstance(refs, str) else refs


def _resolve_id(
    ref: RapidataBenchmark | RapidataLeaderboard | BenchmarkParticipant | str,
) -> str:
    return ref if isinstance(ref, str) else ref.id
