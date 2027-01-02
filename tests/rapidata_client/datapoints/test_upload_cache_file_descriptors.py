from __future__ import annotations

import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from rapidata.rapidata_client.config import rapidata_config
from rapidata.rapidata_client.config.upload_config import UploadConfig
from rapidata.rapidata_client.datapoints._asset_upload_orchestrator import (
    AssetUploadOrchestrator,
)
from rapidata.rapidata_client.datapoints._asset_uploader import AssetUploader

pytestmark = pytest.mark.skipif(
    not os.path.isdir("/proc/self/fd"), reason="counts descriptors through /proc"
)

SHARDS = 32
WORKERS = 25
FILES = 300


def _cache_descriptors(cache_dir: Path) -> int:
    count = 0
    for fd in os.listdir("/proc/self/fd"):
        try:
            target = os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            continue
        count += target.startswith(str(cache_dir))
    return count


@pytest.fixture
def cache_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cache_dir = tmp_path / "upload_cache"
    monkeypatch.setattr(
        rapidata_config,
        "upload",
        UploadConfig(cacheLocation=cache_dir, cacheShards=SHARDS, maxWorkers=WORKERS),
    )
    monkeypatch.setattr(rapidata_config.logging, "silent_mode", True)
    monkeypatch.setattr(AssetUploader, "_file_cache", None)
    monkeypatch.setattr(AssetUploader, "_file_cache_uses_disk", None)
    return cache_dir


def test_upload_of_many_files_keeps_cache_descriptors_bounded(
    cache_dir: Path, tmp_path: Path
):
    files = []
    for i in range(FILES):
        path = tmp_path / f"{i}.png"
        path.write_bytes(b"\x89PNG" + i.to_bytes(4, "big"))
        files.append(str(path))
    peak = 0
    lock = threading.Lock()

    def upload(file: str, **kwargs):
        nonlocal peak
        open_now = _cache_descriptors(cache_dir)
        with lock:
            peak = max(peak, open_now)
        return SimpleNamespace(file_name=f"asset-{Path(file).name}", warnings=None)

    service = SimpleNamespace(
        environment="rapidata.ai",
        asset=SimpleNamespace(asset_api=SimpleNamespace(asset_file_post=upload)),
    )

    failed = AssetUploadOrchestrator(service).upload_all_assets(set(files))  # type: ignore[arg-type]

    assert failed == []
    # A thread holds at most one shard at a time: database, write-ahead log, shared memory.
    assert peak <= 3 * SHARDS + 3 * WORKERS
    assert _cache_descriptors(cache_dir) == 0


def test_cached_files_are_found_again_after_the_connections_closed(
    cache_dir: Path, tmp_path: Path
):
    path = tmp_path / "cat.png"
    path.write_bytes(b"\x89PNG")
    calls = []

    def upload(file: str, **kwargs):
        calls.append(file)
        return SimpleNamespace(file_name="asset-cat.png", warnings=None)

    service = SimpleNamespace(
        environment="rapidata.ai",
        asset=SimpleNamespace(asset_api=SimpleNamespace(asset_file_post=upload)),
    )
    uploader = AssetUploader(service)  # type: ignore[arg-type]

    assert uploader.upload_asset(str(path)) == "asset-cat.png"
    assert _cache_descriptors(cache_dir) == 0
    assert uploader.upload_asset(str(path)) == "asset-cat.png"
    assert calls == [str(path)]
