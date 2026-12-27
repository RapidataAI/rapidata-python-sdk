"""Tests for what FailedUploadException says outside job-definition creation.

``set_datapoints`` and flow batches raise it without a creation machine: nothing
was staged or created, so the message and ``retry()`` must not point at a job
definition or a dataset that was never attached to anything.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.exceptions.failed_upload import FailedUpload
from rapidata.rapidata_client.exceptions.failed_upload_exception import (
    FailedUploadException,
)


def _failure() -> FailedUpload:
    return FailedUpload(
        item="missing.jpg",
        error_message="Asset upload failed: File not found: missing.jpg",
        error_type="AssetUploadFailed",
    )


def test_failed_set_datapoints_says_the_definition_keeps_its_datapoints() -> None:
    job_definition = MagicMock()
    job_definition.id = "jdf_1"

    message = str(
        FailedUploadException(
            dataset=MagicMock(),
            failed_uploads=[_failure()],
            job_definition=job_definition,
        )
    )

    assert (
        "Nothing was staged: job definition 'jdf_1' keeps the datapoints it had"
        in message
    )
    assert "call set_datapoints() again" in message
    # Running the definition now would label its previous datapoints.
    assert "assign_job" not in message


def test_retry_without_a_creation_machine_points_back_to_the_call() -> None:
    exception = FailedUploadException(dataset=MagicMock(), failed_uploads=[_failure()])

    with pytest.raises(RuntimeError) as raised:
        exception.retry()

    assert "call the method that raised this exception again" in str(raised.value)
    # Filling the dataset by hand stages nothing and creates no flow batch.
    assert "add_datapoints" not in str(raised.value)
