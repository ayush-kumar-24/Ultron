"""The one-click Windows installer files: present, readable by Windows, and the icon helper works."""

from __future__ import annotations

import os
import subprocess
import sys

from maira.shared.utils.paths import project_root

ROOT = project_root()
SCRIPTS = [ROOT / "scripts/windows/install.ps1", ROOT / "scripts/windows/update.ps1"]
BATS = [ROOT / "Install Ultron.bat", ROOT / "Update Ultron.bat"]


def test_scripts_are_ascii_for_windows_powershell() -> None:
  # Windows PowerShell 5.1 reads BOM-less UTF-8 as ANSI: non-ASCII text would break.
  for path in SCRIPTS + BATS:
    path.read_bytes().decode("ascii")


def test_bat_files_start_the_matching_script() -> None:
  assert "scripts\\windows\\install.ps1" in BATS[0].read_text()
  assert "scripts\\windows\\update.ps1" in BATS[1].read_text()
  for bat in BATS:
    text = bat.read_text()
    assert "-ExecutionPolicy Bypass" in text and "pause" in text


def test_installer_never_recreates_the_run_key() -> None:
  # New-Item -Force on the Run key would wipe the user's other startup programs.
  text = SCRIPTS[0].read_text()
  assert "New-Item" not in text
  assert 'Set-ItemProperty -Path "HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" -Name "Ultron"' in text


def test_installer_shortcut_matches_start_with_windows() -> None:
  # Same launcher as AutostartManager, so the tray toggle sees the installer's entry.
  text = SCRIPTS[0].read_text()
  assert "ultron.pyw" in text and "--background" in text and "pythonw.exe" in text


def test_make_icon_writes_an_ico() -> None:
  result = subprocess.run(
    [sys.executable, str(ROOT / "scripts/windows/make_icon.py")],
    capture_output=True, text=True, timeout=120, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
  )
  assert result.returncode == 0, result.stderr
  ico = result.stdout.strip().splitlines()[-1]
  assert ico.endswith("ultron_logo.ico")
