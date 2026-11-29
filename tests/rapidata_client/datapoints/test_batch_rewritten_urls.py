"""The batch-upload API returns each URL as it normalised it (trimmed, lower-cased
host, default port dropped, escapes decoded), not as the caller wrote it."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from rapidata.api_client.models.batch_upload_url_status import BatchUploadUrlStatus
from rapidata.rapidata_client.datapoints._asset_uploader import AssetUploader
from rapidata.rapidata_client.datapoints._batch_asset_uploader import BatchAssetUploader
from rapidata.rapidata_client.datapoints._single_flight_cache import SingleFlightCache
from rapidata.rapidata_client.exceptions.rapidata_error import RapidataError

FROM_A_TEXT_FILE = "https://host/a.jpg\n"
AS_THE_API_RETURNS_IT = "https://host/a.jpg"
UNCHANGED = "https://host/b.jpg"


def _item(url: str, status: BatchUploadUrlStatus, file_name: str | None) -> MagicMock:
    item = MagicMock()
    item.url = url
    item.status = status
    item.file_name = file_name
    item.warnings = None
    item.error_message = (
        None if file_name else "The remote asset could not be retrieved."
    )
    item.stage = None if file_name else "download"
    item.upstream_http_status = None if file_name else 404
    return item


def _uploader(items: list[MagicMock]) -> tuple[BatchAssetUploader, MagicMock]:
    openapi_service = MagicMock()
    openapi_service.environment = "rapidata.ai"
    result = MagicMock()
    result.items = items
    openapi_service.asset.batch_upload_api.asset_batch_upload_batch_upload_id_get.return_value = (
        result
    )
    return BatchAssetUploader(openapi_service), openapi_service


def test_url_the_api_rewrote_is_uploaded_under_the_callers_spelling():
    cache = SingleFlightCache("test url cache", storage={})
    with patch.object(AssetUploader, "_url_cache", cache):
        uploader, openapi_service = _uploader(
            [
                _item(
                    AS_THE_API_RETURNS_IT, BatchUploadUrlStatus.COMPLETED, "batch-a.jpg"
                ),
                _item(UNCHANGED, BatchUploadUrlStatus.COMPLETED, "batch-b.jpg"),
            ]
        )
        single = MagicMock()
        single.file_name = "single-a.jpg"
        single.warnings = None
        openapi_service.asset.asset_api.asset_url_post.return_value = single

        successful, failed = uploader._process_single_batch(
            "batch-1", {"batch-1": [FROM_A_TEXT_FILE, UNCHANGED]}
        )

        assert failed == []
        assert sorted(successful) == sorted([FROM_A_TEXT_FILE, UNCHANGED])
        openapi_service.asset.asset_api.asset_url_post.assert_called_once_with(
            url=FROM_A_TEXT_FILE
        )
        asset_uploader = uploader.asset_uploader
        assert cache.get_storage() == {
            asset_uploader.get_url_cache_key(FROM_A_TEXT_FILE): "single-a.jpg",
            asset_uploader.get_url_cache_key(UNCHANGED): "batch-b.jpg",
        }


def test_rewritten_url_that_fails_is_reported_under_the_callers_spelling():
    cache = SingleFlightCache("test url cache", storage={})
    with patch.object(AssetUploader, "_url_cache", cache):
        uploader, openapi_service = _uploader(
            [_item(AS_THE_API_RETURNS_IT, BatchUploadUrlStatus.FAILED, None)]
        )
        openapi_service.asset.asset_api.asset_url_post.side_effect = RapidataError(
            status_code=400,
            message="The remote asset could not be retrieved.",
            details={
                "title": "The remote asset could not be retrieved.",
                "stage": "download",
                "upstreamHttpStatus": 404,
            },
        )

        successful, failed = uploader._process_single_batch(
            "batch-1", {"batch-1": [FROM_A_TEXT_FILE]}
        )

        assert successful == []
        assert [(f.item, f.error_message, f.stage, f.http_status) for f in failed] == [
            (
                FROM_A_TEXT_FILE,
                "The remote asset could not be retrieved.",
                "download",
                404,
            )
        ]
        assert cache.get_storage() == {}


def test_batch_without_rewritten_urls_makes_no_single_uploads():
    cache = SingleFlightCache("test url cache", storage={})
    with patch.object(AssetUploader, "_url_cache", cache):
        uploader, openapi_service = _uploader(
            [_item(UNCHANGED, BatchUploadUrlStatus.COMPLETED, "batch-b.jpg")]
        )

        successful, failed = uploader._process_single_batch(
            "batch-1", {"batch-1": [UNCHANGED]}
        )

        assert (successful, failed) == ([UNCHANGED], [])
        openapi_service.asset.asset_api.asset_url_post.assert_not_called()
