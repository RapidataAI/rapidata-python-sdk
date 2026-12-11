# Task settings

## Core Concepts

- **Job Definition**: a reusable configuration for a labeling task (task type, instruction, datapoints, answer options). Types: classification, comparison, ranking, locate, draw, select words, free text.
- **Audience**: annotators selected for **one specific task**. `"global"` is the generic pool with no setup, **curated** pools are pre-trained on a domain (alignment: `aud_MU1GZYoESyO`), **custom** audiences are trained on your own qualification examples.
- **Job**: a running instance of a job definition assigned to an audience.
- **MRI/Benchmark**: compare and rank AI models on leaderboards.

## Task settings

Settings control how a task renders and behaves for labelers. Pass them in the `settings` object of a create tool; each tool exposes only the settings that apply to its task type.

| Setting | Effect |
|---|---|
| `settings.no_shuffle: true` | Disable shuffling of answer options (Likert scales and ordered options) |
| `settings.allow_neither_both: true` | Comparison/ranking: show an "Unsure" button (answers "Neither" / "Both") after 5 seconds |
| `settings.markdown: true` | Render markdown in text datapoints |
| `settings.mute_video: true` | Start videos muted |
| `settings.free_text_minimum_characters: <int>` | Min chars (≥ 1) for free-text tasks. Use with caution — see note below |
| `settings.free_text_max_characters: <int>` | Max chars (≥ 1) for free-text tasks. Use with caution — see note below |
| `settings.swap_context_instruction: true` | Swap positions of context and instruction |
| `settings.play_video_percentage: <int>` | Require labelers to watch N% (0–95) of video before answering |
| `settings.original_language_only: true` | Skip translation; show task in original language. Overrides `settings.translate_text_assets: true`. Needs `filters.languages` on `start_job` |
| `settings.no_mistake_option: true` | Add a "No mistakes" button so labelers can confirm the media has no errors |
| `settings.disable_autoloop: true` | Disable automatic media looping |
| `settings.no_instruction_display: true` | Hide instruction from task screen (hides context instead if combined with `settings.swap_context_instruction: true`) |
| `settings.keyboard_numeric: true` | Free text: open numeric keyboard on mobile |
| `settings.locate_max_points: <int>` | Locate: max points (≥ 1, default 3) per labeler |
| `settings.locate_min_points: <int>` | Locate: min points (≥ 1, default 1) per labeler |
| `settings.compare_panorama: true` | Comparison/ranking: render media as 360° panorama |
| `settings.compare_equirectangular: true` | Comparison/ranking: render media as equirectangular VR |
| `settings.classify_equirectangular: true` | Classification: render media as equirectangular 360° view |
| `settings.translate_text_assets: true` | Translate text datapoints and text contexts into the labeler's language (source assumed English; results keep original text) |
| `settings.pin_context_media: true` | Show the context image or video next to the task for the whole rapid instead of inside the collapsible context drawer; only use when the preview has enough space |
| `settings.reference_overlay: true` | Comparison: show one original image from `media_context` over both edited image options with a toggle; needs two image options and exactly one image in `media_context` |

**Note on `settings.free_text_minimum_characters: <int>` / `settings.free_text_max_characters: <int>`:** use these with caution. Free-text responses already pass through a reasonableness check by default, so tightening the bounds is usually unnecessary and will reject otherwise valid answers. Only set them when the question genuinely demands a specific length (e.g. a single word, or a full paragraph).

## Context length

Write each context as one sentence under 150 characters holding only what the question checks. The backend rejects contexts over **400 characters**; shorten long prompts yourself before calling a create tool.
