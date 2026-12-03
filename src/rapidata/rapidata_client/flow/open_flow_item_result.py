from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class OpenResponse:
    """One annotator's answer to an Open rapid.

    Attributes:
        user_id: Pseudonymous id of the annotator.
        user_score: The annotator's reliability between 0 and 1 when they answered.
        answer: The answer the bundle submitted, parsed from JSON.
    """

    user_id: str
    user_score: float
    answer: Any


@dataclass(frozen=True)
class OpenResultRow:
    """The raw responses to one rapid of a flow item.

    Attributes:
        identifier: Identifies the rapid's datapoint.
        private_metadata: The private metadata the datapoint was uploaded with, if any.
        inputs: The inputs the rapid showed, keyed by input name.
        responses: Every response collected for the rapid.
    """

    identifier: str
    private_metadata: dict[str, str] | None
    inputs: dict[str, Any]
    responses: list[OpenResponse]
