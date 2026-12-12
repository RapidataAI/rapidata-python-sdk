from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rapidata.api_client.api.capabilities_api import CapabilitiesApi
    from rapidata.rapidata_client.api.rapidata_api_client import RapidataApiClient


class OrganizationService:
    def __init__(self, api_client: RapidataApiClient) -> None:
        self._api_client = api_client
        self._capabilities_api: CapabilitiesApi | None = None

    @property
    def capabilities_api(self) -> CapabilitiesApi:
        if self._capabilities_api is None:
            from rapidata.api_client.api.capabilities_api import CapabilitiesApi
            self._capabilities_api = CapabilitiesApi(self._api_client)
        return self._capabilities_api
