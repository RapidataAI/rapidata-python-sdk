# Open Flows

Use an Open flow to show each datapoint in your own labeling UI: one HTML bundle (an Open rapid) whose manifest declares its inputs and the JSON answer it submits. `create_open_flow()` returns a `RapidataOpenFlow`. Your organization needs the Open rapids capability.

For the shared lifecycle and flow management methods, see the [flow overview](../flows.md).

## 1. Create a Flow

Pass the bundle file and one input per input its manifest declares:

```python
from rapidata import RapidataClient, OpenTextInput, OpenOptionsInput, OpenAssetInput

client = RapidataClient()

flow = client.flow.create_open_flow(
    name="Politeness",
    bundle="dist/index.html",
    inputs={
        "question": OpenTextInput(literal="Is this text polite?"),
        "item": OpenAssetInput(segment="asset"),
        "choices": OpenOptionsInput(literal=[("Yes", "yes"), ("No", "no")]),
    },
)
```

A literal input is the same on every rapid and is translated for annotators. A segment input reads the datapoint: `"asset"`, `"context"` (`OpenTextInput`) or `"context_asset"`. The response thresholds work as in [classify flows](classify.md).

## 2. Send Batches

Batches take the same arguments as classify batches:

```python
item = flow.create_new_flow_batch(
    datapoints=["Thanks a lot!", "Do it now."],
    contexts=["support chat", "support chat"],
    data_type="text",
)
```

## 3. Read the Answers

`get_raw_results()` waits for the item to finish and returns one row per rapid, with every response:

```python
for row in item.get_raw_results():
    for response in row.responses:
        print(row.identifier, response.user_score, response.answer)
```

`answer` is the JSON your bundle submitted. `get_raw_results()` also works on classify and ranking flow items; `get_results()` on an Open flow item raises a `ValueError`.

## Open Bundles in Ranking Flows

A ranking flow can show its pairs in an Open bundle. `OpenPick` turns each answer into a vote: the value at the JSON `path` equal to `a` votes for the first asset, `b` for the second.

```python
from rapidata import OpenAssetInput, OpenPick, OpenTextInput

flow = client.flow.create_ranking_flow(
    name="Pairs",
    open_bundle="dist/pair.html",
    open_inputs={
        "pair": OpenAssetInput(segment="pair"),
        "question": OpenTextInput(literal="Which image is better?"),
    },
    pick=OpenPick(path="/choice", a="left", b="right"),
)
```

A ranking bundle can bind the segments `"pair"`, `"a"`, `"b"`, `"context"` and `"context_asset"`. With an `open_bundle`, `instruction` is optional.
