# Benchmark results and voter demographics

## Core Concepts

- **Job Definition**: a reusable configuration for a labeling task (task type, instruction, datapoints, answer options). Types: classification, comparison, ranking, locate, draw, select words, free text.
- **Audience**: annotators selected for **one specific task**. `"global"` is the generic pool with no setup, **curated** pools are pre-trained on a domain (alignment: `aud_MU1GZYoESyO`), **custom** audiences are trained on your own qualification examples.
- **Job**: a running instance of a job definition assigned to an audience.
- **MRI/Benchmark**: compare and rank AI models on leaderboards.

## Reading results

Standings and win/loss matrices leave deprecated models and their votes out by default; pass `include_deprecated: true` to bring them back and refit every score. Every standings, matrix, and demographic read accepts the voter-demographic filters and `run_id` below.

## Combine several benchmarks

A benchmark view scores up to 100 benchmarks as one virtual benchmark, grouping leaderboards and participants whose names match (trimmed, case ignored). Before trusting combined scores, check for silently excluded entries:

- benchmarks with `total_responses == 0` (no votes under the filters, or weight `0`),
- unmapped leaderboards or participants (not assigned to any group), and
- a participant named differently in one benchmark (becomes its own model covering fewer benchmarks than expected).

Leaving a participant out of every model also drops every matchup against it, so the remaining models are refitted on their votes against each other. Weights lie in `0..1,000,000` with at least one `> 0`.

## Vote aggregation

Controls how individual annotator responses on a single matchup are aggregated into that matchup's result:

- **`MAJORITY_VOTE` (default):** collapses each matchup to one win for the majority side (ties split `0.5`/`0.5`), so every matchup weighs the same regardless of how many responses it collected.
- **`ALL_VOTES`:** counts every individual response as its own matchup, so heavily-answered matchups dominate the standings.

## Win/loss matrix

Cell `[i, j]` is how often row model `i` beat column model `j`; the diagonal is always 0.

- `tags=None` includes every matchup; `tags=[]` includes none.
- `use_weighted_scoring=True` weights each matchup by annotator reliability (`userScore`), so cells hold weighted float sums; `False` gives raw win counts; `None` uses the server-configured default.
- Leaderboard and benchmark matrices both accept the voter-demographic filters and `run_id` described below.

## Voter demographic filtering

Standings, win/loss matrices, voter demographics, and standings breakdowns accept optional voter-demographic filters plus `run_id` (restricting to one evaluation run):

- `country` (ISO-2 codes) and `language` (ISO 639-1 codes): **observed**.
- `gender`, `age_bucket`, and `occupation`: **estimated** (inferred).

## Voter demographics

Returns the demographic composition of the benchmark's voters, with one row per `(dimension, bucket)` across `AgeBucket`, `Gender`, `Occupation`, `Country`, and `Language`:

| Column | Meaning |
|--------|---------|
| `dimension` | Which attribute the row describes (`AgeBucket`, `Gender`, `Occupation`, `Country`, or `Language`) |
| `value` | The bucket within that dimension |
| `votes` | Raw vote count in the bucket |
| `share` | Fraction of the dimension's votes; shares within a dimension sum to 1 |

Every dimension includes an `"unknown"` bucket for votes whose attribute could not be determined.

## Standings breakdown by voter dimension

Splits standings by one voter dimension (`AgeBucket`, `Gender`, `Occupation`, `Country`, or `Language`), with one row per `(segment, model)`:

| Column | Meaning |
|--------|---------|
| `segment` | The voter segment within the chosen dimension (includes an `"unknown"` bucket) |
| `segment_votes` | Raw vote count for the segment |
| `name` | Model / participant name |
| `wins` | Wins for that model within the segment |
| `total_matches` | Matches the model took part in within the segment |
| `score` | Score rounded to 2 decimals, or `None` |
