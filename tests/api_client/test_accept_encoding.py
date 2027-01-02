from __future__ import annotations

import httpx2

from rapidata.api_client.rest import RESTClientObject


class _Configuration:
    ssl_ca_cert = None
    verify_ssl = True
    proxy = None
    proxy_headers = None
    retries = None


def _session() -> httpx2.Client:
    client = RESTClientObject.__new__(RESTClientObject)
    client.configuration = _Configuration()  # type: ignore[attr-defined]
    client.setup_oauth_with_token(
        client_id="client-id",
        client_secret="client-secret",
        token={
            "access_token": "access-token",
            "token_type": "Bearer",
            "expires_at": 4_102_444_800,
        },
        token_endpoint="https://auth.example/connect/token",
    )
    assert client.session is not None
    return client.session


def test_requests_ask_for_encodings_the_standard_library_reads():
    session = _session()
    try:
        request = session.build_request("GET", "https://api.example/benchmarks")
    finally:
        session.close()

    assert request.headers["accept-encoding"] == "gzip, deflate"


def test_brotli_in_the_environment_does_not_change_the_request(monkeypatch):
    import httpx2._client as httpx2_client

    monkeypatch.setattr(httpx2_client, "ACCEPT_ENCODING", "gzip, deflate, br, zstd")
    session = _session()
    try:
        request = session.build_request("GET", "https://api.example/benchmarks")
    finally:
        session.close()

    assert "br" not in request.headers["accept-encoding"]
