from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class OpenResponse:
    """One annotator's answer to an Open rapid.

    Attributes:
        user_id: Pseudonymous id of the annotator.
        user_score: The annotator's reliability between 0 and 1 when they answered, if known.
        answer: The stored result JSON; for an Open rapid, what the bundle submitted.
    """

    user_id: str
    user_score: float | None
    answer: Any


@dataclass(frozen=True)
class OpenResultRow:
    """The raw responses to one rapid of a flow item.

    Attributes:
        identifier: The rapid's asset name, or one name per asset for a ranking pair.
        private_metadata: The datapoint's private metadata, if any.
        inputs: An Open rapid's inputs as the annotator saw them, by input name; empty for other rapids.
        responses: Every response collected for the rapid.
    """

    identifier: str | list[str]
    private_metadata: dict[str, str] | None
    inputs: dict[str, Any]
    responses: list[OpenResponse]
