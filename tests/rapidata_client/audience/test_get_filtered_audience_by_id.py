"""get_audience_by_id returns a filtered audience as one, with the filters it was created with."""

from __future__ import annotations

from unittest.mock import MagicMock

from rapidata.api_client.models.i_audience_filter import IAudienceFilter
from rapidata.rapidata_client.audience.rapidata_audience import RapidataAudience
from rapidata.rapidata_client.audience.rapidata_audience_manager import (
    RapidataAudienceManager,
)
from rapidata.rapidata_client.audience.rapidata_filtered_audience import (
    RapidataFilteredAudience,
)
from rapidata.rapidata_client.filter import CountryFilter, LanguageFilter


def _manager(slice_filter: dict | None) -> RapidataAudienceManager:
    service = MagicMock()
    response = service.audience.audience_api.audience_audience_id_get.return_value
    response.name = "Global Audience (filtered)" if slice_filter else "Global Audience"
    response.filters = []
    response.filter = IAudienceFilter.from_dict(slice_filter) if slice_filter else None
    return RapidataAudienceManager(service)


def test_a_filtered_audience_comes_back_with_its_filter():
    manager = _manager({"_t": "CountryFilter", "countries": ["CH"]})

    audience = manager.get_audience_by_id("fau_1")

    assert isinstance(audience, RapidataFilteredAudience)
    assert audience.id == "fau_1"
    assert len(audience.filters) == 1
    assert isinstance(audience.filters[0], CountryFilter)
    assert audience.filters[0].country_codes == ["CH"]


def test_several_filters_come_back_as_the_list_filter_took():
    manager = _manager(
        {
            "_t": "AndFilter",
            "filters": [
                {"_t": "CountryFilter", "countries": ["CH"]},
                {"_t": "LanguageFilter", "languages": ["de"]},
            ],
        }
    )

    audience = manager.get_audience_by_id("fau_1")

    assert isinstance(audience, RapidataFilteredAudience)
    assert [type(f) for f in audience.filters] == [CountryFilter, LanguageFilter]


def test_a_regular_audience_is_unchanged():
    audience = _manager(None).get_audience_by_id("aud_1")

    assert type(audience) is RapidataAudience
    assert audience.filters == []
