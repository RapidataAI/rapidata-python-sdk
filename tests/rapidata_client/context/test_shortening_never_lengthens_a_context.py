"""A shortening result replaces a context only when it is shorter: the service
pads short contexts ("A red fox in snow." -> "A red fox stands in deep white snow.")."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.config import rapidata_config
from rapidata.rapidata_client.context.context_manager import (
    MAX_CONTEXT_LENGTH,
    ContextManager,
)
from rapidata.rapidata_client.datapoints._datapoint import Datapoint

QUESTION = "Which image matches the description better?"


@pytest.fixture(autouse=True)
def shorten_every_context():
    original = rapidata_config.upload.contextShortening
    rapidata_config.upload.contextShortening = True
    yield
    rapidata_config.upload.contextShortening = original


def _shorten(contexts: list[str], results: list[str]) -> list[str | None]:
    datapoints = [
        Datapoint(asset="image.jpg", data_type="media", context=context)
        for context in contexts
    ]
    manager = ContextManager(MagicMock())
    manager.shorten_contexts = MagicMock(return_value=results)  # type: ignore[method-assign]
    manager._apply_context_shortening(datapoints, question=QUESTION)
    return [datapoint.context for datapoint in datapoints]


def test_a_longer_result_is_discarded(caplog):
    with caplog.at_level(logging.INFO):
        contexts = _shorten(
            ["A red fox in snow.", "A yellow taxi at night in the rain."],
            [
                "A red fox stands in deep white snow.",
                "A yellow taxi drives on a wet city street at night. Rain falls, "
                "reflecting streetlights on the road surface.",
            ],
        )

    assert contexts == ["A red fox in snow.", "A yellow taxi at night in the rain."]
    assert "Datapoint 0: shortening returned 36 characters for a context of 18" in (
        caplog.text
    )
    assert "shortened context from" not in caplog.text


def test_a_result_of_the_same_length_is_discarded():
    assert _shorten(["A cat on a sofa."], ["A cat on the mat"]) == ["A cat on a sofa."]


def test_a_shorter_result_replaces_the_context():
    assert _shorten(
        ["A woman holding a blue umbrella.", "A" * (MAX_CONTEXT_LENGTH + 1)],
        ["A woman holds a blue umbrella.", "A short scene."],
    ) == ["A woman holds a blue umbrella.", "A short scene."]


def test_each_context_is_judged_on_its_own():
    assert _shorten(
        ["A red fox in snow.", "An old man reading a newspaper on a park bench."],
        ["A red fox stands in deep white snow.", "An old man reads on a bench."],
    ) == ["A red fox in snow.", "An old man reads on a bench."]
