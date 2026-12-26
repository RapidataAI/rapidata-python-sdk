# Job Definition Parameter Reference

This guide provides a comprehensive reference for all parameters available when creating job definitions in the Rapidata Python SDK.

## Overview

When creating a job definition, you'll use parameters to control:

- **What data** is shown to labelers (datapoints, contexts)
- **How many responses** you need (responses_per_datapoint)
- **How tasks are displayed** (settings)
- **When to stop collecting** (`responses_per_datapoint`: an `int`, `AdaptiveStopping` or `QuorumStopping`)

---

## Core Parameters

These parameters are required or commonly used across all job types.

### `name`

| Property | Value |
|----------|-------|
| **Type** | `str` |
| **Required** | Yes |

A descriptive name for your job definition. Used to identify the job in the Rapidata Dashboard and when retrieving jobs programmatically. This name is **not shown to labelers**.

```python
name="Image Quality Rating v2 - January Batch"
```

---

### `instruction`

| Property | Value |
|----------|-------|
| **Type** | `str` |
| **Required** | Yes |

The task instruction shown to labelers. This should clearly explain what action they need to take.

**Best Practices:**

- Be specific and unambiguous
- Use action verbs ("Select", "Choose", "Identify")
- For comparisons, use comparative language ("Which looks better?")
- See [Human Prompting](human_prompting.md) for detailed guidance

```python
instruction="Which image follows the prompt more accurately?"
```

---

### `datapoints`

| Property | Value |
|----------|-------|
| **Type** | `list[str \| UploadedAsset]` or `list[list[str \| UploadedAsset]]` |
| **Required** | Yes |

The data to be labeled. The format depends on the job type:

| Job Type | Format | Description |
|----------|--------|-------------|
| Classification | `list[str]` | Single items to classify |
| Compare | `list[list[str]]` | Pairs of items (exactly 2 per inner list) |
| Locate | `list[str]` | Single items to locate within |
| Draw | `list[str]` | Single items to draw on |
| Select Words | `list[str]` | Single items, each paired with a sentence from `sentences` |
| Free Text | `list[str]` | Single items to answer about |
| Ranking | `list[list[str]]` | Independent rankings (each inner list is one set to rank) |

**Supported Formats:**

