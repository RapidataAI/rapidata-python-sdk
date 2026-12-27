"""A language or country code that does not exist is rejected when the filter is built.

The generated enums accept any string, so that a value the server adds later
still parses. The filters therefore check against the codes the enum declares,
and filters read back from the server keep whatever code they carry.
"""

from __future__ import annotations

import pytest

from rapidata import CountryFilter, LanguageFilter
from rapidata.api_client.models.country import Country
from rapidata.api_client.models.i_audience_filter import IAudienceFilter
from rapidata.api_client.models.i_audience_filter_country_audience_filter import (
    IAudienceFilterCountryAudienceFilter,
)
from rapidata.api_client.models.i_audience_filter_language_audience_filter import (
    IAudienceFilterLanguageAudienceFilter,
)
from rapidata.api_client.models.language import Language
from rapidata.rapidata_client.filter._backend_filter_mapper import BackendFilterMapper


@pytest.mark.parametrize("code", ["jp", "zz", "e1"])
def test_language_filter_rejects_a_code_that_is_no_language(code: str) -> None:
    with pytest.raises(ValueError, match=f"Unknown ISO 639-1 language code: '{code}'"):
        LanguageFilter([code])


@pytest.mark.parametrize("code", ["UK", "XX", "U1"])
def test_country_filter_rejects_a_code_that_is_no_country(code: str) -> None:
    with pytest.raises(
        ValueError, match=f"Unknown ISO 3166-1 alpha-2 country code: '{code}'"
    ):
        CountryFilter([code])


def test_known_codes_pass_in_either_case() -> None:
    assert LanguageFilter(["EN", "ja"]).language_codes == ["en", "ja"]
    assert CountryFilter(["gb", "US"]).country_codes == ["GB", "US"]


def test_a_code_stays_rejected_after_the_enum_was_asked_for_it() -> None:
    Language("qq")
    Country("QQ")

    with pytest.raises(ValueError):
        LanguageFilter(["qq"])
    with pytest.raises(ValueError):
        CountryFilter(["QQ"])


def test_a_filter_read_from_the_server_keeps_a_code_this_sdk_does_not_know() -> None:
    countries = BackendFilterMapper.backend_filter_from_rapidata_filter(
        IAudienceFilter(
            actual_instance=IAudienceFilterCountryAudienceFilter(
                _t="CountryFilter", countries=[Country("US"), Country("QQ")]
            )
        )
    )
    languages = BackendFilterMapper.backend_filter_from_rapidata_filter(
        IAudienceFilter(
            actual_instance=IAudienceFilterLanguageAudienceFilter(
                _t="LanguageFilter", languages=[Language("en"), Language("qq")]
            )
        )
    )

    assert isinstance(countries, CountryFilter)
    assert countries.country_codes == ["US", "QQ"]
    assert isinstance(languages, LanguageFilter)
    assert languages.language_codes == ["en", "qq"]
