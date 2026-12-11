"""Double-click to start Network LABS 2 (on Windows, without a console window)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from netlabs.__main__ import main  # noqa: E402

sys.exit(main())
