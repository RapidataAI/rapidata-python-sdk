# Benchmark results and voter demographics

<!-- for: sdk -->
> Part of the Rapidata agent skill: `python -m rapidata skill benchmark-results`. The **Task design rules** and **Key Gotchas** in the main guide (`python -m rapidata skill`) apply to everything here.

<!-- for: all -->
## Reading results

<!-- for: sdk -->
```python
# Get results
standings = leaderboard.get_standings()                    # Pandas DataFrame for one leaderboard
overall = benchmark.get_overall_standings(tags=None, leaderboard_ids=None)  # Aggregated ELO across all leaderboards
matrix_lb = leaderboard.get_win_loss_matrix()              # Pairwise wins/losses for one leaderboard
matrix_bm = benchmark.get_win_loss_matrix(                 # Pairwise wins/losses across leaderboards
    tags=None, participant_ids=None, leaderboard_ids=None, use_weighted_scoring=None,
)
# These four leave deprecated models and their votes out by default;
# include_deprecated=True brings them back and refits every score.
overall_all = benchmark.get_overall_standings(include_deprecated=True)

# All of the read methods above (plus the two below) accept voter-demographic filters
# and run_id — see **Voter demographic filtering** below.
demographics = benchmark.get_demographics()                # Demographic composition of the voters
breakdown = benchmark.get_standings_breakdown(             # Standings split by a voter dimension
    dimension=BenchmarkDemographicDimension.COUNTRY,
)

# Access the jobs that ran for a leaderboard (one RapidataJob per run, most recent first)
for job in leaderboard.jobs:
    job_results = job.get_results()
```
<!-- for: mcp -->
Standings and win/loss matrices leave deprecated models and their votes out by default; pass `include_deprecated: true` to bring them back and refit every score. Every standings, matrix, and demographic read accepts the voter-demographic filters and `run_id` below.
<!-- for: all -->

## Combine several benchmarks

