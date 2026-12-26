"""A client that is garbage collected closes its HTTP connections.

Left open, each socket raises ResourceWarning when the collector reaches it. A test suite
that turns warnings into errors then fails in whichever test happens to be running.
"""

from __future__ import annotations

import gc

from rapidata.api_client.api.job_api import JobApi
from rapidata.rapidata_client.api.rapidata_api_client import RapidataApiClient


class _Session:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def _client_with_session() -> tuple[RapidataApiClient, _Session]:
    client = RapidataApiClient()
    session = _Session()
    client.rest_client.session = session  # type: ignore[assignment]
    return client, session


def test_the_session_is_closed_when_the_client_is_collected():
    client, session = _client_with_session()

    del client
    gc.collect()

    assert session.closed


def test_the_session_stays_open_while_an_api_object_can_still_use_it():
    client, session = _client_with_session()
    job_api = JobApi(client)

    del client
    gc.collect()
    assert not session.closed

    del job_api
    gc.collect()
    assert session.closed


def test_a_client_that_never_authenticated_is_collected_quietly():
    client = RapidataApiClient()
    assert client.rest_client.session is None

    del client
    gc.collect()
