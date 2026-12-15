# Comparison jobs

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

## Create a comparison job definition

> **The question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

Compare two items and choose the better one.

## Before you create the job definition

Media goes through `upload_media` first. Pass one object per pair in `datapoints`, with `media` set to `[a, b]` (two asset references), plus optional `context`, `media_context` and `metadata`. Pass `a_b_names` to name the two sides in the results instead of A and B. `create_comparison_job_definition` creates a draft and does not spend until you confirm the estimated cost with the user and call `start_job`.

## Settings to consider here

Check these while writing the job definition; add one only when the case fits.

| The case | Add |
|---|---|
| Both options are edits of one original image | `settings.reference_overlay: true`, with that original as the only image in each datapoint's `media_context` |
| Labelers may honestly see no difference | `settings.allow_neither_both: true` (an "Unsure" button after 5 seconds) |
| Videos the labeler must actually watch | `settings.play_video_percentage: <int>`; keep the clips short (task design rule 5). `settings.disable_autoloop: true` stops looping |
| 360° or panorama media | `settings.compare_equirectangular: true` / `settings.compare_panorama: true` |
| English text options | `settings.translate_text_assets: true`, so labelers read them in their own language |
| Text in a language other than English (datapoints, context or a question written in that language) | `filters.languages` on `start_job` (e.g. `["de"]`). `settings.original_language_only: true` needs that filter (Key Gotcha 9) |
| A reference image the labeler must see while judging | `settings.pin_context_media: true`, only if the preview shows enough space |

## Adaptive stopping (the compare default)

Compare jobs do not collect a fixed 10 responses by default: leave `responses_per_datapoint` out and each pair stops at its first settled verdict. Pass an integer (at least 10) only for a fixed count. Read `adaptiveStoppingState.verdict` (`Decided` / `Ambiguous` / `Undecided` / `Open`) rather than `winner` on adaptive results: `Ambiguous` means the pair is genuinely close, not that too few responses came in.

- Each response is weighted by the labeler's user score. The SDK only sends the parameters and passes the state through; never recompute it.
- After every response the pair gets a verdict once it is settled: `Decided` (a winner, wrong with probability below `1 - min_confidence`), `Ambiguous` (the true split lies inside the band, 20/80–80/20 by default), or `Undecided` at `max_responses`. A winner takes priority over ambiguous, so a 70/30 pair can still be `Decided`; the threshold only decides which pairs may stop as ambiguous.
- Unanimous pairs stop after 7 responses, 50/50 pairs at about 16, ~21 per pair on average, ~31 for the hardest pairs (split around 35/65). `max_responses` is a safety cap the defaults never reach (the longest possible run is under 80 responses) — don't tune it.
- For now there is no forecast for the expected response count, so cost estimates and progress use the `max_responses` setting per pair, which is well above the expected cost.

Each adaptive compare result gets `adaptiveStoppingState`:

```json
"adaptiveStoppingState": {
  "verdict": "Decided",
  "winners": ["1"],
  "outcomes": {
    "0": { "weight": 1.485, "lower": 0.004, "upper": 0.496 },
    "1": { "weight": 10.515, "lower": 0.504, "upper": 0.996 }
  },
  "responseCount": 12, "minConfidence": 0.9, "ambiguityThreshold": 0.64
}
```

- `outcomes` keys: `"0"` = first asset of the pair, `"1"` = second. `winners` holds those keys; non-empty only for `Decided`
- `verdict`: `Decided` · `Ambiguous` · `Undecided` (`outcomes` may be empty if every response was a skip) · `Open` (still collecting, or the job was paused or stopped first). The first non-`Open` verdict is frozen with its outcomes and `responseCount`
- `weight`: user-score-weighted responses, scaled to sum to `responseCount`. `lower`/`upper`: the range the option's long-run response share lies in with `min_confidence` certainty; it narrows with every response. Wholly above 0.5 → `Decided`; wholly inside the toss-up zone (~0.2–0.8 by default) → `Ambiguous`
- The key is absent (never `null`) on a datapoint without a state; read it with `.get()`. The value is passed through verbatim: unknown fields and `null` values are kept, and `verdict` may gain new values — don't validate it strictly. There is no `stoppingState` key
- Never recompute the verdict client-side

## Results

```json
{
  "info": { "type": "Compare", "name": "Image Comparison", "instruction": "Which image is higher quality?", "version": "4.1.0" },
  "results": [
    {
      "context": "A small blue book...",
      "winner": "model_b.jpg",
      "winnerIndex": 1,
      "weightedWinner": "model_b.jpg",
      "weightedWinnerIndex": 1,
      "winner_index": 1,
      "assetUrls": {
        "model_a.jpg": "https://assets.rapidata.ai/<random-uuid>.jpg",
        "model_b.jpg": "https://assets.rapidata.ai/<random-uuid>.jpg"
      },
      "aggregatedResults": { "model_a.jpg": 3, "model_b.jpg": 5 },
      "aggregatedResultsRatios": { "model_a.jpg": 0.375, "model_b.jpg": 0.625 },
      "summedUserScores": { "model_a.jpg": 1.0, "model_b.jpg": 2.5 },
      "summedUserScoresRatios": { "model_a.jpg": 0.286, "model_b.jpg": 0.714 },
      "adaptiveStoppingState": {
        "verdict": "Decided", "winners": ["1"],
        "outcomes": { "0": { "weight": 2.4, "lower": 0.03, "upper": 0.48 }, "1": { "weight": 5.6, "lower": 0.52, "upper": 0.97 } },
        "responseCount": 8, "minConfidence": 0.9, "ambiguityThreshold": 0.64
      },
      "detailedResults": [
        {
          "votedFor": "model_b.jpg",
          "userDetails": {
            "country": "US", "language": "en",
            "userScores": { "global": 0.75 },
            "demographics": { "age": "25-34", "gender": "Female" }
          }
        }
      ]
    }
  ],
  "summary": { "A_wins_total": 5, "B_wins_total": 3 }
}
```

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
| `settings.reference_overlay` | `true` | Show a single original image from media_context over both edited image options with a toggle. |
| `settings.compare_panorama` | `true` | Render comparison media in the 360-degree panorama viewer. |
| `settings.compare_equirectangular` | `true` | Render comparison media in the 360-degree equirectangular viewer. |
