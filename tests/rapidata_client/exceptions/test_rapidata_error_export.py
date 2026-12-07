"""RapidataError is what every rejected request raises, so it is importable like the other exceptions."""

from __future__ import annotations


def test_rapidata_error_is_exported_from_the_package_root():
    import rapidata
    from rapidata import RapidataError
    from rapidata.rapidata_client import RapidataError as from_client
    from rapidata.rapidata_client.exceptions.rapidata_error import (
        RapidataError as defined,
    )

    assert RapidataError is defined
    assert from_client is defined
    assert issubclass(rapidata.RapidataError, Exception)
