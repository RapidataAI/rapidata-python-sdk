"""update_config must be able to lower max_responses of a ranking flow.

A flow stops serving at ``serveResponses``, which may not exceed ``maxResponses``.
The wrapper does not expose it, so lowering the maximum below it was rejected.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError
from rapidata.rapidata_client.flow.rapidata_ranking_flow import RapidataRankingFlow

SERVE_ABOVE_MAX = RapidataError(
    status_code=400,
    message="ServeResponses must be less than or equal to MaxResponses.",
    details={
        "errors": {
            "serveResponses": ["ServeResponses must be less than or equal to MaxResponses."]
        }
    },
)


def _flow(*answers: Exception | None) -> tuple[RapidataRankingFlow, list[dict]]:
    """A flow whose PATCH records each body as it was sent and answers in order."""
    sent: list[dict] = []

    def patch(flow_id: str, update_config_endpoint_input) -> None:
        sent.append(update_config_endpoint_input.to_dict())
        answer = answers[len(sent) - 1] if len(sent) <= len(answers) else None
        if answer is not None:
            raise answer

    service = MagicMock()
    service.flow.ranking_flow_api.flow_ranking_flow_id_patch.side_effect = patch
    return RapidataRankingFlow("flw-1", "Flow", service), sent


def test_lowering_the_maximum_also_lowers_the_serve_count_when_the_api_asks_for_it():
    flow, sent = _flow(SERVE_ABOVE_MAX, None)

    flow.update_config(max_responses=80, min_responses=20)

    assert sent == [
        {"minResponses": 20, "maxResponses": 80},
        {"minResponses": 20, "maxResponses": 80, "serveResponses": 80},
    ]


def test_an_accepted_update_is_sent_once_without_a_serve_count():
    flow, sent = _flow()

    flow.update_config(max_responses=120)

    assert sent == [{"maxResponses": 120}]


def test_other_rejections_are_raised_unchanged():
    rejected = RapidataError(
        status_code=400, details={"errors": {"minResponses": ["too high"]}}
    )
    flow, sent = _flow(rejected)

    with pytest.raises(RapidataError) as raised:
        flow.update_config(max_responses=80, min_responses=90)

    assert raised.value is rejected
    assert len(sent) == 1


def test_a_serve_count_rejection_without_a_new_maximum_is_raised():
    flow, sent = _flow(SERVE_ABOVE_MAX)

    with pytest.raises(RapidataError):
        flow.update_config(instruction="New instruction")

    assert len(sent) == 1
