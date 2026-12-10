from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable, Mapping, Sequence, TYPE_CHECKING, Union
from urllib.parse import urlencode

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
class WeightedBenchmark:
    """One benchmark included in a benchmark view, with its relative weight."""

    benchmark: BenchmarkRef
    weight: float = 1.0


@dataclass(frozen=True)
class WeightedLeaderboard:
    """A view leaderboard grouping at most one leaderboard per benchmark."""

    name: str
    leaderboard_ids: Sequence[LeaderboardRef]
    weight: float = 1.0


@dataclass(frozen=True)
class ParticipantGroup:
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
        leaderboards: The view's leaderboards as :class:`WeightedLeaderboard` entries.
        models: The models used as :class:`ParticipantGroup` entries.
        unmapped_participants: Participants in no model, left out of every score:
            ``participant_id``, ``benchmark_id``, ``name``.
        unmapped_leaderboards: The benchmarks' leaderboards in no view leaderboard, left out of
            every score: ``leaderboard_id``, ``benchmark_id``, ``name``.
        total_responses: The number of votes behind the view.

    Call :meth:`url` for a dashboard link that opens this exact view.
    """

    standings: pd.DataFrame
    matrix: pd.DataFrame
    benchmarks: pd.DataFrame
    leaderboards: list[WeightedLeaderboard]
    models: list[ParticipantGroup]
    unmapped_participants: pd.DataFrame
    unmapped_leaderboards: pd.DataFrame
    total_responses: int
    _dashboard_link: Callable[[], str] = field(
        default=lambda: _raise_no_link(), repr=False, compare=False
    )

    def url(self) -> str:
        """A link to this view in the Rapidata dashboard, with its weights, mapping and filters.

        A view with custom ``leaderboards`` or ``models`` makes one extra request, to
        store only how the mapping differs from the name-based one and keep the link short.
        """
        return self._dashboard_link()


def _raise_no_link() -> str:
    raise ValueError(
        "Only a view returned by query_benchmark_view has a dashboard link."
    )


def build_benchmark_view_url(
    environment: str,
    view: BenchmarkViewResult,
    suggestion: BenchmarkViewResult | None,
    filters: Mapping[str, Sequence[str] | bool | None],
) -> str:
    """The dashboard link for ``view``; ``suggestion`` is the name-based view of the same benchmarks."""
    params: dict[str, str] = {
        "b": ",".join(
            (
                row["benchmark_id"]
                if row["weight"] == 1
                else f"{row['benchmark_id']}:{_format_weight(row['weight'])}"
            )
            for row in view.benchmarks.to_dict("records")
        )
    }
    if suggestion is not None:
        boards = _describe_reassignments(
            _group_of_members(
                view.leaderboards,
                "leaderboard_ids",
                view.unmapped_leaderboards,
                "leaderboard_id",
            ),
            _group_of_members(
                suggestion.leaderboards,
                "leaderboard_ids",
                suggestion.unmapped_leaderboards,
                "leaderboard_id",
            ),
        )
        # A suggested weight need not be 1, so every weight is written out.
        weights = {board.name: board.weight for board in view.leaderboards}
        if boards or weights:
            params["boards"] = _to_compact_json(
                {"renames": {}, "assignments": boards, "weights": weights}
            )
        models = _describe_reassignments(
            _group_of_members(
                view.models,
                "participant_ids",
                view.unmapped_participants,
                "participant_id",
            ),
            _group_of_members(
                suggestion.models,
                "participant_ids",
                suggestion.unmapped_participants,
                "participant_id",
            ),
        )
        if models:
            params["mapping"] = _to_compact_json({"renames": {}, "assignments": models})
    for name, value in filters.items():
        if value is True:
            params[name] = "true"
        elif value:
            params[name] = (";" if name == "tags" else ",").join(value)
    return f"https://app.{environment}/mri/views?{urlencode(params, safe=',:;')}"


def _group_of_members(
    groups: Sequence[WeightedLeaderboard] | Sequence[ParticipantGroup],
    members_field: str,
    unmapped: pd.DataFrame,
    unmapped_id_column: str,
) -> dict[str, str]:
    group_of: dict[str, str] = {
        member_id: "" for member_id in unmapped[unmapped_id_column]
    }
    for group in groups:
        for member in getattr(group, members_field):
            group_of[_resolve_id(member)] = group.name
    return group_of


# The dashboard places every id in its name-based group unless an assignment moves it;
# an empty assignment leaves the id out of the view.
def _describe_reassignments(
    wanted: Mapping[str, str], suggested: Mapping[str, str]
) -> dict[str, str]:
    return {
        member_id: group
        for member_id, group in wanted.items()
        if suggested.get(member_id, "") != group
    }


def _to_compact_json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _format_weight(weight: float) -> str:
    text = format(Decimal(repr(float(weight))), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def build_benchmark_view_input(
    benchmarks: (
        Sequence[WeightedBenchmark | BenchmarkRef] | WeightedBenchmark | BenchmarkRef
    ),
    leaderboards: Sequence[WeightedLeaderboard] | None,
    models: Sequence[ParticipantGroup] | None,
    use_weighted_scoring: bool,
) -> QueryBenchmarkViewEndpointInput:
    benchmark_items = (
        [benchmarks]
        if isinstance(benchmarks, (str, WeightedBenchmark))
        or not isinstance(benchmarks, Sequence)
        else benchmarks
    )
    return QueryBenchmarkViewEndpointInput(
        benchmarks=[
            QueryBenchmarkViewEndpointInputBenchmark(
                benchmarkId=_resolve_id(
                    item.benchmark if isinstance(item, WeightedBenchmark) else item
                ),
                weight=float(
                    item.weight if isinstance(item, WeightedBenchmark) else 1.0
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
            WeightedLeaderboard(
                name=board.name,
                leaderboard_ids=list(board.leaderboard_ids),
                weight=board.weight,
            )
            for board in output.leaderboards
        ],
        models=[
            ParticipantGroup(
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
