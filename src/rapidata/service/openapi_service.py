from __future__ import annotations

import json
import subprocess
from importlib.metadata import version, PackageNotFoundError
from typing import TYPE_CHECKING

from rapidata.api_client.configuration import Configuration
from rapidata.service.credential_manager import CredentialManager
from rapidata.rapidata_client.api.rapidata_api_client import RapidataApiClient
from rapidata.rapidata_client.config import logger, managed_print
from authlib.integrations.httpx_client import OAuthError

if TYPE_CHECKING:
    from rapidata.service.services.asset_service import AssetService
    from rapidata.service.services.order_service import OrderService
    from rapidata.service.services.flow_service import FlowService
    from rapidata.service.services.audience_service import AudienceService
    from rapidata.service.services.validation_service import ValidationService
    from rapidata.service.services.dataset_service import DatasetService
    from rapidata.service.services.campaign_service import CampaignService
    from rapidata.service.services.leaderboard_service import LeaderboardService
    from rapidata.service.services.rapid_service import RapidService
    from rapidata.service.services.signal_service import SignalService
    from rapidata.service.services.translation_service import TranslationService
    from rapidata.service.services.payment_service import PaymentService
    from rapidata.service.services.pipeline_service import PipelineService
    from rapidata.service.services.organization_service import OrganizationService


