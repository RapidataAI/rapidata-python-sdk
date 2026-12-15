# Ranking jobs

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

## Create a ranking job definition

> **The question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

## Before you create the job definition

Media goes through `upload_media` first. Group items into one list per independent ranking (with optional per-ranking `context` and `media_context`). Creating a ranking job definition builds a draft without spending until you confirm the estimated cost with the user and call `start_job`.

## Settings to consider here

Check these while writing the job definition; add one only when the case fits.

Ranking is checked as a comparison for settings, so comparison settings apply: `settings.allow_neither_both: true`, `settings.play_video_percentage: <int>`, `settings.disable_autoloop: true`, `settings.compare_equirectangular: true`, `settings.compare_panorama: true`, `settings.translate_text_assets: true`, `settings.original_language_only: true` (with `filters.languages` on `start_job`), and `settings.pin_context_media: true`.

## Ranking parameters

- `comparison_budget_per_ranking`: total comparisons per ranking group.
- `responses_per_comparison`: responses per individual comparison (default `1`), instead of `responses_per_datapoint`.
- `random_comparisons_ratio`: ratio of random vs targeted comparisons (`0`–`1`, default `0.5`). Ignored for rankings of ≤10 datapoints (see below).
- Context and media context are attached **per ranking group**, not per individual item.

**Matchup behavior by ranking size.** How a ranking group is compared depends on how many datapoints it holds:

- **More than 10 datapoints:** matched adaptively (Elo-style) within `comparison_budget_per_ranking`; `random_comparisons_ratio` applies as described above.
- **10 or fewer datapoints:** every unique pair is compared, with the budget spread evenly across pairs (the total is rounded down to a multiple of the pair count; every pair is compared at least once even if the budget is smaller than the pair count). `random_comparisons_ratio` does **not** apply in this case.

## Results

One `results` entry **per ranking** (per inner list of `datapoints`), not per matchup. There is no top-level `summary`.

```json
{
  "info": { "type": "Ranking", "name": "Image Quality Ranking", "instruction": "Which image looks better?", "version": "4.1.0" },
  "results": [
    {
      "group": "0",
      "context": "Optional context",
      "summary": { "img3.jpg": 1335, "img1.jpg": 1200, "img2.jpg": 1064 },
      "results": [
        {
          "winner": "img3.jpg", "winnerIndex": 1, "weightedWinner": "img3.jpg", "weightedWinnerIndex": 1,
          "assetUrls": { "img1.jpg": "https://assets.rapidata.ai/<random-uuid>.jpg", "img3.jpg": "https://assets.rapidata.ai/<random-uuid>.jpg" },
          "aggregatedResults": { "img1.jpg": 0, "img3.jpg": 1 },
          "aggregatedResultsRatios": { "img1.jpg": 0.0, "img3.jpg": 1.0 },
          "summedUserScores": { "img1.jpg": 0.0, "img3.jpg": 0.73 },
          "summedUserScoresRatios": { "img1.jpg": 0.0, "img3.jpg": 1.0 },
          "detailedResults": [ { "votedFor": "img3.jpg", "userDetails": { "country": "DE", "language": "de", "userScores": { "global": 0.73 } } } ]
        }
      ]
    }
  ]
}
```

`group` is the ranking's index in `datapoints`, as a string. `summary` is **the ranking**: each datapoint's identifier → Elo score, highest first, starting from 1200. The inner `results` are the matchups, shaped like Comparison datapoints (no `adaptiveStoppingState`, no `winner_index`). If two datapoints in one ranking share a file name, every identifier in it gets an index prefix (`0/img.jpg`, `1/img.jpg`).

`detailedResults` is omitted unless `include_details` is set on `get_job_results`.

## Every setting of this job type

Pass the ones you need in `settings` and leave out the rest.

| Setting | Value | What it does |
|---|---|---|
| `settings.play_video_percentage` | integer, 0 to 95 | Percentage of the video (0-95) labelers must watch before answering. |
| `settings.disable_autoloop` | `true` | Stop videos from looping automatically after playback finishes. |
| `settings.mute_video` | `true` | Start videos muted. |
| `settings.markdown` | `true` | Render markdown formatting in text datapoints. |
| `settings.original_language_only` | `true` | Skip machine translation and show the task in its original language. Requires filters.languages. |
| `settings.translate_text_assets` | `true` | Machine-translate English text datapoints and text contexts into each labeler's language. |
| `settings.swap_context_instruction` | `true` | Show the instruction above the context instead of the context above the instruction. |
| `settings.pin_context_media` | `true` | Keep the context image or video pinned next to the task instead of inside the collapsible drawer. |
| `settings.no_instruction_display` | `true` | Hide the instruction text from the task screen. |
| `settings.no_mistake_option` | `true` | Add a 'No mistakes' button so labelers can confirm the media has no errors. |
| `settings.allow_neither_both` | `true` | Show an 'Unsure' button (neither/both) after 5 seconds when both options look equal. |
| `settings.compare_panorama` | `true` | Render comparison media in the 360-degree panorama viewer. |
| `settings.compare_equirectangular` | `true` | Render comparison media in the 360-degree equirectangular viewer. |