- Public URLs (https://...)
- Local file paths (will be uploaded automatically)
- `UploadedAsset` references from `client.asset.upload(...)` (used as-is, never uploaded again)

```python
# Classification - list of single items
datapoints=["https://example.com/img1.jpg", "https://example.com/img2.jpg"]

# Compare - list of pairs
datapoints=[
    ["https://example.com/a1.jpg", "https://example.com/b1.jpg"],
    ["https://example.com/a2.jpg", "https://example.com/b2.jpg"],
]

# Upload once, then reuse the reference in any number of job definitions
baseline = client.asset.upload("baseline.jpg")
datapoints=[[baseline, "https://example.com/b1.jpg"], [baseline, "https://example.com/b2.jpg"]]
```

An `UploadedAsset` is media, so it cannot be used with `data_type="text"`.

---

### `responses_per_datapoint`

| Property | Value |
|----------|-------|
| **Type** | `int`, `AdaptiveStopping` or `QuorumStopping` (classification and compare) |
| **Required** | No |
| **Default** | `AdaptiveStopping()` for compare jobs, `10` otherwise |

How many responses to collect for each datapoint.

- An `int` collects exactly that many. The actual number may slightly exceed it due to concurrent labelers.
- `AdaptiveStopping()` stops each classification item or compare pair at a settled verdict or the response cap. Compare pairs average about 21 responses.
- `QuorumStopping(threshold, max_responses)` stops once `threshold` responses agree.

The API accepts 10 or more, as a fixed count or as the maximum of a stopping rule. A lower number raises a `ValueError` before anything is uploaded, unless fewer responses are enabled for your organization (contact info@rapidata.ai). Ranking jobs are not bound by this.

**Related:** [Adaptive Stopping](confidence_stopping.md)

```python
from rapidata import AdaptiveStopping, QuorumStopping

responses_per_datapoint=15                                               # fixed
responses_per_datapoint=AdaptiveStopping(ambiguity_threshold=0.75)  # for compare: fewer pairs called a toss-up, more responses
responses_per_datapoint=QuorumStopping(threshold=7, max_responses=10)
```

---

## Data Type

### `data_type`

| Property | Value |
|----------|-------|
| **Type** | `Literal["media", "text"]` |
| **Required** | No |
| **Default** | `"media"` |

Specifies how datapoints should be interpreted and displayed.

| Value | Description |
|-------|-------------|
| `"media"` | Datapoints are URLs or paths to images, videos, or audio files |
| `"text"` | Datapoints are raw text strings to be displayed directly |

```python
# Comparing two text responses
job_definition = client.job.create_compare_job_definition(
    name="LLM Response Comparison",
    instruction="Which response is more helpful?",
    datapoints=[
        ["Response A text here...", "Response B text here..."],
    ],
    data_type="text",
)
```

Text datapoints are shown exactly as supplied. To translate them into each labeler's language, add [`TranslateTextAssetsSetting()`](#translatetextassetssetting); the source text is assumed to be English.

---

## Context Parameters

Context parameters allow you to provide additional information alongside each datapoint.

### `contexts`

| Property | Value |
|----------|-------|
| **Type** | `Optional[list[str]]` |
| **Required** | No |
| **Default** | `None` |

Text context shown alongside each datapoint. Commonly used to provide prompts, descriptions, or additional instructions specific to each item.

**Constraints:** If provided, must have the same length as `datapoints`.

```python
datapoints=["image1.jpg", "image2.jpg"],
contexts=["A cat sitting on a red couch", "A blue car in the rain"]
```

**Length limit:** A context may be at most 400 characters. A longer one is always shortened before upload — tuned to the `instruction` so only the part relevant to the question is kept — because the backend would otherwise reject it. This cannot be turned off, and a warning is logged reporting how many contexts were shortened, so a rewritten context never goes unnoticed. Shortening runs in concurrent batches with a progress bar; the per-context before/after lengths are logged at info level.

```python
job_definition = client.job.create_classification_job_definition(
    name="Outfit check",
    instruction="Does the main character wear the right clothing?",
    answer_options=["Yes", "No"],
    datapoints=["scene.jpg"],
    contexts=["<a very long, detailed beach-scene description ...>"],
)
```

#### Shortening every context

A context tuned to the question focuses the labeler even when it already fits the limit. Enable `contextShortening` to have *every* context shortened, not just the over-long ones:

```python
from rapidata import rapidata_config

rapidata_config.upload.contextShortening = True
```

You can also shorten contexts directly via the client, without creating a job definition:

```python
short = client.context.shorten_context(
    context="<a very long description ...>",
    question="Does the main character wear the right clothing?",
)

# Or a batch of (context, question) pairs in one call:
shortened = client.context.shorten_contexts([
    (context_a, question_a),
    (context_b, question_b),
])
```

---

### `media_contexts`

| Property | Value |
|----------|-------|
| **Type** | `Optional[list[list[str \| UploadedAsset]]]` |
| **Required** | No |
| **Default** | `None` |

Image URLs shown as reference context alongside each datapoint. Useful when you need to show one or more reference images alongside the item being evaluated.

**Constraints:** If provided, must have the same length as `datapoints`. Each entry is itself a list of image URLs / paths / `UploadedAsset` references. Use a single-element inner list for one image per datapoint, or multiple entries to display several images.

Media contexts open in a collapsible drawer. If there is enough space next to the task, [`PinContextMediaSetting()`](#pincontextmediasetting) keeps the context visible instead. For a compare of two image edits, [`ReferenceOverlaySetting()`](#referenceoverlaysetting) lays the original over both options.

```python
# One reference image per datapoint (each inner list has one entry)
datapoints=["edited1.jpg", "edited2.jpg"],
media_contexts=[["original1.jpg"], ["original2.jpg"]]

# Multiple reference images per datapoint
datapoints=["edited1.jpg", "edited2.jpg"],
media_contexts=[
    ["original1_a.jpg", "original1_b.jpg"],
    ["original2_a.jpg", "original2_b.jpg"],
]
```

---

## Quality Control Parameters

### `confidence_threshold`

| Property | Value |
|----------|-------|
| **Type** | `Optional[float]` |
| **Required** | No |
| **Default** | `None` |
| **Range** | `0.0` to `1.0` (typically `0.99` to `0.999`) |

Deprecated: emits a `DeprecationWarning`. Use adaptive stopping (the default) on compare jobs, and `AdaptiveStopping`, `QuorumStopping` or a fixed `responses_per_datapoint` on classification. Takes an `int` `responses_per_datapoint` as the cap (when omitted: 15 on compare jobs, 10 otherwise).

Enables early stopping when a specified confidence level is reached. The system stops collecting responses once consensus is achieved, reducing costs while maintaining quality.

**How It Works:** Uses labeler trust scores (`userScore`) to calculate statistical confidence for each category.

**Related:** [Confidence Stopping](confidence_stopping.md#confidence-stopping)

On a compare job, adaptive stopping replaces it:

```python
from rapidata import AdaptiveStopping

job_definition = client.job.create_compare_job_definition(
    name="Image Quality Comparison",
    instruction="Which image is higher quality?",
    datapoints=[["img_a.jpg", "img_b.jpg"]],
    responses_per_datapoint=AdaptiveStopping(),  # The default for compare jobs
)
```

---

### `quorum_threshold` (deprecated)

| Property | Value |
|----------|-------|
| **Type** | `Optional[int]` |
| **Required** | No |
| **Default** | `None` |

Deprecated: emits a `DeprecationWarning`. Pass `responses_per_datapoint=QuorumStopping(threshold, max_responses)` instead. It still takes an `int` `responses_per_datapoint` as the cap (when omitted: 15 on compare jobs, 10 otherwise) and cannot be used together with `confidence_threshold`.

**Related:** [Quorum Stopping](confidence_stopping.md#quorum-stopping)

```python
from rapidata import QuorumStopping

job_definition = client.job.create_classification_job_definition(
    name="Cat or Dog with Quorum Stopping",
    instruction="What animal is in this image?",
    answer_options=["Cat", "Dog"],
    datapoints=["pet1.jpg", "pet2.jpg"],
    responses_per_datapoint=QuorumStopping(threshold=7, max_responses=10),
)
```

---

## Settings

Settings allow you to customize how tasks are displayed.

| Property | Value |
|----------|-------|
| **Type** | `Sequence[RapidataSetting]` |
| **Required** | No |
| **Default** | `[]` |

Most settings only apply to specific task types (see each setting's docstring, e.g. *"Supported task types: Compare."*). If you add a setting that the job's task type does not support, the SDK logs a non-fatal warning and still sends the flag — it is never dropped and no error is raised. Ranking jobs are treated as Compare for this check.

On/off settings such as `NoShuffleSetting()` take no arguments: adding the setting turns the behavior on, and leaving it out keeps it off. Passing a value, e.g. `MuteVideoSetting(False)`, raises a `TypeError`.

### Commonly Used Settings

#### `NoShuffleSetting()`

Keeps answer options in the order you specified. By default, options are randomized to reduce bias. Use this for Likert scales or any ordered options.

```python
from rapidata import NoShuffleSetting

job_definition = client.job.create_classification_job_definition(
    name="Image Quality Rating",
    instruction="Rate the quality of this image",
    answer_options=["1: Poor", "2: Fair", "3: Good", "4: Excellent"],
    datapoints=["image.jpg"],
    settings=[NoShuffleSetting()]
)
```

#### `MarkdownSetting()`

Enables limited markdown rendering for text datapoints. Useful when comparing formatted text like LLM outputs.

```python
from rapidata import MarkdownSetting

job_definition = client.job.create_compare_job_definition(
    name="LLM Response Comparison",
    instruction="Which response is better formatted?",
    datapoints=[["**Bold** and _italic_", "Plain text only"]],
    data_type="text",
    settings=[MarkdownSetting()]
)
```

#### `AllowNeitherBothSetting()`

For Compare jobs, allows labelers to select "Neither" or "Both" instead of forcing a choice.

```python
from rapidata import AllowNeitherBothSetting

job_definition = client.job.create_compare_job_definition(
    name="Image Quality Comparison",
    instruction="Which image is higher quality?",
    datapoints=[["img_a.jpg", "img_b.jpg"]],
    settings=[AllowNeitherBothSetting()]
)
```

#### `TranslateTextAssetsSetting()`

Translates text datapoints and text contexts into each labeler's language. Off unless you add it: without it, text assets are shown exactly as supplied. The source text is always assumed to be English, so only use it for English text. Results still reference your original text. Has no effect when combined with `OriginalLanguageOnlySetting()`.

```python
from rapidata import RapidataSettings

job_definition = client.job.create_compare_job_definition(
    name="LLM Response Comparison",
    instruction="Which response is more helpful?",
    datapoints=[["Response A text here...", "Response B text here..."]],
    data_type="text",
    settings=[RapidataSettings.TranslateTextAssets()]
)
```

#### `PinContextMediaSetting()`

Shows the media context next to the task for the whole rapid, instead of inside the collapsible context drawer. Only use it when the task screen has enough space for the context next to the task. Inspect the preview carefully before assigning the job. A multi-asset media context is reduced to its first asset. Works with all task types.

```python
from rapidata import PinContextMediaSetting

job_definition = client.job.create_compare_job_definition(
    name="Video Edit Faithfulness",
    instruction="Which video stays closer to the reference?",
    datapoints=[["edit_a.mp4", "edit_b.mp4"]],
    media_contexts=[["reference.mp4"]],
    settings=[PinContextMediaSetting()]
)
job_definition.preview()  # check the context fits next to the task
```

#### `ReferenceOverlaySetting()`

For Compare jobs between two edits of one image. The media context, labelled "Original", covers both options when the task opens; then the options, labelled "Edit A" and "Edit B", are revealed, and labelers can toggle back to the original. Requires two image options and exactly one image in `media_contexts`. With no media context, or several assets in it, the setting has no effect; options that are not images are not rendered.

```python
from rapidata import ReferenceOverlaySetting

job_definition = client.job.create_compare_job_definition(
    name="Image Edit Comparison",
    instruction="Which edit follows the request better?",
    datapoints=[["edit_a.jpg", "edit_b.jpg"]],
    contexts=["Make the sky stormy"],
    media_contexts=[["original.jpg"]],
    settings=[ReferenceOverlaySetting()]
)
```

---

## Job-Specific Parameters

### Classification Job

| Parameter | Type | Description |
|-----------|------|-------------|
| `answer_options` | `list[str]` or `list[list[str]]` | Categories to classify into. One list applies to every datapoint; one list per datapoint (matched by index) shows different options per datapoint. 2–8 unique options each. |

```python
job_definition = client.job.create_classification_job_definition(
    name="Animal Classification",
    instruction="What animal is in the image?",
    answer_options=["Cat", "Dog", "Bird", "Other"],
    datapoints=["image1.jpg", "image2.jpg"],
)
```

### Compare Job

| Parameter | Type | Description |
|-----------|------|-------------|
| `a_b_names` | `Optional[list[str]]` | Custom labels for the two options (list of exactly 2 strings) |

```python
job_definition = client.job.create_compare_job_definition(
    name="Model Comparison",
    instruction="Which image is better?",
    datapoints=[["model_a.jpg", "model_b.jpg"]],
    a_b_names=["Flux", "Midjourney"],  # Results will show these names
)
```

### Locate Job

Locate has no job-specific parameters — it uses only the core parameters. The `instruction` describes what labelers should locate, and each response is the set of points they tapped on the datapoint.

```python
job_definition = client.job.create_locate_job_definition(
    name="Artifact Detection",
    instruction="Tap on any visual glitches or errors in the image.",
    datapoints=["image1.jpg", "image2.jpg"],
)
```

### Draw Job

Draw has no job-specific parameters — it uses only the core parameters. The `instruction` describes what labelers should draw, and each response is the set of lines they drew on the datapoint.

```python
job_definition = client.job.create_draw_job_definition(
    name="Object Marking",
    instruction="Color in all the blue books",
    datapoints=["image1.jpg", "image2.jpg"],
)
```

### Select Words Job

| Parameter | Type | Description |
|-----------|------|-------------|
| `sentences` | `list[str]` | One sentence per datapoint, split up by spaces for the labeler to select words from (must have the same length as `datapoints`) |

```python
job_definition = client.job.create_select_words_job_definition(
    name="Prompt Alignment",
    instruction="Select the words that are not depicted in the image.",
    datapoints=["image1.jpg", "image2.jpg"],
    sentences=["A cat on a red couch", "A blue car in the rain"],
)
```

### Free Text Job

Free Text has no job-specific parameters — it uses only the core parameters. The `instruction` is the question labelers answer, and each response is the text they typed.

```python
job_definition = client.job.create_free_text_job_definition(
    name="Prompt Collection",
    instruction="What would you like to ask an AI?",
    datapoints=["image1.jpg"],
)
```

### Ranking Job

| Parameter | Type | Description |
|-----------|------|-------------|
| `comparison_budget_per_ranking` | `int` | Number of pairwise matchups collected per ranking (per inner list of `datapoints`) |
| `responses_per_comparison` | `int` | Number of responses collected per matchup (default `1`) — replaces `responses_per_datapoint` |
| `random_comparisons_ratio` | `float` | Ratio of random matchups to total matchups (default `0.5`); the rest are close matchups between similarly-rated datapoints. Only applies to rankings with more than 10 datapoints |

Rankings with more than 10 datapoints pick matchups adaptively (Elo-style) within the comparison budget. Rankings with 10 or fewer datapoints compare every unique pair instead, spreading the budget evenly across the pairs — the total is rounded down to a multiple of the number of pairs, and every pair is compared at least once even if the budget is smaller than the number of pairs.

```python
job_definition = client.job.create_ranking_job_definition(
    name="Image Ranking",
    instruction="Which image looks better?",
    datapoints=[["img1.jpg", "img2.jpg", "img3.jpg"]],
    comparison_budget_per_ranking=50,
)
```

---

## Parameter Availability Matrix

| Parameter | Classification | Compare | Locate | Draw | Select Words | Free Text | Ranking |
|-----------|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| `name` | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: |
| `instruction` | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: |
| `datapoints` | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: |
| `responses_per_datapoint` | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :x: |
| `data_type` | :white_check_mark: | :white_check_mark: | :x: | :x: | :x: | :white_check_mark: | :white_check_mark: |
| `contexts` | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :x: | :white_check_mark: | :white_check_mark: |
| `media_contexts` | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :x: | :white_check_mark: | :white_check_mark: |
| `AdaptiveStopping` | :white_check_mark: | :white_check_mark: | :x: | :x: | :x: | :x: | :x: |
| `confidence_threshold` (deprecated) | :white_check_mark: | :white_check_mark: | :x: | :x: | :x: | :x: | :x: |
| `QuorumStopping` | :white_check_mark: | :white_check_mark: | :x: | :x: | :x: | :x: | :x: |
| `quorum_threshold` (deprecated) | :white_check_mark: | :white_check_mark: | :x: | :x: | :x: | :x: | :x: |
| `settings` | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: | :white_check_mark: |
| `answer_options` | :white_check_mark: | :x: | :x: | :x: | :x: | :x: | :x: |
| `a_b_names` | :x: | :white_check_mark: | :x: | :x: | :x: | :x: | :x: |
| `sentences` | :x: | :x: | :x: | :x: | :white_check_mark: | :x: | :x: |
| `comparison_budget_per_ranking` | :x: | :x: | :x: | :x: | :x: | :x: | :white_check_mark: |
| `responses_per_comparison` | :x: | :x: | :x: | :x: | :x: | :x: | :white_check_mark: |
| `random_comparisons_ratio` | :x: | :x: | :x: | :x: | :x: | :x: | :white_check_mark: |
