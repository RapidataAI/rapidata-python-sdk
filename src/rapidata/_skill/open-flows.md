# Open flows (custom bundles in flows, raw results)

> Part of the Rapidata agent skill: `python -m rapidata skill open-flows`. The **Task design rules** and **Key Gotchas** in the main guide (`python -m rapidata skill`) apply to everything here; flow basics (batches, time to live, status) are in `python -m rapidata skill flows`.

An Open flow shows each datapoint in your own HTML bundle (an Open rapid); the organization needs the Open rapids capability (`python -m rapidata skill capabilities`). `inputs` binds every input the bundle's manifest declares, by name, to a literal shown on every rapid or to a datapoint segment. Literal text is translated for annotators; text hardcoded in the bundle is not.

```python
from rapidata import OpenTextInput, OpenOptionsInput, OpenAssetInput, OpenPick

flow = client.flow.create_open_flow(            # -> RapidataOpenFlow
    name="Politeness",
    bundle="dist/index.html",                   # path; uploaded for you
    inputs={
        "question": OpenTextInput(literal="Is this text polite?"),
        "item": OpenAssetInput(segment="asset"),
        "note": OpenTextInput(segment="context"),
        "choices": OpenOptionsInput(literal=[("Yes", "yes"), ("No", "no")]),  # or ["yes", "no"]
    },
    max_responses_per_datapoint=5,
    min_responses_per_datapoint=3,
)
# Same batch arguments as a classify flow: per-datapoint contexts and context_assets.
item = flow.create_new_flow_batch(datapoints=["Thanks a lot!"], contexts=["chat"], data_type="text")

for row in item.get_raw_results():              # blocks until terminal state; pages through every rapid
    print(row.identifier, row.private_metadata, row.inputs)
    for response in row.responses:
        print(response.user_id, response.user_score, response.answer)  # answer: the JSON the bundle submitted
```

Segments an Open flow can bind: `"asset"`, `"context"` (`OpenTextInput`), `"context_asset"`. `OpenTextInput` takes exactly one of `literal` / `segment`, `OpenOptionsInput` at least one option (else `ValueError`). The backend checks the bindings against the bundle's manifest at creation.

## Open bundles in ranking flows

```python
flow = client.flow.create_ranking_flow(
    name="Pairs",
    open_bundle="dist/pair.html",
    open_inputs={"pair": OpenAssetInput(segment="pair"), "question": OpenTextInput(literal="Which is better?")},
    pick=OpenPick(path="/choice", a="left", b="right"),
)
```

`pick` reads the answer value at JSON `path`: `a` votes for the first asset, `b` for the second; the votes feed the ranking like compare votes. Segments a ranking bundle can bind: `"pair"` (both assets), `"a"`, `"b"`, `"context_asset"`, `"context"`. `instruction` is optional with an `open_bundle` and required without one; `open_bundle` and `pick` go together (else `ValueError`).

## Raw results

`get_raw_results()` works on every flow item (ranking, classify, Open) and returns `list[OpenResultRow]`, one per rapid. `get_results()` on an Open flow item raises `ValueError`: there is nothing to aggregate.

| Field | Type | Meaning |
|-------|------|---------|
| `identifier` | `str \| list[str]` | The rapid's asset name; one name per asset for a ranking pair |
| `private_metadata` | `dict[str, str] \| None` | The datapoint's private metadata |
| `inputs` | dict | An Open rapid's inputs as the annotator saw them; empty for other rapids |
| `responses` | `list[OpenResponse]` | `user_id`, `user_score` (0–1, or `None`), `answer` (stored result JSON) |
