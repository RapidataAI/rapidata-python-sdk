from __future__ import annotations

from typing import TYPE_CHECKING
from rapidata.rapidata_client.config import (
    logger,
    managed_print,
    rapidata_config,
    tracer,
)

if TYPE_CHECKING:
    from datetime import datetime

    from rapidata.service.openapi_service import OpenAPIService
    from rapidata.rapidata_client.filter import RapidataFilter
    from rapidata.rapidata_client.job.rapidata_job_definition import (
        RapidataJobDefinition,
    )
    from rapidata.rapidata_client.job.rapidata_job import RapidataJob
    from rapidata.api_client.models.create_job_endpoint_cost_warning import (
        CreateJobEndpointCostWarning,
    )
    from rapidata.api_client.models.run_job_definition_endpoint_cost_warning import (
        RunJobDefinitionEndpointCostWarning,
    )

_NO_ANSWER_STATUS_CODES = {502, 503, 504}


def _job_may_exist(name: str, started: datetime) -> str:
    return (
        "No answer from Rapidata, so the job may have been created. Look for it with "
        f"audience.find_jobs({name!r}) before calling assign_job again: it would be "
        f"created after {started:%Y-%m-%d %H:%M:%S} UTC."
    )


class RapidataAudienceBase:
    """Shared surface for any kind of Rapidata audience.

    Both :class:`RapidataAudience` (dimension audience — has its own pool of qualified
    annotators) and :class:`RapidataFilteredAudience` (a filtered view on top of a
    dimension audience) inherit from this. Code that only needs to read the id, run a
    job, or list jobs should accept ``RapidataAudienceBase``; code that needs to add
    qualification examples or change recruiting must take ``RapidataAudience``.

    Attributes:
        id (str): The unique identifier of the audience.
        name (str): The name of the audience.
        filters (list[RapidataFilter]): The filters applied to the audience. For a
            dimension audience these are the recruitment filters; for a filtered
            audience they are the slice on top of the base audience.
    """

    def __init__(
        self,
        id: str,
        name: str,
        filters: list[RapidataFilter],
        openapi_service: OpenAPIService,
    ):
        self.id = id
        self._name = name
        self._filters = filters
        self._openapi_service = openapi_service

    @property
    def name(self) -> str:
        """The name of the audience."""
        return self._name

    @property
    def filters(self) -> list[RapidataFilter]:
        """The filters applied to the audience."""
        return self._filters

    def assign_job(
        self,
        job_definition: RapidataJobDefinition,
        run_after: RapidataJob | str | None = None,
    ) -> RapidataJob:
        """Assign a job to this audience.

        Creates a new job instance from the job definition and assigns it to this audience.
        The job runs the revision the job definition object holds (``job_definition.revision``),
        not whatever revision is latest on the server.

        Args:
            job_definition (JobDefinition): The job definition to create and assign to the audience.
            run_after (RapidataJob | str | None): A job that must finish before this one starts.
                The new job is created in the `Queued` state and starts once that job completes
                or fails. Accepts a job or its id. Defaults to None, which starts the job right away.

        Returns:
            RapidataJob: The created job instance.

        Raises:
            RuntimeError: If the job definition has unsaved changes.
            ValueError: If the audience has no ``LanguageFilter`` while the job definition
                uses ``OriginalLanguageOnlySetting``, or has text assets without
                ``TranslateTextAssetsSetting``.
        """
        with tracer.start_as_current_span(f"{type(self).__name__}.assign_job"):
            return self._create_job(job_definition, run_after=run_after)

    def _create_job(
        self,
        job_definition: RapidataJobDefinition,
        experiment_id: str | None = None,
        run_after: RapidataJob | str | None = None,
    ) -> RapidataJob:
        """Creates a job instance from the job definition and assigns it to this audience.

        Args:
            job_definition: The job definition to create and assign to the audience.
            experiment_id: Internal — id of an experiment to attach to the job's
                campaign. Platform.Admin only; ``None`` behaves exactly like
                :py:meth:`assign_job`.
            run_after: A job, or job id, that must finish before this one starts.

        Returns:
            RapidataJob: The created job instance.
        """
        from httpx2 import ConnectError, ConnectTimeout, PoolTimeout

        from rapidata.api_client.exceptions import ApiException
        from rapidata.api_client.rest import without_unsafe_retries
        from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError
        from rapidata.api_client.models.create_job_endpoint_input import (
            CreateJobEndpointInput,
        )
        from rapidata.rapidata_client.job.rapidata_job import RapidataJob
        from datetime import datetime, timezone

        if job_definition.has_unsaved_changes:
            raise RuntimeError(
                f"Job definition '{job_definition.id}' has unsaved changes. "
                "Call save() to run them, or discard_changes() to run the loaded revision."
            )
        self._check_language_filter(job_definition)
        logger.debug(f"Assigning job to audience: {self.id}")
        preceding_job_id = (
            run_after.id if isinstance(run_after, RapidataJob) else run_after
        )
        started = datetime.now(timezone.utc)
        try:
            with without_unsafe_retries():
                response = self._openapi_service.order.job_api.job_post(
                    create_job_endpoint_input=CreateJobEndpointInput(
                        audienceId=self.id,
                        jobDefinitionId=job_definition.id,
                        revisionNumber=job_definition.revision,
                        checkForExplicitContent=rapidata_config.upload.checkForExplicitContent,
                        experimentId=experiment_id,
                        precedingJobId=preceding_job_id,
                    ),
                )
        except RapidataError as e:
            if e.status_code not in _NO_ANSWER_STATUS_CODES:
                raise
            raise RapidataError(
                status_code=e.status_code,
                message=_job_may_exist(job_definition.name, started),
                original_exception=e,
                trace_id=e.trace_id,
            ) from e
        except ApiException as e:
            # These fail before the request leaves the client, so calling again is safe.
            if isinstance(e.__context__, (ConnectError, ConnectTimeout, PoolTimeout)):
                raise
            raise RapidataError(
                message=_job_may_exist(job_definition.name, started),
                original_exception=e,
            ) from e
        job = RapidataJob(
            job_id=response.job_id,
            name=job_definition.name,
            audience_id=self.id,
            created_at=datetime.now(),
            definition_id=job_definition.id,
            openapi_service=self._openapi_service,
        )
        job._experiment_id = response.experiment_id
        logger.info(f"Assigned job to audience: {self.id}")
        managed_print(f"Job '{job.name}' is now viewable under: {job.job_details_page}")
        self._warn_if_cost_exceeds_balance(job.name, response.cost_warning)
        self._warn_if_content_check_skip_denied(job, response.content_check_skip_denied)
        self._warn_if_no_graduated_annotators(job)
        return job

    def _check_language_filter(self, job_definition: RapidataJobDefinition) -> None:
        """Raise before job creation when the job shows untranslated text (OriginalLanguageOnlySetting,
        or text assets without TranslateTextAssetsSetting) on an audience without a LanguageFilter.
        A failed lookup lets the job through.
        """
        from rapidata.rapidata_client.audience._language_filter_check import (
            SKIP_HINT,
            audience_requires_language,
            language_requirement,
        )

        if rapidata_config.skipLanguageFilterCheck:
            return
        try:
            reason = language_requirement(
                job_definition.settings, job_definition._has_text_assets
            )
            if reason is None or audience_requires_language(
                self._openapi_service, self.id
            ):
                return
        except Exception:
            logger.debug(
                "Could not check the language filter of audience '%s'",
                self.id,
                exc_info=True,
            )
            return
        raise ValueError(
            f"Job definition '{job_definition.name}' cannot run on audience '{self._name}' "
            f"({self.id}): {reason} {SKIP_HINT}"
        )

    def _warn_if_no_graduated_annotators(self, job: RapidataJob) -> None:
        """Hook: warn when no annotator has graduated to answer the job yet.

        A filtered audience always reuses its base audience's already-qualified
        pool, so it has annotators by construction — only :class:`RapidataAudience`
        overrides this to warn about a dimension audience that has yet to graduate
        anyone.
        """
        return None

    @staticmethod
    def _warn_if_cost_exceeds_balance(
        job_name: str,
        cost_warning: (
            CreateJobEndpointCostWarning | RunJobDefinitionEndpointCostWarning | None
        ),
    ) -> None:
        """Surface the create response's optional cost warning via the SDK logger.

        The job is created and runs regardless — this is an advisory estimate that it
        may pause for funds before finishing, not an error.
        """
        if cost_warning is None:
            return
        logger.warning(
            "Job '%s' has an estimated cost of %.2f, but the account balance is %.2f — "
            "it will likely pause about %.2f short of finishing. The job was created and "
            "runs as far as the balance allows; top up the account to let it complete. "
            "This is an estimate.",
            job_name,
            cost_warning.estimated_cost,
            cost_warning.available_balance,
            cost_warning.shortfall,
        )

    @staticmethod
    def _warn_if_content_check_skip_denied(
        job: RapidataJob, skip_denied: bool | None
    ) -> None:
        """Warn when a requested explicit-content-check skip was not permitted.

        Set on the response when the caller asked to skip the check
        (``rapidata_config.upload.checkForExplicitContent = False``) but the account
        may not skip it — the check ran regardless. Advisory, not an error.
        """
        if not skip_denied:
            return
        logger.warning(
            "Job '%s' requested skipping the explicit-content check, but this account is "
            "not permitted to skip it — the check ran anyway. Unset "
            "rapidata_config.upload.checkForExplicitContent (or set it to None/True), or "
            "contact Rapidata if you need the skip capability.",
            job.name,
        )

    def find_jobs(
        self, name: str = "", amount: int = 10, page: int = 1
    ) -> list[RapidataJob]:
        """Find jobs assigned to this audience.

        Args:
            name (str, optional): Filter jobs by name (matching jobs will contain this string). Defaults to "" for any job.
            amount (int, optional): The maximum number of jobs to return. Defaults to 10.
            page (int, optional): The page of jobs to return. Defaults to 1.

        Returns:
            list[RapidataJob]: A list of RapidataJob instances assigned to this audience.
        """
        with tracer.start_as_current_span(f"{type(self).__name__}.find_jobs"):
            from rapidata.rapidata_client.job.rapidata_job import RapidataJob
            from rapidata.api_client.models.audience_audience_id_jobs_get_job_id_parameter import (
                AudienceAudienceIdJobsGetJobIdParameter,
            )

            response = self._openapi_service.order.job_api.jobs_get(
                page=page,
                page_size=amount,
                name=AudienceAudienceIdJobsGetJobIdParameter(contains=name),
                audience_id=AudienceAudienceIdJobsGetJobIdParameter(eq=self.id),
                sort=["-created_at"],
            )
            return [
                RapidataJob(
                    job_id=job.job_id,
                    name=job.name,
                    audience_id=job.audience_id,
                    created_at=job.created_at,
                    definition_id=job.job_definition_id,
                    openapi_service=self._openapi_service,
                    pipeline_id=job.pipeline_id,
                )
                for job in response.items
            ]

    def __str__(self) -> str:
        return f"{type(self).__name__}(id={self.id}, name={self._name}, filters={self._filters})"

    def __repr__(self) -> str:
        return self.__str__()
