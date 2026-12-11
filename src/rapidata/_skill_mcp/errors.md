# Errors and failed uploads

## Core Concepts

- **Job Definition**: a reusable configuration for a labeling task (task type, instruction, datapoints, answer options). Types: classification, comparison, ranking, locate, draw, select words, free text.
- **Audience**: annotators selected for **one specific task**. `"global"` is the generic pool with no setup, **curated** pools are pre-trained on a domain (alignment: `aud_MU1GZYoESyO`), **custom** audiences are trained on your own qualification examples.
- **Job**: a running instance of a job definition assigned to an audience.
- **MRI/Benchmark**: compare and rank AI models on leaderboards.

## Error handling

### Upload and setup-review failures

- **`upload_media` errors:** each URL or file returns either a `reference` or an `error`. Fix any failed URL (must be public and point straight at an image, video or audio file) or local file and upload again before calling a create tool; never substitute placeholder media for failed uploads. Remote-URL failures fall into ingestion stages (`download`, `redirect`, `content_type`, `decode`, `timeout`, `size`, `validation`, `internal`) — only `internal` is a Rapidata-side fault; every other stage is caller-actionable.
- **Setup review (`feedback_check: "flagged"`):** when a create tool returns `created: false`, nothing was created. Fix each issue listed in `feedback` and call the tool again. Show the feedback to the user if it cannot be fixed; pass `force: true` only when the user explicitly wants that exact setup anyway.

### Jobs under review or out of funds

`start_job` always creates the job even if the estimated cost exceeds the account balance — the job may pause partway until the user tops up.

Some jobs don't go straight to running. A job can enter manual review (`ManualApproval`), become spend-limited (`SpendLimited`), sit in `Paused` after `pause_job`, or sit in `Blocked` because a rapid was flagged until unflagged on `details_url` in the app. None of these completes on its own; `get_job_results` reports the state instead of blocking — top up, wait for a reviewer, call `resume_job`, or unflag the rapid, then check again.

### Jobs on an audience that can never respond

`start_job` rejects an audience up front when it can never produce responses — nobody graduated **and** nobody is being recruited (recruiting was never started, or the audience is `Ready` with an empty pool). Ask the user to finish setting up the audience in the Rapidata dashboard, or start the job on `"global"`. An audience that is still distilling, an audience in `Pending`/`Recruiting`, or a curated audience is allowed because it can still deliver responses.
