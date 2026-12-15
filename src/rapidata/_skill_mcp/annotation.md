# Locate, draw, select words and free text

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

Locate: labelers tap points. Draw: labelers color in regions. Select words: labelers pick words of a sentence. Free text: labelers type an answer.

## Before you create the job definition

Media goes through `upload_media` first. Creating a job definition builds a draft without spending until you confirm the estimated cost with the user and call `start_job`. `detailedResults` is omitted from results unless `include_details` is set on `get_job_results`.

## Settings to consider here

Check these while writing the job definition; add one only when the case fits.

| The case | Add |
|---|---|
| Locate: how many points a labeler may tap | `settings.locate_max_points: <int>` (default 3) / `settings.locate_min_points: <int>` (default 1) |
| Locate or draw on media that may have no error at all | `settings.no_mistake_option: true`, a "No mistakes" button |
| Free text: the answer is a number | `settings.keyboard_numeric: true` |
| Free text: the question demands a length | `settings.free_text_minimum_characters: <int>` / `settings.free_text_max_characters: <int>`, with caution (see Free Text) |
| Videos the labeler must actually watch | `settings.play_video_percentage: <int>`; keep the clips short (task design rule 5) |

## Locate

> **The question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

Ask labelers to tap on the points in a datapoint that match your instruction. Results are the set of tapped coordinates per datapoint.

## Draw

> **The question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

Ask labelers to draw (color in) regions of an image that match your instruction. Results are the set of drawn lines per datapoint.

### Locate and draw results

```json
{
  "info": { "type": "Locate", "name": "Artifact Detection", "instruction": "Tap on any visual glitches.", "version": "4.1.0" },
  "results": [
    {
      "identifier": "img1.jpg", "originalFileName": "img1.jpg", "assetUrl": "https://assets.rapidata.ai/<random-uuid>.jpg",
      "notApplicable": 1, "notApplicableRatio": 0.0286,
      "aggregatedResults": [ { "x": 68.1007, "y": 32.4029 }, { "x": 23.3924, "y": 31.883 } ],
      "detailedResults": [ { "locations": [ { "x": 68.1007, "y": 32.4029 } ], "userDetails": { "country": "ES", "language": "es", "userScores": { "global": 0.67 } } } ]
    }
  ]
}
```

`x` / `y` are **percentages** (0–100) of the image width and height. `aggregatedResults` is every point from every labeler, flattened and not clustered; `detailedResults[].locations` is one labeler's points (empty when they marked it not applicable). `notApplicable` counts those labelers.

Draw (`"type": "Draw"`) has the same shape with lines instead of points: `aggregatedResults` is a list of `{ "size": 12, "points": [ { "x": 83.85, "y": 79.45 }, ... ] }` (`size` = brush size), and the per-labeler key is `detailedResults[].lines`.

## Select Words

> **The question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

Ask labelers to select the words from a sentence that match your instruction (e.g., words not depicted in an image). Each datapoint is paired with a `sentence` split by spaces.

### Select words results

```json
{
  "info": { "type": "SelectWords", "name": "Image-Text Alignment", "instruction": "Select the words not shown in the image.", "version": "4.1.0" },
  "results": [
    {
      "identifier": "img1.jpg", "originalFileName": "img1.jpg", "assetUrl": "https://assets.rapidata.ai/<random-uuid>.jpg",
      "sentence": "Four cars on the street.",
      "aggregatedResults": [
        { "word": "Four", "wordIndex": 0, "selectedAmount": 0 },
        { "word": "cars", "wordIndex": 1, "selectedAmount": 4 }
      ],
      "detailedResults": [ { "selectedWords": [ { "word": "cars", "wordIndex": 1 } ], "userDetails": { "country": "BR", "language": "pt", "userScores": { "global": 0.71 } } } ]
    }
  ]
}
```

`aggregatedResults` has one entry per word of the sentence, in order, including unselected words. Match on `wordIndex` (position after splitting by spaces), not `word`, when a word repeats.

## Free Text

> **The question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

Ask labelers to answer your instruction with free-form text. Free text answers cannot be graded against a ground truth, so audiences cannot be trained with free text qualification examples.

Use length constraints (`settings.free_text_minimum_characters: <int>` / `settings.free_text_max_characters: <int>`) sparingly: free-text responses already pass through a built-in reasonableness check, so tightening bounds is usually unnecessary and rejects otherwise valid answers.

### Free text results

```json
{
  "info": { "type": "FreeText", "name": "Prompt generation", "instruction": "What would you like to ask an AI?", "version": "4.1.0" },
  "results": [
    {
      "identifier": "img1.png", "originalFileName": "img1.png", "assetUrl": "https://assets.rapidata.ai/<random-uuid>.png",
      "aggregatedResults": [ "How do I bake bread?", "What is the tallest mountain?" ],
      "detailedResults": [ { "answerText": "How do I bake bread?", "userDetails": { "country": "US", "language": "en", "userScores": { "global": 0.81 } } } ]
    }
  ]
}
```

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
| `settings.free_text_minimum_characters` | integer, 1 or more | Minimum number of characters required in a free-text answer. Only for free text. |
| `settings.free_text_max_characters` | integer, 1 or more | Maximum number of characters allowed in a free-text answer. Only for free text. |
| `settings.keyboard_numeric` | `true` | Open a numeric keyboard on mobile devices for free-text answers. Only for free text. |
| `settings.locate_min_points` | integer, 1 or more | Minimum number of points a labeler must place on a locate task. Only for locate. |
| `settings.locate_max_points` | integer, 1 or more | Maximum number of points a labeler can place on a locate task. Only for locate. |
