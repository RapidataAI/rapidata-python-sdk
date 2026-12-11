# Rapidata Python Client

The official Python SDK for the Rapidata API: human feedback from real people for preference data and RLHF, model evaluation and data labeling.

Docs: https://docs.rapidata.ai/

## Install

```bash
pip install -U rapidata
```

## Quick example

Ask real people which of two images they prefer:

```python
from rapidata import RapidataClient

client = RapidataClient()  # logs in automatically; the first run opens a browser

audience = client.audience.get_audience_by_id("global")

job_definition = client.job.create_compare_job_definition(
    name="Example Image Preference",
    instruction="Which image do you prefer?",
    datapoints=[["https://assets.rapidata.ai/midjourney-5.2_37_3.jpg",
                 "https://assets.rapidata.ai/flux-1-pro_37_0.jpg"]],
)

job = audience.assign_job(job_definition)
job.display_progress_bar()
print(job.get_results())
```

Other task types, audiences and result formats: https://docs.rapidata.ai/

## Using a coding agent?

Point it at the guide that ships with the SDK instead of letting it read the installed source:

```bash
python -m rapidata skill  # print the guide
```

The guide is edited in [`src/rapidata/_skill_src/`](https://github.com/RapidataAI/rapidata-python-sdk/tree/main/src/rapidata/_skill_src) (built into [`src/rapidata/_skill/`](https://github.com/RapidataAI/rapidata-python-sdk/tree/main/src/rapidata/_skill)), so it always matches the installed version.

Details and per-agent install commands: https://docs.rapidata.ai/ai_agents/
