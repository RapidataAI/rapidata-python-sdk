from __future__ import annotations


class SpendLimitError(Exception):
    """Raised by ``RapidataJobDefinition.revise()`` when the organization's spend limit
    does not cover an authoring run. Nothing was created.

    Attributes:
        job_definition_id (str): The job definition that was being revised.
    """

    def __init__(self, job_definition_id: str):
        self.job_definition_id = job_definition_id
        super().__init__(
            f"Could not revise job definition '{job_definition_id}': your organization's "
            "spend limit does not cover an authoring run. Raise the limit in the billing "
            "settings of the Rapidata app, then try again."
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
