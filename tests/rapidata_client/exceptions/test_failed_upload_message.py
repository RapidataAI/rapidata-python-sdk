"""The message of a failed upload lists what the caller set, and points at data_type for text."""

from __future__ import annotations

from unittest.mock import MagicMock

from rapidata.rapidata_client.datapoints._datapoint import Datapoint
from rapidata.rapidata_client.exceptions.failed_upload import FailedUpload
from rapidata.rapidata_client.exceptions.failed_upload_exception import (
    FailedUploadException,
)

HINT = 'If these datapoints are text, pass data_type="text".'


def _message(datapoint: Datapoint, reason: str) -> str:
    failure = FailedUpload(
        item=datapoint, error_message=reason, error_type="AssetUploadFailed"
    )
    return str(FailedUploadException(MagicMock(), [failure], machine=MagicMock()))


def test_a_failed_datapoint_is_listed_with_the_fields_that_are_set():
    datapoint = Datapoint(
        asset="b.png", data_type="media", context="A cat", private_metadata={"id": "1"}
    )

    message = _message(datapoint, "Asset upload failed: File not found: b.png")

    assert (
        "    asset='b.png' data_type='media' context='A cat' private_metadata={'id': '1'},\n"
        in message
    )
    assert "=None" not in message


def test_text_sent_as_media_gets_the_data_type_hint():
    datapoint = Datapoint(asset="Could you please pass the salt?", data_type="media")

    message = _message(
        datapoint, "Asset upload failed: File not found: Could you please pass the salt?"
    )

    assert HINT in message


def test_other_failures_get_no_data_type_hint():
    media = Datapoint(asset="https://host/a.png", data_type="media")
    text = Datapoint(asset="Some text", data_type="text")

    assert HINT not in _message(media, "Asset upload failed: download: 404")
    assert HINT not in _message(text, "Datapoint creation failed: File not found: x")
