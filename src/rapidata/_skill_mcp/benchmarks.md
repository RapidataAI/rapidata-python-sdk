# Benchmarks (Model Ranking Insights): setup and leaderboards

## Task design rules in detail

Labelers answer validation tasks in the same session, mostly on phones, and within the 10–15 seconds they read the instruction and the context and play the media. A task they can't take in at a glance gets guessed. A task that passes the SDK's checks can still be far too long.

1. **Responses.** 10 is the default for every job type except comparison. Never lower it to cut cost; label fewer datapoints instead. With 3 responses, a single labeler who misread the task can flip the result. For comparison, leave `responses_per_datapoint` unset so adaptive stopping stops each pair as soon as its verdict is settled.
2. **Instruction.** Keep the instruction to one short question about one criterion, in under 80 characters. To judge several aspects (motion, on-screen text, sound, …), create one job definition per aspect. A list of things to check (defect types, error kinds) becomes the answer options, one per item. Cover definitions and edge cases ("what counts", "what does not count", which side is which) with an answer option such as `"Can't tell"`, by marking the target in the media itself, or with qualification examples on a custom audience. Over 250 characters is rejected; between 80 and 250 is still too long for a 10-second task. Ask about one thing ("What animal is in the image?", not "Does this contain a rabbit, dog, or cat?"), frame it positively ("Which is more realistic?", not "Which is less AI-generated?") and keep answer options distinct ("Poor / Acceptable / Excellent", not "Bad / Not Good / Fine / Good / Great").
   - ✅ `"Which video matches the description better?"`
   - ✅ `"Is there a real dog in the red circle?"` with options `["Yes", "No", "Can't tell"]`
   - ❌ `"Which video is better overall? Consider the motion, timing, camera, style, on-screen text and sound."` (several criteria)
   - ❌ `"Is there a real dog in the red circle? It is small and often blurred. A dog on a poster or a toy dog does not count."` (one criterion, but definitions and edge cases make it 116 characters)
   - ❌ `"Which option best describes the image? Select one answer."` (classification and comparison already accept exactly one answer, so "Select one answer" only adds words to translate and read)
3. **Context.** Nobody reads 300 characters and judges two videos in 15 seconds. Keep each context to one sentence under 150 characters, holding only what the question checks. Never pass a full generation prompt — write the short version yourself; the backend rejects contexts over 400 characters.
4. **Translation.** The instruction, context and answer options are machine-translated into each labeler's device language by default (Key Gotcha 9), so most labelers read a translation, not your English. Use common words and literal phrasing; avoid idioms, slang, wordplay, abbreviations and words with several meanings, which come out wrong or meaningless in translation.
   - ✅ `"Does the video match the description?"` with options `["Yes", "No"]`
   - ❌ `"Does the clip nail the vibe of the prompt?"` with options `["Spot on", "Way off"]` (idiom and slang; "nail" and "spot on" translate literally)
5. **Playback.** Videos play at the same time and muted, so a comparison of two 10-second videos takes 10 seconds. Audio clips play one after the other, so both sides of an audio comparison add up: keep the audio to about 10 seconds in total per task, for example two clips of at most 5 seconds, and trim longer clips to the part the question checks before uploading. A single video that shows A and then B counts in full. After creating a job definition, the SDK checks up to 100 datapoints and logs a warning when one needs more than 15 seconds of playback (audio summed, videos by the longest): trim the clips and create the definition again before assigning it.
   - ✅ Video comparison: two 10-second videos
   - ✅ Audio comparison: two 4-second clips
   - ❌ Audio comparison: two 10-second clips (20 seconds of listening before the labeler can answer)
   - ❌ One 18-second video showing A and then B, with `settings.play_video_percentage: 95` (labelers must sit through 17 seconds)
6. **Responses per matchup.** Keep `min_responses_per_matchup` at 5 or more on every leaderboard (default 5; with 3, one labeler who misreads the question decides a third of a matchup). Pick a `level_of_detail` budget that covers it.

## Core Concepts

- **Job Definition**: a reusable configuration for a labeling task (task type, instruction, datapoints, answer options). Types: classification, comparison, ranking, locate, draw, select words, free text.
- **Audience**: annotators selected for **one specific task**. `"global"` is the generic pool with no setup, **curated** pools are pre-trained on a domain (alignment: `aud_MU1GZYoESyO`), **custom** audiences are trained on your own qualification examples.
- **Job**: a running instance of a job definition assigned to an audience.
- **MRI/Benchmark**: compare and rank AI models on leaderboards.

## Key Gotchas

