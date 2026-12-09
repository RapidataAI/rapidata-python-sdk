"""Tests for RapidataSignal.wait_for_next_job.

The wait must not depend on the caller's clock: a run is new when its job appears
after the wait began, whatever ``started_at`` the server gave it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

import rapidata.rapidata_client.signal.rapidata_signal as signal_module
from rapidata.rapidata_client.signal.rapidata_signal import RapidataSignal

LONG_AGO = datetime(2020, 1, 1, tzinfo=timezone.utc)


def _run(run_id: str, job_id: str | None, started_at: datetime = LONG_AGO) -> MagicMock:
    run = MagicMock()
    run.id = run_id
    run.audience_job_id = job_id
    run.started_at = started_at
    return run


@pytest.fixture
def signal(monkeypatch) -> RapidataSignal:
    monkeypatch.setattr(signal_module, "sleep", lambda seconds: None)
    job_manager = MagicMock()
    job_manager.return_value.get_job_by_id.side_effect = lambda job_id: job_id
    monkeypatch.setattr(
        "rapidata.rapidata_client.job.rapidata_job_manager.RapidataJobManager",
        job_manager,
    )
    data = MagicMock()
    data.id = "sig-1"
    return RapidataSignal(MagicMock(), data)


def _polls(signal: RapidataSignal, *pages: list[MagicMock]) -> MagicMock:
    run_get = signal._openapi_service.signal.signal_api.signal_signal_id_run_get
    run_get.side_effect = [MagicMock(items=page) for page in pages]
    return run_get


def test_returns_the_job_of_a_run_that_started_before_the_callers_clock(signal):
    """trigger() then wait: the run exists already, its job appears while waiting."""
    old = _run("run-old", "job-old")
    _polls(
        signal,
        [_run("run-new", None), old],
        [_run("run-new", "job-new"), old],
    )

    assert signal.wait_for_next_job(timeout=60) == "job-new"


def test_returns_a_run_that_first_appears_with_its_job(signal):
    old = _run("run-old", "job-old")
    _polls(signal, [old], [_run("run-new", "job-new"), old])

    assert signal.wait_for_next_job(timeout=60) == "job-new"


def test_does_not_depend_on_the_local_clock(signal, monkeypatch):
    """A run from the caller's future or past is judged the same way."""
    ahead = datetime.now(timezone.utc) + timedelta(hours=3)
    _polls(signal, [], [_run("run-new", "job-new", started_at=LONG_AGO)])
    assert signal.wait_for_next_job(timeout=60) == "job-new"

    _polls(signal, [_run("run-old", "job-old", started_at=ahead)], [])
    monkeypatch.setattr(signal_module, "monotonic", iter([0.0, 0.0, 61.0]).__next__)
    with pytest.raises(TimeoutError):
        signal.wait_for_next_job(timeout=60)


def test_returns_the_earliest_of_several_new_jobs(signal):
    _polls(
        signal,
        [],
        [_run("run-3", "job-3"), _run("run-2", "job-2"), _run("run-1", None)],
    )

    assert signal.wait_for_next_job(timeout=60) == "job-2"


def test_ignores_a_firing_that_spawned_no_job(signal, monkeypatch):
    skipped = _run("run-skipped", None)
    _polls(signal, [skipped], [skipped])
    monkeypatch.setattr(signal_module, "monotonic", iter([0.0, 0.0, 61.0]).__next__)

    with pytest.raises(TimeoutError, match="No new job from signal 'sig-1'"):
        signal.wait_for_next_job(timeout=60)
