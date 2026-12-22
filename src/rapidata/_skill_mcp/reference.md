# Shared job reference

## Core Concepts

- **Job Definition**: a reusable configuration for a labeling task (task type, instruction, datapoints, answer options). Types: classification, comparison, ranking, locate, draw, select words, free text.
- **Audience**: annotators selected for **one specific task**. `"global"` is the generic pool with no setup, **curated** pools are pre-trained on a domain (alignment: `aud_MU1GZYoESyO`), **custom** audiences are trained on your own qualification examples.
- **Job**: a running instance of a job definition assigned to an audience.
- **MRI/Benchmark**: compare and rank AI models on leaderboards.

## Workflow and limits

- **Upload media first:** run every image, video or audio asset through `upload_media` (and `list_uploads` after a browser upload) to obtain asset references, which can be reused across job definitions. Never pass raw URLs or file paths as `media`.
- **Instruction and context limits:** `instruction` has a 250-character hard cap (target under 80 characters, one criterion). `context` has a 400-character hard cap (target one sentence under 150 characters). `media_context` takes up to 10 asset references per datapoint.
- **Draft then confirm:** create tools build a draft job definition and return `estimated_cost_usd` without spending. Confirm the cost with the user before calling `start_job`.
- **Lifecycle tools:** inspect running jobs with `get_job_status` and `list_jobs`, stop or restart collection with `pause_job` and `resume_job`, and read results with `get_job_results` (`include_details` is off by default and `max_datapoints` caps payload size).

## Stopping rules (`responses_per_datapoint`)

The stopping rule is the value of `responses_per_datapoint`:

| Value | Rule | Job types |
|-------|------|-----------|
| `adaptive stopping` | Stop each item at a settled verdict or the cap. **Compare default** | Classification, Compare |
| `int` | Exactly that many responses. Default `10` for all other job types | All |

## Results: shared fields

Every job type returns `{"info": {type, name, instruction, version, createdAt}, "results": [...], "summary"?}`. What one `results` entry is, and where each labeler's answer sits in its `detailedResults`:

| Job type (`info.type`) | One `results` entry | Aggregate fields | Answer in `detailedResults[]` | `summary` |
|---|---|---|---|---|
| `Classification` | one datapoint | `aggregatedResults` (votes per option), `summedUserScores` (+ `…Ratios`), `adaptiveStoppingState` when enabled | `selectedCategory` | votes per option |
| `Compare` | one pair | `winner`/`winnerIndex`, `weightedWinner`, `aggregatedResults`, `summedUserScores`, `adaptiveStoppingState` | `votedFor` | `A_wins_total`/`B_wins_total` |
| `Ranking` | **one ranking** (`group` = its index in `datapoints`) | `summary`: datapoint → Elo score; `results`: its matchups, each shaped like a Compare pair | `votedFor` (inside each matchup) | none at top level |
| `Locate` | one datapoint | `aggregatedResults`: every tapped `{x, y}` (percent of width/height), `notApplicable` | `locations` | none |
| `Draw` | one datapoint | `aggregatedResults`: every `{size, points}` line, `notApplicable` | `lines` | none |
| `SelectWords` | one datapoint | `sentence`, `aggregatedResults`: `{word, wordIndex, selectedAmount}` per word | `selectedWords` | none |
| `FreeText` | one datapoint | `aggregatedResults`: list of answers | `answerText` | none |

Datapoint entries carry `identifier` (your URL, file name or text — join on it), `assetUrl`, and `context` / `privateMetadata` when set. Full examples are in each task's guide.

Datapoint-based results (all but Comparison and Ranking) carry `context`, `mediaContext` and `privateMetadata` when you set them; keys that don't apply are omitted rather than `null`.

| Field | Meaning |
|-------|---------|
| `info.type` / `info.name` / `info.instruction` | Task type (`Classification`, `Compare`, `Ranking`, `Locate`, `Draw`, `SelectWords`, `FreeText`), the job name, and the instruction shown to labelers |
| `assetUrls` | Maps each option to the Rapidata-hosted URL of the exact file shown to labelers (random-UUID filenames; not encrypted) |
| `winner` | Most-voted option by raw vote count (`argmax` of `aggregatedResults`); `null` when nothing was voted or the top count is tied |
| `winnerIndex` | Position of `winner` in the ordered option list (`0` = first asset, `1` = second; `Both`/`Neither` appear as trailing indexes when voted); `null` under the same conditions as `winner` |
| `weightedWinner` / `weightedWinnerIndex` | Reliability-weighted winner (`argmax` of `summedUserScores`) and its index, same index space and `null`-on-tie behavior. Can differ from `winner` on close votes |
| `winner_index` | **Deprecated** alias of `winnerIndex`, kept for backwards compatibility; will be removed in a future release |
| `aggregatedResults` | Raw vote counts |
| `aggregatedResultsRatios` | Vote percentages |
| `summedUserScores` | Per-option sum of each choosing labeler's aggregated `userScore` |
| `summedUserScoresRatios` | `summedUserScores` normalized to sum to 1 |
| `confidencePerCategory` | Confidence level per category (with `confidence_threshold`) |
| `adaptiveStoppingState` | Adaptive stopping only (the compare default): the `verdict`, `winners` (`"0"`/`"1"` for compare), per-option `outcomes` (`weight`, `lower`, `upper`), `responseCount` and the parameters used. Absent on non-adaptive datapoints. Prefer it over `winner` on adaptive results — see the comparison guide |
| `userScore` | 0-1 value indicating individual labeler reliability |
| `userDetails.userId` | Pseudonymous labeler id (`rtr_…`), the same in all your jobs: group by it to follow one labeler. Reveals nothing else. Missing from results computed before it was added |

A labeler's `demographics` may be empty when no demographic data was collected for them.

`winnerIndex`, `weightedWinner` and `weightedWinnerIndex` are only emitted by aggregator version `4.1.0`+ (`info.version`); results produced by older versions carry only `winner` and `winner_index`.
