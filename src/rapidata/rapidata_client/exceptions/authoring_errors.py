from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError


class SpendLimitError(Exception):
    """Raised by ``RapidataJobDefinition.revise()`` and ``create_open_job_definition()``
    when the organization's spend limit does not cover an authoring run. Nothing was authored.

    Attributes:
        job_definition_id (str | None): The job definition being revised, None when creating one.
    """

    def __init__(self, job_definition_id: str | None):
        self.job_definition_id = job_definition_id
        target = (
            f"job definition '{job_definition_id}'"
            if job_definition_id
            else "the job definition"
        )
        super().__init__(
            f"Could not author {target}: your organization's spend limit does not cover "
            "an authoring run. Raise the limit in the billing settings of the Rapidata "
            "app, then try again."
        )


class AuthoringInProgressError(Exception):
    """Raised by ``RapidataJobDefinition.revise()`` while another revision of the same
    job definition is still being authored. Nothing was created.

    Attributes:
        job_definition_id (str): The job definition that was being revised.
    """

    def __init__(self, job_definition_id: str, detail: str | None = None):
        self.job_definition_id = job_definition_id
        super().__init__(
            f"Cannot revise job definition '{job_definition_id}': "
            + (
                detail
                or "another revision of it is being authored; wait for it to finish."
            )
        )


def authoring_refusal(
    e: RapidataError, job_definition_id: str | None
) -> Exception | None:
    """The clear error for a spend-limit (402) or missing-capability (403) refusal, else None."""
    if e.status_code == 402:
        return SpendLimitError(job_definition_id)
    if e.status_code == 403:
        return PermissionError(
            f"Cannot author an Open rapid from an instruction: {e.get_reason()} "
            "Ask Rapidata to enable Open rapid authoring for your organization."
        )
    return None
