# Audience filters

## Core Concepts

- **Job Definition**: a reusable configuration for a labeling task (task type, instruction, datapoints, answer options). Types: classification, comparison, ranking, locate, draw, select words, free text.
- **Audience**: annotators selected for **one specific task**. `"global"` is the generic pool with no setup, **curated** pools are pre-trained on a domain (alignment: `aud_MU1GZYoESyO`), **custom** audiences are trained on your own qualification examples.
- **Job**: a running instance of a job definition assigned to an audience.
- **MRI/Benchmark**: compare and rank AI models on leaderboards.

Narrow who answers a job by passing `filters` to `start_job` (multiple filters are ANDed together):

| Filter | Value | When to use |
|---|---|---|
| `filters.countries` | 2-letter ISO 3166-1 alpha-2 codes (e.g. `["US", "DE"]`) | Only when the user wants the opinion of people in those countries |
| `filters.languages` | 2-letter ISO 639-1 codes (e.g. `["en", "fr"]`) | Only when labelers must understand speech in audio/video, rendered text inside images/videos, or untranslated text (`settings.original_language_only: true`) |

Do not restrict evaluations to English speakers just because the instruction, context, or answer options are in English — those are already machine-translated into each labeler's device language. Age, gender, device, and logic-combinator filters are only available in the Python SDK.
