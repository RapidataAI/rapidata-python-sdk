"""List methods reject a page below 1 or a negative amount before any request.

Most list endpoints answer those values with a 500, and an amount of 0 with an
empty page, a 400 or a 500 depending on the endpoint.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.audience._audience_base import RapidataAudienceBase
from rapidata.rapidata_client.audience.rapidata_audience import RapidataAudience
from rapidata.rapidata_client.audience.rapidata_audience_manager import (
    RapidataAudienceManager,
)
from rapidata.rapidata_client.benchmark.rapidata_benchmark_manager import (
    RapidataBenchmarkManager,
)
from rapidata.rapidata_client.flow.rapidata_flow import RapidataFlow
from rapidata.rapidata_client.flow.rapidata_flow_manager import RapidataFlowManager
from rapidata.rapidata_client.job.rapidata_job_manager import RapidataJobManager
from rapidata.rapidata_client.signal.rapidata_signal import RapidataSignal
from rapidata.rapidata_client.signal.rapidata_signal_manager import (
    RapidataSignalManager,
)
from rapidata.rapidata_client.validation.validation_set_manager import (
    ValidationSetManager,
)

LIST_METHODS = [
    (RapidataJobManager.find_jobs, "amount"),
    (RapidataJobManager.find_job_definitions, "amount"),
    (RapidataAudienceBase.find_jobs, "amount"),
    (RapidataAudienceManager.find_audiences, "amount"),
    (RapidataBenchmarkManager.find_benchmarks, "amount"),
    (RapidataFlow.get_flow_items, "amount"),
    (RapidataFlowManager.find_flows, "amount"),
    (RapidataSignalManager.find_signals, "amount"),
    (RapidataSignal.get_jobs, "page_size"),
    (ValidationSetManager.find_validation_sets, "amount"),
]
ALL_METHODS = LIST_METHODS + [(RapidataAudience.get_examples, "amount")]
IDS = [method.__qualname__ for method, _ in ALL_METHODS]


@pytest.mark.parametrize("method, amount", ALL_METHODS, ids=IDS)
def test_a_page_below_one_is_rejected_before_any_request(method, amount):
    owner = MagicMock()

    with pytest.raises(ValueError, match="page must be at least 1, got 0"):
        method(owner, page=0)

    assert owner.mock_calls == []


@pytest.mark.parametrize("method, amount", ALL_METHODS, ids=IDS)
def test_a_negative_amount_is_rejected_before_any_request(method, amount):
    owner = MagicMock()

    with pytest.raises(ValueError, match="amount must not be negative, got -1"):
        method(owner, **{amount: -1})

    assert owner.mock_calls == []


@pytest.mark.parametrize("method, amount", LIST_METHODS, ids=IDS[:-1])
def test_an_amount_of_zero_returns_nothing_without_a_request(method, amount):
    owner = MagicMock()

    assert method(owner, **{amount: 0}) == []
    assert owner.mock_calls == []
