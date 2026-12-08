"""An empty ``tags`` list must reach the API as a filter that matches no matchup.

The query string cannot carry an empty list: it is left out, and the call then
returns unfiltered standings although the caller asked for none.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.api_client.api.benchmark_api import BenchmarkApi
from rapidata.api_client.api_client import ApiClient
from rapidata.api_client.models.benchmark_demographic_dimension import (
    BenchmarkDemographicDimension,
)
from rapidata.api_client.models.query_benchmark_view_endpoint_output import (
    QueryBenchmarkViewEndpointOutput,
)
from rapidata.rapidata_client.benchmark._vote_filters import tags_filter
from rapidata.rapidata_client.benchmark.leaderboard.rapidata_leaderboard import (
    RapidataLeaderboard,
)
from rapidata.rapidata_client.benchmark.rapidata_benchmark import RapidataBenchmark
from rapidata.rapidata_client.benchmark.rapidata_benchmark_manager import (
    RapidataBenchmarkManager,
)

EMPTY_VIEW = {
    "standings": [],
    "matrix": {"index": [], "columns": [], "data": []},
    "benchmarks": [],
    "leaderboards": [],
    "models": [],
    "unmappedLeaderboards": [],
    "unmappedParticipants": [],
    "totalResponses": 0,
}


def _empty_answer() -> MagicMock:
    answer = MagicMock()
    answer.items = []
    answer.data, answer.index, answer.columns = [], [], []
    answer.segments = []
    dimensions = answer.dimensions
    dimensions.age_bucket = dimensions.gender = dimensions.occupation = []
    dimensions.country = dimensions.language = []
    return answer


def _benchmark_call(method: str, endpoint: str, **kwargs):
    service = MagicMock()
    api_method = getattr(service.leaderboard.benchmark_api, endpoint)
    api_method.return_value = _empty_answer()
    getattr(RapidataBenchmark("bm", "bm-1", service), method)(**kwargs)
    return api_method.call_args.kwargs["tags"]


def _leaderboard_call(method: str, endpoint: str, **kwargs):
    service = MagicMock()
    api_method = getattr(service.leaderboard.leaderboard_api, endpoint)
    api_method.return_value = _empty_answer()
    leaderboard = RapidataLeaderboard(
        "lb", "Which is better?", False, False, False, 2000, 3, "bm-1", "lb-1", service
    )
    getattr(leaderboard, method)(**kwargs)
    return api_method.call_args.kwargs["tags"]


def _view_call(method: str, endpoint: str, **kwargs):
    service = MagicMock()
    api_method = getattr(service.leaderboard.benchmark_view_api, endpoint)
    api_method.return_value = QueryBenchmarkViewEndpointOutput.from_dict(EMPTY_VIEW)
    getattr(RapidataBenchmarkManager(service), method)(**kwargs)
    return api_method.call_args.kwargs["tags"]


CALLS = [
    (_benchmark_call, "get_overall_standings", "benchmark_benchmark_id_standings_query_get", {}),
    (_benchmark_call, "get_win_loss_matrix", "benchmark_benchmark_id_matrix_query_get", {}),
    (_benchmark_call, "get_demographics", "benchmark_benchmark_id_demographics_get", {}),
    (
        _benchmark_call,
        "get_standings_breakdown",
        "benchmark_benchmark_id_standings_breakdown_get",
        {"dimension": BenchmarkDemographicDimension.GENDER},
    ),
    (_leaderboard_call, "get_standings", "leaderboard_leaderboard_id_standings_query_get", {}),
    (_leaderboard_call, "get_win_loss_matrix", "leaderboard_leaderboard_id_matrix_query_get", {}),
    (_view_call, "query_benchmark_view", "benchmark_view_query_post", {"benchmarks": "bmk_a"}),
]
IDS = [f"{call.__name__[1:-5]}.{method}" for call, method, _, _ in CALLS]


@pytest.mark.parametrize("call, method, endpoint, extra", CALLS, ids=IDS)
def test_an_empty_tags_list_is_sent_as_a_filter_that_matches_nothing(
    call, method, endpoint, extra
):
    assert call(method, endpoint, tags=[], **extra).var_in == [""]


@pytest.mark.parametrize("call, method, endpoint, extra", CALLS, ids=IDS)
def test_tags_none_sends_no_filter(call, method, endpoint, extra):
    assert call(method, endpoint, tags=None, **extra).var_in is None


@pytest.mark.parametrize("call, method, endpoint, extra", CALLS, ids=IDS)
def test_named_tags_are_sent_unchanged(call, method, endpoint, extra):
    assert call(method, endpoint, tags=["outdoor", "Text"], **extra).var_in == [
        "outdoor",
        "Text",
    ]


@pytest.mark.parametrize(
    "tags, query",
    [(None, ""), ([], "?tags%5Bin%5D="), (["outdoor"], "?tags%5Bin%5D=outdoor")],
)
def test_the_query_string_carries_the_empty_filter(tags, query):
    api = BenchmarkApi(ApiClient())
    serialize = api._benchmark_benchmark_id_standings_query_get_serialize
    arguments = dict.fromkeys(serialize.__code__.co_varnames[1 : serialize.__code__.co_argcount])
    arguments.update(benchmark_id="bm-1", tags=tags_filter(tags), _headers={}, _host_index=0)

    url = serialize(**arguments)[1]

    assert url.endswith(f"/benchmark/bm-1/standings/query{query}")
