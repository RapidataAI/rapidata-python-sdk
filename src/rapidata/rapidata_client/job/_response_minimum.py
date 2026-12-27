from __future__ import annotations

from typing import TYPE_CHECKING

from rapidata.rapidata_client.config import logger

if TYPE_CHECKING:
    from rapidata.rapidata_client.referee import Referee
    from rapidata.service.openapi_service import OpenAPIService

MINIMUM_RESPONSES_PER_DATAPOINT = 10
LOW_RESPONSE_COUNT_CAPABILITY = "LowResponseCount"
LOW_RESPONSE_COUNT_MESSAGE = (
    f"At least {MINIMUM_RESPONSES_PER_DATAPOINT} responses per datapoint are required. "
    "To collect fewer, email info@rapidata.ai with your use case and we will enable it "
    "for your organization."
)


def find_response_cap(referee: Referee) -> int | None:
    """The most responses one datapoint can collect, or None when the server picks the cap."""
    from rapidata.rapidata_client.referee import (
        EarlyStoppingReferee,
        NaiveReferee,
        QuorumReferee,
    )
    from rapidata.rapidata_client.referee._adaptive_stopping_referee import (
        AdaptiveStoppingReferee,
    )

    if isinstance(referee, NaiveReferee):
        return referee.responses
    if isinstance(referee, EarlyStoppingReferee):
        return referee.max_responses
    if isinstance(referee, (QuorumReferee, AdaptiveStoppingReferee)):
        return referee.max_votes
    return None


def fetch_granted_capabilities(
    openapi_service: OpenAPIService,
) -> frozenset[str] | None:
    """The capabilities of the caller's organization, or None when they cannot be read."""
    from rapidata.rapidata_client.api.rapidata_api_client import (
        suppress_rapidata_error_logging,
    )
    from rapidata.service.credential_manager import CredentialManager

    try:
        token = openapi_service.api_client.rest_client.get_token()
        organization_id = CredentialManager._token_organization(token["access_token"])
        if not organization_id:
            return None
        with suppress_rapidata_error_logging():
            output = openapi_service.organization.capabilities_api.organizations_organization_id_capabilities_get(
                organization_id
            )
        return frozenset(capability.value for capability in output.capabilities)
    except Exception:
        logger.debug("Could not read the organization's capabilities", exc_info=True)
        return None


def refuse_low_response_count(
    openapi_service: OpenAPIService, referee: Referee
) -> None:
    """Raise before anything is uploaded when the API would refuse the response count."""
    cap = find_response_cap(referee)
    if cap is None or cap >= MINIMUM_RESPONSES_PER_DATAPOINT:
        return

    granted = fetch_granted_capabilities(openapi_service)
    # Capabilities unknown: go on, the API decides.
    if granted is None or LOW_RESPONSE_COUNT_CAPABILITY in granted:
        return

    raise ValueError(LOW_RESPONSE_COUNT_MESSAGE)