1. **Watch early responses** — after starting a job, open its `details_url` to check that labelers understand the instruction as intended
4. **Responses may exceed `responses_per_datapoint`** — concurrent labelers can cause slight overflow
8. **Jobs can pause for manual review or funds** — `start_job` always creates the job, but if its estimated cost exceeds the account balance the job may pause until topped up. A job can also enter manual review (`ManualApproval`), become spend-limited (`SpendLimited`), or be `Blocked` because a rapid was flagged; `get_job_results` reports the state instead of blocking — top up, wait for a reviewer, or unflag the rapid on `details_url` in the app, then check again.
9. **Don't restrict evaluations to English speakers for comprehension** — the instruction, the `context` string and answer options are translated into each labeler's device language automatically, so the global pool understands an English task. Turn this off with `settings.original_language_only: true`. Two exceptions:
   - **Text assets are NOT translated by default** — text datapoints are shown as supplied unless you set `settings.translate_text_assets: true`, which translates them into each labeler's language (always treating source text as English; for non-English text, leave it off and set `filters.languages` on `start_job`). `settings.original_language_only: true` wins over it.
   - **Text inside images and videos is never translated.** To measure it (e.g. rendered text in a generated image), run it as its own job or leaderboard that asks only about that dimension, on an audience filtered with `filters.languages` for the text's language — not `filters.countries`, since a country's labelers don't all read its language. Keep the other dimensions on the unfiltered audience.
   - **`settings.original_language_only: true` needs `filters.languages`** on `start_job` (or on the audience itself): `start_job` rejects the call without a language filter.

Compare and rank three or more AI models on leaderboards. Supports images, videos, audio, and text. To compare just **two** models once, use a comparison job instead.

## Create a benchmark, leaderboards and models

> **The leaderboard question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

- **Skipping the initial run:** never set `skip_initial_run: true` unless the user explicitly asks for it. The initial run evaluates the models already in the benchmark; skipping marks them submitted without comparing them, so a later run evaluates nothing.
- **Batch submission:** submitting multiple unsubmitted models together evaluates them symmetrically in one run (each model compared against every other and the already-submitted field, while two candidates never play each other).
- **Visibility and candidates:** `is_public: false` limits visibility to the benchmark's organization and staff while still pairing normally; `is_candidate: true` plays the field without later models playing it until promoted.

## Testing variants against one baseline

Testing several variants of a model against the same baseline? Use **one benchmark** with the baseline in its field and add each variant with `is_candidate: true`: a candidate plays the field only, never another candidate. A new benchmark per variant uploads the baseline again and pays for its votes again. Check existing benchmarks first, and compare each variant against the baseline in the win/loss matrix. A different resolution or prompt set is a different baseline: give it its own benchmark.

## Settings to consider here

Check these while configuring a leaderboard; add one only when the case fits.

Video models: `settings.play_video_percentage: <int>` (keep clips short, task design rule 5). Text models: `settings.translate_text_assets: true` for English text, else target speakers of the text's language with `filters.languages` (Key Gotcha 9). Rendered text in images is never translated: give it its own leaderboard on a language-filtered audience.

## Responses per matchup (`min_responses_per_matchup`)

Keep `min_responses_per_matchup` at **5 or more** on every leaderboard (default 5; values below 3 are rejected). With 3, one labeler who misreads the question decides a third of a matchup. Pick `level_of_detail` so the budget covers it: one leaderboard needs at least models × (models − 1) / 2 × prompts × `min_responses_per_matchup` responses for one round of every pair on every prompt (3 models, 6 prompts, 5 per matchup = 90).

## Prompts shown to labelers

A prompt shown to labelers (`show_prompt: true`, e.g. on a prompt-alignment leaderboard) is a context: one sentence under 150 characters, holding only what the question checks (task design rule 3). When generation prompts are longer, register a short display text as each benchmark prompt, give it a stable identifier, keep the full generation prompt in your own data, and pair every model's media through `identifiers`.

## Response budgets (`level_of_detail`)

`level_of_detail` accepts a named level or a positive integer response budget. Named levels map to fixed budgets:

| Level | Budget |
|-------|--------|
| `"debug"` | 20 |
| `"low"` | 2,000 |
| `"medium"` | 4,000 |
| `"high"` | 8,000 |
| `"very high"` | 16,000 |

Changing the budget applies to future evaluations — already-computed standings are not recomputed. Changing `vote_aggregation` re-counts already-collected responses immediately (no re-evaluation needed). `included_tags` and `excluded_tags` are fixed at creation — create a new leaderboard to re-scope.
