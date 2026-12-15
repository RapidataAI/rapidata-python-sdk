# Ranking Flows

Use a ranking flow to compare the items in each batch and collect a score for every item. `create_ranking_flow()` returns a `RapidataRankingFlow`.

For the shared lifecycle and flow management methods, see the [flow overview](../flows.md).

## Human Rewards for GRPO

A ranking batch returns one score per item, which is the group reward that GRPO needs. Submit the G samples generated for a prompt as one batch, and use the scores in place of a learned reward model.

![Ranking flows supply human feedback as the reward signal for GRPO training of a flow matching text-to-image model](../media/flows_grpo.svg)

## 1. Create a Flow

Start by creating a ranking flow with an instruction that will be shown to evaluators for each comparison:

```python
from rapidata import RapidataClient

client = RapidataClient()

flow = client.flow.create_ranking_flow(
    name="Image Quality Ranking",
    instruction="Which image looks better?",
)
```

You can optionally configure a **response threshold range** to control how many pairwise comparison responses are collected per flow item:

- `max_response_threshold` (default `100`): The target number of responses. The system will try to collect up to this many responses for each flow item.
- `min_response_threshold` (default = `max_response_threshold`): The minimum number of responses you are willing to accept. If the `time_to_live` expires and fewer than `min_response_threshold` responses have been collected, the flow item is marked as **Incomplete**. If at least `min_response_threshold` responses have been collected, it is marked as **Completed**.

```python
flow = client.flow.create_ranking_flow(
    name="Image Quality Ranking",
    instruction="Which image looks better?",
    max_response_threshold=200, # (1)!
    min_response_threshold=50, # (2)!
)
```

1. The target number of responses. The system will try to collect up to this many responses for each flow item.
2. The minimum acceptable response count. If `time_to_live` expires with fewer than this, the flow item is marked as **Incomplete**; otherwise it's **Completed**.

## 2. Add a Flow Batch

Submit datapoints to the flow by creating a batch. Each batch uploads a set of items that will be compared and ranked:

```python
flow_item = flow.create_new_flow_batch(
    datapoints=[
        "https://example.com/image_a.jpg",
        "https://example.com/image_b.jpg",
        "https://example.com/image_c.jpg",
    ],
)
```

Ranking batches accept one shared `context: str` and `context_assets: list[str]` (1–10 image, video, or audio paths/URLs). You can also set `time_to_live`:

```python
flow_item = flow.create_new_flow_batch(
    datapoints=[
        "https://example.com/image_a.jpg",
        "https://example.com/image_b.jpg",
        "https://example.com/image_c.jpg",
    ],
    context="A red fox sitting in a snowy forest at sunrise", # (1)!
    time_to_live=300, # (2)!
)
```

1. Shown alongside the instruction for each comparison — here, the prompt the images were generated from.
2. Stops the flow item after this many seconds and returns the responses collected so far. Up to 1 hour, and at least 60 seconds with the default flow settings; defaults to 4 minutes when omitted.

## 3. Get Results

Call `get_results()` on a flow item to retrieve the ranking results. If the flow item is still processing, this will automatically wait until it completes (or becomes incomplete due to `time_to_live`):

```python
results = flow_item.get_results()
```

This returns a `FlowItemResult`. For the batch above it looks like this:

```python
FlowItemResult(
    datapoints={
        "https://example.com/image_a.jpg": 1243,
        "https://example.com/image_b.jpg": 1102,
        "https://example.com/image_c.jpg": 987,
    },
    total_votes=150,
)
```

It has two fields:

- `datapoints`: a mapping of each item to its score. The score is a [Bradley–Terry](https://en.wikipedia.org/wiki/Bradley%E2%80%93Terry_model) strength estimate fitted over all pairwise comparisons, then mapped onto an Elo-style scale (default starting score 1200) so the values read like familiar Elo ratings. Items are keyed by their source URL when provided, otherwise by their original filename (the file name without its folder). Local files in one batch therefore need distinct file names: a batch with two different files of the same name raises a `ValueError` before anything is uploaded. A higher score means the item was preferred more often across comparisons.
- `total_votes`: the total number of pairwise comparisons collected across all items.

Access the fields directly:

```python
ranking = results.datapoints  # {"https://example.com/image_a.jpg": 1243, ...}
votes = results.total_votes   # 150

# Items sorted from best to worst
ranked = sorted(results.datapoints.items(), key=lambda item: item[1], reverse=True)
```

You can also check the status without blocking:

```python
status = flow_item.get_status()  # Pending, Running, Completed, Failed, Stopping, Stopped, or Incomplete
```

!!! note
    A ranking flow item enters the `Incomplete` state when its `time_to_live` expires with fewer than `min_response_threshold` responses. You can still retrieve partial results from incomplete flow items.

To get the win/loss matrix per flow item and see what datapoints were preferred over each other:

```python
matrix = flow_item.get_win_loss_matrix()
```

This returns a pandas `DataFrame` where `matrix.loc[a, b]` is the number of times item `a` was preferred over item `b`.

To get the total number of pairwise comparison responses collected for a flow item:

```python
response_count = flow_item.get_response_count()
```

## 4. Update Flow Configuration

You can update the configuration of a ranking flow at any time:

```python
flow.update_config(
    instruction="Which image has higher visual quality?",
)
```

`max_responses` caps the responses accepted and billed per flow item; `serve_responses` is the count at which an item stops being served, at most `max_responses`. A flow created with `max_response_threshold=100` stops serving at 100 and accepts up to 150, so raising how many responses you collect means raising `serve_responses`, and lowering `max_responses` below it means passing both:

```python
flow.update_config(max_responses=200, serve_responses=150)
flow.update_config(max_responses=80, serve_responses=80)
```

!!! note
    This config will only affect new flow items and not modify existing ones.
