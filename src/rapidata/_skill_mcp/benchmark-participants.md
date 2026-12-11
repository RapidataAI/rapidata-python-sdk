# Benchmark participants, uploads and prompts

## Core Concepts

- **Job Definition**: a reusable configuration for a labeling task (task type, instruction, datapoints, answer options). Types: classification, comparison, ranking, locate, draw, select words, free text.
- **Audience**: annotators selected for **one specific task**. `"global"` is the generic pool with no setup, **curated** pools are pre-trained on a domain (alignment: `aud_MU1GZYoESyO`), **custom** audiences are trained on your own qualification examples.
- **Job**: a running instance of a job definition assigned to an audience.
- **MRI/Benchmark**: compare and rank AI models on leaderboards.

## Participant lifecycle

- **Deprecate vs delete:** deprecating stops new matchups and removes the participant and its votes from default standings, and is reversible (restore brings it back). Deleting removes the participant and its uploaded media permanently.
- **Promote:** moves a candidate participant (`is_candidate: true`) into the benchmark field so models submitted later play it; promoting does not start a run on its own.

## Minimum samples per prompt

`min_assets_per_prompt` (integer ≥ 2) is an **advisory** gate, not a rejection: submitting a participant with a prompt filled below the required count still completes and marks the participant `SUBMITTED`, with a shortfall warning naming the short prompt identifiers.

## Participant pricing

A benchmark participant can carry the model's list price so it appears on the benchmark's **"Score vs. cost"** chart. Pricing is separate participant metadata — add the model first, then set its price.

- `price` is in **USD per unit** (finite number > 0); `unit` is one of `"image"`, `"video_second"`, `"million_tokens"`, or `"sample"`.
- Unpriced participants are **hidden** from the cost chart, and only participants quoted in the benchmark's **majority unit** are plotted. Set the price only when the vendor publishes a list price you are confident in; otherwise leave it unset and say so.

## Prompt-tag scoping (`included_tags` / `excluded_tags`)

These restrict **which benchmark prompts the leaderboard collects matchups for**. A prompt is used when it carries at least one `included_tags` value and no `excluded_tags` value; `excluded_tags` always wins, and a non-empty `included_tags` drops untagged prompts. Matching is on the tag value only — the category is irrelevant. The filter is applied when a run starts, not snapshotted at creation, and is fixed for the life of the leaderboard.

This is distinct from read-time `tags` filtering on standings and win/loss matrices, which filters what you read back rather than what gets collected.
