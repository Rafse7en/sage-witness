"""Script entry point for the Memory Model v1.0 CLI.

The canonical CLI lives in the package at ``sage_witness.core_layer.cli``.
This mirror keeps the former ``core/tests/cli.py`` path working:

    python src/sage_witness/core_layer/tests/cli.py --json ...
"""

from __future__ import annotations

import os
import sys

_SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from sage_witness.core_layer.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
