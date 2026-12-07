"""The batch URL upload must account for every URL and must not poll forever.

Three ways it lost URLs or hung: a batch that failed to submit was only logged, the
poll could finish while the last batch was still being submitted, and a status call
that kept failing was repeated without end.
"""

from __future__ import annotations

import threading
from unittest.mock import MagicMock

import pytest

import rapidata.rapidata_client.datapoints._batch_asset_uploader as module
from rapidata.rapidata_client.datapoints._batch_asset_uploader import BatchAssetUploader
from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError


class StillPolling(Exception):
    pass


@pytest.fixture
def uploader(monkeypatch) -> BatchAssetUploader:
    real_sleep = module.time.sleep
    sleeps = iter(range(2000))

    # Short real sleeps keep the submitter thread running; the cap turns an endless poll into a failure.
    def bounded_sleep(_seconds: float) -> None:
        if next(sleeps, None) is None:
            raise StillPolling("the upload is still waiting after 2000 sleeps")
        real_sleep(0.001)

    monkeypatch.setattr(module.time, "sleep", bounded_sleep)
    batch_uploader = BatchAssetUploader(MagicMock())
    batch_uploader._process_single_batch = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda batch_id, batch_to_urls: (batch_to_urls[batch_id], [])
    )
    return batch_uploader


def _status(*completed: str) -> MagicMock:
    return MagicMock(
        completed_batches=list(completed), completed_count=len(completed), failed_count=0
    )


def test_urls_of_a_batch_that_failed_to_submit_are_reported_with_the_reason(
    uploader: BatchAssetUploader,
):
    uploader._split_into_batches = lambda urls: [urls[:1], urls[1:]]  # type: ignore[method-assign]
    batch_api = uploader.openapi_service.asset.batch_upload_api
    batch_api.asset_batch_upload_post.side_effect = [
        MagicMock(batch_upload_id="b1"),
        RapidataError(status_code=500, message="asset service is down"),
    ]
    batch_api.asset_batch_upload_status_get.return_value = _status("b1")

    failures = uploader.batch_upload_urls(["https://a/1.png", "https://a/2.png"])

    assert [failure.item for failure in failures] == ["https://a/2.png"]
    assert "asset service is down" in str(failures[0].error_message)


def test_no_batch_submitted_reports_the_reason_for_every_url(
    uploader: BatchAssetUploader,
):
    uploader.openapi_service.asset.batch_upload_api.asset_batch_upload_post.side_effect = RapidataError(
        status_code=403, message="not allowed"
    )

    failures = uploader.batch_upload_urls(["https://a/1.png", "https://a/2.png"])

    assert [failure.item for failure in failures] == ["https://a/1.png", "https://a/2.png"]
    assert all("not allowed" in str(failure.error_message) for failure in failures)


def test_a_batch_submitted_during_the_last_poll_is_still_processed(
    uploader: BatchAssetUploader,
):
    batch_ids = ["b1"]
    batch_to_urls = {"b1": ["https://a/1.png"], "b2": ["https://a/2.png"]}
    submission_complete = threading.Event()

    def status_get(correlation_id: str) -> MagicMock:
        if not submission_complete.is_set():
            # The submitter finishes while the first status call is in flight.
            batch_ids.append("b2")
            submission_complete.set()
            return _status("b1")
        return _status("b1", "b2")

    uploader.openapi_service.asset.batch_upload_api.asset_batch_upload_status_get.side_effect = (
        status_get
    )

    uploader._poll_until_complete(
        batch_ids, batch_to_urls, threading.Lock(), submission_complete, "corr", None, None
    )

    assert uploader._processed_batches == {"b1", "b2"}


def test_a_status_call_that_keeps_failing_ends_the_upload(uploader: BatchAssetUploader):
    urls = ["https://a/1.png", "https://a/2.png", "https://a/3.png"]
    uploader._split_into_batches = lambda urls: [urls[:1], urls[1:]]  # type: ignore[method-assign]
    batch_api = uploader.openapi_service.asset.batch_upload_api
    batch_api.asset_batch_upload_post.side_effect = [
        MagicMock(batch_upload_id="b1"),
        MagicMock(batch_upload_id="b2"),
    ]
    batch_api.asset_batch_upload_status_get.side_effect = [_status("b1")] + [
        RapidataError(status_code=500, message="status endpoint is down")
    ] * 500

    failures = uploader.batch_upload_urls(urls)

    assert sorted(failure.item for failure in failures) == urls[1:]
    assert all("status endpoint is down" in str(f.error_message) for f in failures)
    assert (
        batch_api.asset_batch_upload_status_get.call_count
        == 1 + module.MAX_CONSECUTIVE_POLL_FAILURES
    )
    batch_api.asset_batch_upload_batch_upload_id_abort_post.assert_called_once_with(
        batch_upload_id="b2"
    )


def test_a_status_call_that_recovers_does_not_end_the_upload(uploader: BatchAssetUploader):
    batch_ids = ["b1"]
    batch_to_urls = {"b1": ["https://a/1.png"]}
    submission_complete = threading.Event()
    submission_complete.set()
    down = RapidataError(status_code=503, message="busy")
    uploader.openapi_service.asset.batch_upload_api.asset_batch_upload_status_get.side_effect = (
        [down] * (module.MAX_CONSECUTIVE_POLL_FAILURES - 1) + [_status()] + [down] * 3 + [_status("b1")]
    )

    failures = uploader._poll_until_complete(
        batch_ids, batch_to_urls, threading.Lock(), submission_complete, "corr", None, None
    )

    assert failures == []
    assert uploader._processed_batches == {"b1"}
