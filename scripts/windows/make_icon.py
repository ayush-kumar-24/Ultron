"""Write Ultron's logo as data/assets/ultron_logo.ico (used by the desktop shortcut).

Run by scripts/windows/install.ps1:  .venv\\Scripts\\python.exe scripts\\windows\\make_icon.py
Prints the .ico path on success.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def main() -> int:
  os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # no window needed
  from PySide6.QtGui import QGuiApplication  # noqa: PLC0415

  from maira.shared.utils.paths import data_dir  # noqa: PLC0415
  from maira.ui.system_tray import export_icon_files  # noqa: PLC0415

  _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
  icons = export_icon_files(data_dir() / "assets")
  if icons is None:
    return 1
  print(icons.ico)
  return 0


if __name__ == "__main__":
  raise SystemExit(main())
