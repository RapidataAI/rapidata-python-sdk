"""Results leave out the keys that do not apply to a datapoint; the dataframe must keep what any datapoint has."""

from __future__ import annotations

import pandas as pd
import pytest

from rapidata.rapidata_client.results.rapidata_results import RapidataResults

TASK_TYPES = ["Locate", "Draw", "SelectWords", "FreeText"]


def _results(task_type: str, *datapoints: dict) -> RapidataResults:
    return RapidataResults({"info": {"type": task_type}, "results": list(datapoints)})


LOCAL_FILE = {
    "identifier": "a.jpg",
    "originalFileName": "a.jpg",
    "aggregatedResults": ["first"],
    "privateMetadata": {"model": "A"},
    "detailedResults": [],
}
URL_WITH_CONTEXT = {
    "identifier": "https://example.com/b.jpg",
    "url": "https://example.com/b.jpg",
    "context": "only the second datapoint has one",
    "aggregatedResults": ["second"],
    "privateMetadata": {"model": "B", "seed": "7"},
    "detailedResults": [],
}


@pytest.mark.parametrize("task_type", TASK_TYPES)
def test_fields_the_first_datapoint_lacks_are_kept(task_type: str):
    df = _results(task_type, LOCAL_FILE, URL_WITH_CONTEXT).to_pandas()

    second = df.iloc[1]
    assert second["context"] == "only the second datapoint has one"
    assert second["url"] == "https://example.com/b.jpg"
    assert second["privateMetadata_seed"] == "7"
    assert pd.isna(df.iloc[0]["context"])
    assert pd.isna(second["originalFileName"])


@pytest.mark.parametrize("task_type", TASK_TYPES)
def test_columns_come_in_the_order_they_first_appear(task_type: str):
    df = _results(task_type, LOCAL_FILE, URL_WITH_CONTEXT).to_pandas()

    assert list(df.columns) == [
        "identifier",
        "originalFileName",
        "aggregatedResults",
        "privateMetadata_model",
        "detailedResults",
        "url",
        "context",
        "privateMetadata_seed",
    ]


def test_datapoints_with_the_same_fields_give_the_same_table_as_before():
    df = _results("FreeText", LOCAL_FILE, {**LOCAL_FILE, "identifier": "c.jpg"}).to_pandas()

    assert df.to_dict("records") == [
        {
            "identifier": identifier,
            "originalFileName": "a.jpg",
            "aggregatedResults": ["first"],
            "privateMetadata_model": "A",
            "detailedResults": [],
        }
        for identifier in ("a.jpg", "c.jpg")
    ]
