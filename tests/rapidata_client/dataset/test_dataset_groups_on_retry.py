"""A dataset creates each of its groups once.

A retry hands the failed datapoints to add_datapoints again, and with them groups that
already exist. They used to be created a second time: the API answered 500 (duplicate
key), so FailedUploadException.retry() never finished a ranking job definition.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from rapidata.rapidata_client.datapoints._datapoint import Datapoint
from rapidata.rapidata_client.dataset._rapidata_dataset import RapidataDataset


def _dataset(fail_first_attempt: set[str]) -> tuple[RapidataDataset, list[str]]:
    """A dataset whose API refuses a group it already has and whose uploader fails the named texts once."""
    service = MagicMock()
    created_groups: list[str] = []

    def create_group(dataset_id: str, create_dataset_group_endpoint_input) -> None:
        group = create_dataset_group_endpoint_input.group
        if group in created_groups:
            raise RuntimeError(
                f'duplicate key value: (dataset_id, "group")=({dataset_id}, {group})'
            )
        created_groups.append(group)

    service.dataset.dataset_group_api.dataset_dataset_id_group_post.side_effect = (
        create_group
    )
    dataset = RapidataDataset("ds-1", service)
    remaining = set(fail_first_attempt)

    def upload_datapoint(dataset_id: str, datapoint: Datapoint, index: int) -> None:
        assert isinstance(datapoint.asset, str)
        if datapoint.asset in remaining:
            remaining.discard(datapoint.asset)
            raise RuntimeError("temporary failure")

    dataset.datapoint_uploader.upload_datapoint = upload_datapoint  # type: ignore[method-assign]
    dataset.asset_orchestrator.upload_all_assets = MagicMock(return_value=[])  # type: ignore[method-assign]
    return dataset, created_groups


def _ranking(group: str, *texts: str) -> list[Datapoint]:
    return [
        Datapoint(asset=text, data_type="text", context=f"ranking {group}", group=group)
        for text in texts
    ]


def test_a_retry_does_not_create_an_existing_group_again():
    dataset, created_groups = _dataset(fail_first_attempt={"c"})
    datapoints = _ranking("0", "a", "b", "c") + _ranking("1", "d", "e", "f")

    _, failed = dataset.add_datapoints(datapoints)
    assert [failure.item.asset for failure in failed] == ["c"]

    retried, failed_again = dataset.add_datapoints([failure.item for failure in failed])

    assert [datapoint.asset for datapoint in retried] == ["c"]
    assert failed_again == []
    assert created_groups == ["0", "1"]


def test_a_group_that_first_appears_in_a_later_call_is_created():
    dataset, created_groups = _dataset(fail_first_attempt=set())

    dataset.add_datapoints(_ranking("0", "a", "b"))
    dataset.add_datapoints(_ranking("0", "c") + _ranking("1", "d", "e"))

    assert created_groups == ["0", "1"]