<!-- for: sdk -->
`client.mri.query_benchmark_view(benchmarks, leaderboards=None, models=None, use_weighted_scoring=False, ...)` scores several benchmarks as one virtual benchmark. A view **leaderboard** groups one leaderboard per benchmark (e.g. every benchmark's "Realism" board); each board weighs `benchmark weight × view leaderboard weight`, all are blended with equal match-up mass, and each view leaderboard is also scored on its own. Needs a current SDK (`pip install -U rapidata`); older versions lack the method.

1. Find the benchmarks: `client.mri.find_benchmarks(name="Video Editing", amount=50)` (the default `amount` is 10, so a large set gets cut off).
2. Run once without `leaderboards` and `models`: leaderboards, and participants, whose names match (trimmed, case ignored) are grouped.
3. Check the grouping before trusting any score; each of these is left out **silently**:
   - `view.benchmarks`: a benchmark with `total_responses == 0` did not count, either because it has no votes under the filters or because its weight is 0.
   - `view.unmapped_leaderboards` (`leaderboard_id`, `benchmark_id`, `name`): boards in no view leaderboard.
   - `view.unmapped_participants` (`participant_id`, `benchmark_id`, `name`): participants in no model.
   - A participant named differently in one benchmark is **not** unmapped: it becomes a model of its own. Find models covering fewer benchmarks than expected through `view.models` (one participant per benchmark) or `standings["benchmarks"]`, and compare their names.
4. Fix the mapping: copy/update `view.leaderboards` (`list[WeightedLeaderboard]`) or `view.models` (`list[ParticipantGroup]`), add the strays, pass them back. Each view leaderboard and each model holds at most one leaderboard or participant per benchmark. Leaving a participant out of every model also drops every match-up against it, so the remaining models are refitted on their votes against each other and can change order.
5. Set weights: benchmarks as `WeightedBenchmark(benchmark, weight=...)` (plain benchmarks/ids weigh 1.0; 0 lists a benchmark without counting it), view leaderboards via `WeightedLeaderboard(..., weight=...)` (default 1.0; the name-based suggestion copies each board's own weight in its benchmark). Weights between 0 and 1,000,000 with one > 0; at most 100 benchmarks.

```python
from dataclasses import replace
from rapidata import WeightedBenchmark

benchmarks = client.mri.find_benchmarks(name="Video Editing Model Comparison", amount=50)
view = client.mri.query_benchmark_view(benchmarks)     # grouped by name
print(view.benchmarks, view.unmapped_leaderboards, view.unmapped_participants)

leaderboards = [
    replace(lb, weight=2.0) if lb.name == "Realism" else lb
    for lb in view.leaderboards
]
models = [
    replace(m, participant_ids=[*m.participant_ids, "participant_id_named_differently"])
    if m.name == "Seedance 2 R2V"
    else m
    for m in view.models
]
view = client.mri.query_benchmark_view(
    [WeightedBenchmark(b, weight=1.0) for b in benchmarks],
    leaderboards=leaderboards,
    models=models,
    country=["US"],                                    # filters like a benchmark page
)
view.standings   # name, participant_ids, wins, total_matches, score, <one column per leaderboard>, benchmarks
view.matrix      # head-to-head wins of row over column
view.url()       # dashboard link to this exact view: weights, mapping, filters
```

6. Hand the result to the user as `view.url()`: it opens the same standings in the dashboard, where they can adjust the view and copy the link again. With custom `leaderboards` or `models` it makes one extra request; the reader needs read access to every benchmark in it.

Filters: `tags`, the voter-demographic filters, `include_deprecated`. Each view leaderboard column is named after it, or `leaderboard: <name>` when that name is already a standings column (e.g. one called "score"). `standings["benchmarks"]` maps each benchmark id to the model's `{"wins", "total_matches"}` there. A benchmark the caller cannot read (or a deleted one) fails the call with 403; a 400 names the field, e.g. `leaderboards[1].leaderboardIds[0]`.

## Vote aggregation (`VoteAggregation`)

`VoteAggregation` controls how the individual annotator responses on a single matchup (one comparison of two models on one prompt) are aggregated into that matchup's result. Importable from the top-level `rapidata` package (and from `rapidata.types`).

```python
from rapidata import VoteAggregation
```

| Member | Meaning |
|--------|---------|
| `VoteAggregation.MAJORITY_VOTE` | Collapses each matchup to a single win for the side the majority of responses picked, splitting ties 0.5/0.5. Every matchup weighs the same regardless of how many responses it collected. **Default.** |
| `VoteAggregation.ALL_VOTES` | Counts every individual response as its own matchup, so heavily-answered matchups dominate the standings |
| `VoteAggregation.EXPECTED_MAJORITY` | Pools a matchup's responses across runs into matches of 5 by default, each won by the expected majority |

- Set at creation via `benchmark.create_leaderboard(..., vote_aggregation=...)` (defaults to `VoteAggregation.MAJORITY_VOTE`).
- Read back via the read-only `leaderboard.vote_aggregation` property (returns a `VoteAggregation`). For a leaderboard read from the benchmark's listing the value is lazily fetched on first access and cached.
- Change afterwards via `leaderboard.update(vote_aggregation=...)`.

```python
from rapidata import VoteAggregation

leaderboard = benchmark.create_leaderboard(
    name="Realism",
    instruction="Which image is more realistic?",
    min_responses_per_matchup=5,
    vote_aggregation=VoteAggregation.ALL_VOTES,
)
print(leaderboard.vote_aggregation)   # VoteAggregation.ALL_VOTES
```
<!-- for: mcp -->
A benchmark view scores up to 100 benchmarks as one virtual benchmark, grouping leaderboards and participants whose names match (trimmed, case ignored). Before trusting combined scores, check for silently excluded entries:

- benchmarks with `total_responses == 0` (no votes under the filters, or weight `0`),
- unmapped leaderboards or participants (not assigned to any group), and
- a participant named differently in one benchmark (becomes its own model covering fewer benchmarks than expected).

Leaving a participant out of every model also drops every matchup against it, so the remaining models are refitted on their votes against each other. Weights lie in `0..1,000,000` with at least one `> 0`.

## Vote aggregation

Controls how individual annotator responses on a single matchup are aggregated into that matchup's result:

- **`MAJORITY_VOTE` (default):** collapses each matchup to one win for the majority side (ties split `0.5`/`0.5`), so every matchup weighs the same regardless of how many responses it collected.
- **`ALL_VOTES`:** counts every individual response as its own matchup, so heavily-answered matchups dominate the standings.
<!-- for: all -->

## Win/loss matrix

<!-- for: sdk -->
`leaderboard.get_win_loss_matrix(tags=None, use_weighted_scoring=None)` and `benchmark.get_win_loss_matrix(tags=None, participant_ids=None, leaderboard_ids=None, use_weighted_scoring=None)` return a square pandas DataFrame indexed by participant name on both axes. Cell `[i, j]` is how often row model `i` beat column model `j`; the diagonal is always 0.
<!-- for: mcp -->
Cell `[i, j]` is how often row model `i` beat column model `j`; the diagonal is always 0.
<!-- for: all -->

- `tags=None` includes every matchup; `tags=[]` includes none.
- `use_weighted_scoring=True` weights each matchup by annotator reliability (`userScore`), so cells hold weighted float sums; `False` gives raw win counts; `None` uses the server-configured default.
<!-- for: sdk -->
- Both also accept the voter-demographic filters and `run_id` described below.
<!-- for: mcp -->
- Leaderboard and benchmark matrices both accept the voter-demographic filters and `run_id` described below.
<!-- for: all -->

## Voter demographic filtering

<!-- for: sdk -->
Every benchmark and leaderboard read method that returns standings or a matrix accepts the same six optional voter-demographic filters plus `run_id`, restricting the result to votes cast by matching voters:

- **Benchmark:** `get_overall_standings`, `get_win_loss_matrix`, `get_demographics`, `get_standings_breakdown`.
- **Leaderboard:** `get_standings`, `get_win_loss_matrix`.

| Parameter | Type | Notes |
|-----------|------|-------|
| `country` | `list[str] \| None` | ISO-2 country codes; **observed** |
| `language` | `list[str] \| None` | Language codes; **observed** |
| `gender` | `list[Gender] \| None` | SDK `Gender` enum; **estimated** (inferred) |
| `age_bucket` | `list[AgeGroup] \| None` | SDK `AgeGroup` enum; **estimated** (inferred) |
| `occupation` | `list[str] \| None` | Occupation strings; **estimated** (inferred) |
| `run_id` | `str \| None` | Restrict to a single evaluation run |

```python
from rapidata import Gender, AgeGroup, BenchmarkDemographicDimension

# Standings from US/GB voters aged 18–29
overall = benchmark.get_overall_standings(
    country=["US", "GB"],
    age_bucket=[AgeGroup.BETWEEN_18_29],
)
```

`gender`/`age_bucket` enum values are converted to backend values internally.

## `benchmark.get_demographics(...)`

Returns the demographic composition of the benchmark's voters. Accepts `tags`, `leaderboard_ids`, and the six demographic filters plus `run_id` above. The DataFrame has one row per `(dimension, bucket)`:
<!-- for: mcp -->
Standings, win/loss matrices, voter demographics, and standings breakdowns accept optional voter-demographic filters plus `run_id` (restricting to one evaluation run):

- `country` (ISO-2 codes) and `language` (ISO 639-1 codes): **observed**.
- `gender`, `age_bucket`, and `occupation`: **estimated** (inferred).

## Voter demographics

Returns the demographic composition of the benchmark's voters, with one row per `(dimension, bucket)` across `AgeBucket`, `Gender`, `Occupation`, `Country`, and `Language`:
<!-- for: all -->

| Column | Meaning |
|--------|---------|
<!-- for: sdk -->
| `dimension` | Which attribute the row describes (a `BenchmarkDemographicDimension` value) |
<!-- for: mcp -->
| `dimension` | Which attribute the row describes (`AgeBucket`, `Gender`, `Occupation`, `Country`, or `Language`) |
<!-- for: all -->
| `value` | The bucket within that dimension |
| `votes` | Raw vote count in the bucket |
| `share` | Fraction of the dimension's votes; shares within a dimension sum to 1 |

Every dimension includes an `"unknown"` bucket for votes whose attribute could not be determined.

<!-- for: sdk -->
## `benchmark.get_standings_breakdown(dimension, ...)`

Returns standings split by a demographic dimension of the voters. `dimension` (required, first positional arg) is a `BenchmarkDemographicDimension`; the method also accepts `tags`, `leaderboard_ids`, and the six demographic filters plus `run_id`. The DataFrame has one row per `(segment, model)`:
<!-- for: mcp -->
## Standings breakdown by voter dimension

Splits standings by one voter dimension (`AgeBucket`, `Gender`, `Occupation`, `Country`, or `Language`), with one row per `(segment, model)`:
<!-- for: all -->

| Column | Meaning |
|--------|---------|
| `segment` | The voter segment within the chosen dimension (includes an `"unknown"` bucket) |
| `segment_votes` | Raw vote count for the segment |
| `name` | Model / participant name |
| `wins` | Wins for that model within the segment |
| `total_matches` | Matches the model took part in within the segment |
| `score` | Score rounded to 2 decimals, or `None` |

<!-- for: sdk -->
## `BenchmarkDemographicDimension`

Importable from the top-level `rapidata` package. Selects which voter attribute `get_standings_breakdown` splits on and identifies the `dimension` column of `get_demographics`. Members: `AGEBUCKET`, `GENDER`, `OCCUPATION`, `COUNTRY`, `LANGUAGE` (rendered as `AgeBucket`, `Gender`, `Occupation`, `Country`, `Language`).

```python
from rapidata import BenchmarkDemographicDimension
```

## Example

### Model Benchmark — Voter Demographics

Standings, win/loss matrices, and both demographic read methods accept the same
optional voter-demographic filters. `country` (ISO-2 codes), `language`, and
`occupation` take plain strings; `gender` takes the `Gender` enum and `age_bucket`
the `AgeGroup` enum. `run_id` restricts to a single evaluation run. `gender` /
`age_bucket` / `occupation` are estimated (inferred); `country` / `language` are
observed.

```python
from rapidata import RapidataClient, Gender, AgeGroup, BenchmarkDemographicDimension

client = RapidataClient()
benchmark = client.mri.get_benchmark_by_id("benchmark_id")

# Restrict any read to a demographic slice of the voters.
standings = benchmark.get_overall_standings(
    country=["US", "CA"],
    language=["en"],
    gender=[Gender.FEMALE],
    age_bucket=[AgeGroup.BETWEEN_18_29],
)
matrix = benchmark.get_win_loss_matrix(country=["US"])

# The same filters work on a single leaderboard's reads.
# lb.get_standings(country=["US"], occupation=["student"])
# lb.get_win_loss_matrix(gender=[Gender.MALE])

# Who voted: one row per (dimension, value) with vote counts and shares that sum
# to 1 within each dimension. Every dimension has an "unknown" bucket for votes
# whose attribute could not be determined.
demographics = benchmark.get_demographics()
print(demographics)  # columns: dimension, value, votes, share

# Standings split by one demographic dimension of the voters.
breakdown = benchmark.get_standings_breakdown(
    dimension=BenchmarkDemographicDimension.COUNTRY,
)
print(breakdown)  # columns: segment, segment_votes, name, wins, total_matches, score
```
