# Classification jobs

<!-- for: sdk -->
> Part of the Rapidata agent skill: `python -m rapidata skill classification`. The **Task design rules** and **Key Gotchas** in the main guide (`python -m rapidata skill`) apply to everything here; parameters shared by every job type are in `python -m rapidata skill reference`.

<!-- for: all -->
## Create a classification job definition

> **The question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

Labelers pick exactly one of the answer options; the task screen allows only one, so the instruction never needs to say so.

**Several things to check?** Ask what is wrong and make each item an answer option, with `"Nothing"` and `"Can't tell"`: `"What is wrong with the person's body?"` → `["Extra or missing part", "Malformed hand or foot", "Malformed face", "Fused body parts", "Nothing", "Can't tell"]`. This gives two results from one job: the votes per option say which defect labelers saw, and the votes for all defect options added together say whether the item has any defect at all. A labeler picks one option, so when two defects often appear together and you need the rate of each, create one Yes/No job definition per defect instead.

<!-- for: sdk -->
```python
from rapidata import NoShuffleSetting

job_def = client.job.create_classification_job_definition(
    name="Image Classification",
    instruction="What animal is in this image?",
    answer_options=["Cat", "Dog", "Bird", "Other"],
    datapoints=["img1.jpg", "img2.jpg"],
    data_type="media",              # "media" (default) or "text" — text assets are NOT translated unless TranslateTextAssetsSetting is added
    responses_per_datapoint=10,     # Fixed count, or QuorumStopping(threshold=7, max_responses=10) to stop once 7 agree
    contexts=["Optional context 1", "Optional context 2"],  # one per datapoint
    media_contexts=[["optional_ref1.jpg"], ["optional_ref2.jpg"]],
    settings=[NoShuffleSetting()],         # Keep answer order
    failure_tolerance=0.01,         # Optional: fraction of datapoints allowed to fail the upload
    private_metadata=[{"id": "abc"}, {"id": "def"}],
)
```

<!-- for: mcp -->
## Before you create the job definition

Media goes through `{{call:upload_media}}` first. Pass one object per datapoint in `datapoints` (with `media`, and optional `context`, `media_context` and `metadata`), and 2–8 unique `answer_options`. Omit `datapoints` only for a genuinely text-only question with no media. `{{call:create_classification}}` creates a draft and does not spend until you confirm the estimated cost with the user and call `{{call:assign_job}}`.

<!-- for: all -->
## Settings to consider here

<!-- for: sdk -->
Check these while writing the job definition; add one only when the case fits. Every setting with its arguments: `python -m rapidata skill settings`.
<!-- for: mcp -->
Check these while writing the job definition; add one only when the case fits.
<!-- for: all -->

| The case | Add |
|---|---|
| Ordered options: ratings, Likert scales, "how much" | `{{setting:no_shuffle}}`, since options are shuffled otherwise |
<!-- for: sdk -->
| English text datapoints (`data_type="text"`) | `{{setting:translate_text_assets}}`, so labelers read them in their own language |
| Text in a language other than English (datapoints, context or a question written in that language) | A `LanguageFilter` for that language on the audience, e.g. `client.audience.get_audience_by_id("global").filter([LanguageFilter(["de"])])`. `OriginalLanguageOnlySetting()` needs that filter, else `assign_job` raises `ValueError` (Key Gotcha 9) |
<!-- for: mcp -->
| English text datapoints | `{{setting:translate_text_assets}}`, so labelers read them in their own language |
| Text in a language other than English (datapoints, context or a question written in that language) | `{{filter:language}}` on `{{call:assign_job}}` (e.g. `["de"]`). `{{setting:original_language_only}}` needs that filter (Key Gotcha 9) |
<!-- for: all -->
| Videos the labeler must actually watch | `{{setting:play_video_percentage}}`; keep the clips short (task design rule 5). `{{setting:disable_autoloop}}` stops looping |
| 360° media | `{{setting:classify_equirectangular}}` |
| Text with markdown formatting | `{{setting:markdown}}` |

<!-- for: sdk -->
## Classification-specific parameters

| Parameter | Type | Description |
|-----------|------|-------------|
| `answer_options` | list[str] \| list[list[str]] | Categories to choose from. Pass one list per datapoint (same length as `datapoints`) to show different options per datapoint; 2–8 unique options each |

