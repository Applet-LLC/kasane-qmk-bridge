# SPDX-License-Identifier: GPL-2.0-or-later
"""Entry point for the PyInstaller exe (a top-level script, so it uses an absolute import; `python -m kasane_qmk_bridge` uses __main__.py)."""
import sys

from kasane_qmk_bridge.cli import main

if __name__ == "__main__":
    sys.exit(main())
