# Audiences

## Core Concepts

- **Job Definition**: a reusable configuration for a labeling task (task type, instruction, datapoints, answer options). Types: classification, comparison, ranking, locate, draw, select words, free text.
- **Audience**: annotators selected for **one specific task**. `"global"` is the generic pool with no setup, **curated** pools are pre-trained on a domain (alignment: `aud_MU1GZYoESyO`), **custom** audiences are trained on your own qualification examples.
- **Job**: a running instance of a job definition assigned to an audience.
- **MRI/Benchmark**: compare and rank AI models on leaderboards.

## Key Gotchas

3. **Custom audiences need ≥ `min_tasks` examples AND an explicit recruiting start** — recruiting never begins on its own. Add **at least `min_tasks` qualification examples** (default 10, min 3), then start recruiting **once**, before `start_job`. Skip either step and the audience recruits nobody and can never produce responses. Use `"global"` when you don't need task-specific qualification.
   - **One audience = one task.** A custom audience is qualified for the specific task its examples describe. Reusing it for a different, unrelated task is a misuse — the qualification no longer applies and the quality guarantee is lost. Reuse it only for repeated/scheduled runs of the *same* task; spin up a new audience for a new task.

## What an audience is

**Goal.** An audience selects a specific group of annotators for a **specific task**. You tailor the pool to that task two ways — by training it on **qualification examples** (tasks with a known-correct answer; only labelers who answer them correctly are recruited) and/or by attaching **recruitment filters** (country, language, demographics). The point is to get the *right* annotators onto *that* task.

A task-specific audience is meant for that task and its repeated or scheduled runs — **not** for reuse on a different, unrelated task. The qualification examples encode what "good" means for the original task; once the task changes they no longer describe the work, so reusing the audience silently loses the quality it was built for. Create a new audience per distinct task. (The `global` audience is the exception: it's the generic baseline pool for tasks that need no special qualification.)

**Three kinds:**

| Kind | Audience id | When to use |
|---|---|---|
| global | `"global"` | Instant, baseline quality, no setup |
| curated | e.g. `"aud_MU1GZYoESyO"` (alignment) | Pre-trained on a domain |
| custom | your custom audience id | You need labelers qualified on *your* task |

Pass the audience id (plus optional `filters.countries` / `filters.languages`) to `start_job`.

## Custom audiences

Create an audience trained on your specific task.

⚠️ **Recruiting is explicit — you must start it yourself.** A custom audience recruits nobody until you (1) add **at least `min_tasks` qualification examples** (default 10, never fewer than 3) and (2) start recruiting once all examples are added and reviewed, before `start_job`. Adding examples does **not** start recruiting; until recruiting starts, the audience stays in `Created` and can never produce responses. If you don't need task-specific qualification, skip custom audiences and run on `"global"`.

**Important:** Every qualification example and its associated truth must be manually and thoroughly reviewed by a human before use. If an example has a wrong or ambiguous truth value, the qualification process will filter out good labelers who answer correctly while letting through bad labelers who happen to match the incorrect answer — completely inverting quality control. Always verify that each example has a clear, unambiguous correct answer.

## Fast-tracked graduation

By default (`accelerate_graduation: true`), starting recruitment also invites annotators who recently qualified on similar audiences. Invited annotators take a **shorter admission trial**: `min(5, min_tasks)` qualification tasks at the same `target_accuracy`; everyone else takes the full `min_tasks`. It brings the first graduates in faster, mostly on audiences that would otherwise fill slowly (niche filters, few matching annotators), and fast-tracked graduates have been as accurate on jobs as regularly admitted ones. Set `accelerate_graduation: false` when every annotator must complete the full `min_tasks` trial.

## Admission bar

Three optional parameters set how strict qualification is:

| Parameter | Type | Description |
|-----------|------|-------------|
| `target_accuracy` | float \| None | Fraction of qualification tasks (0.0–1.0) a labeler must answer correctly. Server default `0.75` |
| `min_tasks` | int \| None | Qualification tasks a labeler must complete before the accuracy verdict is trusted. Server default `10` |
| `max_tasks` | int \| None | Upper bound on admission-trial tasks before a verdict is forced. Default `None` (no cap) |

Supplying only one of the three is fine — the rest fall back to the defaults (`0.75` / `10`). Constraints: `target_accuracy` in `0.0..1.0`, `min_tasks >= 1`, and `max_tasks >= min_tasks`.

## Recruiting funnel metrics

All counts are zero for audiences that have not recruited anyone and for curated audiences.

| Field | Type | Meaning |
|-------|------|---------|
| `graduated` | int | Passed qualification, eligible to work now |
| `distilling` | int | Still going through qualification |
| `dropped` | int | Removed from the pool (score too low, limits hit, …) |
| `inactive` | int | Previously graduated/distilling, went quiet |

Buckets are mutually exclusive — each annotator is counted exactly once.

## Queueing jobs

When `run_after` is supported, setting it to an earlier job id queues the new job in the `Queued` state so it starts only once the preceding job **completes or fails**, keeping one audience from splitting its annotators across two jobs at the same time.
