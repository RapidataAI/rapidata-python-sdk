# Free text jobs

> Part of the Rapidata agent skill: `python -m rapidata skill free_text`. The **Task design rules** and **Key Gotchas** in the main guide (`python -m rapidata skill`) apply to everything here; parameters shared by every job type are in `python -m rapidata skill reference`.

Labelers type an answer.

## Settings to consider here

Check these while writing the job definition; add one only when the case fits. Every setting with its arguments: `python -m rapidata skill settings`.

| The case | Add |
|---|---|
| The answer is a number | `KeyboardNumericSetting()` |
| The question demands a length | `FreeTextMinimumCharactersSetting(n)` / `FreeTextMaxCharactersSetting(n)`, with caution (see below) |
| Videos the labeler must actually watch | `PlayPercentageVideoSetting(percentage)`; keep the clips short (task design rule 5) |

## Create a free text job definition

> **The question:** one criterion, under 80 characters (task design rule 2). Definitions and edge cases go into answer options, markings in the media or qualification examples, never into the instruction.

Ask labelers to answer your instruction with free-form text. No `answer_options`, `a_b_names`, `confidence_threshold`, or `quorum_threshold`. Note: free text answers cannot be graded against a ground truth, so audiences cannot be trained with free text qualification examples.

```python
job_def = client.job.create_free_text_job_definition(
    name="Prompt Collection",
    instruction="What would you like to ask an AI? Please spell out the question.",
    datapoints=["image.jpg"],
    responses_per_datapoint=15,
    contexts=["Optional text context"],
)
```

Free Text has no job-specific parameters — only the core parameters apply. `answer_options`, `a_b_names`, `confidence_threshold`, and `quorum_threshold` are not available.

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

## Examples

### Free Text Job

```python
from rapidata import RapidataClient

client = RapidataClient()
audience = client.audience.get_audience_by_id("global")

job_def = client.job.create_free_text_job_definition(
    name="Prompt Collection",
    instruction="What would you like to ask an AI? Please spell out the question.",
    datapoints=["image.jpg"],
    responses_per_datapoint=15,
)
job = audience.assign_job(job_def)
job.view()
job.display_progress_bar()
results = job.get_results()
```

### Free-Text Length Constraints

Use length constraints sparingly. Free-text responses are already filtered by a built-in reasonableness check, so these settings are usually unnecessary and will reject otherwise valid answers. Only set them when the question genuinely demands a specific length.

```python
from rapidata import (
    RapidataClient,
    FreeTextMinimumCharactersSetting,
    FreeTextMaxCharactersSetting,
)

client = RapidataClient()
audience = client.audience.get_audience_by_id("global")

job_def = client.job.create_free_text_job_definition(
    name="Caption Generation",
    instruction="Describe what's happening in this image in one sentence.",
    datapoints=["scene1.jpg", "scene2.jpg"],
    settings=[
        FreeTextMinimumCharactersSetting(20),
        FreeTextMaxCharactersSetting(200),
    ],
)
job = audience.assign_job(job_def)
