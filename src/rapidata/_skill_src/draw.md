# Draw jobs

<!-- for: sdk -->
> Part of the Rapidata agent skill: `python -m rapidata skill draw`. The **Task design rules** and **Key Gotchas** in the main guide (`python -m rapidata skill`) apply to everything here; parameters shared by every job type are in `python -m rapidata skill reference`.

Labelers color in regions of an image. Audience qualification examples are in `python -m rapidata skill audiences`.
<!-- for: mcp -->
Labelers color in regions of an image.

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
| Media that may have no error at all | `{{setting:no_mistake_option}}`, a "No mistakes" button |
| Videos the labeler must actually watch | `{{setting:play_video_percentage}}`; keep the clips short (task design rule 5) |

## Create a draw job definition

> **The question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

<!-- for: sdk -->
Ask labelers to draw (color in) regions of an image that match your instruction. Results are the set of drawn lines per datapoint. No `answer_options`, `a_b_names`, `data_type`, `confidence_threshold`, or `quorum_threshold`.

```python
job_def = client.job.create_draw_job_definition(
    name="Artifact Drawing",
    instruction="Color in any visual glitches or errors in the image.",
    datapoints=["img1.jpg", "img2.jpg"],
    responses_per_datapoint=35,
    contexts=["Optional context 1", "Optional context 2"],
    media_contexts=[["optional_ref1.jpg"], ["optional_ref2.jpg"]],
    private_metadata=[{"id": "abc"}, {"id": "def"}],
)
```

Draw has no job-specific parameters — only the core parameters apply. `data_type`, `answer_options`, `a_b_names`, `confidence_threshold`, and `quorum_threshold` are not available for draw jobs. `datapoints` is `list[str]`.

For draw audience examples, use `audience.add_draw_example(instruction, datapoint, truths, context=None, media_context=None, explanation=None, settings=None)` where `truths` is a `list[Box]` (import `Box` from `rapidata`); coordinates are image ratios (0.0–1.0), and labelers pass when their lines fall within a box.
<!-- for: mcp -->
Ask labelers to draw (color in) regions of an image that match your instruction. Results are the set of drawn lines per datapoint.
<!-- for: all -->

### Draw results

Results have `"type": "Draw"`. Each datapoint's `aggregatedResults` is a list of lines, every line from every labeler: `{ "size": 12, "points": [ { "x": 83.85, "y": 79.45 }, ... ] }` (`size` = brush size). `x` / `y` are **percentages** (0–100) of the image width and height. The per-labeler key is `detailedResults[].lines` (empty when they marked it not applicable); `notApplicable` counts those labelers.

<!-- for: sdk -->
## Examples

### Draw Job

```python
from rapidata import RapidataClient

client = RapidataClient()

# Simple: use the ready-to-go global pool
audience = client.audience.get_audience_by_id("global")

job_def = client.job.create_draw_job_definition(
    name="Artifact Drawing",
    instruction="Color in any visual glitches or errors in the image.",
    datapoints=["img1.jpg", "img2.jpg", "img3.jpg"],
    responses_per_datapoint=35,
)
job = audience.assign_job(job_def)
job.view()
job.display_progress_bar()
results = job.get_results()
```

For a custom draw audience, follow the custom-audience example in `python -m rapidata skill locate` with `audience.add_draw_example(...)` (same `truths=list[Box]` shape).
