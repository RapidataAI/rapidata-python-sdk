"""The upload cache tells apart two files that share a relative path, a size and a modification time.

The key held the path as typed, so `x.png` uploaded from inside `model_a/` answered for
`x.png` inside `model_b/`: the second file was never uploaded and labelers got the first.
"""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from rapidata.rapidata_client.config import rapidata_config
from rapidata.rapidata_client.config.upload_config import UploadConfig
from rapidata.rapidata_client.datapoints._asset_uploader import AssetUploader

STAMP = 1_766_000_000_000_000_000


@pytest.fixture(params=[True, False], ids=["disk", "memory"])
def uploader(request, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        rapidata_config,
        "upload",
        UploadConfig(
            cacheLocation=tmp_path / "upload_cache",
            cacheShards=4,
            cacheToDisk=request.param,
        ),
    )
    monkeypatch.setattr(AssetUploader, "_file_cache", None)
    monkeypatch.setattr(AssetUploader, "_file_cache_uses_disk", None)

    service = MagicMock()
    service.environment = "rapidata.ai"
    service.asset.asset_api.asset_file_post.side_effect = lambda file, **_: MagicMock(
        file_name=f"uploaded-{Path(file).resolve().parent.name}.png", warnings=None
    )
    uploader = AssetUploader(service)
    yield uploader, service
    storage = uploader._get_file_cache().get_storage()
    if not isinstance(storage, dict):
        storage.close()


def _same_size_and_time(folder: Path, content: bytes) -> Path:
    folder.mkdir()
    path = folder / "x.png"
    path.write_bytes(content)
    os.utime(path, ns=(STAMP, STAMP))
    return path


def test_the_same_relative_path_in_two_folders_is_uploaded_twice(
    uploader, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    asset_uploader, service = uploader
    first = _same_size_and_time(tmp_path / "model_a", b"red pixels")
    second = _same_size_and_time(tmp_path / "model_b", b"bluepixels")
    assert first.stat().st_size == second.stat().st_size
    assert first.stat().st_mtime_ns == second.stat().st_mtime_ns

    monkeypatch.chdir(first.parent)
    from_a = asset_uploader.upload_asset("x.png")
    monkeypatch.chdir(second.parent)
    from_b = asset_uploader.upload_asset("x.png")

    assert (from_a, from_b) == ("uploaded-model_a.png", "uploaded-model_b.png")
    assert service.asset.asset_api.asset_file_post.call_count == 2


def test_one_file_is_uploaded_once_whether_named_relative_or_absolute(
    uploader, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    asset_uploader, service = uploader
    image = _same_size_and_time(tmp_path / "model_a", b"red pixels")

    monkeypatch.chdir(image.parent)
    assert asset_uploader.upload_asset("x.png") == "uploaded-model_a.png"
    assert asset_uploader.upload_asset(str(image)) == "uploaded-model_a.png"

    service.asset.asset_api.asset_file_post.assert_called_once()
