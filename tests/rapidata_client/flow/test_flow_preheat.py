"""preheat() is enabled per organization; without it the API answers 403 "You cannot access this campaign"."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError
from rapidata.rapidata_client.flow.rapidata_flow_manager import (
    PREHEAT_NOT_ENABLED,
    RapidataFlowManager,
)


def _manager() -> tuple[RapidataFlowManager, MagicMock]:
    service = MagicMock()
    return (
        RapidataFlowManager(service),
        service.campaign.campaign_api.campaign_boost_preheat_post,
    )


def test_a_refused_preheat_says_that_it_is_not_enabled():
    manager, preheat = _manager()
    preheat.side_effect = RapidataError(
        status_code=403,
        details={"title": "You cannot access this campaign.", "status": 403},
        trace_id="trace-1",
    )

    with pytest.raises(RapidataError) as raised:
        manager.preheat()

    assert raised.value.status_code == 403
    assert raised.value.trace_id == "trace-1"
    assert PREHEAT_NOT_ENABLED in str(raised.value)
    assert "campaign" not in str(raised.value)


def test_other_failures_are_raised_unchanged():
    manager, preheat = _manager()
    failed = RapidataError(status_code=500, message="boom")
    preheat.side_effect = failed

    with pytest.raises(RapidataError) as raised:
        manager.preheat()

    assert raised.value is failed


def test_an_enabled_preheat_is_sent_once():
    manager, preheat = _manager()

    manager.preheat()

    preheat.assert_called_once_with()
