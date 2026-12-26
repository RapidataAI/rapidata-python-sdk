"""Select-words examples and validation rapids split a sentence the way the API splits it for a job.

The API splits a job's sentence on spaces, trims each part and drops the empty ones. A
qualification example that counted the gap of a double space as a word showed labelers an
empty word and could make that empty word the truth.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.audience.audience_example_handler import (
    AudienceExampleHandler,
)
from rapidata.rapidata_client.datapoints._asset_mapper import AssetMapper
from rapidata.rapidata_client.datapoints._sentence_words import split_into_words
from rapidata.rapidata_client.validation.rapids.rapids_manager import RapidsManager

SENTENCE = "A small cat.  It sits on a mat."
WORDS = ["A", "small", "cat.", "It", "sits", "on", "a", "mat."]


@pytest.mark.parametrize(
    "sentence, words",
    [
        (SENTENCE, WORDS),
        ("  leading and trailing  ", ["leading", "and", "trailing"]),
        ("one\ntwo three", ["one\ntwo", "three"]),
        ("tab\t separated", ["tab", "separated"]),
        ("   ", []),
    ],
)
def test_a_sentence_is_split_on_spaces_without_empty_words(sentence, words):
    assert split_into_words(sentence) == words


def test_a_validation_rapid_has_no_empty_word_and_keeps_the_word_meant():
    rapid = RapidsManager(MagicMock()).select_words_rapid(
        instruction="Select the word that starts the second sentence",
        truths=[WORDS.index("It")],
        datapoint="a.png",
        sentence=SENTENCE,
    )

    payload = rapid.payload.actual_instance
    assert [(w.word_index, w.word) for w in payload.transcription] == list(
        enumerate(WORDS)
    )
    truth = rapid.truth.actual_instance
    assert [(w.word_index, w.word) for w in truth.correct_words] == [(3, "It")]
    assert rapid.random_correct_probability == 1 / len(WORDS)


def test_a_validation_rapid_needs_a_word_in_its_sentence():
    with pytest.raises(ValueError, match="at least one word"):
        RapidsManager(MagicMock()).select_words_rapid(
            instruction="Select the wrong words",
            truths=[],
            datapoint="a.png",
            sentence="   ",
        )


def test_an_audience_example_has_no_empty_word_and_keeps_the_word_meant():
    service = MagicMock()
    handler = AudienceExampleHandler(service, "aud_1")
    handler._asset_uploader = MagicMock()
    handler._asset_uploader.upload_and_map_asset.return_value = (
        AssetMapper.create_existing_asset_input("uploaded.png")
    )

    handler.add_select_words_example(
        instruction="Select the word that starts the second sentence",
        datapoint="a.png",
        sentence=SENTENCE,
        truths=[WORDS.index("It")],
    )

    sent = service.audience.examples_api.audience_audience_id_example_post.call_args.kwargs[
        "add_example_to_audience_endpoint_input"
    ]
    payload = sent.payload.actual_instance
    assert [(w.word_index, w.word) for w in payload.transcription] == list(
        enumerate(WORDS)
    )
    truth = sent.truth.actual_instance
    assert [(w.word_index, w.word) for w in truth.correct_words] == [(3, "It")]
    assert sent.random_correct_probability == 1 / len(WORDS)
