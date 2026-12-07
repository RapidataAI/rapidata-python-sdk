"""Validation set helpers name the argument that does not fit, instead of an IndexError."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.validation.rapids.rapids_manager import RapidsManager
from rapidata.rapidata_client.validation.validation_set_manager import (
    ValidationSetManager,
)


def _manager() -> tuple[ValidationSetManager, MagicMock]:
    service = MagicMock()
    return ValidationSetManager(service), service.validation.validation_api.validation_set_post


@pytest.mark.parametrize(
    "argument, message",
    [
        ("contexts", "number of contexts and datapoints"),
        ("media_contexts", "number of media contexts and datapoints"),
        ("explanations", "number of explanations and datapoints"),
    ],
)
def test_an_empty_list_for_a_per_datapoint_argument_is_a_value_error(argument, message):
    manager, create = _manager()

    with pytest.raises(ValueError, match=message):
        manager.create_classification_set(
            name="Set",
            instruction="What is shown?",
            answer_options=["cat", "dog"],
            datapoints=["a.png", "b.png"],
            truths=[["cat"], ["dog"]],
            **{argument: []},
        )

    create.assert_not_called()


def test_compare_set_checks_its_explanation_list_the_same_way():
    manager, create = _manager()

    with pytest.raises(ValueError, match="number of explanations and datapoints"):
        manager.create_compare_set(
            name="Set",
            instruction="Which is better?",
            datapoints=[["a.png", "b.png"]],
            truths=["a.png"],
            explanation=[],
        )

    create.assert_not_called()


@pytest.mark.parametrize("index", [99, 4, -1])
def test_a_word_index_outside_the_sentence_is_rejected(index: int):
    with pytest.raises(ValueError, match="it has 4 words, so the indices go from 0 to 3"):
        RapidsManager(MagicMock()).select_words_rapid(
            instruction="Select the wrong words",
            truths=[0, index],
            datapoint="a.png",
            sentence="A cat on wheels",
        )


def test_word_indices_inside_the_sentence_build_the_rapid():
    rapid = RapidsManager(MagicMock()).select_words_rapid(
        instruction="Select the wrong words",
        truths=[0, 3],
        datapoint="a.png",
        sentence="A cat on wheels",
    )

    assert rapid.sentence == "A cat on wheels"
