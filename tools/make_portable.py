"""Assemble dist/Blunderprint: a portable Windows folder that runs on the signed python.org runtime.

Run with a python.org CPython (not the Microsoft Store one) whose environment has the app's dependencies:
    pip install -e ".[all]"
    python tools/fetch_stockfish.py
    python tools/fetch_maia.py
    python tools/make_portable.py [out_dir] [--zip]

Why not PyInstaller: its unsigned bootloader .exe gets blocked by Microsoft Defender SmartScreen and Smart App
Control on many machines, while pythonw.exe is signed by the Python Software Foundation. The app's own code is
precompiled to hash-checked .pyc files, so Python never needs to write next to it.
"""
from __future__ import annotations

import argparse
import compileall
import py_compile
import re
import shutil
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from blunderprint import __version__  # noqa: E402

OUT = ROOT / "dist" / "Blunderprint"
BASE = Path(sys.base_prefix)
SITE = Path(next(p for p in sys.path if p.endswith("site-packages")))
LAUNCHER = '''"""Starts Blunderprint with the bundled runtime (see Blunderprint.cmd)."""
import sys

from blunderprint.ui.main_window import run

if __name__ == "__main__":
    sys.exit(run())
'''

RUNTIME_FILES = ["python.exe", "pythonw.exe", "python3.dll", f"python{sys.version_info[0]}{sys.version_info[1]}.dll",
                 "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"]
SKIP_DLLS = {"_tkinter.pyd", "tcl86t.dll", "tk86t.dll"}
SKIP_LIB = {"site-packages", "test", "tkinter", "idlelib", "ensurepip", "turtledemo", "lib2to3", "__pycache__",
            "venv", "pydoc_data"}

# PySide6: only what the app imports (QtCore, QtGui, QtWidgets, QtSvg) and the plugins Qt Widgets needs.
PYSIDE_KEEP_FILES = {
    "__init__.py", "_config.py", "_git_pyside_version.py",
    "QtCore.pyd", "QtGui.pyd", "QtWidgets.pyd", "QtSvg.pyd",
    "Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll", "Qt6Svg.dll",
    "pyside6.abi3.dll", "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "concrt140.dll",
    "vcruntime140.dll", "vcruntime140_1.dll", "qt.conf",
}
PYSIDE_KEEP_DIRS = {"support"}
PYSIDE_PLUGINS = {
    "platforms": {"qwindows.dll", "qoffscreen.dll", "qminimal.dll"},
    "styles": None,
    "imageformats": {"qico.dll", "qsvg.dll", "qjpeg.dll", "qgif.dll"},
    "iconengines": None,
}


def precompile(path: Path, **kw) -> None:
    # Hash-checked .pyc files stay valid after a copy changes file times, so Python never has to
    # rewrite them; a folder under Controlled folder access would otherwise block those writes.
    compileall.compile_dir(str(path), quiet=1, invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH, **kw)


def ignore_cache(_dir, names):
    return [n for n in names if n == "__pycache__" or n.endswith(".pyc")]


def dependency_closure(root: str) -> list[metadata.Distribution]:
    """The installed distribution and everything it requires (optional extras left out)."""
    seen: set[str] = set()
    todo, found = [root], []
    while todo:
        name = todo.pop()
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue  # only needed on other Python versions
        found.append(dist)
        for req in dist.requires or []:
            if "extra ==" not in req:
                todo.append(re.match(r"[A-Za-z0-9_.\-]+", req).group(0))
    return found


def copy_distributions(root: str, site: Path) -> list[str]:
    names = []
    for dist in dependency_closure(root):
        names.append(f"{dist.metadata['Name']} {dist.version}")
        for rel in dist.files or []:
            if rel.parts[0] == ".." or "__pycache__" in rel.parts or rel.suffix == ".pyc":
                continue  # console scripts live outside site-packages
            src = Path(str(dist.locate_file(rel)))
            if src.is_file():
                dst = site / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
    return names


