# Rapidata SDK — Capabilities

Rapidata enables some features per organization. Each one below shows its status for the organization this machine is logged in to (`python -m rapidata status`), read live every time this guide is printed. Use a feature only when its status says **enabled**; otherwise tell the user what it does and that Rapidata enables it on request (info@rapidata.ai).

<!-- capability: LowResponseCount -->
## Fewer than 10 responses per datapoint

Jobs need at least 10 responses per datapoint; the API rejects a lower fixed count or stopping-rule maximum. This capability lifts that minimum.

<!-- when enabled -->
Pass the lower count as usual, e.g. `responses_per_datapoint=5` on `create_*_job_definition`. Task design rule 1 still holds: go below 10 only when the user asks for it, never to cut cost on your own.

<!-- end capability -->
<!-- capability: UploadLongMedia -->
## Long video and audio

Uploads are limited to 21 seconds per video and 11 seconds per audio clip. This capability raises both limits to 10 minutes.

<!-- when enabled -->
Upload the longer files as usual (`datapoints=[...]` or `client.asset.upload(...)`). Task design rule 5 still holds: a labeler answers in about 10 seconds, so agree the longer task with Rapidata first, and expect the playback warning after creating the job definition.

<!-- end capability -->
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
<!-- capability: BringYourOwnAudience -->
## Unlisted audiences (your own annotators)

An unlisted audience is labeled only by the people the user shares its link with, never by Rapidata's labelers. They open the link in a browser, pick a running job and annotate without an account.

<!-- when enabled -->
```python
audience = client.audience.create_unlisted_audience("In-house reviewers")
job = audience.assign_job(job_def)   # runs like on any audience, same pricing

print(audience.link)                 # lists every running job of the audience
print(audience.get_job_link(job))    # drops annotators straight into this job
```

Ids start with `ula_`; `client.audience.get_audience_by_id("ula_...")` loads one. There are no filters, qualification examples or recruiting, and `OriginalLanguageOnlySetting` needs no `LanguageFilter` here. Nothing is labeled until the user shares a link, so print it for them.

<!-- end capability -->
