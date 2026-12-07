from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence, TYPE_CHECKING, Union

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
    LeaderboardRef = Union[RapidataLeaderboard, str]
    ParticipantRef = Union[BenchmarkParticipant, str]


@dataclass(frozen=True)
class BenchmarkViewBenchmark:
    """One benchmark included in a benchmark view, with its relative weight."""

    benchmark: BenchmarkRef
    weight: float = 1.0


@dataclass(frozen=True)
class BenchmarkViewLeaderboard:
    """A view leaderboard grouping at most one leaderboard per benchmark."""

    name: str
    leaderboard_ids: Sequence[LeaderboardRef]
    weight: float = 1.0


@dataclass(frozen=True)
class BenchmarkViewModel:
    """A unified model grouping its participants across the view's benchmarks."""

    name: str
    participant_ids: Sequence[ParticipantRef]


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
            holds the wins of model ``i`` over model ``j`` (weighted by voter
            reliability when ``use_weighted_scoring=True``).
        benchmarks: ``benchmark_id``, ``weight``, ``total_responses``; a benchmark with 0
            responses did not count.
        leaderboards: The view's leaderboards as :class:`BenchmarkViewLeaderboard` entries.
        models: The models used as :class:`BenchmarkViewModel` entries.
        unmapped_participants: Participants in no model, left out of every score:
            ``participant_id``, ``benchmark_id``, ``name``.
        unmapped_leaderboards: The benchmarks' leaderboards in no view leaderboard, left out of
            every score: ``leaderboard_id``, ``benchmark_id``, ``name``.
        total_responses: The number of votes behind the view.
    """

    standings: pd.DataFrame
    matrix: pd.DataFrame
    benchmarks: pd.DataFrame
    leaderboards: list[BenchmarkViewLeaderboard]
    models: list[BenchmarkViewModel]
    unmapped_participants: pd.DataFrame
    unmapped_leaderboards: pd.DataFrame
    total_responses: int


def build_benchmark_view_input(
    benchmarks: (
        Sequence[BenchmarkViewBenchmark | BenchmarkRef]
        | BenchmarkViewBenchmark
        | BenchmarkRef
    ),
    leaderboards: Sequence[BenchmarkViewLeaderboard] | None,
    models: Sequence[BenchmarkViewModel] | None,
    use_weighted_scoring: bool,
) -> QueryBenchmarkViewEndpointInput:
    benchmark_items = (
        [benchmarks]
        if isinstance(benchmarks, (str, BenchmarkViewBenchmark))
        or not isinstance(benchmarks, Sequence)
        else benchmarks
    )
    return QueryBenchmarkViewEndpointInput(
        benchmarks=[
            QueryBenchmarkViewEndpointInputBenchmark(
                benchmarkId=_resolve_id(
                    item.benchmark if isinstance(item, BenchmarkViewBenchmark) else item
                ),
                weight=float(
                    item.weight if isinstance(item, BenchmarkViewBenchmark) else 1.0
                ),
            )
            for item in benchmark_items
        ],
        leaderboards=(
            None
            if not leaderboards
            else [
                QueryBenchmarkViewEndpointInputLeaderboard(
                    name=lb.name,
                    weight=float(lb.weight),
                    leaderboardIds=[
                        _resolve_id(ref) for ref in _wrap_single_ref(lb.leaderboard_ids)
                    ],
                )
                for lb in leaderboards
            ]
        ),
        models=(
            None
            if not models
            else [
                QueryBenchmarkViewEndpointInputModelGroup(
                    name=model.name,
                    participantIds=[
                        _resolve_id(ref)
                        for ref in _wrap_single_ref(model.participant_ids)
                    ],
                )
                for model in models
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
        leaderboards=[
            BenchmarkViewLeaderboard(
                name=board.name,
                leaderboard_ids=list(board.leaderboard_ids),
                weight=board.weight,
            )
            for board in output.leaderboards
        ],
        models=[
            BenchmarkViewModel(
                name=model.name, participant_ids=list(model.participant_ids)
            )
            for model in output.models
        ],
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