class OpenAPIService:
    def __init__(
        self,
        client_id: str | None,
        client_secret: str | None,
        environment: str,
        oauth_scope: str,
        cert_path: str | None = None,
        token: dict | None = None,
        token_file: str | None = None,
        leeway: int = 60,
        organization_id: str | None = None,
    ):
        self.environment = environment
        endpoint = f"https://api.{environment}"
        auth_endpoint = f"https://auth.{environment}"

        if environment == "rapidata.dev" and not cert_path:
            cert_path = _get_local_certificate()

        logger.debug(
            "Using cert_path: %s environment: %s client_id: %s",
            cert_path,
            environment,
            client_id,
        )
        logger.debug("Initializing OpenAPIService")
        self.credential_manager = CredentialManager(
            endpoint=auth_endpoint, cert_path=cert_path, organization_id=organization_id
        )
        logger.debug("CredentialManager initialized")

        logger.debug("Initializing RapidataApiClient")
        client_configuration = Configuration(host=endpoint, ssl_ca_cert=cert_path)
        logger.debug("Client configuration: %s", client_configuration)
        self.api_client = RapidataApiClient(
            configuration=client_configuration,
            header_name="X-Client",
            header_value=f"RapidataPythonSDK/{self._get_rapidata_package_version()}",
        )
        logger.debug("RapidataApiClient initialized")

        self._asset: AssetService | None = None
        self._order: OrderService | None = None
        self._flow: FlowService | None = None
        self._audience: AudienceService | None = None
        self._validation: ValidationService | None = None
        self._dataset: DatasetService | None = None
        self._campaign: CampaignService | None = None
        self._leaderboard: LeaderboardService | None = None
        self._rapid: RapidService | None = None
        self._signal: SignalService | None = None
        self._translation: TranslationService | None = None
        self._payment: PaymentService | None = None
        self._pipeline: PipelineService | None = None
        self._organization: OrganizationService | None = None

        if token or token_file:
            if token is None:
                assert token_file is not None
                token = _read_token_file(token_file)
            logger.debug("Using token for authentication")
            self.api_client.rest_client.setup_oauth_with_token(
                token=token,
                token_endpoint=f"{auth_endpoint}/connect/token",
                client_id=client_id,
                client_secret=client_secret,
                leeway=leeway,
                token_file=token_file,
            )
            logger.debug("Token authentication setup complete")
            return

        credentials_are_saved = not client_id or not client_secret
        if credentials_are_saved:
            logger.debug(
                "Client ID and secret not provided, fetching from credential manager"
            )
            credentials = self.credential_manager.get_client_credentials()
            if not credentials:
                raise ValueError("Failed to fetch client credentials")
            client_id = credentials.client_id
            client_secret = credentials.client_secret
        try:
            self.api_client.rest_client.setup_oauth_client_credentials(
                client_id=client_id,
                client_secret=client_secret,
                token_endpoint=f"{auth_endpoint}/connect/token",
                scope=oauth_scope,
                leeway=leeway,
            )
        except OAuthError as e:
            # Credentials the caller passed are theirs to fix: the saved login stays, no browser opens.
            if e.error != "invalid_client" or not credentials_are_saved:
                raise
            logger.warning(
                "Invalid client credentials detected, resetting and retrying: %s", e
            )
            self.reset_credentials()

            # Retry with fresh credentials
            credentials = self.credential_manager.get_client_credentials()
            if not credentials:
                raise ValueError(
                    "Failed to fetch client credentials after reset"
                ) from e

            self.api_client.rest_client.setup_oauth_client_credentials(
                client_id=credentials.client_id,
                client_secret=credentials.client_secret,
                token_endpoint=f"{auth_endpoint}/connect/token",
                scope=oauth_scope,
                leeway=leeway,
            )
            managed_print("Credentials were reset and re-authenticated successfully")

        logger.debug("Client credentials authentication setup complete")

    def reset_credentials(self):
        logger.info("Resetting credentials in OpenAPIService")
        self.credential_manager.reset_credentials()
        logger.info("Credentials reset in OpenAPIService")

    @property
    def asset(self) -> AssetService:
        if self._asset is None:
            from rapidata.service.services.asset_service import AssetService
            self._asset = AssetService(self.api_client)
        return self._asset

    @property
    def order(self) -> OrderService:
        if self._order is None:
            from rapidata.service.services.order_service import OrderService
            self._order = OrderService(self.api_client)
        return self._order

    @property
    def flow(self) -> FlowService:
        if self._flow is None:
            from rapidata.service.services.flow_service import FlowService
            self._flow = FlowService(self.api_client)
        return self._flow

    @property
    def audience(self) -> AudienceService:
        if self._audience is None:
            from rapidata.service.services.audience_service import AudienceService
            self._audience = AudienceService(self.api_client)
        return self._audience

    @property
    def validation(self) -> ValidationService:
        if self._validation is None:
            from rapidata.service.services.validation_service import ValidationService
            self._validation = ValidationService(self.api_client)
        return self._validation

    @property
    def dataset(self) -> DatasetService:
        if self._dataset is None:
            from rapidata.service.services.dataset_service import DatasetService
            self._dataset = DatasetService(self.api_client)
        return self._dataset

    @property
    def campaign(self) -> CampaignService:
        if self._campaign is None:
            from rapidata.service.services.campaign_service import CampaignService
            self._campaign = CampaignService(self.api_client)
        return self._campaign

    @property
    def leaderboard(self) -> LeaderboardService:
        if self._leaderboard is None:
            from rapidata.service.services.leaderboard_service import LeaderboardService
            self._leaderboard = LeaderboardService(self.api_client)
        return self._leaderboard

    @property
    def rapid(self) -> RapidService:
        if self._rapid is None:
            from rapidata.service.services.rapid_service import RapidService
            self._rapid = RapidService(self.api_client)
        return self._rapid

    @property
    def signal(self) -> SignalService:
        if self._signal is None:
            from rapidata.service.services.signal_service import SignalService
            self._signal = SignalService(self.api_client)
        return self._signal

    @property
    def translation(self) -> TranslationService:
        if self._translation is None:
            from rapidata.service.services.translation_service import TranslationService
            self._translation = TranslationService(self.api_client)
        return self._translation

    @property
    def payment(self) -> PaymentService:
        if self._payment is None:
            from rapidata.service.services.payment_service import PaymentService
            self._payment = PaymentService(self.api_client)
        return self._payment

    @property
    def pipeline(self) -> PipelineService:
        if self._pipeline is None:
            from rapidata.service.services.pipeline_service import PipelineService
            self._pipeline = PipelineService(self.api_client)
        return self._pipeline

    @property
    def organization(self) -> OrganizationService:
        if self._organization is None:
            from rapidata.service.services.organization_service import OrganizationService
            self._organization = OrganizationService(self.api_client)
        return self._organization

    def _get_rapidata_package_version(self):
        """
        Returns the version of the currently installed rapidata package.

        Returns:
            Optional[str]: The version of the installed rapidata package,
                        or None if the package is not found
        """
        try:
            return version("rapidata")
        except PackageNotFoundError:
            return None

    def __repr__(self) -> str:
        return self.__str__()

    def __str__(self) -> str:
        return f"OpenAPIService(environment={self.environment})"


def _read_token_file(token_file: str) -> dict:
    try:
        with open(token_file) as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f"Failed to read token file '{token_file}': {e}") from e


def _get_local_certificate() -> str | None:
    result = subprocess.run(["mkcert", "-CAROOT"], capture_output=True)
    if result.returncode != 0:
        return None

    output = result.stdout.decode("utf-8").strip()
    if not output:
        return None

    return f"{output}/rootCA.pem"
