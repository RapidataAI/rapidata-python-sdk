from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pandas as pd


@dataclass(frozen=True)
class OpenResponse:
    """One annotator's answer to a rapid, accepted or not.

    Attributes:
        user_id: The annotator's rater pseudonym (``rtr_…``).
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


class RapidataRawResults(list[OpenResultRow]):
    """The rows of :meth:`RapidataFlowItem.get_raw_results`, with exports.

    Every response is listed, including ones the flow did not count (not accepted, or over the limit).
    """

    def to_pandas(self) -> pd.DataFrame:
        """One row per response: ``identifier``, ``private_metadata.<key>``, ``inputs.<name>``,
        ``user_id``, ``user_score``, and the answer flattened into ``answer.<path>`` columns
        (``answer.verdict.winner``), or a single ``answer`` column when it is not an object.
        """
        import pandas as pd

        records = [
            {
                "identifier": row.identifier,
                **{
                    f"private_metadata.{key}": value
                    for key, value in (row.private_metadata or {}).items()
                },
                **{f"inputs.{name}": value for name, value in row.inputs.items()},
                "user_id": response.user_id,
                "user_score": response.user_score,
                "answer": response.answer,
            }
            for row in self
            for response in row.responses
        ]
        return pd.json_normalize(records, max_level=None)

    def to_json(self, path: str = "./raw_results.json") -> None:
        """Save the rows, with their responses nested, as a JSON file."""
        with open(path, "w", encoding="utf-8") as file:
            json.dump([asdict(row) for row in self], file, ensure_ascii=False)

    def to_csv(self, path: str = "./raw_results.csv") -> None:
        """Save :meth:`to_pandas` as a CSV file."""
        self.to_pandas().to_csv(path, index=False)
