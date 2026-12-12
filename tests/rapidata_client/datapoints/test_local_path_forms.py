"""A path below the home directory is read, and a URL of another scheme is named as such.

`~/cat.png` and `s3://bucket/cat.png` both ended as "File not found" with a hint to
pass data_type="text", which points away from the cause.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.datapoints._asset_uploader import AssetUploader
from rapidata.rapidata_client.datapoints._datapoint import Datapoint
from rapidata.rapidata_client.datapoints._single_flight_cache import SingleFlightCache
from rapidata.rapidata_client.exceptions.failed_upload import FailedUpload
from rapidata.rapidata_client.exceptions.failed_upload_exception import (
    FailedUploadException,
)

TEXT_HINT = 'If these datapoints are text, pass data_type="text".'


def _uploader() -> tuple[AssetUploader, MagicMock]:
    service = MagicMock()
    service.environment = "rapidata.ai"
    service.asset.asset_api.asset_file_post.return_value = MagicMock(
        file_name="stored.png", warnings=None
    )
    return AssetUploader(service), service.asset.asset_api.asset_file_post


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    (home / "cat.png").write_bytes(b"png")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)
    cache = SingleFlightCache("file", {})
    monkeypatch.setattr(AssetUploader, "_get_file_cache", staticmethod(lambda: cache))
    return home


def test_a_path_below_the_home_directory_is_uploaded(home: Path):
    uploader, asset_file_post = _uploader()

    assert uploader.upload_asset("~/cat.png") == "stored.png"

    assert asset_file_post.call_args.kwargs["file"] == str(home / "cat.png")


def test_a_folder_that_is_really_named_tilde_is_read_as_given(
    home: Path, tmp_path: Path
):
    (tmp_path / "~").mkdir()
    (tmp_path / "~" / "cat.png").write_bytes(b"other png")
    uploader, asset_file_post = _uploader()

    uploader.upload_asset("~/cat.png")

    assert asset_file_post.call_args.kwargs["file"] == "~/cat.png"


@pytest.mark.parametrize(
    "url", ["s3://bucket/cat.png", "gs://bucket/cat.png", "file:///tmp/cat.png"]
)
def test_a_url_of_another_scheme_is_named_as_unsupported(home: Path, url: str):
    uploader, asset_file_post = _uploader()

    with pytest.raises(FileNotFoundError) as error:
        uploader.upload_asset(url)

    assert str(error.value) == (
        f"Unsupported URL: {url}. Only http:// and https:// URLs and "
        "local file paths can be uploaded."
    )
    asset_file_post.assert_not_called()

    datapoint = Datapoint(asset=url, data_type="media")
    failure = FailedUpload(
        item=datapoint,
        error_message=f"Asset upload failed: {error.value}",
        error_type="AssetUploadFailed",
    )
    message = str(FailedUploadException(MagicMock(), [failure], machine=MagicMock()))
    assert TEXT_HINT not in message


@pytest.mark.parametrize("path", ["missing.png", "C://missing.png", "~/missing.png"])
def test_a_missing_file_keeps_its_message(home: Path, path: str):
    uploader, _ = _uploader()

    with pytest.raises(FileNotFoundError, match="^File not found: "):
        uploader.upload_asset(path)
