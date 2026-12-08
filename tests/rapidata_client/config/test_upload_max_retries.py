"""``maxRetries`` counts attempts, so the uploaders need at least one."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from rapidata.rapidata_client.config.upload_config import UploadConfig


def test_zero_is_rejected_when_set():
    config = UploadConfig()

    with pytest.raises(ValidationError, match="greater than or equal to 1"):
        config.maxRetries = 0

    assert config.maxRetries == 3


def test_zero_is_rejected_at_creation():
    with pytest.raises(ValidationError, match="greater than or equal to 1"):
        UploadConfig(maxRetries=0)


def test_one_attempt_is_allowed():
    config = UploadConfig()

    config.maxRetries = 1

    assert config.maxRetries == 1
