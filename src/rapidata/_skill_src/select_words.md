# Select words jobs

<!-- for: sdk -->
> Part of the Rapidata agent skill: `python -m rapidata skill select_words`. The **Task design rules** and **Key Gotchas** in the main guide (`python -m rapidata skill`) apply to everything here; parameters shared by every job type are in `python -m rapidata skill reference`.

Labelers pick words of a sentence. Audience qualification examples are in `python -m rapidata skill audiences`.
<!-- for: mcp -->
Labelers pick words of a sentence.

## Before you create the job definition

Media goes through `{{call:upload_media}}` first. Creating a job definition builds a draft without spending until you confirm the estimated cost with the user and call `{{call:assign_job}}`. `detailedResults` is omitted from results unless `include_details` is set on `{{call:get_results}}`.
<!-- for: all -->

## Settings to consider here

<!-- for: sdk -->
Check these while writing the job definition; add one only when the case fits. Every setting with its arguments: `python -m rapidata skill settings`.
<!-- for: mcp -->
Check these while writing the job definition; add one only when the case fits.
<!-- for: all -->

| The case | Add |
|---|---|
| Videos the labeler must actually watch | `{{setting:play_video_percentage}}`; keep the clips short (task design rule 5) |

## Create a select words job definition

> **The question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

<!-- for: sdk -->
Ask labelers to select the words from a sentence that match your instruction (e.g., words not depicted in an image). Each datapoint is paired with a `sentence` split by spaces. No `contexts`, `media_contexts`, `data_type`, `answer_options`, `a_b_names`, `confidence_threshold`, or `quorum_threshold`.

```python
job_def = client.job.create_select_words_job_definition(
    name="Image-Text Alignment",
    instruction="Select the words not correctly depicted in the image.",
    datapoints=["img1.jpg", "img2.jpg"],
    sentences=["A cat on a red couch [No_mistakes]", "A blue car in the rain [No_mistakes]"],
    responses_per_datapoint=15,
    private_metadata=[{"id": "abc"}, {"id": "def"}],
)
```

| Parameter | Type | Description |
|-----------|------|-------------|
| `sentences` | list[str] | One sentence per datapoint, split by spaces for labelers to select words from (must have same length as `datapoints`) |

`contexts`, `media_contexts`, `data_type`, `answer_options`, `a_b_names`, `confidence_threshold`, and `quorum_threshold` are not available for select words jobs.

For select words audience examples, use `audience.add_select_words_example(instruction, datapoint, sentence, truths, required_precision=1, required_completeness=1, explanation=None, settings=None)` where `truths` is a `list[int]` of 0-based word indices to select. `required_precision` is the minimum share of selected words that must be correct, `required_completeness` the minimum share of correct words that must be selected (both default `1` = exact match).
<!-- for: mcp -->
Ask labelers to select the words from a sentence that match your instruction (e.g., words not depicted in an image). Each datapoint is paired with a `sentence` split by spaces.
<!-- for: all -->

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

<!-- for: sdk -->
## Examples

### Select Words Job

```python
from rapidata import RapidataClient

IMAGES = ["img1.jpg", "img2.jpg", "img3.jpg", "img4.jpg"]
PROMPTS = [
    "The black camera was next to the white tripod.",
    "Four cars on the street.",
    "Car is bigger than the airplane.",
    "One cat and two dogs sitting on the grass.",
]
SENTENCES = [p + " [No_mistakes]" for p in PROMPTS]

client = RapidataClient()
audience = client.audience.get_audience_by_id("global")

job_def = client.job.create_select_words_job_definition(
    name="Image-Text Alignment",
    instruction="Select the words that the image does not show.",
    datapoints=IMAGES,
    sentences=SENTENCES,
    responses_per_datapoint=15,
)
job = audience.assign_job(job_def)
job.view()
job.display_progress_bar()
results = job.get_results()
```
