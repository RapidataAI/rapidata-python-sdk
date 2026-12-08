"""The batch URL upload must account for every URL and must not poll forever."""

from __future__ import annotations

import threading
import time
from unittest.mock import MagicMock

import pytest

import rapidata.rapidata_client.datapoints._batch_asset_uploader as module
from rapidata.rapidata_client.datapoints._batch_asset_uploader import BatchAssetUploader
from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError


class StillPolling(Exception):
    pass


class FakeClock:
    """Stands in for the uploader's `time` module: a sleep advances the clock instead of waiting."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps = 0

    def monotonic(self) -> float:
        return self.now

    def time(self) -> float:
        return self.now

    # The short real sleep lets the submitter thread run; the cap turns an endless poll into a failure.
    def sleep(self, seconds: float) -> None:
        self.sleeps += 1
        if self.sleeps > 2000:
            raise StillPolling("the upload is still waiting after 2000 sleeps")
        self.now += seconds
        time.sleep(0.001)


@pytest.fixture
def clock(monkeypatch) -> FakeClock:
    fake_clock = FakeClock()
    monkeypatch.setattr(module, "time", fake_clock)
    monkeypatch.setattr(module, "backoff_delay", lambda attempt: min(2.0**attempt, 30.0))
    return fake_clock


@pytest.fixture
def uploader(clock: FakeClock) -> BatchAssetUploader:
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


def test_a_status_call_that_keeps_failing_ends_the_upload(
    uploader: BatchAssetUploader, clock: FakeClock
):
    urls = ["https://a/1.png", "https://a/2.png", "https://a/3.png"]
    uploader._split_into_batches = lambda urls: [urls[:1], urls[1:]]  # type: ignore[method-assign]
    batch_api = uploader.openapi_service.asset.batch_upload_api
    batch_api.asset_batch_upload_post.side_effect = [
        MagicMock(batch_upload_id="b1"),
        MagicMock(batch_upload_id="b2"),
    ]
    failed_at: list[float] = []

    def status_get(correlation_id: str) -> MagicMock:
        if batch_api.asset_batch_upload_status_get.call_count == 1:
            return _status("b1")
        failed_at.append(clock.now)
        raise RapidataError(status_code=500, message="status endpoint is down")

    batch_api.asset_batch_upload_status_get.side_effect = status_get

    failures = uploader.batch_upload_urls(urls)

    assert sorted(failure.item for failure in failures) == urls[1:]
    assert all("status endpoint is down" in str(f.error_message) for f in failures)
    waits = [later - earlier for earlier, later in zip(failed_at, failed_at[1:])]
    assert waits == [1.0, 2.0, 4.0, 8.0, 16.0, 29.0]
    assert failed_at[-1] - failed_at[0] == module.POLL_FAILURE_GRACE_SECONDS
    batch_api.asset_batch_upload_batch_upload_id_abort_post.assert_called_once_with(
        batch_upload_id="b2"
    )


def test_a_status_call_that_recovers_does_not_end_the_upload(uploader: BatchAssetUploader):
    batch_ids = ["b1"]
    batch_to_urls = {"b1": ["https://a/1.png"]}
    submission_complete = threading.Event()
    submission_complete.set()
    down = RapidataError(status_code=503, message="busy")
    # The seventh call of each streak lands on the last second of the grace period.
    uploader.openapi_service.asset.batch_upload_api.asset_batch_upload_status_get.side_effect = (
        [down] * 6 + [_status()] + [down] * 6 + [_status("b1")]
    )

    failures = uploader._poll_until_complete(
        batch_ids, batch_to_urls, threading.Lock(), submission_complete, "corr", None, None
    )

    assert failures == []
    assert uploader._processed_batches == {"b1"}
