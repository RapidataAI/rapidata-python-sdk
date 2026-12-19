<!-- for: sdk -->
# Rapidata SDK — Capabilities

Rapidata enables some features per organization. Each one below shows its status for the organization this machine is logged in to (`python -m rapidata status`), read live every time this guide is printed. Use a feature only when its status says **enabled**; otherwise tell the user what it does and that Rapidata enables it on request (info@rapidata.ai).
<!-- for: mcp -->
# Capabilities

Rapidata enables some features per organization. Each one below shows its status for the caller's organization, read live when this guide is fetched. Use a feature only when its status says **enabled**; otherwise tell the user what it does and that Rapidata enables it on request (info@rapidata.ai).
<!-- for: all -->

<!-- capability: LowResponseCount -->
## Fewer than 10 responses per datapoint

Jobs need at least 10 responses per datapoint; the API rejects a lower fixed count or stopping-rule maximum. This capability lifts that minimum.

<!-- when enabled -->
<!-- for: sdk -->
Pass the lower count as usual, e.g. `responses_per_datapoint=5` on `create_*_job_definition`. Task design rule 1 still holds: go below 10 only when the user asks for it, never to cut cost on your own.
<!-- for: mcp -->
Pass the lower `responses_per_datapoint` count on the create tool. Task design rule 1 still holds: go below 10 only when the user asks for it, never to cut cost on your own.
<!-- for: all -->

<!-- end capability -->
<!-- capability: UploadLongMedia -->
## Long video and audio

Uploads are limited to 21 seconds per video and 11 seconds per audio clip. This capability raises both limits to 10 minutes.

<!-- when enabled -->
<!-- for: sdk -->
Upload the longer files as usual (`datapoints=[...]` or `client.asset.upload(...)`). Task design rule 5 still holds: a labeler answers in about 10 seconds, so agree the longer task with Rapidata first, and expect the playback warning after creating the job definition.
<!-- for: mcp -->
Upload the longer files through `{{call:upload_media}}` as usual. Task design rule 5 still holds: a labeler answers in about 10 seconds, so agree the longer task with Rapidata first.
<!-- for: all -->

<!-- end capability -->
<!-- for: sdk -->
<!-- capability: SkipContentCheck -->
## Skipping the explicit-content check

Rapidata checks the media of every job and audience example for explicit content before labelers see it. This capability lets a job or audience skip that check, for data that is meant to contain such content.

<!-- when enabled -->
```python
from rapidata import rapidata_config

rapidata_config.upload.checkForExplicitContent = False  # before assign_job / adding examples
```

Set it only when the user asks for it. `None` (the default) and `True` keep the check on.

<!-- end capability -->
<!-- capability: PreheatBoost -->
## Preheating flows

`client.flow.preheat()` brings labelers in ahead of time, so the first flow items of a burst are answered with low latency.

<!-- when enabled -->
```python
client.flow.preheat()  # ~5 minutes before a latency-sensitive batch of flow items
```

It applies to ranking and classify flows alike (`python -m rapidata skill flows`).

<!-- end capability -->
<!-- capability: OpenRapidAuthoring -->
## Authoring Open job definitions from an instruction

For an Open job definition (a custom rapid UI), an authoring agent writes and verifies the rapid from a plain-words instruction, both for a new definition and for a change to an existing one. A revision goes `Authoring` → `Pending` → `Completed` (about 5 to 15 minutes) and then is the latest revision new jobs run. Authoring is billed once the revision is `Completed`.

<!-- when enabled -->
```python
from rapidata import AssetInput, TextInput, OptionsInput

revision = client.job.create_open_job_definition(
    name="Caption check",
    instruction="Show the image with its caption and ask whether the caption describes it.",  # ≤4000 chars
    inputs={
        "image": AssetInput(),                         # the datapoint ("context_asset" for media_contexts)
        "caption": TextInput(segment="context"),       # each datapoint's context; required on every datapoint
        "question": TextInput(literal="Does the caption describe the image?"),
        "choices": OptionsInput(literal=["Yes", "No"]),  # or OptionsInput(segment="answer_options") + answer_options=
    },
    datapoints=["https://.../a.png", "https://.../b.png"],
    contexts=["A sunset over mountains", "A city street"],
    responses_per_datapoint=10,
)
revision.wait(timeout=1800)                   # raises RuntimeError on Failed
print(revision.summary, revision.preview_url(language="en"))
job_def = client.job.get_job_definition_by_id(revision.definition_id)

revision = job_def.revise("Show the caption in bold.")  # bases on the newest revision with a rapid
revision.wait()
job_def.reload(revision.revision)             # job_def stays on its old revision until reloaded
```

- The agent keeps your segment inputs (`AssetInput`, `segment=` inputs) unchanged and may add, change or remove literal inputs.
- `revision.download_screenshots(dir)` saves what the agent saw; `revision.screenshots` are their URLs.
- On `Failed`, `wait()` raises `RuntimeError`; inspect `revision.failure_message` and `revision.failure_category`.
- After an interrupted `wait()`, pick the revision up again with `job_def.get_revision(n)`.
- Both calls raise `SpendLimitError` (402) or `PermissionError` (capability not enabled); `revise()` also raises `AuthoringInProgressError` (another revision is authoring) and `RevisionConflictError`.
- A `job_def` loaded at an `Authoring`/`Failed` revision has no workflow: its getters raise until you `reload()` a finished revision.

<!-- end capability -->
