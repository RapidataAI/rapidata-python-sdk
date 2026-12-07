"""The example in the RapidataConfig docstring, shown on docs.rapidata.ai, must run."""

from __future__ import annotations

import inspect
import re
import textwrap

from rapidata.rapidata_client.config.rapidata_config import RapidataConfig


def test_the_docstring_example_sets_a_setting_that_exists():
    doc = inspect.cleandoc(RapidataConfig.__doc__ or "")
    example = re.search(r"```python\n(.*?)```", doc, re.S)
    assert example is not None
    code = textwrap.dedent(example.group(1))
    assert "from rapidata import rapidata_config\n" in code
    # A fresh object instead of the imported one, so the test leaves the global settings alone.
    config = RapidataConfig()

    exec(  # noqa: S102 - text from this repository
        code.replace("from rapidata import rapidata_config\n", ""),
        {"rapidata_config": config},
    )

    assert config.upload.maxWorkers == 20
