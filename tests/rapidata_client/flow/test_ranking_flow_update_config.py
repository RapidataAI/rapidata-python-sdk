"""update_config sends serveResponses only when it is given."""

from __future__ import annotations

from unittest.mock import MagicMock

from rapidata.rapidata_client.flow.rapidata_ranking_flow import RapidataRankingFlow


def _flow() -> tuple[RapidataRankingFlow, list[dict]]:
    """A flow that records each PATCH body it is sent."""
    sent: list[dict] = []
    service = MagicMock()
    service.flow.ranking_flow_api.flow_ranking_flow_id_patch.side_effect = (
        lambda flow_id, update_config_endpoint_input: sent.append(
            update_config_endpoint_input.to_dict()
        )
    )
    return RapidataRankingFlow("flw-1", "Flow", service), sent


def test_a_serve_count_is_sent_with_the_maximum():
    flow, sent = _flow()

    flow.update_config(max_responses=80, serve_responses=80)

    assert sent == [{"maxResponses": 80, "serveResponses": 80}]


def test_a_serve_count_can_change_on_its_own():
    flow, sent = _flow()

    flow.update_config(serve_responses=120)

    assert sent == [{"serveResponses": 120}]


def test_an_omitted_serve_count_is_not_sent():
    flow, sent = _flow()

    flow.update_config(max_responses=120)

    assert sent == [{"maxResponses": 120}]
