"""A validation set that could not be filled is not left behind, and the error says why."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError
from rapidata.rapidata_client.validation.rapidata_validation_set import (
    RapidataValidationSet,
)
from rapidata.rapidata_client.validation.validation_set_manager import (
    ValidationSetManager,
)


def _manager() -> tuple[ValidationSetManager, MagicMock]:
    service = MagicMock()
    service.environment = "rapidata.ai"
    api = service.validation.validation_api
    api.validation_set_post.return_value.validation_set_id = "vls-1"
    return ValidationSetManager(service), api


def _rapid(text: str) -> MagicMock:
    return MagicMock(asset=text, data_type="text", media_context=None)


TOO_LONG = RapidataError(
    status_code=400, details={"title": "The instruction is longer than 250 characters."}
)


def test_a_rejected_rapid_deletes_the_set_and_names_the_reason():
    manager, api = _manager()

    def add_rapid(self, rapid):
        if rapid.asset == "second":
            raise TOO_LONG

    with patch.object(RapidataValidationSet, "add_rapid", add_rapid):
        with pytest.raises(RuntimeError) as raised:
            manager.create_mixed_set("Set", [_rapid("first"), _rapid("second")])

    api.validation_set_validation_set_id_delete.assert_called_once_with("vls-1")
    assert str(raised.value) == (
        "Failed to add 1 of 2 datapoints to the validation set. Nothing was created: "
        "the incomplete validation set was deleted. Reasons: "
        "second: The instruction is longer than 250 characters."
    )


def test_a_set_that_cannot_be_deleted_is_named_in_the_error():
    manager, api = _manager()
    api.validation_set_validation_set_id_delete.side_effect = RuntimeError("down")

    with patch.object(
        RapidataValidationSet, "add_rapid", side_effect=ValueError("bad truth")
    ):
        with pytest.raises(RuntimeError) as raised:
            manager.create_mixed_set("Set", [_rapid("first")])

    assert "The incomplete validation set vls-1 still exists." in str(raised.value)
    assert "first: bad truth" in str(raised.value)


def test_a_complete_set_is_kept():
    manager, api = _manager()

    with patch.object(RapidataValidationSet, "add_rapid"):
        validation_set = manager.create_mixed_set("Set", [_rapid("first")])

    assert validation_set.id == "vls-1"
    api.validation_set_validation_set_id_delete.assert_not_called()
