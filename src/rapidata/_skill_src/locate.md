# Locate jobs

<!-- for: sdk -->
> Part of the Rapidata agent skill: `python -m rapidata skill locate`. The **Task design rules** and **Key Gotchas** in the main guide (`python -m rapidata skill`) apply to everything here; parameters shared by every job type are in `python -m rapidata skill reference`.

Labelers tap points on a datapoint. Audience qualification examples are in `python -m rapidata skill audiences`.
<!-- for: mcp -->
Labelers tap points on a datapoint.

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
| How many points a labeler may tap | `{{setting:locate_max_points}}` (default 3) / `{{setting:locate_min_points}}` (default 1) |
| Media that may have no error at all | `{{setting:no_mistake_option}}`, a "No mistakes" button |
| Videos the labeler must actually watch | `{{setting:play_video_percentage}}`; keep the clips short (task design rule 5) |

## Create a locate job definition

> **The question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

<!-- for: sdk -->
Ask labelers to tap on the points in a datapoint that match your instruction. Results are the set of tapped coordinates per datapoint. No `answer_options`, `a_b_names`, `data_type`, `confidence_threshold`, or `quorum_threshold`.

```python
from rapidata import LocateMaxPointsSetting

job_def = client.job.create_locate_job_definition(
    name="Artifact Detection",
    instruction="Tap on any visual glitches or errors in the image.",
    datapoints=["img1.jpg", "img2.jpg"],
    responses_per_datapoint=35,
    contexts=["Optional context 1", "Optional context 2"],
    media_contexts=[["optional_ref1.jpg"], ["optional_ref2.jpg"]],
    settings=[LocateMaxPointsSetting(5)],
    private_metadata=[{"id": "abc"}, {"id": "def"}],
)
```

Locate has no job-specific parameters — only the core parameters apply. `data_type`, `answer_options`, `a_b_names`, `confidence_threshold`, and `quorum_threshold` are not available for locate jobs. `datapoints` is `list[str]` (one item per row).

For locate audience examples, use `audience.add_locate_example(instruction, datapoint, truths, context=None, media_context=None, explanation=None, settings=None)` where `truths` is a `list[Box]` (import `Box` from `rapidata`); coordinates are image ratios (0.0–1.0).
<!-- for: mcp -->
Ask labelers to tap on the points in a datapoint that match your instruction. Results are the set of tapped coordinates per datapoint.
<!-- for: all -->

### Locate results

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

<!-- for: sdk -->
## Examples

### Locate Job

```python
from rapidata import RapidataClient

client = RapidataClient()

# Simple: use the ready-to-go global pool
audience = client.audience.get_audience_by_id("global")

job_def = client.job.create_locate_job_definition(
    name="Artifact Detection",
    instruction="Tap on any visual glitches or errors in the image.",
    datapoints=["img1.jpg", "img2.jpg", "img3.jpg"],
    responses_per_datapoint=35,
)
job = audience.assign_job(job_def)
job.view()
job.display_progress_bar()
results = job.get_results()
```

Custom audience with locate qualification examples:

```python
from rapidata import RapidataClient, Box

client = RapidataClient()

audience = client.audience.create_audience(name="Artifact Detection Audience", min_tasks=3)

EXAMPLES = [
    ("example1.jpg", [Box(x_min=0.44, y_min=0.42, x_max=0.58, y_max=0.63)]),
    ("example2.jpg", [Box(x_min=0.07, y_min=0.37, x_max=0.39, y_max=0.71)]),
    ("example3.jpg", [Box(x_min=0.04, y_min=0.10, x_max=0.31, y_max=0.28)]),
]

for datapoint, truths in EXAMPLES:
    audience.add_locate_example(
        instruction="Tap on any visual glitches or errors in the image.",
        datapoint=datapoint,
        truths=truths,
        explanation="The artifact is within the highlighted region.",
    )

audience.start_recruiting()  # required — a job assigned before this can never receive responses

job_def = client.job.create_locate_job_definition(
    name="Artifact Detection",
    instruction="Tap on any visual glitches or errors in the image.",
    datapoints=["img1.jpg", "img2.jpg", "img3.jpg"],
    responses_per_datapoint=35,
)
job = audience.assign_job(job_def)
job.view()
job.display_progress_bar()
results = job.get_results()
```
