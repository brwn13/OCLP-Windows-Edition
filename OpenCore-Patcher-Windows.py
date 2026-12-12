"""
OpenCore-Patcher-Windows.py: Windows entry point for OpenCore Legacy Patcher
"""

import sys
from pathlib import Path

# Ensure package root is on sys.path
_ROOT = Path(__file__).parent.resolve()
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from opencore_legacy_patcher import application_entry


if __name__ == "__main__":
    application_entry.main()
