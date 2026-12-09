"""The UploadConfig docstring is rendered on docs.rapidata.ai, so it must describe the real fields."""

from __future__ import annotations

import inspect
import re

import pytest
from pydantic import ValidationError

from rapidata.rapidata_client.config.upload_config import UploadConfig


def _documented() -> dict[str, str]:
    # cleandoc: Python 3.13 strips the indentation of a docstring, older versions keep it.
    doc = inspect.cleandoc(UploadConfig.__doc__ or "")
    documented = dict(re.findall(r"^    (\w+) \([^)]*\): (.*)$", doc, re.M))
    assert "maxWorkers" in documented
    return documented


def test_every_documented_attribute_is_a_field():
    assert set(_documented()) <= set(UploadConfig.model_fields)


def test_documented_defaults_are_the_real_ones():
    config = UploadConfig()
    for name, text in _documented().items():
        default = re.search(r"Defaults to ([\d.]+)\.(?: |$)", text)
        if default:
            assert float(default.group(1)) == float(getattr(config, name)), name


@pytest.mark.parametrize("size", [99, 10_001])
def test_a_batch_size_outside_the_documented_range_is_rejected(size: int):
    with pytest.raises(ValidationError):
        UploadConfig(batchSize=size)


@pytest.mark.parametrize("size", [100, 10_000])
def test_the_ends_of_the_batch_size_range_are_accepted(size: int):
    assert UploadConfig(batchSize=size).batchSize == size
