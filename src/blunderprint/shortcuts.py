"""Desktop / Start menu shortcuts that launch the app with the bundled, signed pythonw.exe."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from . import db

_PS = r"""
$sh = New-Object -ComObject WScript.Shell
$dirs = @()
if ($env:CT_DIRS) { $dirs = $env:CT_DIRS.Split('|') }
else { $dirs = @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop')) }
foreach ($d in $dirs) {
  $path = Join-Path $d 'Blunderprint.lnk'
  try {
    $lnk = $sh.CreateShortcut($path)
    $lnk.TargetPath = $env:CT_TARGET
    $lnk.Arguments = $env:CT_ARGS
    $lnk.WorkingDirectory = $env:CT_WD
    $lnk.IconLocation = $env:CT_ICON
    $lnk.Description = 'Blunderprint: game analysis, mistake patterns, training plan'
    $lnk.Save()
    if (-not (Test-Path -LiteralPath $path)) { throw 'the file was not created' }
    Write-Output "OK`t$path"
  } catch {
    Write-Output ("FAIL`t$path`t" + $_.Exception.Message.Trim())
  }
}
"""

# Windows' Controlled folder access protects the Desktop (and Documents) from apps it doesn't trust.
BLOCKED_HINT = ("Windows' ransomware protection (Controlled folder access) may have blocked the Desktop. "
                "Open Start, find Blunderprint under All apps and drag it onto the Desktop instead.")


def pythonw() -> Path:
    bundled = db.app_dir() / "runtime" / "pythonw.exe"
    return bundled if bundled.exists() else Path(sys.executable).with_name("pythonw.exe")


def is_portable() -> bool:
    return (db.app_dir() / "runtime" / "pythonw.exe").exists()


def create(dirs: list[str] | None = None) -> tuple[list[str], list[tuple[str, str]]]:
    """Create 'Blunderprint.lnk' in the Start menu and on the Desktop (or in `dirs`).

    Returns (created paths, [(path, reason)] for the ones that failed).
    """
    root = db.app_dir()
    env = dict(os.environ)
    env.update({
        "CT_TARGET": str(pythonw()),
        "CT_ARGS": f'-s -E "{root / "main.py"}"',
        "CT_WD": str(root),
        "CT_ICON": str(db.asset("icon.ico")),
        "CT_DIRS": "|".join(dirs) if dirs else "",
    })
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PS], env=env,
                          capture_output=True, text=True, timeout=60, creationflags=flags)
    made, failed = [], []
    for line in proc.stdout.splitlines():
        parts = line.strip().split("\t")
        if parts[0] == "OK" and len(parts) >= 2:
            made.append(parts[1])
        elif parts[0] == "FAIL" and len(parts) >= 2:
            failed.append((parts[1], parts[2] if len(parts) > 2 else "unknown error"))
    if not made and not failed:
        raise RuntimeError(proc.stderr.strip() or "PowerShell failed")
    return made, failed