## Adaptive stopping

Classification defaults to 10 fixed responses. Pass `responses_per_datapoint=AdaptiveStopping()` to stop each item at a settled verdict or the default cap of 100 responses. Two options behave like a compare pair (~21 responses on average). With three or more it never costs less than the fixed 10: an item everyone agrees on needs 10 responses with 3 options, 16 with 5 and 26 with 8, a close call can run to the cap, and `estimated_cost` counts the cap. Set `max_responses` to bound it. Import `AdaptiveStopping` from `rapidata`. Read `adaptiveStoppingState` on each result for the verdict, winners, outcomes and response count.

## Quorum stopping

Stop collecting responses once a fixed number of responses agree on the same answer.

```python
from rapidata import QuorumStopping

job_def = client.job.create_classification_job_definition(
    name="Animal Classification",
    instruction="What animal is in this image?",
    answer_options=["Cat", "Dog"],
    datapoints=["pet1.jpg", "pet2.jpg"],
    responses_per_datapoint=QuorumStopping(threshold=7, max_responses=10),
)
```

A datapoint stops when:
1. `threshold` responses agree on the same answer, **OR**
2. Quorum becomes mathematically impossible (e.g. responses are too split to reach the threshold), **OR**
3. `max_responses` total responses are collected

`QuorumStopping` is a frozen dataclass; both fields are positive ints and `threshold` ≤ `max_responses`, else `ValueError`. Other job types than classification and compare raise `ValueError`.

Quorum stopping works on comparison jobs too; there it replaces the adaptive default.

<!-- for: all -->
## Results

```json
{
  "info": { "type": "Classification", "version": "3.0.0" },
  "results": [
    {
      "identifier": "image1.jpg",
      "originalFileName": "image1.jpg",
      "assetUrl": "https://assets.rapidata.ai/<random-uuid>.jpg",
      "aggregatedResults": { "Cat": 15, "Dog": 8 },
      "aggregatedResultsRatios": { "Cat": 0.6522, "Dog": 0.3478 },
      "summedUserScores": { "Cat": 9.5, "Dog": 4.2 },
      "summedUserScoresRatios": { "Cat": 0.6934, "Dog": 0.3066 },
      "confidencePerCategory": { "Cat": 0.989, "Dog": 0.011 },
      "detailedResults": [
        { "selectedCategory": "Cat", "userDetails": { "country": "US", "language": "en", "userScores": { "global": 0.75 } } }
      ]
    }
  ],
  "summary": { "Cat": 15, "Dog": 8 }
}
```

<!-- for: sdk -->
`identifier` is the source URL, the original file name, or the text of the datapoint; `summary` is the category counts summed over all datapoints. `confidencePerCategory` appears only with `confidence_threshold`.

## Examples

### Simple Classification

```python
from rapidata import RapidataClient

client = RapidataClient()
audience = client.audience.get_audience_by_id("global")

job_def = client.job.create_classification_job_definition(
    name="Image Classification",
    instruction="What's in this image?",
    answer_options=["Cat", "Dog", "Bird"],
    datapoints=["img1.jpg", "img2.jpg"],
)
job = audience.assign_job(job_def)
job.view()
job.display_progress_bar()
results = job.get_results()
df = results.to_pandas()
```

### Classification with Likert Scale

```python
from rapidata import RapidataClient, NoShuffleSetting

client = RapidataClient()
audience = client.audience.get_audience_by_id("global")

job_def = client.job.create_classification_job_definition(
    name="Quality Rating",
    instruction="How well does the video match the description?",
    answer_options=["1: Poor", "2: Fair", "3: Good", "4: Excellent"],
    datapoints=["video1.mp4", "video2.mp4"],
    contexts=["A cat playing piano", "A sunset over the ocean"],
    responses_per_datapoint=15,
    settings=[NoShuffleSetting()],  # Critical for ordered scales
)
job = audience.assign_job(job_def)
```
<!-- for: mcp -->
`identifier` is the uploaded asset reference or the text of the datapoint; `summary` is the category counts summed over all datapoints. `detailedResults` is omitted unless `include_details` is set on `{{call:get_results}}`.
