"""Importing the SDK must not raise a DeprecationWarning.

Projects that run their tests with ``filterwarnings = error`` cannot import a
package that does.
"""

from __future__ import annotations

import os
import subprocess
import sys


def test_import_passes_with_deprecation_warnings_as_errors():
    result = subprocess.run(
        [sys.executable, "-W", "error::DeprecationWarning", "-c", "import rapidata"],
        capture_output=True,
        text=True,
        env={**os.environ, "RAPIDATA_DISABLE_OTLP": "1"},
        check=False,
    )

    assert result.returncode == 0, result.stderr[-600:]
