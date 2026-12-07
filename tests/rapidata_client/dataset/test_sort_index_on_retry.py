"""A datapoint keeps its sort index when it is uploaded again.

The index used to be the position in the list handed to add_datapoints, so a retry
of the failed datapoints started at 0 again and collided with the ones that had
succeeded.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from rapidata.rapidata_client.datapoints._datapoint import Datapoint
from rapidata.rapidata_client.dataset._rapidata_dataset import RapidataDataset


def _dataset(fail_first_attempt: set[str]) -> tuple[RapidataDataset, list[tuple[str, int]]]:
    """A dataset whose uploader records (text, sort index) and fails the named texts once."""
    dataset = RapidataDataset("ds-1", MagicMock())
    sent: list[tuple[str, int]] = []
    remaining = set(fail_first_attempt)

    def upload_datapoint(dataset_id: str, datapoint: Datapoint, index: int) -> None:
        assert isinstance(datapoint.asset, str)
        if datapoint.asset in remaining:
            remaining.discard(datapoint.asset)
            raise RuntimeError("temporary failure")
        sent.append((datapoint.asset, index))

    dataset.datapoint_uploader.upload_datapoint = upload_datapoint  # type: ignore[method-assign]
    dataset.asset_orchestrator.upload_all_assets = MagicMock(return_value=[])  # type: ignore[method-assign]
    return dataset, sent


def _texts(*texts: str) -> list[Datapoint]:
    return [Datapoint(asset=text, data_type="text") for text in texts]


def test_retried_datapoints_keep_their_first_index():
    dataset, sent = _dataset(fail_first_attempt={"a", "c"})
    datapoints = _texts("a", "b", "c", "d", "e")

    _, failed = dataset.add_datapoints(datapoints)
    assert sorted(failure.item.asset for failure in failed) == ["a", "c"]

    dataset.add_datapoints([failure.item for failure in failed])

    assert sorted(sent) == [("a", 0), ("b", 1), ("c", 2), ("d", 3), ("e", 4)]


def test_datapoints_added_later_continue_the_count():
    dataset, sent = _dataset(fail_first_attempt=set())

    dataset.add_datapoints(_texts("a", "b"))
    dataset.add_datapoints(_texts("c"))

    assert sorted(sent) == [("a", 0), ("b", 1), ("c", 2)]
