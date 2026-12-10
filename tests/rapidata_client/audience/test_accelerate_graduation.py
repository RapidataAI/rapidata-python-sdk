from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.audience.rapidata_audience_manager import (
    RapidataAudienceManager,
)


def _send_accelerate_graduation(**kwargs) -> bool:
    openapi_service = MagicMock()
    openapi_service.environment = "rapidata.ai"
    audience_api = openapi_service.audience.audience_api
    audience_api.audience_post.return_value.audience_id = "aud_abc"

    RapidataAudienceManager(openapi_service).create_audience("Audience", **kwargs)

    sent = audience_api.audience_post.call_args.kwargs["create_audience_endpoint_input"]
    return sent.accelerate_graduation


def test_create_audience_accelerates_graduation_by_default():
    assert _send_accelerate_graduation() is True


@pytest.mark.parametrize("explicit", [True, False])
def test_create_audience_keeps_an_explicit_choice(explicit: bool):
    assert _send_accelerate_graduation(accelerate_graduation=explicit) is explicit
