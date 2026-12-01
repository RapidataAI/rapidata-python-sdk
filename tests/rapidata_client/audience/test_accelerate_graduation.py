from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.audience.rapidata_audience_manager import (
    RapidataAudienceManager,
)
from rapidata.rapidata_client.config import rapidata_config


def _send_accelerate_graduation(**kwargs) -> bool:
    openapi_service = MagicMock()
    openapi_service.environment = "rapidata.ai"
    audience_api = openapi_service.audience.audience_api
    audience_api.audience_post.return_value.audience_id = "aud_abc"

    RapidataAudienceManager(openapi_service).create_audience("Audience", **kwargs)

    sent = audience_api.audience_post.call_args.kwargs["create_audience_endpoint_input"]
    return sent.accelerate_graduation


@pytest.fixture
def beta_features(monkeypatch: pytest.MonkeyPatch):
    def set_beta_features(enabled: bool) -> None:
        monkeypatch.setattr(rapidata_config, "enableBetaFeatures", enabled)

    return set_beta_features


@pytest.mark.parametrize("is_admin", [True, False])
def test_create_audience_defaults_acceleration_to_admin_status(
    beta_features, is_admin: bool
):
    beta_features(is_admin)

    assert _send_accelerate_graduation() is is_admin


@pytest.mark.parametrize("is_admin", [True, False])
@pytest.mark.parametrize("explicit", [True, False])
def test_create_audience_keeps_an_explicit_choice(
    beta_features, is_admin: bool, explicit: bool
):
    beta_features(is_admin)

    assert _send_accelerate_graduation(accelerate_graduation=explicit) is explicit
