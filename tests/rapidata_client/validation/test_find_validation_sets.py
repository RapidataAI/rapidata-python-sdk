"""find_validation_sets answers from the list response alone.

It used to open every listed set with a request of its own, so one set the caller
may list but not open failed the whole call.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from rapidata.rapidata_client.validation.validation_set_manager import (
    ValidationSetManager,
)


def _listed(set_id: str, name: str, dimensions: list[str] | None) -> MagicMock:
    item = MagicMock(id=set_id, dimensions=dimensions)
    item.name = name
    return item


def test_found_sets_come_from_the_list_response():
    service = MagicMock()
    service.environment = "rapidata.ai"
    api = service.validation.validation_api
    api.validation_sets_get.return_value.items = [
        _listed("vls-1", "First", ["quality"]),
        _listed("vls-2", "Second", None),
    ]
    api.validation_set_validation_set_id_get.side_effect = AssertionError(
        "a listed set must not be opened"
    )

    found = ValidationSetManager(service).find_validation_sets(name="s")

    assert [(v.id, v.name, v.dimensions) for v in found] == [
        ("vls-1", "First", ["quality"]),
        ("vls-2", "Second", []),
    ]
    api.validation_set_validation_set_id_get.assert_not_called()
