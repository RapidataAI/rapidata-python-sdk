"""get_examples shows the truth of every example kind an audience can hold.

Only classification and compare truths were formatted; the truth column was empty
for locate, draw and select-words examples.
"""

from __future__ import annotations

import pytest

from rapidata.api_client.models.i_example_truth import IExampleTruth
from rapidata.rapidata_client.audience.example_formatter import ExampleFormatter

BOX = {"xMin": 10, "yMin": 10, "xMax": 50, "yMax": 50}


def _format(data: dict) -> str | None:
    truth = IExampleTruth.from_dict(data)
    assert truth is not None
    return ExampleFormatter._format_truth(truth)


@pytest.mark.parametrize("kind", ["LocateExampleTruth", "LineExampleTruth"])
def test_locate_and_draw_truths_read_as_the_boxes_that_were_passed(kind: str):
    assert (
        _format({"_t": kind, "boundingBoxes": [BOX]})
        == "[Box(x_min=0.1, y_min=0.1, x_max=0.5, y_max=0.5)]"
    )


def test_box_coordinates_lose_the_noise_of_the_percent_conversion():
    stored = {"xMin": 44.0, "yMin": 42.0, "xMax": 57.99999999999999, "yMax": 63.0}

    assert (
        _format({"_t": "LocateExampleTruth", "boundingBoxes": [stored]})
        == "[Box(x_min=0.44, y_min=0.42, x_max=0.58, y_max=0.63)]"
    )


def test_a_stored_box_the_validators_would_refuse_does_not_fail_the_listing():
    flat = {"xMin": 20, "yMin": 30, "xMax": 20, "yMax": 30}

    assert (
        _format({"_t": "LineExampleTruth", "boundingBoxes": [flat]})
        == "[Box(x_min=0.2, y_min=0.3, x_max=0.2, y_max=0.3)]"
    )


def test_a_select_words_truth_reads_as_index_and_word():
    truth = {
        "_t": "TranscriptionExampleTruth",
        "correctWords": [
            {"word": "red", "wordIndex": 3},
            {"word": "today", "wordIndex": 4},
        ],
    }

    assert _format(truth) == "[(3, 'red'), (4, 'today')]"


def test_classification_and_compare_truths_are_unchanged():
    assert (
        _format({"_t": "ClassifyExampleTruth", "correctCategories": ["Red"]})
        == "['Red']"
    )
    assert _format({"_t": "CompareExampleTruth", "winnerId": "a.png"}) == "a.png"