def copy_runtime(dst: Path) -> None:
    dst.mkdir(parents=True)
    for name in RUNTIME_FILES:
        shutil.copy2(BASE / name, dst / name)
    (dst / "DLLs").mkdir()
    for f in (BASE / "DLLs").iterdir():
        if f.is_file() and f.name not in SKIP_DLLS:
            shutil.copy2(f, dst / "DLLs" / f.name)
    lib = dst / "Lib"
    lib.mkdir()
    for item in (BASE / "Lib").iterdir():
        if item.name in SKIP_LIB:
            continue
        if item.is_dir():
            shutil.copytree(item, lib / item.name, ignore=ignore_cache)
        else:
            shutil.copy2(item, lib / item.name)
    site = lib / "site-packages"
    site.mkdir()
    for pkg in ("chess", "segno", "shiboken6"):
        shutil.copytree(SITE / pkg, site / pkg, ignore=ignore_cache)
    print("AI coach packages: " + ", ".join(copy_distributions("anthropic", site)))
    print("Bluetooth (electronic board) packages: " + ", ".join(copy_distributions("bleak", site)))
    src, out = SITE / "PySide6", site / "PySide6"
    out.mkdir()
    for f in src.iterdir():
        if f.is_file() and f.name in PYSIDE_KEEP_FILES:
            shutil.copy2(f, out / f.name)
        elif f.is_dir() and f.name in PYSIDE_KEEP_DIRS:
            shutil.copytree(f, out / f.name, ignore=ignore_cache)
    for group, keep in PYSIDE_PLUGINS.items():
        sdir = src / "plugins" / group
        if not sdir.is_dir():
            continue
        ddir = out / "plugins" / group
        ddir.mkdir(parents=True)
        for f in sdir.iterdir():
            if keep is None or f.name in keep:
                shutil.copy2(f, ddir / f.name)
    precompile(lib, workers=0)


def copy_app(dst: Path) -> None:
    engines = ROOT / "engines"
    if not (engines / "stockfish.exe").is_file():
        raise SystemExit("engines/stockfish.exe is missing: run python tools/fetch_stockfish.py first")
    if not (engines / "lc0" / "lc0.exe").is_file() or not list((engines / "maia").glob("maia-*.pb.gz")):
        raise SystemExit("lc0 or the Maia networks are missing: run python tools/fetch_maia.py first")
    (dst / "main.py").write_text(LAUNCHER, encoding="utf-8")
    shutil.copytree(ROOT / "src" / "blunderprint", dst / "blunderprint", ignore=ignore_cache)
    (dst / "engines").mkdir()
    for name in ("stockfish.exe", "Stockfish-LICENSE.txt", "VERSION"):
        if (engines / name).is_file():
            shutil.copy2(engines / name, dst / "engines" / name)
    for folder in ("lc0", "maia"):  # exactly what fetch_maia.py put there
        shutil.copytree(engines / folder, dst / "engines" / folder)
    for name in ("README.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "CHANGELOG.md"):
        shutil.copy2(ROOT / name, dst / name)
    precompile(dst / "blunderprint")
    (dst / "Blunderprint.cmd").write_text(
        '@echo off\r\nstart "" "%~dp0runtime\\pythonw.exe" -s -E "%~dp0main.py" %*\r\n', encoding="ascii")


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the portable Windows app.")
    ap.add_argument("out", nargs="?", type=Path, default=OUT, help="target folder (default dist/Blunderprint)")
    ap.add_argument("--zip", action="store_true", help="also write dist/Blunderprint-<version>-windows-x64.zip")
    args = ap.parse_args()
    if sys.platform != "win32":
        raise SystemExit("The portable build bundles the Windows python.org runtime: run it on Windows.")
    out = args.out.resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    copy_runtime(out / "runtime")
    copy_app(out)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"built {out} ({size / 1e6:.0f} MB)")
    if args.zip:
        archive = ROOT / "dist" / f"Blunderprint-{__version__}-windows-x64"
        shutil.make_archive(str(archive), "zip", root_dir=out.parent, base_dir=out.name)
        print(f"wrote {archive}.zip")


if __name__ == "__main__":
    main()
