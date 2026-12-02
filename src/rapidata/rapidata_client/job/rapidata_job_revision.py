from __future__ import annotations

import json
import time
from pathlib import Path
from typing import TYPE_CHECKING

import requests
from tqdm.auto import tqdm

from rapidata.rapidata_client.config import logger, managed_print, rapidata_config
from rapidata.rapidata_client.config import tracer

if TYPE_CHECKING:
    from rapidata.api_client.models.get_job_revision_endpoint_output import (
        GetJobRevisionEndpointOutput,
    )
    from rapidata.rapidata_client.job.rapidata_job_definition import RevisionState
    from rapidata.service.openapi_service import OpenAPIService

_DONE_STATES = ("Review", "Completed", "Failed")


class RapidataJobRevision:
    """A revision of an Open job definition that an authoring agent writes from your instruction.

    Get one from :py:meth:`RapidataJobDefinition.revise`. The revision moves from
    ``Authoring`` to ``Pending`` (its preview is built) to ``Review``, where you look at
    the summary, screenshots and preview and then :py:meth:`accept` it. It ends in
    ``Failed`` when the agent could not write a working bundle.
    """

    def __init__(
        self, definition_id: str, revision: int, openapi_service: OpenAPIService
    ):
        self.definition_id = definition_id
        self.revision = revision
        self._openapi_service = openapi_service
        self._loaded: GetJobRevisionEndpointOutput | None = None

    def _refresh(self) -> GetJobRevisionEndpointOutput:
        self._loaded = self._openapi_service.order.job_api.job_definition_definition_id_revision_revision_number_get(
            definition_id=self.definition_id, revision_number=self.revision
        )
        return self._loaded

    @property
    def _snapshot(self) -> GetJobRevisionEndpointOutput:
        return self._loaded or self._refresh()

    @property
    def state(self) -> RevisionState:
        """The current state, fetched from the server."""
        return self._refresh().state.value  # type: ignore[return-value]

    @property
    def instruction(self) -> str | None:
        """The instruction the agent was given."""
        authoring = self._snapshot.authoring
        return authoring.instruction if authoring else None

    @property
    def summary(self) -> str | None:
        """What the agent changed, in its own words. Set once the revision reaches ``Review``."""
        authoring = self._snapshot.authoring
        return authoring.summary if authoring else None

    @property
    def failure_message(self) -> str | None:
        """Why the revision failed, when it did."""
        return self._snapshot.failure_message

    @property
    def failure_category(self) -> str | None:
        """``LeakBlocked``, ``VerifyFailed``, ``BudgetExhausted``, ``AgentError``, ``Timeout`` or ``ValidationFailed``, when it failed."""
        authoring = self._snapshot.authoring
        if authoring is None or authoring.failure_category is None:
            return None
        return authoring.failure_category.value

    @property
    def screenshots(self) -> list[str]:
        """URLs of the screenshots the agent took of its rapid."""
        authoring = self._snapshot.authoring
        if authoring is None:
            return []
        return [
            f"https://assets.{self._openapi_service.environment}/{name}"
            for name in authoring.screenshot_file_names
        ]

    def download_screenshots(self, directory: str | Path) -> list[Path]:
        """Save the screenshots into ``directory`` and return their paths."""
        target = Path(directory)
        target.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        for url in self.screenshots:
            response = requests.get(url, timeout=60)
            response.raise_for_status()
            path = target / Path(url.rsplit("/", 1)[-1]).name
            path.write_bytes(response.content)
            paths.append(path)
        return paths

    def preview_url(self, language: str = "en") -> str:
        """A link that shows this revision's rapids as a labeler sees them.

        Raises:
            RuntimeError: If the preview is not built yet (the revision is ``Authoring`` or ``Pending``).
        """
        with tracer.start_as_current_span("RapidataJobRevision.preview_url"):
            pipeline_id = self._snapshot.pipeline_id or self._refresh().pipeline_id
            if pipeline_id is None:
                raise RuntimeError(
                    f"Revision {self.revision} has no preview yet; call wait() first."
                )
            environment = self._openapi_service.environment
            # The generated client leaves out GET /pipeline/{id}: it is deprecated.
            response = self._openapi_service.api_client.call_api(
                "GET", f"https://api.{environment}/pipeline/{pipeline_id}"
            )
            body = response.read().decode("utf-8")
            if not 200 <= response.status < 300:
                from rapidata.rapidata_client.exceptions.rapidata_error import (
                    RapidataError,
                )

                raise RapidataError(status_code=response.status, message=body)
            pipeline = json.loads(body)
            campaign = (pipeline.get("artifacts") or {}).get("campaign-artifact") or {}
            if not campaign.get("campaignId"):
                raise RuntimeError(
                    f"Revision {self.revision} has no preview yet; call wait() first."
                )
            return (
                f"https://rapids.{environment}/preview/campaign?id={campaign['campaignId']}"
                f"&isBulkLabelingPreview=true&language={language}"
            )

    def wait(
        self, timeout: float = 1800, poll_interval: float = 10
    ) -> RapidataJobRevision:
        """Block until the revision is in ``Review``, ``Completed`` or ``Failed``.

        Authoring usually takes 5 to 15 minutes.

        Raises:
            TimeoutError: If it is still being authored after ``timeout`` seconds.
            RuntimeError: If the revision failed; ``failure_message`` says why.
        """
        with tracer.start_as_current_span("RapidataJobRevision.wait"):
            deadline = time.monotonic() + timeout
            with tqdm(
                desc=f"Authoring revision {self.revision}",
                bar_format="{desc} [{elapsed}]",
                disable=rapidata_config.logging.silent_mode,
            ) as pbar:
                while (state := self.state) not in _DONE_STATES:
                    pbar.set_description_str(
                        f"Authoring revision {self.revision}: {state}"
                    )
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            f"Revision {self.revision} of job definition "
                            f"'{self.definition_id}' is still {state} after {timeout} seconds."
                        )
                    time.sleep(poll_interval)
                pbar.set_description_str(f"Authoring revision {self.revision}: {state}")
            if state == "Failed":
                raise RuntimeError(
                    f"Revision {self.revision} of job definition '{self.definition_id}' "
                    f"failed ({self.failure_category}): {self.failure_message}"
                )
            return self

    def accept(self) -> RapidataJobRevision:
        """Accept a revision in ``Review``; it becomes ``Completed`` and runs like any other revision.

        A ``RapidataJobDefinition`` you already hold keeps its revision; ``reload()`` it to run this one.
        """
        with tracer.start_as_current_span("RapidataJobRevision.accept"):
            self._openapi_service.order.job_api.job_definition_definition_id_revision_revision_number_accept_post(
                definition_id=self.definition_id, revision_number=self.revision
            )
            self._loaded = None
            logger.info(
                "Accepted revision %s of job definition '%s'",
                self.revision,
                self.definition_id,
            )
            managed_print(
                f"Revision {self.revision} of job definition '{self.definition_id}' accepted."
            )
            return self

    def __str__(self) -> str:
        return (
            f"JobRevision(definition_id={self.definition_id}, revision={self.revision})"
        )

    def __repr__(self) -> str:
        return self.__str__()
