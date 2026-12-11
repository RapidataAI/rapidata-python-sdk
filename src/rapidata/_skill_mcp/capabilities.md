# Capabilities

## Core Concepts

- **Job Definition**: a reusable configuration for a labeling task (task type, instruction, datapoints, answer options). Types: classification, comparison, ranking, locate, draw, select words, free text.
- **Audience**: annotators selected for **one specific task**. `"global"` is the generic pool with no setup, **curated** pools are pre-trained on a domain (alignment: `aud_MU1GZYoESyO`), **custom** audiences are trained on your own qualification examples.
- **Job**: a running instance of a job definition assigned to an audience.
- **MRI/Benchmark**: compare and rank AI models on leaderboards.

Rapidata enables some features per organization. Each one below shows its status for the caller's organization, read live when this guide is fetched. Use a feature only when its status says **enabled**; otherwise tell the user what it does and that Rapidata enables it on request (info@rapidata.ai).

<!-- capability: LowResponseCount -->
## Fewer than 10 responses per datapoint

Jobs need at least 10 responses per datapoint; the API rejects a lower fixed count or stopping-rule maximum. This capability lifts that minimum.

<!-- when enabled -->
Pass the lower `responses_per_datapoint` count on the create tool. Task design rule 1 still holds: go below 10 only when the user asks for it, never to cut cost on your own.

<!-- end capability -->
<!-- capability: UploadLongMedia -->
## Long video and audio

Uploads are limited to 21 seconds per video and 11 seconds per audio clip. This capability raises both limits to 10 minutes.

<!-- when enabled -->
Upload the longer files through `upload_media` as usual. Task design rule 5 still holds: a labeler answers in about 10 seconds, so agree the longer task with Rapidata first.

<!-- end capability -->
