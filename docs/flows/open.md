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

`answer` is the JSON your bundle submitted, and `user_id` the annotator's rater pseudonym. Every response is listed, including ones the flow did not count. Export with `results.to_pandas()` (one row per response, the answer flattened into `answer.<path>` columns), `results.to_csv(path)` or `results.to_json(path)`.

`get_raw_results()` also works on classify and ranking flow items; `get_results()` on an Open flow item raises a `ValueError`.

## Open Bundles in Ranking Flows

A ranking flow can show its pairs in an Open bundle. `OpenPick` turns each answer into a vote: the answer value at `path` (property names separated by dots, e.g. `"verdict.winner"`) equal to `a` votes for the first asset, `b` for the second. The backend checks at creation that the bundle's answer schema offers both values there.

```python
from rapidata import OpenAssetInput, OpenPick, OpenTextInput

flow = client.flow.create_ranking_flow(
    name="Pairs",
    open_bundle="dist/pair.html",
    open_inputs={
        "pair": OpenAssetInput(segment="pair"),
        "question": OpenTextInput(literal="Which image is better?"),
    },
    pick=OpenPick(path="verdict.winner", a="a", b="b"),
)
```

A ranking bundle can bind the segments `"pair"`, `"a"`, `"b"`, `"context"` and `"context_asset"`; when it binds `context` or `context_asset`, every batch must pass them. With an `open_bundle`, `instruction` is optional.
