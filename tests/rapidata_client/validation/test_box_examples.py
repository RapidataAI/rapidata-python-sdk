"""Every ``Box(...)`` written in the SDK's docstrings must be a box the class accepts."""

from __future__ import annotations

import inspect
import re

import rapidata.rapidata_client.validation.rapids.rapids_manager as rapids_manager
import rapidata.rapidata_client.validation.validation_set_manager as validation_set_manager
from rapidata.rapidata_client.validation.rapids.box import Box


def test_box_examples_in_docstrings_can_be_built():
    source = inspect.getsource(validation_set_manager) + inspect.getsource(rapids_manager)
    examples = set(re.findall(r"Box\([^()]*\)", source))

    assert examples, "no Box example found"
    for example in sorted(examples):
        eval(example, {"Box": Box})  # noqa: S307 - text from this repository
