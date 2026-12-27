"""Tests for the request body of RapidataSignal.update().

The API reads an explicit null as "clear this field", so a field the caller
leaves out must be absent from the body, not null.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from rapidata.rapidata_client.signal.rapidata_signal import RapidataSignal


def _signal() -> RapidataSignal:
    data = MagicMock()
    data.id = "sig-1"
    return RapidataSignal(MagicMock(), data)


def _sent_body(signal: RapidataSignal) -> dict[str, Any]:
    patch = signal._openapi_service.signal.signal_api.signal_signal_id_patch
    patch.assert_called_once()
    signal_id, update_input = patch.call_args.args
    assert signal_id == "sig-1"
    return update_input.to_dict()


def test_renaming_leaves_the_description_out_of_the_request() -> None:
    signal = _signal()

    signal.update(name="renamed")

    assert _sent_body(signal) == {"name": "renamed"}


def test_a_new_interval_leaves_the_description_out_of_the_request() -> None:
    signal = _signal()

    signal.update(interval_hours=12)

    assert _sent_body(signal) == {"intervalSeconds": 43200}


def test_a_given_description_is_sent() -> None:
    signal = _signal()

    signal.update(description="Weekly drift check")

    assert _sent_body(signal) == {"description": "Weekly drift check"}
